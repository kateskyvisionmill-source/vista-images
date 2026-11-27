#!/usr/bin/env python3
"""
Builds the Vista daily-landscape image pool from Wikimedia Commons.

ONLY files whose licence is CC0 or public domain are accepted. Every file is
checked twice: by structured data in the search (P275=CC0 / P6216=public domain)
and again by the file's own licence metadata (License must be "cc0" or "pd",
no extra restrictions such as personality or trademark rights).

Runs in GitHub Actions (the watch fetches the result through GitHub Pages):
    python3 tools/build_pool.py            # top up every category to TARGET
    python3 tools/build_pool.py --rebuild  # re-render all JPEGs from pool.json

State:  pool.json      ordered list per category (append-only, so a photo keeps its number)
        blocklist.txt  one Commons file title per line; removed from the pool on the next run
Output: docs/<cat>/<NNN>.jpg   454x454 JPEG (largest watch screen; the phone resizes)
        docs/manifest.json     {"v":2,"n":{"lakes":60,...}}   read by the watch
        docs/index.html        contact sheet for review
        CREDITS.md             title, author, licence, source link of every photo
"""
import html as htmlmod
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from PIL import Image, ImageEnhance, ImageOps, ImageStat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
API = "https://commons.wikimedia.org/w/api.php"
UA = "VistaWatchFacePool/1.0 (https://github.com/kateskyvisionmill-source/vista-images; Garmin watch face, CC0/PD only)"
SIZE = 454
REPO = "https://github.com/kateskyvisionmill-source/vista-images"
PAGES = "https://kateskyvisionmill-source.github.io/vista-images/"
TARGET = int(os.environ.get("VISTA_TARGET", "60"))
MAX_NEW_PER_RUN = int(os.environ.get("VISTA_MAX_NEW", "100"))  # per category per run

# Order matters: the watch uses the index of each category (keep in sync with tools/gen_options.py in Vista).
CATEGORIES = [
    ("lakes", "Lakes", ["lake", "alpine lake", "lake mountains", "lake reflection", "lake shore"]),
    ("mountains", "Mountains", ["mountain landscape", "mountain peak", "mountains valley", "mountain range", "alps"]),
    ("sea", "Sea & coast", ["coast", "beach", "seascape", "sea cliffs", "ocean waves", "bay"]),
    ("forests", "Forests", ["forest", "forest trail", "woodland trees", "pine forest", "redwood forest"]),
    ("waterfalls", "Waterfalls", ["waterfall", "waterfalls", "falls river", "cascade"]),
    ("snow", "Snow", ["snow landscape", "winter landscape", "snowy mountains", "snow trees", "glacier"]),
    ("desert", "Desert", ["desert", "sand dunes", "desert landscape", "canyon desert", "badlands"]),
    ("night", "Night sky", ["milky way", "night sky stars", "aurora borealis", "starry night", "night sky national park"]),
    ("greece", "Greek islands", ["Santorini caldera", "Santorini sea", "Greece beach", "Greek island coast",
                                 "Greece sea", "Zakynthos beach", "Navagio", "Mykonos coast", "Milos beach",
                                 "Crete beach", "Balos", "Elafonisi", "Corfu coast", "Kefalonia beach",
                                 "Naxos beach", "Rhodes coast", "Cyclades sea", "Aegean sea coast"]),
    ("autumn", "Autumn", ["autumn forest colors", "fall foliage trees", "autumn landscape lake", "autumn mountains",
                          "fall colors forest", "autumn trees landscape", "autumn valley"]),
    ("rivers", "Rivers", ["river landscape", "river valley", "river canyon", "mountain river", "river bend",
                          "stream forest", "creek mountains"]),
    ("volcanoes", "Volcanoes & rocks", ["volcano", "volcanic landscape", "rock formation", "lava", "arch rock"]),
]
CAT_KEYS = [c[0] for c in CATEGORIES]

LICENCE_FILTERS = ["haswbstatement:P275=Q6938433"]
if os.environ.get("VISTA_LICENCE", "cc0").lower() == "all":
    LICENCE_FILTERS.append("haswbstatement:P6216=Q19652")

# Titles/categories with these words are not landscape photos (or contain people, text, etc.)
BAD = re.compile(
    r"(\buss\b|missile|launch|artist|impression|orbit|satellite|landsat|sentinel|\biss0|astronaut|"
    r"data acquired|\bmaps?\b|diagram|chart|logo|church|cathedral|chapel|monastery|temple|museum|building|"
    r"\bhouses?\b|hotel|street|station|portrait|woman|\bmen\b|\bman\b|girl|\bboy\b|people|person|wedding|"
    r"couple|selfie|\bcars?\b|truck|\bships?\b|aircraft|airplane|helicopter|soldier|army|navy|military|"
    r"\bsigns?\b|poster|stamp|painting|drawing|engraving|illustration|lithograph|postcard|spitzer|hubble|"
    r"chandra|nebula|x-ray|infrared|composite|annotated|graph|food|\bdogs?\b|\bcats?\b|\bbirds?\b|insect|"
    r"flower|close-up|macro|crowd|festival|concert|protest|interior|aerial view of the|screenshot|text|"
    r"school|gannet|kingfisher|heron|\bgulls?\b|\bduck|\bgeese|\bgoose|\bdeer\b|\bbears?\b|\belk\b|moose|bison|"
    r"\bfish|\bfox\b|\bwolf|eagle|\bowl\b|animal|\bmatpc\b|\bloc\b|library of congress|\bhorse|\bcows?\b|sheep|"
    r"kayak|canoe|swimmer|surfer|hiker|hiking|climber|tent|camp(ing|site)|bench|boardwalk|pier|dock|"
    r"manuscript|folio|codex|score|sheet music|\bpage\b|document|letter|\bbook|\bcoin|vase|\bicon\b|fresco|"
    r"mosaic|sculpture|statue|relief|inscription|louvre|cemetery|grave|wreath|tower|observatory|ceiling|"
    r"balloon|buggy|jeep|vehicle|\bbridge|\broad\b|railway|lodge|cabin|cottage|village|\btown\b|\bcity\b|"
    r"harbou?r|\bboats?\b|yacht|dories|\bhut\b|ruins?\b|castle|\bfort\b|monument|fire\b|firefight|wildfire|"
    r"smoke|volunteer|trail work|expedition|stargazing|silhouette|footprint|wildlife|robin|sightseeing|"
    r"exploring|looking off|observing)",
    re.I)
MAX_PER_AUTHOR = 5     # variety: no long series from one photographer / agency in a category
YEAR = re.compile(r"(1[89]\d\d|20\d\d)")
NIGHT_BAD = re.compile(r"(galaxy cluster|telescope image|eso\d|hst|webb|jwst)", re.I)
GOOD_SOURCE = re.compile(r"(national park|\bnps\b|usfws|usgs|\bblm\b|forest service|noaa)", re.I)


def api(params):
    params = dict(params, format="json", maxlag="5")
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            if "error" in data and data["error"].get("code") == "maxlag":
                time.sleep(5)
                continue
            return data
        except Exception as e:  # noqa: BLE001
            print("  api retry", attempt, e)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("Commons API failed")


def fetch(url):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            print("  download retry", attempt, e)
            time.sleep(4 * (attempt + 1))
    return None


def strip_html(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", s).strip()


def search(query, limit=250):
    out, offset = [], 0
    while offset < limit:
        data = api({
            "action": "query", "generator": "search", "gsrnamespace": 6, "gsrlimit": 50,
            "gsroffset": offset, "gsrsearch": query + " filetype:bitmap",
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280,
            "iiextmetadatafilter": "License|LicenseShortName|LicenseUrl|DateTimeOriginal|Restrictions|Categories|Artist|Credit|Copyrighted|AttributionRequired",
        })
        out.extend((data.get("query") or {}).get("pages", {}).values())
        cont = data.get("continue") or {}
        if "gsroffset" not in cont:
            break   # no more search pages (Commons may send "continue" without an offset)
        offset = cont["gsroffset"]
        time.sleep(0.3)
    return out


# Public domain is accepted ONLY for works of US federal agencies (17 U.S.C. 105). Every other kind
# of "public domain" (expired copyright of old works, photos of artworks, Flickr's Public Domain Mark,
# un-reviewed claims) is rejected: those claims are weaker than a CC0 dedication or a federal work.
PD_FEDERAL = re.compile(r"^(PD[ -]US[ -]?(NPS|USDA|BLM|NOAA|USGS|FWS|USFWS|Government|Army|Navy|Air Force|"
                        r"NASA|DOI|Interior|Forest Service)|PD[ -]USGS|PD[ -]USDA|PD[ -]USGov)", re.I)
PD_WEAK = re.compile(r"(PD[ -]old|PD[ -]Art|PD France|missing SDC copyright status|FlickrPDM|Public Domain Mark|PD[ -]ineligible|"
                     r"PD[ -]textlogo|PD[ -]shape|PD[ -]simple)", re.I)
# Commons categories that mean the file's licence is being questioned.
DISPUTED = re.compile(r"(deletion request|copyright violation|speedy delet|disputed|unknown copyright|"
                      r"no permission|no source|license review needed|possible copyright|insufficient)", re.I)
# Default: CC0 only (Peter's choice, 2026-11-27). VISTA_LICENCE=all also allows US federal works.
CC0_ONLY = os.environ.get("VISTA_LICENCE", "cc0").lower() != "all"


def cat_list(meta):
    return [c.strip() for c in (meta.get("Categories", {}).get("value") or "").split("|") if c.strip()]


def licence_ok(meta, cats=None):
    lic = (meta.get("License", {}).get("value") or "").lower().strip()
    if strip_html(meta.get("Restrictions", {}).get("value")):
        return False
    if (meta.get("AttributionRequired", {}).get("value") or "").lower() == "true":
        return False
    cats = cat_list(meta) if cats is None else cats
    if any(DISPUTED.search(c) for c in cats):
        return False
    if lic == "cc0":
        return True
    if lic == "pd" and not CC0_ONLY:
        return any(PD_FEDERAL.search(c) for c in cats) and not any(PD_WEAK.search(c) for c in cats)
    return False


def verify_pool(pool):
    """Re-check every photo already in the pool against Commons. Returns titles that must go."""
    titles = [e["title"] for k in CAT_KEYS for e in pool[k]]
    bad = set()
    for s in range(0, len(titles), 50):
        batch = titles[s:s + 50]
        # Categories come from each file's own metadata: prop=categories is cut off across 50 files.
        data = api({
            "action": "query", "titles": "|".join(batch), "redirects": 1,
            "prop": "imageinfo", "iiprop": "extmetadata",
            "iiextmetadatafilter": "License|LicenseShortName|Restrictions|AttributionRequired|Categories",
        })
        q = data.get("query") or {}
        back = {}
        for n in q.get("normalized", []) + q.get("redirects", []):
            back[n["to"]] = back.get(n["from"], n["from"])
        seen = set()
        for page in (q.get("pages") or {}).values():
            t = back.get(page["title"], page["title"])
            seen.add(t)
            info = (page.get("imageinfo") or [None])[0]
            if "missing" in page or not info:
                bad.add(t)
                continue
            if not licence_ok(info.get("extmetadata") or {}):
                bad.add(t)
        bad.update(t for t in batch if t not in seen)
        time.sleep(0.3)
    for t in sorted(bad):
        print("  licence re-check failed, removing:", t)
    return bad


def candidate(page, cat):
    info = (page.get("imageinfo") or [None])[0]
    if not info:
        return None
    meta = info.get("extmetadata") or {}
    if not licence_ok(meta):
        return None
    if info.get("mime") != "image/jpeg":
        return None
    w, h = info.get("width", 0), info.get("height", 0)
    if min(w, h) < 1000 or not (0.6 <= w / max(h, 1) <= 2.2):
        return None
    cats = meta.get("Categories", {}).get("value") or ""
    text = page["title"] + " " + cats
    if BAD.search(text):
        return None
    if cat == "night" and NIGHT_BAD.search(text):
        return None
    # Modern colour photos only (drops old archive scans, paintings and engravings).
    y = YEAR.search(strip_html(meta.get("DateTimeOriginal", {}).get("value")))
    if y and int(y.group(1)) < 1995:
        return None
    score = math.log(min(w, h))
    if "unsplash" in page["title"].lower():
        score += 3
    if GOOD_SOURCE.search(text):
        score += 2
    if "Quality images" in cats or "Featured pictures" in cats:
        score += 2
    return {
        "title": page["title"],
        "thumb": info.get("thumburl") or info.get("url"),
        "page": info.get("descriptionurl"),
        "author": strip_html(meta.get("Artist", {}).get("value"))[:120] or "unknown",
        "licence": strip_html(meta.get("LicenseShortName", {}).get("value")) or meta["License"]["value"],
        "score": round(score, 2),
    }


def looks_ok(img, cat):
    """Reject grey archive scans, sepia drawings and almost-black frames."""
    mean = ImageStat.Stat(img.resize((64, 64)).convert("HSV")).mean
    sat = mean[1] / 255.0
    val = mean[2] / 255.0
    if cat == "night":
        return sat >= 0.08 and val >= 0.06
    return sat >= 0.15 and val >= 0.12


def render(raw, path, cat=None):
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if cat is not None and not looks_ok(img, cat):
        raise ValueError("no colour / too dark")
    img = ImageOps.fit(img, (SIZE, SIZE), Image.LANCZOS, centering=(0.5, 0.55))
    # Slightly darker so white digits stay readable (playbook: dark backgrounds, readable text).
    img = ImageEnhance.Brightness(img).enhance(0.88)
    img = ImageEnhance.Color(img).enhance(1.08)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "JPEG", quality=80, optimize=True, progressive=False)


def photo_name(title):
    """'File:Mountains reflected in a lake (Unsplash).jpg' -> 'Mountains reflected in a lake'"""
    n = re.sub(r"^File:", "", title)
    n = re.sub(r"\.(jpe?g|png|tiff?)$", "", n, flags=re.I)
    n = re.sub(r"\s*\((Unsplash[^)]*|\d{6,})\)", "", n)
    return n.strip() or title


def entry_bytes(e):
    """Source bytes of a pool entry: our own photo from the repo, or the Commons thumbnail."""
    if e.get("own"):
        try:
            return open(os.path.join(ROOT, e["file"]), "rb").read()
        except OSError as err:
            print("  own photo missing:", e["file"], err)
            return None
    return fetch(e["thumb"])


def load_own():
    """own.json: {"lakes": [{"file": "own/lakes/x.jpg", "title": "...", "author": "Kate"}], ...}
    Written by tools/add_own.py. These photos always stay, first in their category."""
    p = os.path.join(ROOT, "own.json")
    data = json.load(open(p)) if os.path.exists(p) else {}
    out = {}
    for k in CAT_KEYS:
        out[k] = []
        for o in data.get(k, []):
            out[k].append({"title": "Own:" + o["file"], "own": True, "file": o["file"],
                           "name": o.get("title") or os.path.splitext(os.path.basename(o["file"]))[0],
                           "author": o.get("author", "Kate"), "licence": "own", "thumb": None, "page": ""})
    return out


def licence_label(e):
    lic = (e.get("licence") or "").lower()
    if e.get("own"):
        return f"Own photo by {e.get('author', 'Kate')} (all rights reserved, used with permission)"
    if "cc0" in lic:
        return "CC0 1.0 (public domain dedication)"
    return "Public domain (work of the US government)"


def load_pool():
    p = os.path.join(ROOT, "pool.json")
    pool = json.load(open(p)) if os.path.exists(p) else {}
    for k in CAT_KEYS:
        pool.setdefault(k, [])
    return pool


def load_block():
    p = os.path.join(ROOT, "blocklist.txt")
    if not os.path.exists(p):
        return set()
    return {l.strip() for l in open(p) if l.strip() and not l.startswith("#")}


def write_outputs(pool):
    manifest = {"v": 2, "size": SIZE, "n": {k: len(pool[k]) for k in CAT_KEYS}}
    json.dump(manifest, open(os.path.join(DOCS, "manifest.json"), "w"), separators=(",", ":"))

    cr = ["# Vista photo credits", "",
          "Photos are either our own (owner named, used with permission) or CC0 photos from Wikimedia Commons,",
          "checked against their Commons licence metadata on every run.",
          "Photos are cropped to a square, resized and slightly darkened.", ""]
    esc = htmlmod.escape
    page = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>",
            "<title>Vista photo credits</title>",
            "<style>body{background:#111;color:#ddd;font:15px/1.4 sans-serif;max-width:760px;margin:auto;padding:12px}"
            "a{color:#8cf}.p{display:flex;gap:12px;align-items:center;padding:8px;border-bottom:1px solid #333}"
            ".p img{width:96px;height:96px;border-radius:50%;flex:none}.p:target{background:#234}"
            "small{color:#999}</style>",
            "<h1>Vista photo credits</h1>",
            "<p>Photos on the Vista watch face are either <b>our own</b> (the owner is named; all rights reserved) or "
            "<b>CC0</b> photos from Wikimedia Commons (the photographer gave up all rights). We always name the "
            "photographer, and each Commons photo links to its source page.</p>",
            f"<p>Want a photo removed? <a href='{REPO}/issues'>Open an issue</a> with its code (e.g. lakes-012).</p>"]
    html = ["<!doctype html><meta charset=utf-8><title>Vista pool</title>",
            "<style>body{background:#111;color:#ddd;font:12px sans-serif}img{width:120px;height:120px;border-radius:50%}"
            "figure{display:inline-block;margin:4px;width:124px;vertical-align:top}figcaption{word-break:break-all}</style>"]
    for key, name, _ in CATEGORIES:
        cr.append(f"## {name} ({key})\n")
        html.append(f"<h2>{name} ({len(pool[key])})</h2>")
        page.append(f"<h2>{esc(name)}</h2>")
        for i, e in enumerate(pool[key]):
            code = f"{key}-{i:03d}"
            own_ = bool(e.get("own"))
            name_ = e["name"] if own_ else photo_name(e["title"])
            lic = licence_label(e)
            credit_url = f"{PAGES}credits.html#{code}"
            src = credit_url if own_ else e["page"]
            cr.append(f"- {key}/{i:03d}.jpg: {name_ if own_ else f'[{name_}]({src})'} by {e['author']}, {lic}")
            html.append(f"<figure><img loading=lazy src='{key}/{i:03d}.jpg'><figcaption>{i:03d} "
                        f"{'★ ' if own_ else ''}{esc(name_[:40])}</figcaption></figure>")
            link = "" if own_ else f"<a href='{esc(src)}'>Source on Wikimedia Commons</a> "
            page.append(f"<div class=p id='{code}'><img loading=lazy src='{key}/{i:03d}.jpg' alt=''><div>"
                        f"<b>{esc(name_)}</b><br>by {esc(e['author'])}<br>{esc(lic)}<br>"
                        f"{link}<small>{code}</small></div></div>")
            # Small info file the watch downloads next to the photo (shown in the settings).
            info = {"t": name_[:60], "a": e["author"][:40], "l": lic, "u": src, "c": credit_url}
            json.dump(info, open(os.path.join(DOCS, key, f"{i:03d}.json"), "w"), ensure_ascii=False,
                      separators=(",", ":"))
        cr.append("")
    open(os.path.join(ROOT, "CREDITS.md"), "w").write("\n".join(cr) + "\n")
    open(os.path.join(DOCS, "credits.html"), "w").write("\n".join(page) + "\n")
    open(os.path.join(DOCS, "index.html"), "w").write("\n".join(html) + "\n")
    json.dump(pool, open(os.path.join(ROOT, "pool.json"), "w"), indent=1, ensure_ascii=False)
    print("manifest", manifest)


def main():
    rebuild = "--rebuild" in sys.argv
    pool = load_pool()
    block = load_block()

    # 0. reset.txt: categories to rebuild from scratch (used once, then emptied).
    dirty = set()
    reset_path = os.path.join(ROOT, "reset.txt")
    if os.path.exists(reset_path):
        for line in open(reset_path):
            k = line.strip()
            if k in pool and not k.startswith("#"):
                print(f"[{k}] reset")
                pool[k] = []
                d = os.path.join(DOCS, k)
                if os.path.isdir(d):
                    for f in os.listdir(d):
                        os.remove(os.path.join(d, f))
        open(reset_path, "w").write("# category keys to rebuild from scratch, one per line (emptied after a run)\n")

    # 1. Our own photos (own.json, added with tools/add_own.py) always come first and are never
    #    removed by the blocklist, the licence re-check or a reset.
    own = load_own()
    for k in CAT_KEYS:
        commons = [e for e in pool[k] if not e.get("own")]
        new = own[k] + commons
        if [e["title"] for e in new] != [e["title"] for e in pool[k]]:
            dirty.add(k)
        pool[k] = new

    # 2. Drop blocklisted Commons photos and those whose licence no longer passes on Commons;
    #    renumber that category (files are re-rendered below).
    commons_only = {k: [e for e in pool[k] if not e.get("own")] for k in CAT_KEYS}
    block = block | verify_pool(commons_only)
    for k in CAT_KEYS:
        keep = [e for e in pool[k] if e.get("own") or e["title"] not in block]
        if len(keep) != len(pool[k]):
            pool[k] = keep
            dirty.add(k)

    # 3. Own photos count towards the target: drop surplus Commons photos from the end.
    for k in CAT_KEYS:
        if len(pool[k]) > TARGET:
            n_own = len(own[k])
            keep_commons = max(0, TARGET - n_own)
            trimmed = own[k] + [e for e in pool[k] if not e.get("own")][:keep_commons]
            if len(trimmed) != len(pool[k]):
                print(f"[{k}] trimmed to {len(trimmed)} ({n_own} own)")
                pool[k] = trimmed
                dirty.add(k)

    used = {e["title"] for k in CAT_KEYS for e in pool[k]}

    # Categories that will be re-rendered anyway: render them first, so new photos land on the right numbers.
    for k in sorted(dirty):
        d = os.path.join(DOCS, k)
        if os.path.isdir(d):
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
        for i, e in enumerate(pool[k]):
            raw = entry_bytes(e)
            if raw:
                render(raw, os.path.join(d, f"{i:03d}.jpg"))
            time.sleep(0 if e.get("own") else 0.3)
    rendered = set(dirty)

    # 4. Top up each category from Commons with only as many photos as are missing.
    for key, _, keywords in CATEGORIES:
        need = min(TARGET - len(pool[key]), MAX_NEW_PER_RUN)
        if need <= 0:
            continue
        print(f"[{key}] need {need}")
        found = {}
        for kw in keywords:
            for lf in LICENCE_FILTERS:
                for page in search(f"{kw} {lf}"):
                    t = page.get("title")
                    if t in used or t in block or t in found:
                        continue
                    c = candidate(page, key)
                    if c:
                        found[t] = c
        ranked = sorted(found.values(), key=lambda c: -c["score"])
        print(f"[{key}] {len(ranked)} candidates")
        added = 0
        per_author = {}
        for e in pool[key]:
            if not e.get("own"):
                per_author[e["author"]] = per_author.get(e["author"], 0) + 1
        for c in ranked:
            if added >= need:
                break
            if per_author.get(c["author"], 0) >= MAX_PER_AUTHOR:
                continue
            raw = fetch(c["thumb"])
            if not raw:
                continue
            idx = len(pool[key])
            try:
                render(raw, os.path.join(DOCS, key, f"{idx:03d}.jpg"), key)
            except Exception as e:  # noqa: BLE001
                print("  skip", c["title"], e)
                continue
            pool[key].append({k: c[k] for k in ("title", "thumb", "page", "author", "licence")})
            used.add(c["title"])
            per_author[c["author"]] = per_author.get(c["author"], 0) + 1
            added += 1
            time.sleep(0.3)
        print(f"[{key}] added {added}, now {len(pool[key])}")

    # 5. --rebuild: re-render every category that was not re-rendered above.
    for k in CAT_KEYS:
        if not rebuild or k in rendered:
            continue
        d = os.path.join(DOCS, k)
        if os.path.isdir(d):
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
        for i, e in enumerate(pool[k]):
            raw = entry_bytes(e)
            if raw:
                render(raw, os.path.join(d, f"{i:03d}.jpg"))
            time.sleep(0 if e.get("own") else 0.3)

    os.makedirs(DOCS, exist_ok=True)
    write_outputs(pool)


if __name__ == "__main__":
    main()
