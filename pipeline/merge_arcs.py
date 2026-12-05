# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Merge per-prefecture build_arcs.py outputs into one dataset.

Arcs are deduped by exact quantized geometry (canonical direction):
prefecture-border arcs emitted by both neighbours collapse to one.
Face arc references are remapped; partial traversals are re-expressed
against the canonical arc by locating the walked point sequence.

Run: uv run merge_arcs.py [--parts arcs_parts] [--out arcs_merged]
Verification: every face ring must chain (consecutive arc endpoints
meet) and close; failures are counted in report.json.
"""
import argparse, json, struct
from pathlib import Path

HERE = Path(__file__).parent

def read_varint(d, o):
    s = v = 0
    while True:
        c = d[o]
        o += 1
        v |= (c & 0x7F) << s
        s += 7
        if not (c & 0x80):
            return v, o

def unzz(n):
    return (n >> 1) ^ -(n & 1)

def zz(n):
    return (n << 1) ^ (n >> 63)

def write_varint(n):
    b = bytearray()
    while True:
        c = n & 0x7F
        n >>= 7
        if n:
            b.append(c | 0x80)
        else:
            b.append(c)
            return bytes(b)

def load_part(pdir):
    data = (pdir / "arcs.bin").read_bytes()
    n, = struct.unpack_from("<I", data, 0)
    off = 4
    arcs = []
    for _ in range(n):
        m, = struct.unpack_from("<I", data, off)
        off += 4
        x, y = struct.unpack_from("<2i", data, off)
        off += 8
        pts = [(x, y)]
        for _i in range(m - 1):
            dx, off = read_varint(data, off)
            dy, off = read_varint(data, off)
            x += unzz(dx)
            y += unzz(dy)
            pts.append((x, y))
        arcs.append(pts)
    faces = json.loads((pdir / "faces.json").read_text(encoding="utf-8"))
    return arcs, faces

def traversal(arcs, ref):
    """Point sequence a face ring walks for one arc reference.
    Partial refs carry the start vertex key at 1e-7 deg; arcs here are
    quantized at 1e-5 deg, so the key is scaled by 1/100."""
    aid, sgn = ref[0], ref[1]
    pts = arcs[aid] if sgn > 0 else arcs[aid][::-1]
    if len(ref) == 5:
        want = (round(ref[2] / 100), round(ref[3] / 100))
        cnt = ref[4]
        idx = [i for i, p in enumerate(pts) if p == want]
        si = idx[0] if idx else 0
        pts = pts[si:si + cnt + 1]
    return pts

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", default=str(HERE / "arcs_parts"))
    ap.add_argument("--out", default=str(HERE / "arcs_merged"))
    a = ap.parse_args()
    parts = sorted(Path(a.parts).glob("pref*"))
    if not parts:
        raise SystemExit("no parts found")
    canon = {}          # canonical key -> new arc id
    new_arcs = []       # canonical point lists
    pos_in_canon = []   # per arc: {point: first index}
    all_faces = []
    n_arcs_in = 0
    for pdir in parts:
        arcs, faces = load_part(pdir)
        n_arcs_in += len(arcs)
        remap = []      # old aid -> (new aid, flip) flip: stored dir differs
        for pts in arcs:
            rev = pts[::-1]
            key = min(tuple(pts), tuple(rev))
            if key in canon:
                nid = canon[key]
                flip = (tuple(pts) != key)
            else:
                nid = len(new_arcs)
                canon[key] = nid
                new_arcs.append(list(key))
                pos = {}
                for i, p in enumerate(key):
                    pos.setdefault(p, i)
                pos_in_canon.append(pos)
                flip = (tuple(pts) != key)
            remap.append((nid, flip))
        for fj in faces:
            rings_out = []
            for ring in fj["rings"]:
                refs_out = []
                for ref in ring:
                    t = traversal(arcs, ref)
                    nid, flip = remap[ref[0]]
                    carc = new_arcs[nid]
                    # locate t as a contiguous run in carc or its reverse
                    def find(seq):
                        starts = [i for i, p in enumerate(seq) if p == t[0]]
                        for i in starts:
                            if seq[i:i + len(t)] == t:
                                return i
                        return None
                    si = find(carc)
                    if si is not None:
                        d = +1
                    else:
                        si = find(carc[::-1])
                        assert si is not None, "traversal not found"
                        d = -1
                    if len(t) == len(carc):
                        refs_out.append([nid, d])
                    else:
                        refs_out.append([nid, d, t[0][0] * 100,
                                         t[0][1] * 100, len(t) - 1])
                rings_out.append(refs_out)
            all_faces.append({"codes": fj["codes"], "rings": rings_out})
    # write merged arcs.bin
    blob = bytearray()
    blob += struct.pack("<I", len(new_arcs))
    for pts in new_arcs:
        blob += struct.pack("<I", len(pts))
        blob += struct.pack("<2i", pts[0][0], pts[0][1])
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            blob += write_varint(zz(x1 - x0)) + write_varint(zz(y1 - y0))
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "arcs.bin").write_bytes(bytes(blob))
    (outdir / "faces.json").write_text(
        json.dumps(all_faces, ensure_ascii=False), encoding="utf-8")
    # verify ring chaining on merged data (coordinates back to degrees)
    bad = 0
    for fj in all_faces:
        for ring in fj["rings"]:
            chain = []
            for ref in ring:
                t = traversal(new_arcs, ref)
                t = [(x / 100000, y / 100000) for x, y in t]
                if chain and chain[-1] != t[0]:
                    bad += 1
                    break
                chain.extend(t[1:] if chain else t)
            else:
                if chain and chain[0] != chain[-1]:
                    bad += 1
    report = {"parts": len(parts), "faces": len(all_faces),
              "arcs_in": n_arcs_in, "arcs_merged": len(new_arcs),
              "deduped": n_arcs_in - len(new_arcs),
              "arcs_bin_bytes": len(blob), "ring_chain_failures": bad}
    (outdir / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))

if __name__ == "__main__":
    main()
