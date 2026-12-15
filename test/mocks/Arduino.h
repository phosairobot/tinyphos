#pragma once
#include <stddef.h>
#include <stdint.h>
#include <deque>
#include <string>
#define WIO_KEY_A 1
#define WIO_KEY_B 2
#define WIO_KEY_C 3
#define WIO_BUZZER 12
#define WIO_5S_UP 31
#define WIO_5S_DOWN 34
#define WIO_5S_LEFT 32
#define WIO_5S_RIGHT 33
#define WIO_5S_PRESS 35
#define OUTPUT 1
#define INPUT_PULLUP 2
#define LOW 0
#define HIGH 1

extern uint32_t testNow;
extern uint8_t testPinValues[128];
extern uint32_t testToneFrequency;
extern uint8_t testTonePin;
extern uint32_t testToneCalls;
extern uint32_t testNoToneCalls;
inline uint32_t millis() { return testNow; }
inline void pinMode(uint8_t, uint8_t) {}
inline void digitalWrite(uint8_t pin, uint8_t value) { if (pin < 128) testPinValues[pin] = value; }
inline int digitalRead(uint8_t pin) { return pin < 128 ? testPinValues[pin] : HIGH; }
template <typename T> inline T min(T a, T b) { return a < b ? a : b; }
template <typename T> inline T max(T a, T b) { return a > b ? a : b; }
template <typename T> inline T constrain(T value, T low, T high) {
  return value < low ? low : (value > high ? high : value);
}
inline long random(long minimum, long maximum) {
  if (maximum <= minimum) return minimum;
  static uint32_t seed = 0x13579BDFU;
  seed = seed * 1664525U + 1013904223U;
  return minimum + static_cast<long>(seed % static_cast<uint32_t>(maximum - minimum));
}
inline void tone(uint32_t pin, uint32_t frequency, uint32_t = 0) {
  testTonePin = static_cast<uint8_t>(pin); testToneFrequency = frequency; ++testToneCalls;
}
inline void noTone(uint32_t pin) { testTonePin = static_cast<uint8_t>(pin); testToneFrequency = 0; ++testNoToneCalls; }

class TestSerial {
 public:
  void begin(unsigned long) {}
  int available() const { return static_cast<int>(input.size()); }
  int read() { if (input.empty()) return -1; const int value=input.front(); input.pop_front(); return value; }
  explicit operator bool() const { return true; }
  int availableForWrite() const { return 512; }
  size_t write(const uint8_t* bytes,size_t size) { output.append(reinterpret_cast<const char*>(bytes),size); return size; }
  void feed(const char* line) { while (*line) input.push_back(static_cast<uint8_t>(*line++)); }
  void clearOutput() { output.clear(); }
  std::deque<uint8_t> input;
  std::string output;
};

extern TestSerial Serial;
