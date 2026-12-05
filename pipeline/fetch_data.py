#!/usr/bin/env python3
"""Download the JMA GIS shapefiles listed in manifest.json and verify them.

The shapefiles themselves are NOT redistributed with this repository (they
are updated by JMA from time to time); fetch your own copy here.

Usage:
    python3 fetch_data.py [--out DIR] [--all] [slug ...]

Default: fetch the four municipality-level sets the packs are built from
(city_quake, city_weather, city_river, city_volcano) into
<repo>/work/geocoder-dataset/  (zips/ and shp/<slug>/).

Source: Japan Meteorological Agency, https://www.data.jma.go.jp/developer/gis/
Terms: Government Standard Terms of Use (v2.0) - attribution required.
Standard library only.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_SLUGS = ["city_quake", "city_weather", "city_river", "city_volcano"]
EXTS = {".shp", ".shx", ".dbf", ".prj"}


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*", help="manifest slugs (default: the 4 city sets)")
    ap.add_argument("--all", action="store_true", help="fetch every set in the manifest")
    ap.add_argument("--out", default=str(HERE.parent / "work" / "geocoder-dataset"))
    args = ap.parse_args()

    manifest = json.loads((HERE / "manifest.json").read_text())
    by_slug = {e["slug"]: e for e in manifest}
    slugs = list(by_slug) if args.all else (args.slugs or DEFAULT_SLUGS)
    out = Path(args.out)
    (out / "zips").mkdir(parents=True, exist_ok=True)

    for slug in slugs:
        e = by_slug.get(slug)
        if e is None:
            print(f"{slug}: not in manifest, skipped", file=sys.stderr)
            continue
        zpath = out / "zips" / e["zip_file"]
        if zpath.exists() and sha256_of(zpath) == e["zip_sha256"]:
            print(f"{slug}: zip already present, sha256 OK")
        else:
            print(f"{slug}: downloading {e['zip_bytes'] / 1e6:.0f} MB from {e['source_url']}")
            urllib.request.urlretrieve(e["source_url"], zpath)
            got = sha256_of(zpath)
            if got != e["zip_sha256"]:
                print(f"{slug}: SHA256 MISMATCH (got {got}) - the file may have been "
                      f"updated upstream; update manifest.json before building", file=sys.stderr)
                return 1
            print(f"{slug}: sha256 OK")
        dest = out / "shp" / slug
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():
                if Path(name).suffix.lower() in EXTS:
                    target = dest / Path(name).name
                    target.write_bytes(z.read(name))
        print(f"{slug}: extracted to {dest}")
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
