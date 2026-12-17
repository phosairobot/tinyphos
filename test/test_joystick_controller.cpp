#include "mocks/Arduino.h"
#include "../src/input/JoystickController.h"
#include <cassert>
#include <initializer_list>
#include <iostream>

uint32_t testNow=0;
uint8_t testPinValues[128]={};
uint32_t testToneFrequency=0;
uint8_t testTonePin=0;
uint32_t testToneCalls=0,testNoToneCalls=0;
TestSerial Serial;

int main() {
  for (uint8_t pin : {31,32,33,34,35}) testPinValues[pin]=HIGH;
  JoystickController joystick; joystick.begin();
  testPinValues[31]=LOW;
  assert(joystick.update(0)==JoystickEvent::None);
  assert(joystick.update(27)==JoystickEvent::None);
  assert(joystick.update(28)==JoystickEvent::Up);
  assert(joystick.update(29)==JoystickEvent::None);
  testPinValues[31]=HIGH; joystick.update(40); joystick.update(68);
  testPinValues[32]=LOW; joystick.update(70); assert(joystick.update(98)==JoystickEvent::Left);
  testPinValues[32]=HIGH; joystick.update(100); joystick.update(128);
  testPinValues[35]=LOW; joystick.update(130); assert(joystick.update(158)==JoystickEvent::Press);
  testPinValues[35]=HIGH; joystick.update(160); joystick.update(188);
  testPinValues[34]=LOW; joystick.update(190); assert(joystick.update(218)==JoystickEvent::Down);
  testPinValues[34]=HIGH; joystick.update(220); joystick.update(248);
  testPinValues[33]=LOW; joystick.update(250); assert(joystick.update(278)==JoystickEvent::Right);
  std::cout << "Joystick debounce tests passed\n";
}
