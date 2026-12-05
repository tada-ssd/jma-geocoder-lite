// geo_server.cpp - PC reverse-geocoder using the ESP32 implementation.
// The lookup core is bench/impl.cpp, included unmodified: same GEO1
// packed data (geo_data.h, v2), same point-in-polygon code that runs
// on the StampS3. This file only adds a tiny HTTP server around it:
//   GET /                       -> map page (Leaflet + GSI tiles)
//   GET /lookup?lat=..&lon=..   -> {"code","name","region","us"} | {"code":null}
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <string>

#ifdef _WIN32
  #include <winsock2.h>
  #include <ws2tcpip.h>
  #include <windows.h>
  #pragma comment(lib, "ws2_32.lib")
  using sock_t = SOCKET;
  static const sock_t BAD_SOCK = INVALID_SOCKET;
  static void sockClose(sock_t s) { closesocket(s); }
#else
  #include <sys/socket.h>
  #include <netinet/in.h>
  #include <arpa/inet.h>
  #include <unistd.h>
  using sock_t = int;
  static const sock_t BAD_SOCK = -1;
  static void sockClose(sock_t s) { close(s); }
#endif

#include "Arduino.h"   // host shim (Serial stub, micros)
SerialStub Serial;     // defined here, as in bench/host/main.cpp
#include "impl.cpp"    // ESP32 geocoder implementation, unmodified
#include "names.h"
#include "page.h"

static const GeoName* findName(const char* code) {
  int lo = 0, hi = GEO_NAMES_N - 1;
  while (lo <= hi) {
    int mid = (lo + hi) / 2;
    int c = strcmp(code, GEO_NAMES[mid].code);
    if (c == 0) return &GEO_NAMES[mid];
    if (c < 0) hi = mid - 1; else lo = mid + 1;
  }
  return nullptr;
}

static std::string jsonEsc(const char* s) {
  std::string out;
  for (const unsigned char* p = (const unsigned char*)s; *p; p++) {
    if (*p == '"' || *p == '\\') { out += '\\'; out += (char)*p; }
    else if (*p < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", *p); out += b; }
    else out += (char)*p;
  }
  return out;
}

static bool queryParam(const char* q, const char* key, double* out) {
  size_t klen = strlen(key);
  for (const char* p = q; *p; p++) {
    if ((p == q || p[-1] == '&' || p[-1] == '?') &&
        strncmp(p, key, klen) == 0 && p[klen] == '=') {
      *out = strtod(p + klen + 1, nullptr);
      return true;
    }
  }
  return false;
}

static void sendAll(sock_t s, const char* data, size_t len) {
  while (len > 0) {
    int n = (int)send(s, data, (int)len, 0);
    if (n <= 0) return;
    data += n; len -= n;
  }
}

static void respond(sock_t s, const char* ctype, const std::string& body) {
  char hdr[256];
  int hlen = snprintf(hdr, sizeof hdr,
      "HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
      "Connection: close\r\n\r\n", ctype, body.size());
  sendAll(s, hdr, hlen);
  sendAll(s, body.data(), body.size());
}

static void handleClient(sock_t c) {
  char buf[8192];
  int n = (int)recv(c, buf, sizeof buf - 1, 0);
  if (n <= 0) return;
  buf[n] = 0;
  if (strncmp(buf, "GET ", 4) != 0) return;
  char* path = buf + 4;
  char* sp = strchr(path, ' ');
  if (sp) *sp = 0;
  if (strcmp(path, "/") == 0 || strcmp(path, "/index.html") == 0) {
    respond(c, "text/html; charset=utf-8", std::string(PAGE_HTML));
    return;
  }
  if (strncmp(path, "/lookup", 7) == 0) {
    double lat, lon;
    if (queryParam(path, "lat", &lat) && queryParam(path, "lon", &lon)) {
      // same float quantization as the ESP bench
      float flon = (float)lon, flat = (float)lat;
      int32_t px = (int32_t)(flon * 100000.0f);
      int32_t py = (int32_t)(flat * 100000.0f);
      char code[16] = {0};
      uint32_t t0 = micros();
      lookup(px, py, code, sizeof code);
      uint32_t us = micros() - t0;
      std::string body;
      if (code[0]) {
        const GeoName* g = findName(code);
        body = "{\"code\":\"" + std::string(code) + "\",\"name\":\"" +
               jsonEsc(g ? g->name : "") + "\",\"region\":\"" +
               jsonEsc(g ? g->region : "") + "\",\"us\":" +
               std::to_string(us) + "}";
      } else {
        body = "{\"code\":null,\"us\":" + std::to_string(us) + "}";
      }
      respond(c, "application/json; charset=utf-8", body);
      return;
    }
  }
  const char* nf = "not found";
  char hdr[160];
  int hlen = snprintf(hdr, sizeof hdr,
      "HTTP/1.1 404 Not Found\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n",
      strlen(nf));
  sendAll(c, hdr, hlen);
  sendAll(c, nf, strlen(nf));
}

static bool initGeo() {
  // same header init as runBenchImpl() in impl.cpp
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
  int port = argc > 1 ? atoi(argv[1]) : 8766;
  if (!initGeo()) { printf("bad GEO data\n"); return 1; }
#ifdef _WIN32
  WSADATA wsa;
  if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) { printf("WSAStartup failed\n"); return 1; }
#endif
  sock_t ls = socket(AF_INET, SOCK_STREAM, 0);
  if (ls == BAD_SOCK) { printf("socket failed\n"); return 1; }
  int one = 1;
  setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, (const char*)&one, sizeof one);
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons((uint16_t)port);
  if (bind(ls, (sockaddr*)&addr, sizeof addr) != 0) {
    printf("bind failed (port %d in use?)\n", port);
    return 1;
  }
  listen(ls, 8);
  printf("geo-lookup (ESP32 impl, packed v2) at http://127.0.0.1:%d/\n", port);
  printf("close this window to stop.\n");
  fflush(stdout);
#ifdef _WIN32
  {
    char url[64];
    snprintf(url, sizeof url, "http://127.0.0.1:%d/", port);
    ShellExecuteA(nullptr, "open", url, nullptr, nullptr, SW_SHOWNORMAL);
  }
#endif
  for (;;) {
    sock_t c = accept(ls, nullptr, nullptr);
    if (c == BAD_SOCK) continue;
    handleClient(c);
    sockClose(c);
  }
  return 0;
}
