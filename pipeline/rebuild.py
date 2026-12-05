#!/usr/bin/env python3
"""End-to-end rebuild driver: JMA shapefiles -> GEO1 packs in data/.

Stages (run in order; select with --stages, default all except refresh):
  refresh   scrape the JMA GIS page for newer city-set editions and update
            manifest.json (zip name / URL / size / SHA256) where changed
  fetch     fetch_data.py: download + verify + extract the 4 city sets
  build     run_parallel.py: per-prefecture shared-arc build (heavy;
            resumable - finished prefectures are skipped)
  merge     merge_arcs.py: parts -> pipeline/arcs_merged/{arcs.bin,faces.json}
  pack      pack_geocoder.py -> work/out/geocoder_v2.bin (+ test_points.h),
            then a quake-only faces variant -> work/out/geocoder_quake.bin
  names     gen_names4.py -> decoder/names4.h
  verify    build the host examples against the staged pack and report the
            test-vector score + a C/Python cross-check (report only)
  stage     copy packs to data/, test_points.h to decoder/host/, and write
            data/PROVENANCE.json

Examples:
  python3 rebuild.py                      # full rebuild from current manifest
  python3 rebuild.py --refresh            # pick up new JMA editions first
  python3 rebuild.py --stages pack,verify,stage --work <dir with arcs_merged>
Standard library only; the stage scripts run under `uv run` (PEP 723).
"""
import argparse
import hashlib
import shutil
import json
import re
import struct
import subprocess
import sys
import urllib.request
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
UV = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
UA = {"User-Agent": "jma-geocoder-lite rebuild (manual JMA GIS check; no polling)"}
GIS_PAGE = "https://www.data.jma.go.jp/developer/gis.html"
CITY_KEYS = ("quake", "weather", "river", "volcano")


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    r = subprocess.run([str(c) for c in cmd], **kw)
    if r.returncode != 0:
        raise SystemExit(f"stage failed ({r.returncode}): {cmd[0]}")


def stage_refresh(args):
    manifest_path = HERE / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    req = urllib.request.Request(GIS_PAGE, headers=UA)
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    found = {}
    for m in re.finditer(r"(\d{8})_AreaInformationCity_(quake|weather|river|volcano)_GIS\.zip", html):
        found[m.group(2)] = m.group(0)
    changed = 0
    for e in manifest:
        key = e["slug"].removeprefix("city_")
        if key not in CITY_KEYS or key not in found:
            continue
        if e["zip_file"] == found[key]:
            print(f"{e['slug']}: up to date ({e['zip_file']})")
            continue
        url = "https://www.data.jma.go.jp/developer/gis/" + found[key]
        print(f"{e['slug']}: new edition {found[key]}, downloading to verify...")
        tmp = Path(args.work) / "zips" / found[key]
        tmp.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as fh:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
        e["zip_file"] = found[key]
        e["source_url"] = url
        e["zip_bytes"] = tmp.stat().st_size
        h = hashlib.sha256()
        with open(tmp, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        e["zip_sha256"] = h.hexdigest()
        changed += 1
    if changed:
        (HERE / "manifest.json.bak").write_text(manifest_path.read_text())
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
        print(f"manifest.json updated ({changed} set(s)); backup in manifest.json.bak")
    else:
        print("no newer editions found")


def stage_fetch(args):
    cmd = [sys.executable, HERE / "fetch_data.py", "--out", args.dataset]
    if args.allow_unverified:
        cmd.append("--allow-unverified")
    run(cmd)


def stage_build(args):
    # If the manifest now names editions different from the last verified
    # build (data/PROVENANCE.json), the result is unverified until the
    # verify stage and a fresh provenance close the loop - say so loudly.
    prov_path = ROOT / "data" / "PROVENANCE.json"
    if prov_path.exists():
        prov = json.loads(prov_path.read_text())
        verified = {s["slug"]: s["zip_file"] for s in prov["sources"]}
        manifest = json.loads((HERE / "manifest.json").read_text())
        newer = [f"{e['slug']}: {verified.get(e['slug'])} -> {e['zip_file']}"
                 for e in manifest
                 if e["slug"] in verified and verified[e["slug"]] != e["zip_file"]]
        if newer:
            print("=" * 60)
            print("WARNING: 動作保証外の版で構築しようとしています")
            for n in newer:
                print("  -", n)
            print("前回の検証済み構築（data/PROVENANCE.json）より新しい版です。")
            print("verify ステージの通過と PROVENANCE の再生成までは結果は未検証です。")
            print("=" * 60)
            if not args.allow_unverified:
                print("中止します。意図した更新であれば --allow-unverified を付けて再実行してください。")
                raise SystemExit(2)
    cmd = [UV, "run", HERE / "run_parallel.py", args.dataset,
           "--jobs", str(args.jobs), "--tol-m", str(args.tol_m)]
    if args.allow_unverified:
        cmd.append("--allow-unverified")
    run(cmd)


def stage_merge(args):
    run([UV, "run", HERE / "merge_arcs.py"])


def merged_dir(args):
    return Path(args.merged) if args.merged else HERE / "arcs_merged"


def stage_pack(args):
    md = merged_dir(args)
    out = Path(args.work) / "out"
    out.mkdir(parents=True, exist_ok=True)
    run([UV, "run", HERE / "pack_geocoder.py",
         md / "arcs.bin", md / "faces.json", out / "geocoder_v2.bin"])
    faces = json.loads((md / "faces.json").read_text())
    for f in faces:
        for k in ("weather", "river", "volcano"):
            f["codes"][k] = ""
    qfaces = Path(args.work) / "faces_quake.json"
    qfaces.write_text(json.dumps(faces))
    run([UV, "run", HERE / "pack_geocoder.py",
         md / "arcs.bin", qfaces, out / "geocoder_quake.bin"])


def stage_names(args):
    run([UV, "run", HERE / "gen_names4.py",
         "--shp-dir", Path(args.dataset) / "shp",
         "--faces", merged_dir(args) / "faces.json",
         "--out", ROOT / "decoder" / "names4.h"])


def pack_stats(path):
    b = Path(path).read_bytes()
    _m, na, nf = struct.unpack_from("<4s2I", b, 0)
    return {"bytes": len(b), "md5": hashlib.md5(b).hexdigest(),
            "arcs": na, "faces": nf}


def stage_verify(args):
    import tempfile
    pack = Path(args.work) / "out" / "geocoder_v2.bin"
    if not pack.exists():
        pack = ROOT / "data" / "geocoder_v2.bin"
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        run([sys.executable, ROOT / "tools" / "bin2header.py", pack, td / "geo_data.h"])
        inc = ["-I", ROOT / "decoder", "-I", ROOT / "decoder" / "host", "-I", td]
        run(["g++", "-O2", *inc, ROOT / "decoder" / "host" / "example_check.cpp",
             "-o", td / "check", "-lz"])
        out = subprocess.run([td / "check"], capture_output=True, text=True).stdout
        line = [l for l in out.splitlines() if "correct" in l]
        print("test vectors:", line[0] if line else out.strip().splitlines()[-1])
        run(["g++", "-O2", *inc, ROOT / "decoder" / "host" / "example_lookup.cpp",
             "-o", td / "lookup", "-lz"])
        for lat, lon in ((35.681, 139.767), (43.062, 141.354)):
            c = subprocess.run([td / "lookup", str(lat), str(lon)],
                               capture_output=True, text=True).stdout
            p = subprocess.run([sys.executable, HERE / "lookup_py.py", str(lat), str(lon)],
                               capture_output=True, text=True,
                               env={"GEOCODER_BIN": str(pack), "PATH": "/usr/bin:/bin"}).stdout
            pj = json.loads(p)
            cq = c.split()[1] if c and "no match" not in c else None
            print(f"cross-check ({lat},{lon}): C={cq} py={pj.get('quake')}",
                  "OK" if cq == pj.get("quake") else "MISMATCH")


def stage_stage(args):
    out = Path(args.work) / "out"
    for name in ("geocoder_v2.bin", "geocoder_quake.bin"):
        src = out / name
        if src.exists():
            (ROOT / "data" / name).write_bytes(src.read_bytes())
            print(f"staged data/{name}")
    tp = HERE / "test_points.h"
    if tp.exists():
        (ROOT / "decoder" / "host" / "test_points.h").write_bytes(tp.read_bytes())
        print("staged decoder/host/test_points.h")
    stage_provenance(args)


def stage_provenance(args):
    manifest = json.loads((HERE / "manifest.json").read_text())
    sources = [{k: e[k] for k in ("slug", "zip_file", "zip_sha256", "source_url")}
               for e in manifest if e["slug"].startswith("city_")
               and e["slug"].removeprefix("city_") in CITY_KEYS]
    prov = {"generated_at": date.today().isoformat(),
            "tolerance_m": args.tol_m,
            "packs": {n: pack_stats(ROOT / "data" / n)
                      for n in ("geocoder_v2.bin", "geocoder_quake.bin")},
            "sources": sources}
    (ROOT / "data" / "PROVENANCE.json").write_text(
        json.dumps(prov, ensure_ascii=False, indent=1))
    print("wrote data/PROVENANCE.json")


STAGES = {"refresh": stage_refresh, "fetch": stage_fetch, "build": stage_build,
          "merge": stage_merge, "pack": stage_pack, "names": stage_names,
          "verify": stage_verify, "stage": stage_stage,
          "provenance": stage_provenance}
DEFAULT = ["fetch", "build", "merge", "pack", "names", "verify", "stage"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stages", default="", help="comma list (default: all but refresh)")
    ap.add_argument("--refresh", action="store_true", help="prepend the refresh stage")
    ap.add_argument("--dataset", default=str(ROOT / "work" / "geocoder-dataset"))
    ap.add_argument("--work", default=str(ROOT / "work" / "build"))
    ap.add_argument("--merged", default="", help="existing arcs_merged dir (skip build/merge)")
    ap.add_argument("--allow-unverified", action="store_true",
                    help="proceed with shapefile editions that differ from the verified ones (warned about, not blocked)")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--tol-m", type=float, default=250.0)
    args = ap.parse_args()
    stages = args.stages.split(",") if args.stages else list(DEFAULT)
    if args.refresh and "refresh" not in stages:
        stages = ["refresh"] + stages
    if args.merged:
        stages = [s for s in stages if s not in ("build", "merge")]
    for s in stages:
        print(f"=== stage: {s} ===", flush=True)
        STAGES[s](args)
    print("rebuild done")


if __name__ == "__main__":
    main()
