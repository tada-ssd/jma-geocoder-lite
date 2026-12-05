#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <chrono>
template <typename T> static inline T min(T a, T b) { return a < b ? a : b; }
template <typename T> static inline T max(T a, T b) { return a > b ? a : b; }
static inline uint32_t micros() {
  using namespace std::chrono;
  static auto t0 = steady_clock::now();
  return (uint32_t)duration_cast<microseconds>(steady_clock::now() - t0).count();
}
static inline void delay(uint32_t) {}
struct SerialStub {
  void begin(int) {}
  void println(const char* s) { printf("%s\n", s); }
  template <typename... A> void printf(const char* fmt, A... a) { ::printf(fmt, a...); }
};
extern SerialStub Serial;
static inline void vTaskDelete(void*) {}
template <typename F> static inline void xTaskCreatePinnedToCore(F f, const char*, int, void*, int, void*, int) { f(nullptr); }
