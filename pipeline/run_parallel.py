# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Parallel driver for build_arcs.py: one process per prefecture prefix,
then merge_arcs.py combines the parts.

Run: uv run run_parallel.py <dataset_dir> [--jobs 8] [--tol-m 250]
Parts go to arcs_parts/pref<XX>/ next to this script. Finished parts
(with report.json) are skipped, so a stopped run resumes.
Prefecture borders: each side emits its own copy of the border arc;
simplification is deterministic on identical input points, so the
copies are identical and merge_arcs.py dedupes them by geometry.
"""
import argparse, subprocess, sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).parent
PREFS = [f"{i:02d}" for i in range(1, 48)]

def run_one(ds, pref, tol, grid, allow_unverified=False):
    out = HERE / "arcs_parts" / f"pref{pref}"
    if (out / "report.json").exists():
        return pref, "skip"
    cmd = ["uv", "run", str(HERE / "build_arcs.py"), str(ds),
           "--prefix", pref, "--tol-m", str(tol),
           "--grid-deg", str(grid), "--out", str(out)]
    if allow_unverified:
        cmd.append("--allow-unverified")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        (out / "error.log").parent.mkdir(parents=True, exist_ok=True)
        (out / "error.log").write_text(r.stdout + r.stderr, encoding="utf-8")
        return pref, "FAIL (see arcs_parts/pref%s/error.log)" % pref
    return pref, "done"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", nargs="?", default="")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--tol-m", type=float, default=250.0)
    ap.add_argument("--grid-deg", type=float, default=0.05)
    ap.add_argument("--allow-unverified", action="store_true")
    ap.add_argument("--prefs", default="",
                    help="comma list, default all 01..47")
    a = ap.parse_args()
    if not a.dataset:
        a.dataset = "."  # scripts auto-find locations.json (siblings too)
        print("dataset dir omitted: relying on locations.json auto-detect")
    prefs = a.prefs.split(",") if a.prefs else PREFS
    done = 0
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        futs = {ex.submit(run_one, a.dataset, p, a.tol_m, a.grid_deg, a.allow_unverified): p
                for p in prefs}
        for f in as_completed(futs):
            pref, st = f.result()
            done += 1
            print(f"[{done}/{len(prefs)}] pref{pref}: {st}", flush=True)
    print("all parts finished; now run merge_arcs.py")

if __name__ == "__main__":
    main()
