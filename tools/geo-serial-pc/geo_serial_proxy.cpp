// geo_serial_proxy.cpp - serves the map page on 127.0.0.1:8766 and
// forwards /lookup queries over USB serial to the ESP32 running
// geo-serial-esp. The PC does NOT compute anything itself; it only
// relays the ESP's JSON response to the browser.
// Usage: geo_serial_proxy.exe [COM3]
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <mutex>
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <shellapi.h>
#pragma comment(lib, "ws2_32.lib")
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <fcntl.h>
#include <termios.h>
#define SOCKET int
#define INVALID_SOCKET (-1)
#define closesocket close
#endif
#include "page_serial.h"

// ---------------- serial ----------------
#ifdef _WIN32
static HANDLE g_ser = INVALID_HANDLE_VALUE;
static bool serialOpen(const char* port) {
  char path[64];
  snprintf(path, sizeof(path), "\\\\.\\%s", port);
  g_ser = CreateFileA(path, GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                      OPEN_EXISTING, 0, nullptr);
  if (g_ser == INVALID_HANDLE_VALUE) return false;
  DCB dcb = {};
  dcb.DCBlength = sizeof(dcb);
  GetCommState(g_ser, &dcb);
  dcb.BaudRate = 115200;
  dcb.ByteSize = 8;
  dcb.Parity = NOPARITY;
  dcb.StopBits = ONESTOPBIT;
  dcb.fDtrControl = DTR_CONTROL_ENABLE;
  dcb.fRtsControl = RTS_CONTROL_ENABLE;
  SetCommState(g_ser, &dcb);
  COMMTIMEOUTS to = {};
  to.ReadIntervalTimeout = 50;
  to.ReadTotalTimeoutConstant = 200;
  to.WriteTotalTimeoutConstant = 5000;
  SetCommTimeouts(g_ser, &to);
  PurgeComm(g_ser, PURGE_RXCLEAR | PURGE_TXCLEAR);
  return true;
}
static void serialPurge() { PurgeComm(g_ser, PURGE_RXCLEAR); }
static bool serialWrite(const std::string& s) {
  DWORD w = 0;
  return WriteFile(g_ser, s.data(), (DWORD)s.size(), &w, nullptr) && w == s.size();
}
static int serialRead(char* buf, int cap) {
  DWORD r = 0;
  if (!ReadFile(g_ser, buf, cap, &r, nullptr)) return -1;
  return (int)r;
}
#else
static int g_ser = -1;
static bool serialOpen(const char* path) {
  g_ser = open(path, O_RDWR | O_NOCTTY);
  if (g_ser < 0) return false;
  termios t = {};
  tcgetattr(g_ser, &t);
  cfsetispeed(&t, B115200);
  cfsetospeed(&t, B115200);
  t.c_cflag = CS8 | CREAD | CLOCAL;
  t.c_iflag = 0;
  t.c_oflag = 0;
  t.c_lflag = 0;
  t.c_cc[VMIN] = 0;
  t.c_cc[VTIME] = 2;
  tcsetattr(g_ser, TCSANOW, &t);
  tcflush(g_ser, TCIOFLUSH);
  return true;
}
static void serialPurge() { tcflush(g_ser, TCIFLUSH); }
static bool serialWrite(const std::string& s) {
  return write(g_ser, s.data(), s.size()) == (ssize_t)s.size();
}
static int serialRead(char* buf, int cap) { return (int)read(g_ser, buf, cap); }
#endif

static std::mutex g_mtx;
// Send "lat lon\n", return the ESP's JSON line (the one carrying "lat").
// Empty string on timeout.
static std::string serialQuery(const std::string& lat, const std::string& lon) {
  std::lock_guard<std::mutex> lk(g_mtx);
  serialPurge();
  if (!serialWrite(lat + " " + lon + "\n")) return "";
  std::string acc, line;
  char buf[512];
  for (int iter = 0; iter < 400; iter++) {  // ~ up to 20+ s of short reads
    int n = serialRead(buf, sizeof(buf));
    if (n < 0) return "";
    if (n == 0) continue;
    acc.append(buf, n);
    size_t pos;
    while ((pos = acc.find('\n')) != std::string::npos) {
      line = acc.substr(0, pos);
      acc.erase(0, pos + 1);
      if (line.rfind("{\"lat\"", 0) == 0) return line;
    }
  }
  return "";
}

// ---------------- http ----------------
static void sendAll(SOCKET s, const std::string& body) {
  size_t off = 0;
  while (off < body.size()) {
    int n = send(s, body.data() + off, (int)(body.size() - off), 0);
    if (n <= 0) break;
    off += n;
  }
}
static void respond(SOCKET s, int code, const char* ctype, const std::string& body) {
  char hdr[256];
  snprintf(hdr, sizeof(hdr),
           "HTTP/1.1 %d OK\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
           "Connection: close\r\n\r\n", code, ctype, body.size());
  sendAll(s, hdr);
  sendAll(s, body);
}
static std::string getParam(const std::string& req, const char* name) {
  std::string key = std::string(name) + "=";
  size_t p = req.find(key);
  if (p == std::string::npos) return "";
  p += key.size();
  size_t e = req.find_first_of(" &\r\n", p);
  return req.substr(p, e - p);
}
static void handleClient(SOCKET c) {
  char buf[4096];
  int n = recv(c, buf, sizeof(buf) - 1, 0);
  if (n <= 0) { closesocket(c); return; }
  buf[n] = 0;
  std::string req(buf, n);
  if (req.rfind("GET /lookup", 0) == 0) {
    std::string lat = getParam(req, "lat"), lon = getParam(req, "lon");
    if (lat.empty() || lon.empty()) {
      respond(c, 400, "application/json", "{\"error\":\"lat and lon required\"}");
    } else {
      std::string j = serialQuery(lat, lon);
      if (j.empty())
        respond(c, 502, "application/json", "{\"error\":\"ESP no response\"}");
      else
        respond(c, 200, "application/json", j);
    }
  } else if (req.rfind("GET / ", 0) == 0 || req.rfind("GET /HTTP", 0) == 0 ||
             req.rfind("GET /index", 0) == 0) {
    respond(c, 200, "text/html; charset=utf-8", PAGE_HTML);
  } else {
    respond(c, 404, "text/plain", "not found");
  }
  closesocket(c);
}

int main(int argc, char** argv) {
  const char* port =
#ifdef _WIN32
      argc > 1 ? argv[1] : "COM3";
#else
      argc > 1 ? argv[1] : "/dev/ttyACM0";
#endif
  if (!serialOpen(port)) {
    printf("cannot open serial port %s\n", port);
#ifdef _WIN32
    printf("press Enter to exit\n");
    getchar();
#endif
    return 1;
  }
  printf("serial %s open\n", port);
#ifdef _WIN32
  WSADATA wsa;
  WSAStartup(MAKEWORD(2, 2), &wsa);
#endif
  SOCKET ls = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, (const char*)&one, sizeof(one));
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons(8766);
  if (bind(ls, (sockaddr*)&addr, sizeof(addr)) != 0) {
    printf("bind failed (port 8766 in use?)\n");
    return 1;
  }
  listen(ls, 8);
  printf("open http://127.0.0.1:8766/ in a browser\n");
#ifdef _WIN32
  ShellExecuteA(nullptr, "open", "http://127.0.0.1:8766/", nullptr, nullptr, SW_SHOWNORMAL);
#endif
  for (;;) {
    SOCKET c = accept(ls, nullptr, nullptr);
    if (c == INVALID_SOCKET) continue;
    handleClient(c);
  }
  return 0;
}
