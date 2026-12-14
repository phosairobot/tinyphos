#include "ButtonController.h"
#include "AppConfig.h"
void ButtonController::begin() {
  const uint8_t pins[]={AppConfig::ButtonA,AppConfig::ButtonB,AppConfig::ButtonC};
  for (uint8_t i=0;i<3;i++) { states_[i].pin=pins[i]; pinMode(pins[i],INPUT_PULLUP); states_[i].stableHigh=states_[i].candidateHigh=digitalRead(pins[i]); }
}
bool ButtonController::update(uint32_t now, ButtonEvent& event) {
  for (uint8_t i=0;i<3;i++) {
    State& s=states_[i]; const bool raw=digitalRead(s.pin);
    if (raw!=s.candidateHigh) { s.candidateHigh=raw; s.changedAt=now; }
    if (raw!=s.stableHigh && now-s.changedAt>=AppConfig::ButtonDebounceMs) {
      s.stableHigh=raw;
      if (!raw) { s.pressedAt=now; s.longSent=false; }
      else if (!s.longSent) { event={static_cast<ButtonId>(i),ButtonEventType::ShortPress}; return true; }
    }
    if (!s.stableHigh && !s.longSent && now-s.pressedAt>=AppConfig::ButtonLongPressMs) {
      s.longSent=true; event={static_cast<ButtonId>(i),ButtonEventType::LongPress}; return true;
    }
  }
  return false;
}
