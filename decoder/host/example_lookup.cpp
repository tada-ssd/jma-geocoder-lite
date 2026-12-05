// Host example: look up one coordinate and print all four category codes
// with names. Usage: example_lookup <lat> <lon>
// Build like example_check.cpp (needs a generated geo_data.h, see there).
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "../geo_impl.h"
#include "../names4.h"

static const char* findName(const GeoName* tab, int n, const char* code) {
  int lo = 0, hi = n - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    int c = strcmp(code, tab[mid].code);
    if (c == 0) return tab[mid].name;
    if (c < 0) hi = mid - 1; else lo = mid + 1;
  }
  return nullptr;
}

// The decoder keeps section offsets in globals; initialise them from the
// pack header once before the first lookup (same as the firmware does).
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

int main(int argc, char** argv) {
  if (argc < 3) { fprintf(stderr, "usage: %s <lat> <lon>\n", argv[0]); return 2; }
  if (!initGeo()) { fprintf(stderr, "bad pack\n"); return 1; }
  float lat = (float)atof(argv[1]);
  float lon = (float)atof(argv[2]);
  int32_t px = (int32_t)(lon * 100000.0f);
  int32_t py = (int32_t)(lat * 100000.0f);
  char out[4][16];
  int32_t r = lookupAll(px, py, out);
  if (r < 0) { printf("no match (sea / outside coverage)\n"); return 0; }
  const GeoName* tabs[4] = {NAMES_QUAKE, NAMES_WEATHER, NAMES_RIVER, NAMES_VOLCANO};
  const int ns[4] = {NAMES_QUAKE_N, NAMES_WEATHER_N, NAMES_RIVER_N, NAMES_VOLCANO_N};
  const char* labels[4] = {"quake  ", "weather", "river  ", "volcano"};
  for (int i = 0; i < 4; i++) {
    const char* nm = out[i][0] ? findName(tabs[i], ns[i], out[i]) : nullptr;
    printf("%s %s %s\n", labels[i], out[i][0] ? out[i] : "-", nm ? nm : "");
  }
  return 0;
}
