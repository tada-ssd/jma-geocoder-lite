// geo_impl.h - derived from bench/impl.cpp (ESP32 geocoder, GEO1 v2)
// with lookupCore/lookupAll added: same geometry walk, but the
// inside-face branch now writes all four category codes
// (quake, weather, river, volcano) that the face record holds.
// lookup() keeps the original single-code behaviour.
// Geocoder benchmark for ESP32-S3 (StampS3), format GEO1 (pack_geocoder.py).
// Measures: (1) zlib inflate throughput over all arc blocks,
// (2) point-in-polygon lookup cost + correctness on TEST_POINTS,
// (3) warm-cache repeat lookup.
#include <Arduino.h>
#include "impl.h"
#include <string.h>
#include "miniz.h"
#include "geo_data.h"
#include "test_points.h"

static const uint8_t* B = GEO_DATA;
static uint32_t rd32(const uint8_t* p) { uint32_t v; memcpy(&v, p, 4); return v; }
static uint16_t rd16(const uint8_t* p) { uint16_t v; memcpy(&v, p, 2); return v; }
static int32_t rd32s(const uint8_t* p) { int32_t v; memcpy(&v, p, 4); return v; }

static uint32_t N_ARCS, N_FACES, N_AB, AB_IDX_OFF, FACES_OFF, GRID_OFF;
struct Ref { uint32_t aid; int sgn; int32_t kx, ky; uint32_t cnt; bool partial; };

static const int ARC_BLOCK = 512, FACE_BLOCK = 1024;

static uint32_t getVarint(const uint8_t* p, uint32_t* out) {
  uint32_t v = 0; int s = 0; uint32_t n = 0;
  for (;;) { uint8_t c = p[n++]; v |= (uint32_t)(c & 0x7F) << s; s += 7; if (!(c & 0x80)) break; }
  *out = v; return n;
}
static int32_t unzz(uint32_t n) { return (int32_t)(n >> 1) ^ -(int32_t)(n & 1); }
static bool inflateTo(const uint8_t* src, size_t slen, uint8_t* dst, size_t cap, size_t* dlen) {
  size_t out = tinfl_decompress_mem_to_mem(dst, cap, (const char*)src, slen, TINFL_FLAG_PARSE_ZLIB_HEADER);
  if (out == TINFL_DECOMPRESS_MEM_TO_MEM_FAILED) return false;
  *dlen = out; return true;
}

// ---------- arc block cache ----------
// Fixed buffers, sized from this pack's measured maxima over all
// 393 arc blocks (firsts raw = 14 B/arc by construction; dx/dy raw
// <= 4046 B, buffers carry 2x margin; face block raw <= 71299 B).
// inflateTo fails safe if a stream ever exceeds its buffer.
// No malloc in the load path: heap pressure from WiFi/WebServer made
// per-block malloc fail intermittently on device.
static uint8_t aFirsts[512 * 14];
static uint8_t aDx[8192];
static uint8_t aDy[8192];
static size_t aFirstsLen = 0, aDxLen = 0, aDyLen = 0;
static int aBlkCached = -1;
static uint32_t aBlkNArcs = 0, aBlkFirst = 0;

static bool loadArcBlock(int blk) {
  if (blk == aBlkCached) return true;
  uint32_t off = rd32(B + AB_IDX_OFF + 4 * blk);
  const uint8_t* p = B + off;
  uint32_t npts = rd32(p); p += 4;
  uint32_t nArcs = min<uint32_t>(ARC_BLOCK, N_ARCS - blk * ARC_BLOCK);
  if (nArcs * 14 > sizeof(aFirsts)) { aBlkCached = -1; return false; }
  uint8_t* dst[3] = {aFirsts, aDx, aDy};
  size_t caps[3] = {sizeof(aFirsts), sizeof(aDx), sizeof(aDy)};
  size_t* lens[3] = {&aFirstsLen, &aDxLen, &aDyLen};
  for (int s = 0; s < 3; s++) {
    uint32_t clen = rd32(p); p += 4;
    if (!inflateTo(p, clen, dst[s], caps[s], lens[s])) { aBlkCached = -1; return false; }
    p += clen;
  }
  aBlkCached = blk; aBlkNArcs = nArcs; aBlkFirst = blk * ARC_BLOCK;
  return true;
}

// Stream arc points, calling cb(x, y) for each (1e-5 deg integers).
// Partial traversal: if startKey >= 0, skip until that point, then
// take cnt edges (cnt+1 points).
typedef void (*PtCb)(int32_t x, int32_t y, void* ctx);
static bool arcWalk(uint32_t aid, int sgn, int32_t startKeyX, int32_t startKeyY, uint32_t cnt, PtCb cb, void* ctx) {
  if (!loadArcBlock(aid / ARC_BLOCK)) return false;
  uint32_t local = aid - aBlkFirst;
  const uint8_t* fr = aFirsts + local * 14;
  uint16_t npts = rd16(fr);
  uint16_t dxlen = rd16(fr + 2), dylen = rd16(fr + 4);
  int32_t x = rd32s(fr + 6), y = rd32s(fr + 10);
  // byte offsets of this arc inside dx/dy streams: sum lengths of prior arcs
  uint32_t dxoff = 0, dyoff = 0;
  for (uint32_t i = 0; i < local; i++) {
    dxoff += rd16(aFirsts + i * 14 + 2);
    dyoff += rd16(aFirsts + i * 14 + 4);
  }
  const uint8_t* dxp = aDx + dxoff;
  const uint8_t* dyp = aDy + dyoff;
  // collect points (max arc in the data is 248 points; cap 2048)
  static int32_t xs[2048], ys[2048];
  if (npts > 2048) return false;
  xs[0] = x; ys[0] = y;
  for (uint16_t i = 1; i < npts; i++) {
    uint32_t v; uint32_t n;
    n = getVarint(dxp, &v); dxp += n; x += unzz(v);
    n = getVarint(dyp, &v); dyp += n; y += unzz(v);
    xs[i] = x; ys[i] = y;
  }
  int begin = 0, end = npts; // in stored orientation
  if (startKeyX != INT32_MIN) {
    int found = -1;
    for (uint16_t i = 0; i < npts; i++)
      if (xs[i] == startKeyX && ys[i] == startKeyY) { found = i; break; }
    if (found < 0) return false;
    begin = found; end = min<uint32_t>(npts, found + cnt + 1);
  }
  if (sgn > 0) {
    for (int i = begin; i < end; i++) cb(xs[i], ys[i], ctx);
  } else {
    for (int i = end - 1; i >= begin; i--) cb(xs[i], ys[i], ctx);
  }
  return true;
}

// ---------- face block cache ----------
static uint8_t fBuf[80 * 1024];
static size_t fBufLen = 0;
static int fBlkCached = -1;
static uint32_t fBlkFirst = 0, fDictOff = 0, fIndexOff = 0, NF_BLK = 0;

static bool loadFaceBlock(int blk) {
  if (blk == fBlkCached) return true;
  uint32_t rel = rd32(B + FACES_OFF + fIndexOff + 4 * blk);
  const uint8_t* p = B + FACES_OFF + rel;
  uint32_t clen = rd32(p); p += 4;
  if (!inflateTo(p, clen, fBuf, sizeof(fBuf), &fBufLen)) { fBlkCached = -1; return false; }
  fBlkCached = blk; fBlkFirst = blk * FACE_BLOCK;
  return true;
}

// Parse face record at position p (within decompressed block); returns
// pointer past the record. Fills code idxs and calls ringCb per ring
// with a ref-stream pointer; or pass nullptr cb to just skip.
static const uint8_t* parseFace(const uint8_t* p, uint16_t* codes4, bool wantRefs,
                                Ref* refs, uint32_t* nRefs, uint32_t maxRefs) {
  memcpy(codes4, p, 8); p += 8;
  uint8_t nrings = *p++;
  uint32_t nr = 0;
  for (uint8_t r = 0; r < nrings; r++) {
    uint16_t nref = rd16(p); p += 2;
    for (uint16_t i = 0; i < nref; i++) {
      uint32_t v; p += getVarint(p, &v);
      Ref rf; rf.aid = v >> 2; int kind = v & 3;
      rf.sgn = (kind == 0 || kind == 2) ? 1 : -1;
      rf.partial = kind >= 2; rf.kx = rf.ky = INT32_MIN; rf.cnt = 0;
      if (rf.partial) {
        uint32_t t; p += getVarint(p, &t); rf.kx = unzz(t);
        p += getVarint(p, &t); rf.ky = unzz(t);
        p += getVarint(p, &rf.cnt);
      }
      if (wantRefs && nr < maxRefs) refs[nr] = rf;
      nr++;
    }
  }
  if (nRefs) *nRefs = nr;
  return p;
}

// code dictionary: index -> string (points into blob)
static const char* codeStr(uint16_t idx, uint8_t* lenOut) {
  const uint8_t* p = B + FACES_OFF + 2; // skip u16 count
  for (uint16_t i = 0; i < idx; i++) { uint8_t l = *p++; p += l; }
  *lenOut = *p++;
  return (const char*)p;
}

struct EdgeCtx {
  int32_t px, py, prevx, prevy, firstx, firsty;
  bool havePrev, inside;
};
static void edgeCb(int32_t x, int32_t y, void* vctx) {
  EdgeCtx* c = (EdgeCtx*)vctx;
  if (!c->havePrev) {
    c->prevx = x; c->prevy = y; c->firstx = x; c->firsty = y; c->havePrev = true;
    return;
  }
  if ((c->prevy > c->py) != (y > c->py)) {
    int32_t dx = x - c->prevx, dy = y - c->prevy;
    int64_t lhs = (int64_t)(c->px - c->prevx) * dy;
    int64_t rhs = (int64_t)(c->py - c->prevy) * dx;
    if (dy > 0 ? lhs < rhs : lhs > rhs) c->inside = !c->inside;
  }
  c->prevx = x; c->prevy = y;
}

// Full lookup with proper ring handling.
static int32_t lookupCore(int32_t px, int32_t py, char out[4][16]) {
  uint32_t W = rd32(B + GRID_OFF), H = rd32(B + GRID_OFF + 4);
  int32_t lon0 = rd32s(B + GRID_OFF + 8), lat0 = rd32s(B + GRID_OFF + 12);
  int32_t cx = (px - lon0) / 10000; // cell 0.1 deg = 10000 units of 1e-5
  int32_t cy = (py - lat0) / 10000;
  if (cx < 0 || cy < 0 || cx >= (int32_t)W || cy >= (int32_t)H) return -1;
  const uint8_t* offp = B + GRID_OFF + 16;
  uint32_t cell = cy * W + cx;
  uint32_t i0 = rd32(offp + 4 * cell), i1 = rd32(offp + 4 * (cell + 1));
  const uint8_t* idp = offp + 4 * (W * H + 1);
  for (uint32_t i = i0; i < i1; i++) {
    uint32_t fid = rd32(idp + 4 * i);
    // detailed test
    int blk = fid / FACE_BLOCK;
    if (!loadFaceBlock(blk)) continue;
    const uint8_t* p = fBuf;
    uint32_t local = fid - fBlkFirst;
    uint16_t dummy[4];
    for (uint32_t k = 0; k < local; k++) p = parseFace(p, dummy, false, nullptr, nullptr, 0);
    uint16_t codes[4];
    memcpy(codes, p, 8); p += 8;
    uint8_t nrings = *p++;
    bool inside = false;
    for (uint8_t r = 0; r < nrings; r++) {
      uint16_t nref = rd16(p); p += 2;
      int32_t prevx = 0, prevy = 0; bool havePrev = false;
      int32_t firstx = 0, firsty = 0;
      for (uint16_t ri = 0; ri < nref; ri++) {
        uint32_t v; p += getVarint(p, &v);
        uint32_t aid = v >> 2; int kind = v & 3;
        int sgn = (kind == 0 || kind == 2) ? 1 : -1;
        int32_t kx = INT32_MIN, ky = INT32_MIN; uint32_t cnt = 0;
        if (kind >= 2) {
          uint32_t t; p += getVarint(p, &t); kx = unzz(t);
          p += getVarint(p, &t); ky = unzz(t);
          p += getVarint(p, &cnt);
        }
        EdgeCtx ec{px, py, prevx, prevy, firstx, firsty, havePrev, inside};
        arcWalk(aid, sgn, kx, ky, cnt, edgeCb, &ec);
        prevx = ec.prevx; prevy = ec.prevy; firstx = ec.firstx; firsty = ec.firsty;
        havePrev = ec.havePrev; inside = ec.inside;
      }
      // close ring
      if (havePrev && (prevx != firstx || prevy != firsty)) {
        int32_t x = firstx, y = firsty;
        if ((prevy > py) != (y > py)) {
          int32_t dx = x - prevx, dy = y - prevy;
          int64_t lhs = (int64_t)(px - prevx) * dy;
          int64_t rhs = (int64_t)(py - prevy) * dx;
          if (dy > 0 ? lhs < rhs : lhs > rhs) inside = !inside;
        }
      }
    }
    if (inside) {
      for (int k = 0; k < 4; k++) {
        uint8_t l; const char* s = codeStr(codes[k], &l);
        if (out && out[k]) {
          if (16 > l) { memcpy(out[k], s, l); out[k][l] = 0; }
          else out[k][0] = 0;
        }
      }
      return (int32_t)fid;
    }
  }
  return -1;
}


// Original single-code lookup (quake), unchanged behaviour.
static int32_t lookup(int32_t px, int32_t py, char* codeOut, size_t codeCap) {
  char all[4][16] = {};
  int32_t r = lookupCore(px, py, all);
  if (r >= 0 && codeOut && codeCap > strlen(all[0])) strcpy(codeOut, all[0]);
  else if (codeOut && codeCap) codeOut[0] = 0;
  return r;
}

// All-category lookup: out = {quake, weather, river, volcano} code strings.
static int32_t lookupAll(int32_t px, int32_t py, char out[4][16]) {
  return lookupCore(px, py, out);
}

static void benchTask(void* arg) {
  runBenchImpl();
  vTaskDelete(nullptr);
}

void runBench() {
  xTaskCreatePinnedToCore(benchTask, "bench", 96 * 1024, nullptr, 1, nullptr, 1);
}

void runBenchImpl() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("GEOBENCH start");
  if (memcmp(B, "GEO1", 4) != 0) { Serial.println("bad magic"); return; }
  N_ARCS = rd32(B + 4); N_FACES = rd32(B + 8); N_AB = rd32(B + 12);
  AB_IDX_OFF = rd32(B + 16); FACES_OFF = rd32(B + 20); GRID_OFF = rd32(B + 24);
  // faces section layout: dict, then index, then blocks
  uint16_t nCodes = rd16(B + FACES_OFF);
  const uint8_t* p = B + FACES_OFF + 2;
  for (uint16_t i = 0; i < nCodes; i++) { uint8_t l = *p++; p += l; }
  fDictOff = 0;
  fIndexOff = (uint32_t)(p - (B + FACES_OFF));
  NF_BLK = (N_FACES + FACE_BLOCK - 1) / FACE_BLOCK;
  Serial.printf("arcs %u faces %u arcBlocks %u blob %u bytes\n",
                N_ARCS, N_FACES, N_AB, GEO_LEN);
  // (1) inflate throughput over all arc blocks
  uint32_t t0 = micros();
  uint64_t rawBytes = 0; bool ok = true;
  for (uint32_t b = 0; b < N_AB; b++) {
    aBlkCached = -1;
    if (!loadArcBlock(b)) { ok = false; break; }
    rawBytes += aFirstsLen + aDxLen + aDyLen;
  }
  uint32_t t1 = micros();
  Serial.printf("inflate all arc blocks: ok=%d %u us, raw %llu bytes, %.2f MB/s\n",
                ok, t1 - t0, rawBytes, rawBytes / (double)(t1 - t0));
  // (2) lookup correctness + cost (semi-cold)
  aBlkCached = -1; fBlkCached = -1;
  const int NT = sizeof(TEST_POINTS) / sizeof(TEST_POINTS[0]);
  int correct = 0; uint32_t tot = 0, mx = 0;
  for (int i = 0; i < NT; i++) {
    char code[16] = {0};
    int32_t px = (int32_t)(TEST_POINTS[i].lon * 100000.0f);
    int32_t py = (int32_t)(TEST_POINTS[i].lat * 100000.0f);
    uint32_t s = micros();
    lookup(px, py, code, sizeof(code));
    uint32_t dt = micros() - s;
    tot += dt; if (dt > mx) mx = dt;
    if (strcmp(code, TEST_POINTS[i].code) == 0) correct++;
  }
  Serial.printf("lookup: %d/%d correct, avg %u us, max %u us\n",
                correct, NT, tot / NT, mx);
  // (3) warm repeat
  tot = 0;
  for (int i = 0; i < NT; i++) {
    char code[16] = {0};
    int32_t px = (int32_t)(TEST_POINTS[i].lon * 100000.0f);
    int32_t py = (int32_t)(TEST_POINTS[i].lat * 100000.0f);
    uint32_t s = micros();
    lookup(px, py, code, sizeof(code));
    tot += micros() - s;
  }
  Serial.printf("lookup warm: avg %u us\n", tot / NT);
  Serial.println("GEOBENCH done");
}
