#include "BuzzerController.h"

void BuzzerController::begin(uint8_t pin) {
  pin_ = pin;
  pinMode(pin_, OUTPUT);
  digitalWrite(pin_, LOW);
  begun_ = true;
}

void BuzzerController::playPattern(SoundPattern pattern, uint32_t now) {
  stop();
  if (!begun_ || muted_ || pattern == SoundPattern::NONE) return;

  const SoundProfile& profile = soundProfileForPattern(pattern);
  if (!profile.steps || profile.stepCount == 0) return;
  steps_ = profile.steps;
  stepCount_ = profile.stepCount;
  stepIndex_ = 0;
  playing_ = true;
  startCurrentStep(now);
}

void BuzzerController::update(uint32_t now) {
  if (!playing_) return;

  // A bounded pattern has at most five segments; catch up after any brief
  // scheduling delay without blocking the application loop.
  uint8_t advanced = 0;
  while (playing_ && now - stepStartedAt_ >= steps_[stepIndex_].durationMs && advanced < stepCount_) {
    stepStartedAt_ += steps_[stepIndex_].durationMs;
    ++stepIndex_;
    ++advanced;
    if (stepIndex_ >= stepCount_) {
      stop();
      return;
    }
    startCurrentStep(stepStartedAt_);
  }
}

void BuzzerController::startCurrentStep(uint32_t now) {
  stepStartedAt_ = now;
  const uint16_t frequency = steps_[stepIndex_].frequencyHz;
  if (frequency == 0) {
    if (toneActive_) noTone(pin_);
    toneActive_ = false;
  } else {
    tone(pin_, frequency);
    toneActive_ = true;
  }
}

void BuzzerController::stop() {
  if (begun_ && toneActive_) noTone(pin_);
  toneActive_ = false;
  steps_ = nullptr;
  stepCount_ = 0;
  stepIndex_ = 0;
  playing_ = false;
}

void BuzzerController::setMuted(bool muted) {
  if (muted_ == muted) return;
  muted_ = muted;
  if (muted_) stop();
}
