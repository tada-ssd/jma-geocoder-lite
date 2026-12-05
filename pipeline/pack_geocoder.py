# /// script
# requires-python = ">=3.11"
# dependencies = ["shapely>=2"]
# ///
"""Pack merged shared-arc data into the device benchmark format.

Layout (all little-endian):
  header: "GEO1", u32 n_arcs, u32 n_faces, u32 n_arc_blocks,
          u32 arc_block_index_off, u32 faces_off, u32 grid_off
  arc blocks (512 arcs each): u32 n_points, then 3 zlib streams,
          each prefixed u32 compressed length. Stream 1 (firsts):
          per arc u16 n_points, u16 dx_len, u16 dy_len,
          i32 x, i32 y (lengths of this arc's slices of streams 2/3).
          Streams 2/3: dx / dy zigzag-varints.
  arc block index: (n_blocks+1) x u32 offsets from blob start.
  faces section: code dictionary (u16 count, per code u8 len + bytes),
          face blocks of 1024 faces, each zlib-compressed, with a
          (n_fblocks+1) x u32 index (offsets relative to faces_off).
          Face record: 4 x u16 code idx (quake, weather, river, volcano),
          u8 n_rings; per ring u16 n_refs; per ref varint
          (arc_id*4 + kind), kind 0/1 = full +/-, 2/3 = partial +/-;
          partial adds 2 x svarint (start key at 1e-5 deg) + varint cnt.
  grid: u32 cell 0.1deg, origin (122.5, 20.0), W, H;
          CSR offsets (W*H+1) x u32, then face ids u32[].
          A face is listed in every cell its bbox touches.

Also emits test_points.h: 240 sample faces with an interior point and
expected quake code, for on-device verification.
Run: uv run pack_geocoder.py [arcs.bin] [faces.json] [out.bin]
"""
import json, struct, sys, zlib
from pathlib import Path

HERE = Path(__file__).parent
ARC_BLOCK = 512
FACE_BLOCK = 1024
CELL = 0.1
LON0, LAT0 = 122.5, 20.0
W = int(32.0 / CELL)
H = int(26.5 / CELL)

def read_varint(d, o):
    s = v = 0
    while True:
        c = d[o]; o += 1
        v |= (c & 0x7F) << s; s += 7
        if not (c & 0x80):
            return v, o

def unzz(n):
    return (n >> 1) ^ -(n & 1)

def zz(n):
    return (n << 1) ^ (n >> 63)

def varint(n):
    b = bytearray()
    while True:
        c = n & 0x7F; n >>= 7
        if n: b.append(c | 0x80)
        else:
            b.append(c); return bytes(b)

def load_arcs(path):
    data = Path(path).read_bytes()
    n, = struct.unpack_from("<I", data, 0)
    off = 4
    arcs = []
    for _ in range(n):
        m, = struct.unpack_from("<I", data, off); off += 4
        x, y = struct.unpack_from("<2i", data, off); off += 8
        pts = [(x, y)]
        for _i in range(m - 1):
            dx, off = read_varint(data, off)
            dy, off = read_varint(data, off)
            x += unzz(dx); y += unzz(dy)
            pts.append((x, y))
        arcs.append(pts)
    return arcs

def traversal(arcs, ref):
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
    arcs_path = sys.argv[1] if len(sys.argv) > 1 else str(HERE / "arcs.bin")
    faces_path = sys.argv[2] if len(sys.argv) > 2 else str(HERE / "faces.json")
    out_path = sys.argv[3] if len(sys.argv) > 3 else str(HERE / "geocoder.bin")
    arcs = load_arcs(arcs_path)
    faces = json.loads(Path(faces_path).read_text(encoding="utf-8"))
    print(f"arcs {len(arcs)}, faces {len(faces)}")
    # face bboxes (degrees)
    fbbox = []
    for fj in faces:
        xs, ys = [], []
        for ring in fj["rings"]:
            for ref in ring:
                for x, y in traversal(arcs, ref):
                    xs.append(x); ys.append(y)
        fbbox.append((min(xs) / 1e5, min(ys) / 1e5, max(xs) / 1e5, max(ys) / 1e5))
    # code dictionary
    codes = [""]
    cidx = {"": 0}
    for fj in faces:
        for k in ("quake", "weather", "river", "volcano"):
            c = fj["codes"][k]
            if c not in cidx:
                cidx[c] = len(codes); codes.append(c)
    print(f"code dict: {len(codes)}")
    # arc blocks
    blob = bytearray(b"\0" * 28)  # header placeholder
    n_ab = (len(arcs) + ARC_BLOCK - 1) // ARC_BLOCK
    ab_index_pos = len(blob)
    blob += b"\0" * (4 * (n_ab + 1))
    ab_offsets = []
    for b in range(n_ab):
        ab_offsets.append(len(blob))
        chunk = arcs[b * ARC_BLOCK:(b + 1) * ARC_BLOCK]
        firsts = bytearray(); dxs = bytearray(); dys = bytearray()
        npts = 0
        for pts in chunk:
            npts += len(pts)
            dxb = bytearray(); dyb = bytearray()
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                dxb += varint(zz(x1 - x0))
                dyb += varint(zz(y1 - y0))
            assert len(dxb) < 65536 and len(dyb) < 65536
            firsts += struct.pack("<HHH2i", len(pts), len(dxb), len(dyb),
                                  pts[0][0], pts[0][1])
            dxs += dxb; dys += dyb
        blob += struct.pack("<I", npts)
        for stream in (firsts, dxs, dys):
            comp = zlib.compress(bytes(stream), 9)
            blob += struct.pack("<I", len(comp)) + comp
    ab_offsets.append(len(blob))
    for i, o in enumerate(ab_offsets):
        struct.pack_into("<I", blob, ab_index_pos + 4 * i, o)
    arc_section_bytes = len(blob) - ab_index_pos
    # faces section
    faces_off = len(blob)
    fsec = bytearray()
    fsec += struct.pack("<H", len(codes))
    for c in codes:
        b = c.encode()
        fsec += struct.pack("<B", len(b)) + b
    n_fb = (len(faces) + FACE_BLOCK - 1) // FACE_BLOCK
    fb_index_pos = len(fsec)
    fsec += b"\0" * (4 * (n_fb + 1))
    fb_offsets = []
    for b in range(n_fb):
        fb_offsets.append(len(fsec))
        raw = bytearray()
        for fj in faces[b * FACE_BLOCK:(b + 1) * FACE_BLOCK]:
            for k in ("quake", "weather", "river", "volcano"):
                raw += struct.pack("<H", cidx[fj["codes"][k]])
            raw += struct.pack("<B", len(fj["rings"]))
            for ring in fj["rings"]:
                raw += struct.pack("<H", len(ring))
                for ref in ring:
                    aid, sgn = ref[0], ref[1]
                    if len(ref) == 2:
                        raw += varint(aid * 4 + (0 if sgn > 0 else 1))
                    else:
                        raw += varint(aid * 4 + (2 if sgn > 0 else 3))
                        raw += varint(zz(round(ref[2] / 100)))
                        raw += varint(zz(round(ref[3] / 100)))
                        raw += varint(ref[4])
        comp = zlib.compress(bytes(raw), 9)
        fsec += struct.pack("<I", len(comp)) + comp
    fb_offsets.append(len(fsec))
    for i, o in enumerate(fb_offsets):
        struct.pack_into("<I", fsec, fb_index_pos + 4 * i, o)
    blob += fsec
    # grid
    grid_off = len(blob)
    cells = [[] for _ in range(W * H)]
    for fid, (x0, y0, x1, y1) in enumerate(fbbox):
        cx0 = max(0, min(W - 1, int((x0 - LON0) / CELL)))
        cx1 = max(0, min(W - 1, int((x1 - LON0) / CELL)))
        cy0 = max(0, min(H - 1, int((y0 - LAT0) / CELL)))
        cy1 = max(0, min(H - 1, int((y1 - LAT0) / CELL)))
        for cy in range(cy0, cy1 + 1):
            for cx in range(cx0, cx1 + 1):
                cells[cy * W + cx].append(fid)
    gsec = bytearray()
    gsec += struct.pack("<4I", W, H, int(LON0 * 1e5), int(LAT0 * 1e5))
    offs = []
    pos = 4 * (W * H + 1)
    ids = bytearray()
    for c in cells:
        offs.append(pos // 4 - 4)  # placeholder, fixed below
    # simpler: build offsets in id units
    offs = []
    n_ids = 0
    for c in cells:
        offs.append(n_ids)
        n_ids += len(c)
        for fid in c:
            ids += struct.pack("<I", fid)
    offs.append(n_ids)
    for o in offs:
        gsec += struct.pack("<I", o)
    gsec += ids
    blob += gsec
    # header
    struct.pack_into("<4s6I", blob, 0, b"GEO1", len(arcs), len(faces),
                     n_ab, ab_index_pos, faces_off, grid_off)
    Path(out_path).write_bytes(bytes(blob))
    print(f"total {len(blob)} bytes: arcs {arc_section_bytes}, "
          f"faces {len(fsec)}, grid {len(gsec)} (ids {n_ids})")
    # test points: every ~1/240-th face with a quake code
    from shapely.geometry import Polygon
    step = max(1, len(faces) // 240)
    lines = []
    for fid in range(0, len(faces), step):
        fj = faces[fid]
        if not fj["codes"]["quake"]:
            continue
        rings = []
        for ring in fj["rings"]:
            coords = []
            for ref in ring:
                t = [(x / 1e5, y / 1e5) for x, y in traversal(arcs, ref)]
                coords.extend(t[1:] if coords else t)
            rings.append(coords)
        try:
            p = Polygon(rings[0], rings[1:])
            if not p.is_valid or p.area == 0:
                continue
            rp = p.representative_point()
            lines.append((rp.x, rp.y, fj["codes"]["quake"]))
        except Exception:
            continue
    with open(HERE / "test_points.h", "w") as fh:
        fh.write("struct TestPoint { float lon, lat; const char* code; };\n")
        fh.write(f"static const TestPoint TEST_POINTS[] = {{\n")
        for x, y, c in lines:
            fh.write(f'  {{{x:.5f}f, {y:.5f}f, "{c}"}},\n')
        fh.write("};\n")
    print(f"test points: {len(lines)}")

if __name__ == "__main__":
    main()
