#!/usr/bin/env python3
"""Overnight disagreement aggregation on Reno5 A (stdlib only).

For every 0.005-deg grid point (global grid: lon 122.0 + i*0.005,
lat 20.0 + j*0.005), determine the original city_quake code by
scanline-rasterizing orig_quake.bin municipality rings, then run the
packed geocoder.bin lookup (pure-Python decoder, ray-casting parity)
and compare. Aggregates per prefecture + confusion pairs; raw
disagreements go to CSV for later boundary-distance banding.

Usage: phone_diag.py <workdir>   (workdir holds geocoder.bin,
orig_quake.bin; results/ and progress are created inside)
Resumable: prefectures with results/pref_<pp>.json are skipped.
"""
import json, struct, sys, time, zlib
from pathlib import Path

WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
RES = WORK / "results"
RES.mkdir(parents=True, exist_ok=True)
STEP = 0.005
X0D, Y0D = 122.0, 20.0
Q7 = 10_000_000
STEPQ = int(STEP * Q7)  # 50000
X0Q, Y0Q = int(X0D * Q7), int(Y0D * Q7)


def varint(buf, i):
    v = s = 0
    while True:
        c = buf[i]; i += 1
        v |= (c & 0x7F) << s; s += 7
        if not c & 0x80:
            return v, i


def unzz(n):
    return (n >> 1) ^ -(n & 1)


# ---------------- orig_quake.bin ----------------
OB = (WORK / "orig_quake.bin").read_bytes()
assert OB[:3] == b"OQ1"
ON, = struct.unpack_from("<I", OB, 3)
O_OFF = [struct.unpack_from("<I", OB, 7 + 4 * i)[0] for i in range(ON)]
_p = 7 + 4 * ON
O_CODES = []
for _ in range(ON):
    ln = OB[_p]; _p += 1
    O_CODES.append(OB[_p:_p + ln].decode()); _p += ln


def orig_rings(idx):
    """Decode one code's rings: list of list[(x,y)] in 1e-7 units."""
    p = O_OFF[idx]
    bbox = struct.unpack_from("<4i", OB, p); p += 16
    nr, = struct.unpack_from("<I", OB, p); p += 4
    rings = []
    for _ in range(nr):
        n, = struct.unpack_from("<I", OB, p); p += 4
        x, y = struct.unpack_from("<2i", OB, p); p += 8
        pts = [(x, y)]
        for _ in range(n - 1):
            v, p = varint(OB, p); x += unzz(v)
            v, p = varint(OB, p); y += unzz(v)
            pts.append((x, y))
        rings.append(pts)
    return bbox, rings


def raster_points(bbox, rings):
    """Yield (lon, lat) grid points inside the municipality (even-odd)."""
    bx0, by0, bx1, by1 = bbox
    j0 = max(0, -(-(by0 - Y0Q) // STEPQ))
    j1 = (by1 - Y0Q) // STEPQ
    # bucket edge crossings per row
    rows = {}
    for ring in rings:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            if y0 == y1:
                continue
            lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
            ja = max(j0, -(-(lo - Y0Q) // STEPQ))
            jb = min(j1, -(-(hi - Y0Q) // STEPQ) - 1)
            for j in range(ja, jb + 1):
                yq = Y0Q + j * STEPQ
                if lo <= yq < hi:
                    xi = x0 + (yq - y0) * (x1 - x0) / (y1 - y0)
                    rows.setdefault(j, []).append(xi)
    for j, xs in rows.items():
        xs.sort()
        lat = Y0D + j * STEP
        for k in range(0, len(xs) - 1, 2):
            xa, xb = xs[k], xs[k + 1]
            i0 = max(0, -(-(int(xa) - X0Q) // STEPQ))
            i1 = (int(xb) - X0Q) // STEPQ
            for i in range(i0, i1 + 1):
                yield (X0D + i * STEP, lat)


# ---------------- geocoder.bin (packed lookup) ----------------
B = (WORK / "geocoder.bin").read_bytes()
_magic, N_ARCS, N_FACES, N_AB, AB_IDX_OFF, FACES_OFF, GRID_OFF = \
    struct.unpack_from("<4s6I", B, 0)
ARC_BLOCK, FACE_BLOCK = 512, 1024
NC, = struct.unpack_from("<H", B, FACES_OFF)
_codes = []
_p = FACES_OFF + 2
for _ in range(NC):
    ln = B[_p]; _p += 1
    _codes.append(B[_p:_p + ln].decode()); _p += ln
FIDX_OFF = _p - FACES_OFF
NF_BLK = (N_FACES + FACE_BLOCK - 1) // FACE_BLOCK
GW, GH, GLON0, GLAT0 = struct.unpack_from("<2I2i", B, GRID_OFF)
GOFF = GRID_OFF + 16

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
    if len(_arc_cache) > 24:
        _arc_cache.clear()
    _arc_cache[blk] = arcs
    return arcs


_face_cache = {}


def face_rings(fid):
    """Return (quake_code, [ring, ...]) with rings in 1e-5 units."""
    if fid in _face_cache:
        return _face_cache[fid]
    blk = fid // FACE_BLOCK
    rel, = struct.unpack_from("<I", B, FACES_OFF + FIDX_OFF + 4 * blk)
    p = FACES_OFF + rel
    clen, = struct.unpack_from("<I", B, p); p += 4
    raw = zlib.decompress(B[p:p + clen])
    q = 0
    result = None
    for local in range(min(FACE_BLOCK, N_FACES - blk * FACE_BLOCK)):
        codes = struct.unpack_from("<4H", raw, q); q += 8
        nrings = raw[q]; q += 1
        rings = []
        want = local == fid - blk * FACE_BLOCK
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
                if want:
                    pts = arc_block(aid // ARC_BLOCK)[aid % ARC_BLOCK]
                    if kx is not None:
                        si = pts.index((kx, ky)) if (kx, ky) in pts else 0
                        pts = pts[si:si + cnt + 1]
                    if sgn < 0:
                        pts = pts[::-1]
                    coords.extend(pts[1:] if coords else pts)
            if want:
                rings.append(coords)
        if want:
            result = (_codes[codes[0]], rings)
            break
    if len(_face_cache) > 1024:
        _face_cache.clear()
    _face_cache[fid] = result
    return result


def point_in_rings(rings, px, py):
    inside = False
    for ring in rings:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            if (y0 > py) != (y1 > py):
                lhs = (px - x0) * (y1 - y0)
                rhs = (py - y0) * (x1 - x0)
                if (lhs < rhs) if (y1 - y0) > 0 else (lhs > rhs):
                    inside = not inside
    return inside


def packed_lookup(lon, lat):
    px = int(lon * 100000); py = int(lat * 100000)
    cx = (px - GLON0) // 10000
    cy = (py - GLAT0) // 10000
    if not (0 <= cx < GW and 0 <= cy < GH):
        return None
    cell = cy * GW + cx
    i0, i1 = struct.unpack_from("<2I", B, GOFF + 4 * cell)
    idp = GOFF + 4 * (GW * GH + 1)
    for i in range(i0, i1):
        fid, = struct.unpack_from("<I", B, idp + 4 * i)
        code, rings = face_rings(fid)
        if rings and point_in_rings(rings, px, py):
            return code
    return None


# ---------------- main ----------------
def main():
    prefs = {}
    for idx, code in enumerate(O_CODES):
        prefs.setdefault(code[:2], []).append((idx, code))
    csv_path = RES / "disagreements.csv"
    new_csv = not csv_path.exists()
    csv_f = open(csv_path, "a", encoding="utf-8")
    if new_csv:
        csv_f.write("lon,lat,orig,rebuilt\n")
    for pref in sorted(prefs):
        done_path = RES / f"pref_{pref}.json"
        if done_path.exists():
            print(pref, "skip", flush=True)
            continue
        t0 = time.time()
        land = disagree = 0
        confusion = {}
        for idx, code in prefs[pref]:
            bbox, rings = orig_rings(idx)
            for lon, lat in raster_points(bbox, rings):
                land += 1
                rc = packed_lookup(lon, lat)
                if rc != code:
                    disagree += 1
                    key = f"{code}>{rc or ''}"
                    confusion[key] = confusion.get(key, 0) + 1
                    csv_f.write(f"{lon:.3f},{lat:.3f},{code},{rc or ''}\n")
        csv_f.flush()
        out = {"prefix": pref, "land_points": land, "disagree": disagree,
               "agreement": (land - disagree) / land if land else None,
               "confusion": confusion, "seconds": round(time.time() - t0)}
        done_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        print(pref, "land", land, "disagree", disagree,
              f"{out['seconds']}s", flush=True)
    csv_f.close()
    print("ALLDONE", flush=True)


if __name__ == "__main__":
    main()
