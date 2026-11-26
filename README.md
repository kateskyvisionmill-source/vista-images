# vista-images

Daily landscape photos for the Vista Garmin watch face.

- Only **CC0 or public domain** photos from Wikimedia Commons. The licence of every file is checked against its Commons metadata. Credits are in [CREDITS.md](CREDITS.md).
- Served through GitHub Pages from `docs/`: `docs/<category>/<NNN>.jpg` (454x454) and `docs/manifest.json`.
- The **Update photo pool** workflow (Actions tab) builds and tops up the pool. It also runs daily.
- To remove a photo, add its Commons title (e.g. `File:Some lake.jpg`) to `blocklist.txt`. The next run removes it and renumbers that category.
- Contact sheet for review: `docs/index.html` on the Pages site.
