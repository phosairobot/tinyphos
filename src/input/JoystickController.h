#pragma once
#include <Arduino.h>

enum class JoystickEvent : uint8_t { None, Up, Down, Left, Right, Press };

class JoystickController {
 public:
  void begin();
  JoystickEvent update(uint32_t now);
 private:
  struct Key { uint8_t pin; bool stableHigh=true,candidateHigh=true; uint32_t changedAt=0; };
  Key keys_[5]{};
};
