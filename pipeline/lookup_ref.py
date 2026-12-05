# /// script
# requires-python = ">=3.11"
# dependencies = ["pyshp", "shapely>=2", "pyproj"]
# ///
"""Python reference lookup over the packed geocoder.bin (mirrors the
ESP32 bench decoder), plus a Hokkaido agreement diagnosis against the
original city_quake shapes. diag_agreement.py OOMs on prefix 01 in the
VM (4-set overlay), so this validates the packed product directly:
grid points -> packed lookup code vs original code, with distance to
the nearest original boundary for disagreements.
Run: uv run lookup_ref.py [prefix] [step]
"""
import importlib.util, json, struct, sys, zlib
from pathlib import Path
from shapely.geometry import Point, Polygon
from shapely.ops import transform
from shapely.strtree import STRtree

HERE = Path(__file__).parent
DS = HERE.parent / "work" / "geocoder-dataset"
spec = importlib.util.spec_from_file_location("ba", HERE / "build_arcs.py")
ba = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ba)

import os
B = Path(os.environ.get("GEOCODER_BIN", HERE.parent / "data" / "geocoder_v2.bin")).read_bytes()
_magic, N_ARCS, N_FACES, N_AB, AB_IDX_OFF, FACES_OFF, GRID_OFF = struct.unpack_from("<4s6I", B, 0)
ARC_BLOCK, FACE_BLOCK = 512, 1024


def varint(buf, i):
    v = s = 0
    while True:
        c = buf[i]; i += 1
        v |= (c & 0x7F) << s; s += 7
        if not c & 0x80:
            return v, i


def unzz(n):
    return (n >> 1) ^ -(n & 1)


# ---- code dictionary ----
NC, = struct.unpack_from("<H", B, FACES_OFF)
_codes = []
_p = FACES_OFF + 2
for _ in range(NC):
    ln = B[_p]; _p += 1
    _codes.append(B[_p:_p + ln].decode()); _p += ln
FIDX_OFF = _p - FACES_OFF
NF_BLK = (N_FACES + FACE_BLOCK - 1) // FACE_BLOCK

# ---- arc blocks (lazy) ----
_arc_cache = {}


def arc_block(blk):
    if blk in _arc_cache:
        return _arc_cache[blk]
    off, = struct.unpack_from("<I", B, AB_IDX_OFF + 4 * blk)
    p = off
    npts, = struct.unpack_from("<I", B, p); p += 4
    streams = []
    for _ in range(3):
        clen, = struct.unpack_from("<I", B, p); p += 4
        streams.append(zlib.decompress(B[p:p + clen])); p += clen
    firsts, dxs, dys = streams
    arcs = []
    dxoff = dyoff = 0
    for i in range(min(ARC_BLOCK, N_ARCS - blk * ARC_BLOCK)):
        n, dxl, dyl, x, y = struct.unpack_from("<HHHii", firsts, i * 14)
        pts = [(x, y)]
        di, dj = dxoff, dyoff
        for _ in range(n - 1):
            v, di = varint(dxs, di); x += unzz(v)
            v, dj = varint(dys, dj); y += unzz(v)
            pts.append((x, y))
        arcs.append(pts)
        dxoff += dxl; dyoff += dyl
    if len(_arc_cache) > 64:
        _arc_cache.clear()
    _arc_cache[blk] = arcs
    return arcs


def arc_points(aid, sgn, kx, ky, cnt):
    pts = arc_block(aid // ARC_BLOCK)[aid % ARC_BLOCK]
    if kx is not None:
        keys = pts
        si = keys.index((kx, ky)) if (kx, ky) in keys else 0
        pts = pts[si:si + cnt + 1]
    if sgn < 0:
        pts = pts[::-1]
    return [(x / 1e5, y / 1e5) for x, y in pts]


# ---- faces (lazy block) ----
_face_cache = {}


def face_poly(fid):
    if fid in _face_cache:
        return _face_cache[fid]
    blk = fid // FACE_BLOCK
    rel, = struct.unpack_from("<I", B, FACES_OFF + FIDX_OFF + 4 * blk)
    p = FACES_OFF + rel
    clen, = struct.unpack_from("<I", B, p); p += 4
    raw = zlib.decompress(B[p:p + clen])
    # walk to the wanted record, parsing rings only for it
    q = 0
    result = None
    for local in range(min(FACE_BLOCK, N_FACES - blk * FACE_BLOCK)):
        codes = struct.unpack_from("<4H", raw, q); q += 8
        nrings = raw[q]; q += 1
        rings = []
        for _ in range(nrings):
            nref, = struct.unpack_from("<H", raw, q); q += 2
            coords = []
            for _ in range(nref):
                v, q = varint(raw, q)
                aid, kind = v >> 2, v & 3
                sgn = 1 if kind in (0, 2) else -1
                kx = ky = cnt = None
                if kind >= 2:
                    t, q = varint(raw, q); kx = unzz(t)
                    t, q = varint(raw, q); ky = unzz(t)
                    cnt, q = varint(raw, q)
                if local == fid - blk * FACE_BLOCK:
                    pts = arc_points(aid, sgn, kx, ky, cnt)
                    coords.extend(pts[1:] if coords else pts)
            if local == fid - blk * FACE_BLOCK:
                rings.append(coords)
        if local == fid - blk * FACE_BLOCK:
            try:
                poly = Polygon(rings[0], rings[1:]) if rings else None
            except Exception:
                poly = None
            result = (_codes[codes[0]], poly)
            break
    if len(_face_cache) > 8192:
        _face_cache.clear()
    _face_cache[fid] = result
    return result


GW, GH, GLON0, GLAT0 = struct.unpack_from("<2I2i", B, GRID_OFF)
GOFF = GRID_OFF + 16


def lookup(lon, lat):
    cx = int((lon * 1e5 - GLON0) // 10000)
    cy = int((lat * 1e5 - GLAT0) // 10000)
    if not (0 <= cx < GW and 0 <= cy < GH):
        return None
    cell = cy * GW + cx
    i0, i1 = struct.unpack_from("<2I", B, GOFF + 4 * cell)
    idp = GOFF + 4 * (GW * GH + 1)
    pt = Point(lon, lat)
    for i in range(i0, i1):
        fid, = struct.unpack_from("<I", B, idp + 4 * i)
        code, poly = face_poly(fid)
        if poly is not None and poly.covers(pt):
            return code
    return None


def main():
    prefix = sys.argv[1] if len(sys.argv) > 1 else "01"
    step = float(sys.argv[2]) if len(sys.argv) > 2 else 0.02
    quake = ba.load_set(DS, "city_quake", prefix)
    geoms = list(quake.values())
    codes = list(quake.keys())
    otree = STRtree(geoms)
    blines = [transform(lambda xs, ys, zs=None: ba.FWD.transform(xs, ys), g.boundary)
              for g in geoms]
    btree = STRtree(blines)
    minx = min(g.bounds[0] for g in geoms); miny = min(g.bounds[1] for g in geoms)
    maxx = max(g.bounds[2] for g in geoms); maxy = max(g.bounds[3] for g in geoms)
    tot = ok = 0
    bad = []
    x = minx
    while x <= maxx:
        y = miny
        while y <= maxy:
            pt = Point(x, y)
            oc = None
            for idx in otree.query(pt, predicate="intersects"):
                if geoms[idx].covers(pt):
                    oc = codes[idx]; break
            if oc is not None:
                tot += 1
                rc = lookup(x, y)
                if rc == oc:
                    ok += 1
                else:
                    pm = transform(lambda xs, ys, zs=None: ba.FWD.transform(xs, ys), pt)
                    di = btree.query(pm, predicate="dwithin", distance=2000)
                    dmin = min((pm.distance(blines[k]) for k in di), default=99999)
                    bad.append({"lon": x, "lat": y, "orig": oc, "rebuilt": rc,
                                "dist_m": round(dmin)})
            y += step
        x += step
    bands = {"<125m": 0, "125-250m": 0, "250-500m": 0, "500m-1km": 0, ">1km": 0}
    for b in bad:
        dd = b["dist_m"]
        k = "<125m" if dd < 125 else "125-250m" if dd < 250 else \
            "250-500m" if dd < 500 else "500m-1km" if dd < 1000 else ">1km"
        bands[k] += 1
    out = {"prefix": prefix, "land_points": tot,
           "agreement": ok / tot if tot else None, "disagree": len(bad),
           "distance_bands": bands,
           "far_points": [b for b in bad if b["dist_m"] >= 500][:50],
           "note": "packed-format reference lookup (lookup_ref.py)"}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    csv_path = DS / f"errors_{prefix}.csv"
    with open(csv_path, "w", encoding="utf-8") as fh:
        fh.write("lon,lat,orig,rebuilt,dist_m\n")
        for b in bad:
            fh.write(f"{b['lon']},{b['lat']},{b['orig']},{b['rebuilt']},{b['dist_m']}\n")
    (DS / f"diag_out_{prefix}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("csv:", csv_path)


if __name__ == "__main__":
    main()
