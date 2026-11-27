# vista-images

Daily landscape photos for the Vista Garmin watch face.

- Photos are **our own** (owner named, used with permission) or **CC0** photos from Wikimedia Commons.
  Credits: [CREDITS.md](CREDITS.md) and the [credits page](https://kateskyvisionmill-source.github.io/vista-images/credits.html).
- Served through GitHub Pages from `docs/`: `docs/<category>/<NNN>.jpg` (454x454), `docs/<category>/<NNN>.json`
  (title, photographer, licence, source) and `docs/manifest.json`.
- The **Update photo pool** workflow (Actions tab) builds and tops up the pool. It also runs daily.
- To remove a Commons photo, add its Commons title (e.g. `File:Some lake.jpg`) to `blocklist.txt`.
  The next run removes it and renumbers that category.
- Contact sheet for review: `docs/index.html` on the Pages site (own photos are marked ★).

## Our own photos
Own photos always stay: they come first in their category and are never removed by the licence
re-check, the blocklist or a reset. The workflow only fills the rest of each category (60 photos) from Commons.

```
pip3 install pillow                                    # once
python3 tools/add_own.py lakes ~/Pictures/lake1.jpg ~/Pictures/lake2.jpg
python3 tools/add_own.py mountains ~/Pictures/olympus/*.jpg --title "Mount Olympus" --owner Kate
python3 tools/add_own.py --list
python3 tools/add_own.py --remove own/lakes/lake1-3f2a9c1b.jpg
```

The script copies each photo into `own/<category>/` (upright, max 1600 px, **EXIF removed**, so no GPS
location leaves the Mac), adds it to `own.json`, commits, pushes and starts the workflow (with the GitHub
CLI `gh`; otherwise run the workflow on GitHub or wait for the nightly run).

Categories: lakes, mountains, sea, forests, waterfalls, snow, desert, night, greece, autumn, rivers, volcanoes.

Only add photos you took yourself or have written permission for. Avoid recognisable people, number plates,
and recent buildings or public art (Greece, Italy and France have no freedom of panorama).

## Licence policy (Commons photos)
- Accepted: **CC0 1.0** only (the photographer has given up all rights; commercial use allowed).
- Rejected: every "public domain" claim (also US government works), any licence that needs attribution
  or share-alike, files with restrictions (personality rights, trademarks), and files in deletion or
  copyright review on Commons. (`VISTA_LICENCE=all` would also allow US federal works; not used.)
- Every run re-checks every Commons photo in the pool and removes any whose licence changed, that was
  deleted, or that is under review.
- Photos with people, animals, buildings, vehicles or text are filtered out and reviewed by hand.
- We always name the photographer (moral rights in the EU/UK).

## Removal requests
If you believe a photo here should not be used, open an issue in this repository with its code
(e.g. `lakes-012`). It will be removed from the pool and stops being served to watches on the next run.
