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
Terms: Public Data License v1.0 (PDL1.0) - attribution required.
  https://www.digital.go.jp/resources/open_data/public_data_license_v1.0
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


UA = {"User-Agent": "jma-geocoder-lite (manual JMA GIS download; no polling)"}


def download(url, dest):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as fh:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)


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
    ap.add_argument("--allow-unverified", action="store_true",
                    help="extract even if a zip's SHA256 differs from manifest.json (unverified edition)")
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
            download(e["source_url"], zpath)
            got = sha256_of(zpath)
            if got != e["zip_sha256"]:
                print("=" * 60, file=sys.stderr)
                print(f"WARNING: 動作保証外のファイルです: {slug}", file=sys.stderr)
                print(f"  manifest 記載の SHA256: {e['zip_sha256']}", file=sys.stderr)
                print(f"  実際に取得した SHA256: {got}", file=sys.stderr)
                print("  検証済み版と異なる版のため、精度・完全性は保証されません。", file=sys.stderr)
                print("  気象庁の新版を意図的に取り込む場合は rebuild.py --refresh で", file=sys.stderr)
                print("  manifest を更新してから取得し直してください。", file=sys.stderr)
                print("=" * 60, file=sys.stderr)
                if not args.allow_unverified:
                    print("中止します。このまま使うには --allow-unverified を付けてください。", file=sys.stderr)
                    return 1
                print(f"{slug}: --allow-unverified 指定のため、このまま展開します", file=sys.stderr)
            else:
                print(f"{slug}: sha256 OK")
        dest = out / "shp" / slug
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            shp = [n for n in names if n.lower().endswith(".shp")]
            if not shp:
                print(f"{slug}: no .shp inside the zip", file=sys.stderr)
                return 1
            stem = shp[0][:-4]
            for name in names:
                if name[:-4] == stem and Path(name).suffix.lower() in EXTS:
                    # normalise to <slug>.<ext>: downstream tools expect it
                    target = dest / (slug + Path(name).suffix.lower())
                    target.write_bytes(z.read(name))
        print(f"{slug}: extracted to {dest}")
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
