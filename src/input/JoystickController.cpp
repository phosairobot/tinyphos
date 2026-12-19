#include "JoystickController.h"
#include "AppConfig.h"

namespace {
constexpr uint8_t Pins[]={WIO_5S_UP,WIO_5S_DOWN,WIO_5S_LEFT,WIO_5S_RIGHT,WIO_5S_PRESS};
constexpr JoystickEvent Events[]={JoystickEvent::Up,JoystickEvent::Down,JoystickEvent::Left,
                                  JoystickEvent::Right,JoystickEvent::Press};
}

void JoystickController::begin() {
  for (uint8_t i=0;i<5;i++) {
    keys_[i].pin=Pins[i]; pinMode(Pins[i],INPUT_PULLUP);
    keys_[i].stableHigh=keys_[i].candidateHigh=digitalRead(Pins[i]);
  }
}

JoystickEvent JoystickController::update(uint32_t now) {
  for (uint8_t i=0;i<5;i++) {
    Key& key=keys_[i]; const bool raw=digitalRead(key.pin);
    if (raw!=key.candidateHigh) { key.candidateHigh=raw; key.changedAt=now; }
    if (raw!=key.stableHigh && now-key.changedAt>=AppConfig::ButtonDebounceMs) {
      key.stableHigh=raw;
      if (!raw) return Events[i];
    }
  }
  return JoystickEvent::None;
}
