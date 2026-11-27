# vista-images

Daily landscape photos for the Vista Garmin watch face.

- Only **CC0 or public domain** photos from Wikimedia Commons. The licence of every file is checked against its Commons metadata. Credits are in [CREDITS.md](CREDITS.md).
- Served through GitHub Pages from `docs/`: `docs/<category>/<NNN>.jpg` (454x454) and `docs/manifest.json`.
- The **Update photo pool** workflow (Actions tab) builds and tops up the pool. It also runs daily.
- To remove a photo, add its Commons title (e.g. `File:Some lake.jpg`) to `blocklist.txt`. The next run removes it and renumbers that category.
- Contact sheet for review: `docs/index.html` on the Pages site.

## Licence policy
- Accepted: **CC0 1.0** dedications, and **works of US federal agencies** (public domain under 17 U.S.C. 105:
  NPS, US Forest Service, BLM, NOAA, USGS, USFWS ...).
- Rejected: every other "public domain" claim (expired copyright of old works, photos of artworks,
  Flickr's Public Domain Mark), any licence that needs attribution or share-alike, files with
  restrictions (personality rights, trademarks), and files in deletion or copyright review on Commons.
- Every run re-checks every photo already in the pool against Commons and removes any whose licence
  changed, that was deleted, or that is under review.
- Photos with people, animals, buildings, vehicles or text are filtered out and reviewed by hand.

## Removal requests
If you believe a photo here should not be used, open an issue in this repository with the file name
(e.g. `lakes/012.jpg`). It will be removed from the pool (blocklist.txt) and stops being served to watches
on the next run.
