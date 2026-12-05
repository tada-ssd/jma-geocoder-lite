// geo-serial-esp.ino - ESP32-S3 reverse geocoder over USB serial.
// Protocol: one query per line "lat lon\n" (or "PING"), one JSON line
// back with all four JMA codes (quake, weather, river, volcano),
// names, and the on-device compute time in microseconds.
// All work runs in a 96KB-stack task (tinfl workspace does not fit
// in loopTask's 8KB stack).
#include "geo_impl.h"
#include "names4.h"

static void initGeo() {
  if (memcmp(B, "GEO1", 4) != 0) { Serial.println("{\"error\":\"bad GEO magic\"}"); return; }
  N_ARCS = rd32(B + 4); N_FACES = rd32(B + 8); N_AB = rd32(B + 12);
  AB_IDX_OFF = rd32(B + 16); FACES_OFF = rd32(B + 20); GRID_OFF = rd32(B + 24);
  uint16_t nCodes = rd16(B + FACES_OFF);
  const uint8_t* p = B + FACES_OFF + 2;
  for (uint16_t i = 0; i < nCodes; i++) { uint8_t l = *p++; p += l; }
  fDictOff = 0; fIndexOff = (uint32_t)(p - (B + FACES_OFF));
  NF_BLK = (N_FACES + FACE_BLOCK - 1) / FACE_BLOCK;
}

static const GeoName* findName(const GeoName* t, int n, const char* code) {
  int lo = 0, hi = n - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    int c = strcmp(code, t[mid].code);
    if (c == 0) return &t[mid];
    if (c < 0) hi = mid - 1; else lo = mid + 1;
  }
  return nullptr;
}

static const GeoName* nameFor(int cat, const char* code) {
  const GeoName* r = nullptr;
  switch (cat) {
    case 0: r = findName(NAMES_QUAKE, NAMES_QUAKE_N, code); break;
    case 1: r = findName(NAMES_WEATHER, NAMES_WEATHER_N, code); break;
    case 2: r = findName(NAMES_RIVER, NAMES_RIVER_N, code); break;
    case 3: r = findName(NAMES_VOLCANO, NAMES_VOLCANO_N, code); break;
  }
  if (!r) r = findName(NAMES_FILL, NAMES_FILL_N, code);
  return r;
}

static void jsonEsc(const char* s, char* out, size_t cap) {
  size_t o = 0;
  for (const char* p = s; *p && o + 2 < cap; p++) {
    if (*p == '"' || *p == '\\') out[o++] = '\\';
    out[o++] = *p;
  }
  out[o] = 0;
}

static void answer(double lat, double lon) {
  int32_t px = (int32_t)((float)lon * 100000.0f);
  int32_t py = (int32_t)((float)lat * 100000.0f);
  char all[4][16] = {};
  uint32_t t0 = micros();
  int32_t r = lookupAll(px, py, all);
  uint32_t us = micros() - t0;
  static const char* KEYS[4] = {"quake", "weather", "river", "volcano"};
  char buf[1024];
  int o = snprintf(buf, sizeof(buf), "{\"lat\":%.5f,\"lon\":%.5f,\"us\":%u",
                   lat, lon, (unsigned)us);
  for (int k = 0; k < 4; k++) {
    o += snprintf(buf + o, sizeof(buf) - o, ",\"%s\":", KEYS[k]);
    if (r < 0 || !all[k][0]) { o += snprintf(buf + o, sizeof(buf) - o, "null"); continue; }
    const GeoName* nm = nameFor(k, all[k]);
    char en[96], er[128];
    jsonEsc(nm ? nm->name : "", en, sizeof(en));
    jsonEsc(nm ? nm->region : "", er, sizeof(er));
    o += snprintf(buf + o, sizeof(buf) - o,
                  "{\"code\":\"%s\",\"name\":\"%s\",\"region\":\"%s\"}",
                  all[k], en, er);
  }
  snprintf(buf + o, sizeof(buf) - o, "}");
  Serial.println(buf);
}

static void worker(void* arg) {
  Serial.println("{\"ready\":true,\"device\":\"geo-serial-esp\"}");
  char line[128];
  size_t n = 0;
  for (;;) {
    int c = Serial.read();
    if (c < 0) { delay(2); continue; }
    if (c == '\n' || c == '\r') {
      if (n) {
        line[n] = 0;
        if (strcmp(line, "PING") == 0) {
          Serial.println("{\"pong\":true}");
        } else {
          char* sp = strchr(line, ' ');
          if (sp) answer(atof(line), atof(sp + 1));
          else Serial.println("{\"error\":\"expected: lat lon\"}");
        }
        n = 0;
      }
    } else if (n + 1 < sizeof(line)) {
      line[n++] = (char)c;
    }
  }
}

void setup() {
  Serial.begin(115200);
  initGeo();
  xTaskCreatePinnedToCore(worker, "geo", 96 * 1024, nullptr, 1, nullptr, 1);
}

void loop() { delay(1000); }
