# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp", "shapely>=2", "pyproj", "numpy"]
# ///
"""Topology-preserving simplification + shared-arc encoding.

Pipeline:
  1. Load the 4 city sets, union per code.
  2. Atomic faces = polygonize(noded boundaries of all sets); each face
     gets one code per set by representative-point lookup.
  3. Shared arcs = maximal chains of boundary segments with a constant
     face-pair signature, split at junction vertices.
  4. Each arc is Douglas-Peucker simplified once (endpoints fixed), so
     shared borders cannot crack.
  5. Faces are stored as signed arc references; arcs as quantized
     delta-varint point lists (arcs.bin).
  6. Validation: rebuilt faces vs original faces on a lon/lat grid.

Run: uv run build_arcs.py [--tol-m 250] [--grid-deg 0.05]
     [--prefix 16] [--out DIR] [dataset_dir]
--prefix limits input codes (smoke tests). Default output: ./arcs_out
"""
import argparse, json, struct, sys
from collections import defaultdict
from pathlib import Path
import shapefile
from shapely.geometry import shape, Polygon, LineString, Point
from shapely import make_valid
from shapely.ops import unary_union, polygonize, transform
from shapely.strtree import STRtree
from pyproj import Transformer

HERE = Path(__file__).parent

def shp_base(ds, slug):
    cand = ds / "shp" / slug / slug
    if cand.with_suffix(".shp").exists():
        return str(cand)
    sibs = []
    for base in (HERE.parent, HERE.parent.parent):
        sibs += sorted(base.glob("*/locations.json"))
    for lj in (ds / "locations.json", HERE / "locations.json",
               HERE.parent / "locations.json", Path.cwd() / "locations.json",
               *sibs):
        if lj.exists():
            m = json.loads(lj.read_text(encoding="utf-8"))
            if slug in m:
                return str(Path(m[slug]["path"]).with_suffix(""))
    raise FileNotFoundError(
        f"{slug}: no shp/<slug>/ layout and no locations.json entry")


SETS = {"quake": "city_quake", "weather": "city_weather",
        "river": "city_river", "volcano": "city_volcano"}
FWD = Transformer.from_crs(
    "EPSG:6668",
    "+proj=tmerc +lat_0=36.5 +lon_0=138.5 +k=0.9999 +ellps=GRS80",
    always_xy=True)
INV = Transformer.from_crs(FWD.target_crs, "EPSG:6668", always_xy=True)
Q = 10_000_000  # vertex key quantum (1e-7 deg)
OUT_Q = 100_000  # stored coordinate quantum (1e-5 deg)

def check_verified(ds, allow_unverified):
    """Warn (and stop, unless allowed) when the dataset's shapefiles are
    not the verified editions recorded in manifest.json. The guarantee
    (accuracy figures in ACCURACY.md) covers only the recorded editions:
    same file size and record count for each of the four city sets."""
    mpath = HERE / "manifest.json"
    if not mpath.exists():
        print("WARNING: manifest.json が無いため shp の版を照合できません（動作保証外）")
        if not allow_unverified:
            print("中止します。続行するには --allow-unverified を付けてください。")
            sys.exit(2)
        return
    manifest = {e["slug"]: e for e in json.loads(mpath.read_text(encoding="utf-8"))}
    problems = []
    for slug in SETS.values():
        e = manifest.get(slug)
        if e is None:
            problems.append(f"{slug}: manifest.json に記録がありません")
            continue
        try:
            base = shp_base(ds, slug)
        except FileNotFoundError:
            continue  # load_set will report the missing set properly
        shp = Path(base + ".shp")
        got_size = shp.stat().st_size
        if got_size != e["shp_bytes"]:
            problems.append(
                f"{slug}: shp サイズが検証済み版と異なります "
                f"(記録 {e['shp_bytes']} / 実際 {got_size})")
            continue
        n = len(shapefile.Reader(base, encoding="utf-8"))
        if n != e["records"]:
            problems.append(
                f"{slug}: レコード数が検証済み版と異なります "
                f"(記録 {e['records']} / 実際 {n})")
    if problems:
        print("=" * 60)
        print("WARNING: 動作保証外の shp ファイルです")
        for p in problems:
            print("  -", p)
        print("検証済み版（manifest.json 記載）と一致しないデータセットです。")
        print("処理は可能ですが、精度・完全性は保証されません。")
        print("=" * 60)
        if not allow_unverified:
            print("中止します。意図した版であれば --allow-unverified を付けて再実行してください。")
            sys.exit(2)


def load_set(ds, slug, prefix):
    r = shapefile.Reader(shp_base(ds, slug), encoding="utf-8")
    cf = [f[0] for f in r.fields[1:]].index("regioncode")
    out = {}
    for sr in r.iterShapeRecords():
        code = str(sr.record[cf]).strip()
        if not code or (prefix and not code.startswith(prefix)):
            continue
        g = shape(sr.shape.__geo_interface__)
        # JMA data has inconsistent ring winding for a few records
        # (1310300/1310800/1311100): __geo_interface__ then builds an
        # invalid polygon whose mainland ring becomes a "hole" outside
        # the shell, and covers() silently fails for most of the ward.
        # make_valid restores the true MultiPolygon.
        if not g.is_valid:
            g = make_valid(g)
        out.setdefault(code, []).append(g)
    res = {}
    for c, v in out.items():
        u = unary_union(v)
        res[c] = u if u.is_valid else make_valid(u)
    return res

def key(pt):
    return (round(pt[0] * Q), round(pt[1] * Q))

def atomic_faces(sets):
    print("noding boundaries...", flush=True)
    lines = []
    for polys in sets.values():
        for g in polys.values():
            lines.append(g.boundary)
    noded = unary_union(lines)
    print("polygonize...", flush=True)
    faces = [p for p in polygonize(noded) if p.area > 0]
    print(f"faces: {len(faces)}", flush=True)
    trees = {}
    for name, polys in sets.items():
        gl = list(polys.values())
        trees[name] = (STRtree(gl), list(polys.keys()), gl)
    out = []
    for f in faces:
        pt = f.representative_point()
        codes = {}
        for name, (tree, codes_l, gl) in trees.items():
            code = ""
            for idx in tree.query(pt, predicate="intersects"):
                if gl[idx].covers(pt):
                    code = codes_l[idx]
                    break
            codes[name] = code
        out.append((f, codes))
    return out

def extract_arcs(faces):
    seg_faces = defaultdict(set)      # seg key -> face idxs
    seg_pts = {}                      # seg key -> (ka, kb)
    face_rings = []                   # face -> rings -> [vertex keys]
    for fi, (f, _c) in enumerate(faces):
        polys = [f] if f.geom_type == "Polygon" else list(f.geoms)
        rings_all = []
        for p in polys:
            for ring in [p.exterior] + list(p.interiors):
                ks = [key(c) for c in ring.coords]
                if len(ks) > 1 and ks[0] == ks[-1]:
                    ks = ks[:-1]
                rings_all.append(ks)
                n = len(ks)
                for i in range(n):
                    a, b = ks[i], ks[(i + 1) % n]
                    sk = (a, b) if a <= b else (b, a)
                    seg_faces[sk].add(fi)
                    seg_pts[sk] = (a, b)
        face_rings.append(rings_all)
    adj = defaultdict(list)           # vertex -> seg keys
    for sk in seg_faces:
        a, b = seg_pts[sk]
        adj[a].append(sk)
        adj[b].append(sk)
    sig = {sk: frozenset(v) for sk, v in seg_faces.items()}
    def is_junction(v):
        sks = adj[v]
        if len(sks) != 2:
            return True
        return sig[sks[0]] != sig[sks[1]]
    visited = set()
    arcs = []                         # list of vertex-key lists
    arc_of = {}                       # directed edge (v, w) -> (arc id, sign)
    def walk(start_seg, start_v):
        chain = [start_v]
        seg, v = start_seg, start_v
        while True:
            visited.add(seg)
            a, b = seg_pts[seg]
            w = b if a == v else a
            chain.append(w)
            aid = len(arcs)
            arc_of[(v, w)] = (aid, +1)
            arc_of[(w, v)] = (aid, -1)
            if is_junction(w) or w == chain[0]:
                arcs.append(chain)
                return
            nxt = [s for s in adj[w] if s not in visited]
            if not nxt:
                arcs.append(chain)
                return
            seg, v = nxt[0], w
    for sk in list(seg_faces):
        if sk in visited:
            continue
        a, b = seg_pts[sk]
        start = a if is_junction(a) else (b if is_junction(b) else a)
        walk(sk, start)
    # face -> rings -> arc runs: [arc id, sign] for a full-arc traversal.
    # A ring whose vertex list starts mid-arc produces two partial runs
    # (head and tail of the same arc); they are merged back into one full
    # run. Any partial left after that is stored as
    # [arc id, sign, start_key_x, start_key_y, n_edges] with the start
    # vertex key at 1e-7 deg, so consumers can locate it in the
    # simplified arc (indices would not survive simplification).
    face_arc_refs = []
    partial = 0
    for fi, rings_all in enumerate(face_rings):
        refs_rings = []
        for ks in rings_all:
            n = len(ks)
            edges = [arc_of[(ks[i], ks[(i + 1) % n])] for i in range(n)]
            raw = []  # (aid, sgn, start_i, cnt)
            i = 0
            while i < n:
                aid, sgn = edges[i]
                j = i
                while j < n and edges[j] == (aid, sgn):
                    j += 1
                raw.append((aid, sgn, i, j - i))
                i = j
            if len(raw) > 1 and raw[0][0] == raw[-1][0] and raw[0][1] == raw[-1][1]:
                aid, sgn = raw[0][0], raw[0][1]
                merged = (aid, sgn, raw[-1][2], raw[-1][3] + raw[0][3])
                raw = [merged] + raw[1:-1]
            runs = []
            for aid, sgn, si, cnt in raw:
                if cnt == len(arcs[aid]) - 1:
                    runs.append([aid, sgn])
                else:
                    partial += 1
                    kx, ky = ks[si]
                    runs.append([aid, sgn, kx, ky, cnt])
            refs_rings.append(runs)
        face_arc_refs.append(refs_rings)
    if partial:
        print(f"warning: {partial} partial arc traversals", flush=True)
    return arcs, face_arc_refs

def simplify_arc(chain, tol_m):
    pts = [(k[0] / Q, k[1] / Q) for k in chain]
    if len(pts) <= 2:
        return pts
    mp = transform(lambda xs, ys, zs=None: FWD.transform(xs, ys),
                   LineString(pts))
    sp = mp.simplify(tol_m, preserve_topology=False)
    bp = transform(lambda xs, ys, zs=None: INV.transform(xs, ys), sp)
    out = list(bp.coords)
    out[0], out[-1] = pts[0], pts[-1]
    if chain[0] == chain[-1] and len(out) < 4:
        # closed-loop arc (island face / lake hole): collapsing below
        # 4 points makes every ring using it invalid. Retry with a
        # shrinking tolerance; last resort is decimation to <=16 pts.
        t = tol_m
        for _ in range(5):
            t /= 4.0
            sp2 = mp.simplify(t, preserve_topology=False)
            bp2 = transform(lambda xs, ys, zs=None: INV.transform(xs, ys), sp2)
            out2 = list(bp2.coords)
            out2[0], out2[-1] = pts[0], pts[-1]
            if len(out2) >= 4:
                return out2
        if len(pts) <= 17:
            return pts
        import math
        step = math.ceil((len(pts) - 1) / 16)
        sel = pts[::step]
        if sel[-1] != pts[-1]:
            sel.append(pts[-1])
        return sel
    return out

def zz(n):
    return (n << 1) ^ (n >> 63)

def varint(n):
    b = bytearray()
    while True:
        c = n & 0x7F
        n >>= 7
        if n:
            b.append(c | 0x80)
        else:
            b.append(c)
            return bytes(b)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", nargs="?", default=str(Path(__file__).parent.parent))
    ap.add_argument("--tol-m", type=float, default=250.0)
    ap.add_argument("--grid-deg", type=float, default=0.05)
    ap.add_argument("--prefix", default="")
    ap.add_argument("--out", default=str(Path(__file__).parent / "arcs_out"))
    ap.add_argument("--allow-unverified", action="store_true",
                    help="proceed even if the shapefiles differ from the verified editions in manifest.json")
    a = ap.parse_args()
    ds = Path(a.dataset)
    check_verified(ds, a.allow_unverified)
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    sets = {n: load_set(ds, s, a.prefix) for n, s in SETS.items()}
    for n, s in sets.items():
        print(f"{n}: {len(s)} codes", flush=True)
    faces = atomic_faces(sets)
    arcs, refs = extract_arcs(faces)
    raw_pts = sum(len(c) for c in arcs)
    print(f"arcs: {len(arcs)}, raw arc points: {raw_pts}", flush=True)
    print("simplifying...", flush=True)
    simp = [simplify_arc(c, a.tol_m) for c in arcs]
    new_pts = sum(len(p) for p in simp)
    # write arcs.bin
    blob = bytearray()
    blob += struct.pack("<I", len(simp))
    for pts in simp:
        q = [(round(x * OUT_Q), round(y * OUT_Q)) for x, y in pts]
        blob += struct.pack("<I", len(q))
        blob += struct.pack("<2i", q[0][0], q[0][1])
        for (x0, y0), (x1, y1) in zip(q, q[1:]):
            blob += varint(zz(x1 - x0)) + varint(zz(y1 - y0))
    (outdir / "arcs.bin").write_bytes(bytes(blob))
    faces_json = [{"codes": c, "rings": r}
                  for (_f, c), r in zip(faces, refs)]
    (outdir / "faces.json").write_text(
        json.dumps(faces_json, ensure_ascii=False), encoding="utf-8")
    # validation: rebuild faces, grid agreement on quake code
    print("validating...", flush=True)
    rebuilt = []
    for fj in faces_json:
        polys = []
        rings = []
        for ring in fj["rings"]:
            coords = []
            for ref in ring:
                aid, sgn = ref[0], ref[1]
                pts = simp[aid] if sgn > 0 else simp[aid][::-1]
                if len(ref) == 5:
                    want = (ref[2], ref[3])
                    cnt = ref[4]
                    keys = [key(p) for p in pts]
                    si = keys.index(want) if want in keys else 0
                    pts = pts[si:si + cnt + 1]
                coords.extend(pts[1:] if coords else pts)
            rings.append(coords)
        try:
            rebuilt.append(Polygon(rings[0], rings[1:]) if rings else None)
        except Exception:
            rebuilt.append(None)
    orig = [f for f, _c in faces]
    otree = STRtree(orig)
    rtree = STRtree([g for g in rebuilt if g])
    ridx = [i for i, g in enumerate(rebuilt) if g]
    xs = [123.0 + i * a.grid_deg for i in range(int(31 / a.grid_deg))]
    ys = [24.0 + i * a.grid_deg for i in range(int(22.5 / a.grid_deg))]
    tot = ok = 0
    for x in xs:
        for y in ys:
            pt = Point(x, y)
            oc = None
            for idx in otree.query(pt, predicate="intersects"):
                if orig[idx].covers(pt):
                    oc = faces[idx][1]["quake"]
                    break
            if oc is None:
                continue
            tot += 1
            rc = None
            for j in rtree.query(pt, predicate="intersects"):
                if rebuilt[ridx[j]].covers(pt):
                    rc = faces_json[ridx[j]]["codes"]["quake"]
                    break
            if rc == oc:
                ok += 1
    report = {"tol_m": a.tol_m, "faces": len(faces), "arcs": len(arcs),
              "arc_points_raw": raw_pts, "arc_points_simplified": new_pts,
              "arcs_bin_bytes": len(blob),
              "grid_points_on_land": tot,
              "grid_agreement_quake": (ok / tot) if tot else None}
    (outdir / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1), flush=True)

if __name__ == "__main__":
    main()
