// WebAssembly demo wrapper around the unmodified decoder (decoder/geo_impl.h).
// The browser fetches the GEO1 pack, copies it into g_pack_storage through
// geo_pack_buffer(), then calls geo_init() once. Lookups return the same
// JSON shape as the ESP32 firmware's /lookup endpoint, plus the face id.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <emscripten.h>
#include "geo_impl.h"
#include "names4.h"

uint8_t g_pack_storage[4 * 1024 * 1024];
uint32_t g_pack_len = 0;

static const GeoName* findEntry(const GeoName* tab, int n, const char* code) {
  int lo = 0, hi = n - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    int c = strcmp(code, tab[mid].code);
    if (c == 0) return &tab[mid];
    if (c < 0) hi = mid - 1; else lo = mid + 1;
  }
  return nullptr;
}

// Same initialisation as decoder/host/example_lookup.cpp.
static bool initGeo() {
  if (memcmp(B, "GEO1", 4) != 0) return false;
  N_ARCS = rd32(B + 4); N_FACES = rd32(B + 8); N_AB = rd32(B + 12);
  AB_IDX_OFF = rd32(B + 16); FACES_OFF = rd32(B + 20); GRID_OFF = rd32(B + 24);
  uint16_t nCodes = rd16(B + FACES_OFF);
  const uint8_t* p = B + FACES_OFF + 2;
  for (uint16_t i = 0; i < nCodes; i++) { uint8_t l = *p++; p += l; }
  fDictOff = 0;
  fIndexOff = (uint32_t)(p - (B + FACES_OFF));
  NF_BLK = (N_FACES + FACE_BLOCK - 1) / FACE_BLOCK;
  return true;
}

extern "C" {

EMSCRIPTEN_KEEPALIVE uint8_t* geo_pack_buffer() { return g_pack_storage; }
EMSCRIPTEN_KEEPALIVE int geo_pack_capacity() { return (int)sizeof(g_pack_storage); }

EMSCRIPTEN_KEEPALIVE int geo_init(int len) {
  g_pack_len = (uint32_t)len;
  return initGeo() ? 1 : 0;
}

EMSCRIPTEN_KEEPALIVE const char* geo_lookup_json(int32_t px, int32_t py) {
  static char buf[2048];
  char all[4][16] = {};
  uint32_t t0 = micros();
  int32_t r = lookupAll(px, py, all);
  uint32_t us = micros() - t0;
  static const char* KEYS[4] = {"quake", "weather", "river", "volcano"};
  const GeoName* tabs[4] = {NAMES_QUAKE, NAMES_WEATHER, NAMES_RIVER, NAMES_VOLCANO};
  const int ns[4] = {NAMES_QUAKE_N, NAMES_WEATHER_N, NAMES_RIVER_N, NAMES_VOLCANO_N};
  int o = snprintf(buf, sizeof(buf), "{\"face\":%d,\"us\":%u", (int)r, (unsigned)us);
  for (int k = 0; k < 4; k++) {
    o += snprintf(buf + o, sizeof(buf) - o, ",\"%s\":", KEYS[k]);
    if (r < 0 || !all[k][0]) { o += snprintf(buf + o, sizeof(buf) - o, "null"); continue; }
    const GeoName* nm = findEntry(tabs[k], ns[k], all[k]);
    // JMA names contain no quotes or backslashes; embed raw (as the firmware does).
    o += snprintf(buf + o, sizeof(buf) - o,
                  "{\"code\":\"%s\",\"name\":\"%s\",\"region\":\"%s\"}",
                  all[k], nm ? nm->name : "", nm ? nm->region : "");
  }
  snprintf(buf + o, sizeof(buf) - o, "}");
  return buf;
}

EMSCRIPTEN_KEEPALIVE const char* geo_selftest_json() {
  static char buf[256];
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
  snprintf(buf, sizeof(buf), "{\"correct\":%d,\"total\":%d,\"avg_us\":%u,\"max_us\":%u}",
           correct, NT, NT ? tot / NT : 0, (unsigned)mx);
  return buf;
}

}  // extern "C"

int main() { return 0; }
