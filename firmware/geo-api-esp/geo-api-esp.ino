// geo_api.ino - ESP32-S3 reverse-geocoder API (standard set: 4 categories)
// Serves the map page itself and answers /lookup with all four JMA codes
// (quake, weather, river, volcano) computed on-device from the GEO1 v2 pack.
// First boot (or failed STA connect) opens AP "GEO-LOOKUP-SETUP" with a
// WiFi credential form stored in NVS. mDNS name: geolookup.local
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include "geo_impl.h"
#include "names4.h"
#include "page4.h"

WebServer server(80);
Preferences prefs;
bool staMode = false;

// Lookup runs in a dedicated 96KB-stack task: the tinfl workspace used
// by lookupAll does not fit in loopTask's 8KB stack (the web handler
// runs there), which crashed the device on the first lookup.
struct LookupReq {
  double lat, lon;
  char json[1200];
  SemaphoreHandle_t done;
};
static QueueHandle_t g_lookupQ = nullptr;
static void buildJson(double lat, double lon, char* out, size_t cap);
static void lookupTask(void* arg) {
  for (;;) {
    LookupReq* r = nullptr;
    if (xQueueReceive(g_lookupQ, &r, portMAX_DELAY) == pdTRUE) {
      buildJson(r->lat, r->lon, r->json, sizeof(r->json));
      xSemaphoreGive(r->done);
    }
  }
}

static void initGeo() {
  if (memcmp(B, "GEO1", 4) != 0) { Serial.println("bad GEO magic"); return; }
  N_ARCS = rd32(B + 4); N_FACES = rd32(B + 8); N_AB = rd32(B + 12);
  AB_IDX_OFF = rd32(B + 16); FACES_OFF = rd32(B + 20); GRID_OFF = rd32(B + 24);
  uint16_t nCodes = rd16(B + FACES_OFF);
  const uint8_t* p = B + FACES_OFF + 2;
  for (uint16_t i = 0; i < nCodes; i++) { uint8_t l = *p++; p += l; }
  fDictOff = 0; fIndexOff = (uint32_t)(p - (B + FACES_OFF));
  NF_BLK = (N_FACES + FACE_BLOCK - 1) / FACE_BLOCK;
  Serial.printf("geo ready: %u arcs, %u faces\n", N_ARCS, N_FACES);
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

static String jsonEsc(const char* s) {
  String o;
  for (const char* p = s; *p; p++) {
    if (*p == '"' || *p == '\\') { o += '\\'; o += *p; }
    else o += *p;
  }
  return o;
}

static void buildJson(double lat, double lon, char* out, size_t cap) {
  int32_t px = (int32_t)((float)lon * 100000.0f);
  int32_t py = (int32_t)((float)lat * 100000.0f);
  char all[4][16] = {};
  uint32_t t0 = micros();
  int32_t r = lookupAll(px, py, all);
  uint32_t us = micros() - t0;
  static const char* KEYS[4] = {"quake", "weather", "river", "volcano"};
  int o = snprintf(out, cap, "{\"lat\":%.5f,\"lon\":%.5f,\"us\":%u",
                   lat, lon, (unsigned)us);
  for (int k = 0; k < 4; k++) {
    o += snprintf(out + o, cap - o, ",\"%s\":", KEYS[k]);
    if (r < 0 || !all[k][0]) { o += snprintf(out + o, cap - o, "null"); continue; }
    const GeoName* nm = nameFor(k, all[k]);
    char en[96], er[128];
    // names contain no quotes/backslashes in the JMA DBFs; copy raw
    snprintf(en, sizeof(en), "%s", nm ? nm->name : "");
    snprintf(er, sizeof(er), "%s", nm ? nm->region : "");
    o += snprintf(out + o, cap - o,
                  "{\"code\":\"%s\",\"name\":\"%s\",\"region\":\"%s\"}",
                  all[k], en, er);
  }
  snprintf(out + o, cap - o, "}");
}

static void handleLookup() {
  if (!server.hasArg("lat") || !server.hasArg("lon")) {
    server.send(400, "application/json", "{\"error\":\"lat and lon required\"}");
    return;
  }
  LookupReq req;
  req.lat = server.arg("lat").toDouble();
  req.lon = server.arg("lon").toDouble();
  req.done = xSemaphoreCreateBinary();
  req.json[0] = 0;
  LookupReq* rp = &req;
  xQueueSend(g_lookupQ, &rp, portMAX_DELAY);
  if (xSemaphoreTake(req.done, pdMS_TO_TICKS(15000)) == pdTRUE) {
    server.send(200, "application/json", req.json);
  } else {
    server.send(504, "application/json", "{\"error\":\"lookup timeout\"}");
  }
  vSemaphoreDelete(req.done);
}

static const char SETUP_HTML[] =
  "<!DOCTYPE html><html lang=\"ja\"><head><meta charset=\"utf-8\">"
  "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
  "<title>WiFi setup</title></head><body>"
  "<h2>逆ジオコーダ ESP - WiFi 設定</h2>"
  "<form method=\"GET\" action=\"/save\">"
  "SSID <input name=\"ssid\" required><br><br>"
  "Password <input name=\"pass\" type=\"password\"><br><br>"
  "<button type=\"submit\">保存して再起動</button></form>"
  "</body></html>";

static void startPortal() {
  WiFi.mode(WIFI_AP);
  WiFi.softAP("GEO-LOOKUP-SETUP");
  Serial.printf("setup AP: http://%s/\n", WiFi.softAPIP().toString().c_str());
  server.on("/", []() { server.send(200, "text/html", SETUP_HTML); });
  server.on("/save", []() {
    prefs.begin("geo", false);
    prefs.putString("ssid", server.arg("ssid"));
    prefs.putString("pass", server.arg("pass"));
    prefs.end();
    server.send(200, "text/html", "saved, restarting...");
    delay(500);
    ESP.restart();
  });
  server.begin();
}

void setup() {
  Serial.begin(115200);
  delay(300);
  initGeo();
  Serial.printf("heap after geo init: %u\n", ESP.getFreeHeap());
  prefs.begin("geo", true);
  String ssid = prefs.getString("ssid", "");
  String pass = prefs.getString("pass", "");
  prefs.end();
  if (ssid.length()) {
    WiFi.mode(WIFI_STA);
    WiFi.begin(ssid.c_str(), pass.c_str());
    for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  }
  if (WiFi.status() == WL_CONNECTED) {
    staMode = true;
    g_lookupQ = xQueueCreate(2, sizeof(LookupReq*));
    xTaskCreatePinnedToCore(lookupTask, "geo", 48 * 1024, nullptr, 1, nullptr, 1);
    Serial.printf("heap after wifi+task: %u\n", ESP.getFreeHeap());
    Serial.printf("STA: http://%s/  (mDNS: geolookup.local)\n",
                  WiFi.localIP().toString().c_str());
    MDNS.begin("geolookup");
    MDNS.addService("http", "tcp", 80);
    server.on("/", []() { server.send_P(200, "text/html", PAGE_HTML); });
    server.on("/lookup", handleLookup);
    server.on("/wifireset", []() {
      prefs.begin("geo", false); prefs.clear(); prefs.end();
      server.send(200, "text/plain", "wifi cleared, restarting into setup AP");
      delay(500);
      ESP.restart();
    });
    server.begin();
  } else {
    startPortal();
  }
}

void loop() { server.handleClient(); }
