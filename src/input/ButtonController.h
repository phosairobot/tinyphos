#pragma once
#include <Arduino.h>

enum class ButtonId : uint8_t { A, B, C };
enum class ButtonEventType : uint8_t { ShortPress, LongPress };
struct ButtonEvent { ButtonId id; ButtonEventType type; };

class ButtonController {
 public:
  void begin();
  bool update(uint32_t now, ButtonEvent& event);
 private:
  struct State { uint8_t pin; bool stableHigh=true, candidateHigh=true, longSent=false; uint32_t changedAt=0, pressedAt=0; };
  State states_[3]{};
};
