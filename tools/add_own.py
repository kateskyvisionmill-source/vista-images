#!/usr/bin/env python3
"""
Add your own photos to a Vista category. They always stay (first in the category, never removed by
the licence re-check, the blocklist or a reset); the daily workflow only fills the rest from Commons.

Run in the vista-images folder on your Mac (needs: pip3 install pillow):

    python3 tools/add_own.py lakes ~/Pictures/lake1.jpg ~/Pictures/lake2.jpg
    python3 tools/add_own.py mountains ~/Pictures/olympus/*.jpg --owner Kate --title "Mount Olympus"
    python3 tools/add_own.py --list
    python3 tools/add_own.py --remove own/lakes/lake1-3f2a9c1b.jpg
    python3 tools/add_own.py lakes photo.jpg --no-push      (only prepare, commit/push yourself)

What it does:
  1. Copies each photo into own/<category>/, turned upright, max 1600 px, as JPEG, WITHOUT the
     original EXIF data (so no GPS location, camera serial or date leaves your Mac).
  2. Adds it to own.json (the list the workflow reads).
  3. git commit + push, then starts the "Update photo pool" workflow if the GitHub CLI (gh) is installed.
     Without gh: GitHub > Actions > Update photo pool > Run workflow (or wait for the nightly run).

Only add photos you took yourself (or have written permission for). Avoid recognisable people,
car number plates and recent buildings or public art (no freedom of panorama in e.g. Greece, Italy, France).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWN_JSON = os.path.join(ROOT, "own.json")
CATS = ["lakes", "mountains", "sea", "forests", "waterfalls", "snow", "desert", "night",
        "greece", "autumn", "rivers", "volcanoes"]   # same order as tools/build_pool.py
MAX_SIDE = 1600
MIN_SIDE = 700


def load():
    return json.load(open(OWN_JSON)) if os.path.exists(OWN_JSON) else {}


def save(data):
    with open(OWN_JSON, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "photo")[:40]


def git(*args, check=True):
    print("  $ git " + " ".join(args))
    return subprocess.run(["git", *args], cwd=ROOT, check=check)


def publish(message, paths):
    git("add", *paths)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
        print("Nothing to commit.")
        return
    git("commit", "-m", message)
    git("pull", "--no-rebase", "--no-edit")
    git("push")
    if shutil.which("gh"):
        print("Starting the workflow ...")
        r = subprocess.run(["gh", "workflow", "run", "pool.yml"], cwd=ROOT)
        if r.returncode == 0:
            print("Started. The photos are on the watches after the run (about 5-30 min).")
            return
    print("Pushed. Now: GitHub > Actions > Update photo pool > Run workflow "
          "(or wait for the nightly run).")


def add(cat, files, owner, title, push):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        sys.exit("Pillow is missing: pip3 install pillow")
    data = load()
    data.setdefault(cat, [])
    known = {e.get("sha") for k in data for e in data[k]}
    out_dir = os.path.join(ROOT, "own", cat)
    os.makedirs(out_dir, exist_ok=True)
    added = []
    for path in files:
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            print("skip (not a file):", path)
            continue
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()[:8]
        if sha in known:
            print("skip (already added):", path)
            continue
        try:
            img = Image.open(path)
            img = ImageOps.exif_transpose(img).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print("skip (not an image):", path, e)
            continue
        if min(img.size) < MIN_SIDE:
            print(f"skip (too small, {img.size[0]}x{img.size[1]}; need at least {MIN_SIDE}px):", path)
            continue
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        base = slug(os.path.splitext(os.path.basename(path))[0])
        rel = f"own/{cat}/{base}-{sha}.jpg"
        img.save(os.path.join(ROOT, rel), "JPEG", quality=88, optimize=True)   # no exif= -> metadata dropped
        entry = {"file": rel, "author": owner, "sha": sha,
                 "title": title or os.path.splitext(os.path.basename(path))[0].replace("_", " ")}
        data[cat].append(entry)
        known.add(sha)
        added.append(rel)
        print("added:", rel)
    if not added:
        print("No photos added.")
        return
    save(data)
    print(f"{cat}: {len(data[cat])} own photo(s), always shown; the rest is filled from Commons (CC0).")
    if push:
        publish(f"Add {len(added)} own photo(s) to {cat}", ["own.json"] + added)
    else:
        print("Not pushed (--no-push). Commit and push own.json and the own/ folder when ready.")


def remove(rel, push):
    data = load()
    for k in data:
        before = len(data[k])
        data[k] = [e for e in data[k] if e["file"] != rel]
        if len(data[k]) != before:
            save(data)
            full = os.path.join(ROOT, rel)
            if os.path.exists(full):
                os.remove(full)
            print("removed:", rel)
            if push:
                git("add", "-A", "own.json", "own")
                publish(f"Remove own photo {os.path.basename(rel)}", ["own.json"])
            return
    print("not found:", rel)


def show():
    data = load()
    total = 0
    for k in CATS:
        for e in data.get(k, []):
            print(f"{k:11s} {e['file']}  by {e['author']}  ({e.get('title', '')})")
            total += 1
    print(f"{total} own photo(s).")


def main():
    ap = argparse.ArgumentParser(description="Add your own photos to a Vista category.")
    ap.add_argument("category", nargs="?", choices=CATS)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--owner", default="Kate", help="photographer / owner shown in the credits (default Kate)")
    ap.add_argument("--title", default=None, help="title for all photos (default: the file name)")
    ap.add_argument("--no-push", action="store_true", help="do not commit, push or start the workflow")
    ap.add_argument("--list", action="store_true", help="list your own photos")
    ap.add_argument("--remove", metavar="own/<category>/<file>.jpg", help="remove one of your own photos")
    a = ap.parse_args()
    if a.list:
        show()
    elif a.remove:
        remove(a.remove, not a.no_push)
    elif a.category and a.files:
        add(a.category, a.files, a.owner, a.title, not a.no_push)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
