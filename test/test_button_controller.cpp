#include "../src/input/ButtonController.h"
#include <cassert>
#include <iostream>

uint32_t testNow = 0;
uint8_t testPinValues[128] = {};
uint32_t testToneFrequency = 0;
uint8_t testTonePin = 0;
uint32_t testToneCalls = 0;
uint32_t testNoToneCalls = 0;

int main() {
  testPinValues[1] = testPinValues[2] = testPinValues[3] = HIGH;
  ButtonController shortPress;
  shortPress.begin();
  ButtonEvent event{};
  testPinValues[3] = LOW;
  assert(!shortPress.update(0, event));
  assert(!shortPress.update(28, event));
  testPinValues[3] = HIGH;
  assert(!shortPress.update(40, event));
  assert(shortPress.update(68, event));
  assert(event.id == ButtonId::C && event.type == ButtonEventType::ShortPress);

  ButtonController longPress;
  testPinValues[3] = HIGH;
  longPress.begin();
  testPinValues[3] = LOW;
  assert(!longPress.update(100, event));
  assert(!longPress.update(128, event));
  assert(longPress.update(928, event));
  assert(event.id == ButtonId::C && event.type == ButtonEventType::LongPress);
  testPinValues[3] = HIGH;
  assert(!longPress.update(940, event));
  assert(!longPress.update(968, event)); // Long press never emits a short calibration event.

  std::cout << "Button C short/long press tests passed\n";
}
