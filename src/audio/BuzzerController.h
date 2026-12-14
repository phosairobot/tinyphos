#pragma once

#include <Arduino.h>
#include "SoundProfiles.h"

class BuzzerController {
 public:
  void begin(uint8_t pin);
  void update(uint32_t now);
  void playPattern(SoundPattern pattern, uint32_t now);
  void stop();
  void setMuted(bool muted);
  bool isMuted() const { return muted_; }
  bool isPlaying() const { return playing_; }

 private:
  void startCurrentStep(uint32_t now);

  uint8_t pin_ = 0;
  const SoundStep* steps_ = nullptr;
  uint8_t stepCount_ = 0;
  uint8_t stepIndex_ = 0;
  uint32_t stepStartedAt_ = 0;
  bool begun_ = false;
  bool muted_ = false;
  bool playing_ = false;
  bool toneActive_ = false;
};
