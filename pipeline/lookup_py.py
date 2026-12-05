#!/usr/bin/env python3
"""Single-point reference lookup over a GEO1 pack, in pure Python
(standard library only). Mirrors the C decoder in decoder/geo_impl.h:
grid cell -> candidate faces -> even-odd ray casting over shared arcs.

Usage: python3 lookup_py.py <lat> <lon> [pack.bin]
Default pack: ../data/geocoder_v2.bin (override with $GEOCODER_BIN).

Boundary note: points exactly on a boundary may resolve to either
neighbour (ray casting is half-open); the C decoder is authoritative.
"""
import json
import os
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).parent
PACK = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(
    os.environ.get("GEOCODER_BIN", HERE.parent / "data" / "geocoder_v2.bin"))
B = PACK.read_bytes()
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


NC, = struct.unpack_from("<H", B, FACES_OFF)
_codes = []
_p = FACES_OFF + 2
for _ in range(NC):
    ln = B[_p]; _p += 1
    _codes.append(B[_p:_p + ln].decode()); _p += ln
FIDX_OFF = _p - FACES_OFF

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
        si = pts.index((kx, ky)) if (kx, ky) in pts else 0
        pts = pts[si:si + cnt + 1]
    if sgn < 0:
        pts = pts[::-1]
    return pts


_face_cache = {}


def face_rings(fid):
    """(codes[4], [ring, ...]) with ring coords in 1e-5-degree integers."""
    if fid in _face_cache:
        return _face_cache[fid]
    blk = fid // FACE_BLOCK
    rel, = struct.unpack_from("<I", B, FACES_OFF + FIDX_OFF + 4 * blk)
    p = FACES_OFF + rel
    clen, = struct.unpack_from("<I", B, p); p += 4
    raw = zlib.decompress(B[p:p + clen])
    q = 0
    result = None
    target = fid - blk * FACE_BLOCK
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
                if local == target:
                    pts = arc_points(aid, sgn, kx, ky, cnt)
                    coords.extend(pts[1:] if coords else pts)
            if local == target:
                rings.append(coords)
        if local == target:
            result = (tuple(_codes[c] for c in codes), rings)
            break
    if len(_face_cache) > 8192:
        _face_cache.clear()
    _face_cache[fid] = result
    return result


GW, GH, GLON0, GLAT0 = struct.unpack_from("<2I2i", B, GRID_OFF)
GOFF = GRID_OFF + 16


def inside(px, py, rings):
    crossings = 0
    for ring in rings:
        for i in range(len(ring) - 1):
            x1, y1 = ring[i]
            x2, y2 = ring[i + 1]
            if (y1 > py) != (y2 > py):
                xin = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                if px < xin:
                    crossings += 1
    return crossings % 2 == 1


def lookup(lat, lon):
    px = int(lon * 100000)
    py = int(lat * 100000)
    cx = (px - GLON0) // 10000
    cy = (py - GLAT0) // 10000
    if not (0 <= cx < GW and 0 <= cy < GH):
        return None
    cell = cy * GW + cx
    i0, i1 = struct.unpack_from("<2I", B, GOFF + 4 * cell)
    idp = GOFF + 4 * (GW * GH + 1)
    for i in range(i0, i1):
        fid, = struct.unpack_from("<I", B, idp + 4 * i)
        codes, rings = face_rings(fid)
        if rings and inside(px, py, rings):
            return codes
    return None


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    lat, lon = float(sys.argv[1]), float(sys.argv[2])
    codes = lookup(lat, lon)
    if codes is None:
        print(json.dumps({"lat": lat, "lon": lon, "match": None}))
        return 0
    keys = ("quake", "weather", "river", "volcano")
    print(json.dumps({"lat": lat, "lon": lon,
                      **{k: (v or None) for k, v in zip(keys, codes)}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
