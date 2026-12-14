#pragma once

#include <stdint.h>
#include "../agent/AgentStateMachine.h"

enum class SoundPattern : uint8_t {
  NONE,
  WAITING_USER,
  DONE,
  SUCCESS,
  ERROR,
  NOTIFICATION
};

struct SoundStep {
  uint16_t frequencyHz; // Zero denotes a silent pause.
  uint16_t durationMs;
};

struct SoundProfile {
  SoundPattern pattern;
  const SoundStep* steps;
  uint8_t stepCount;
};

const SoundProfile& soundProfileForState(AgentState state);
const SoundProfile& soundProfileForPattern(SoundPattern pattern);
