#include "SoundProfiles.h"

namespace {
const SoundStep kNoSound[] = {{0, 0}};
const SoundStep kWaitingUser[] = {{1200, 100}, {0, 100}, {1200, 100}};
const SoundStep kDone[] = {{800, 100}, {0, 50}, {1200, 150}};
const SoundStep kSuccess[] = {{800, 100}, {0, 40}, {1200, 100}, {0, 40}, {1600, 150}};
const SoundStep kError[] = {{1200, 150}, {0, 60}, {800, 150}, {0, 60}, {400, 200}};
const SoundStep kNotification[] = {{1400, 100}};

const SoundProfile kProfiles[] = {
  {SoundPattern::NONE, kNoSound, 0},
  {SoundPattern::NONE, kNoSound, 0},
  {SoundPattern::NONE, kNoSound, 0},
  {SoundPattern::NONE, kNoSound, 0},
  {SoundPattern::WAITING_USER, kWaitingUser, sizeof(kWaitingUser) / sizeof(kWaitingUser[0])},
  {SoundPattern::DONE, kDone, sizeof(kDone) / sizeof(kDone[0])},
  {SoundPattern::SUCCESS, kSuccess, sizeof(kSuccess) / sizeof(kSuccess[0])},
  {SoundPattern::ERROR, kError, sizeof(kError) / sizeof(kError[0])},
  {SoundPattern::NOTIFICATION, kNotification, sizeof(kNotification) / sizeof(kNotification[0])}
};
}

const SoundProfile& soundProfileForState(AgentState state) {
  const uint8_t index = static_cast<uint8_t>(state);
  if (index >= sizeof(kProfiles) / sizeof(kProfiles[0])) return kProfiles[0];
  return kProfiles[index];
}

const SoundProfile& soundProfileForPattern(SoundPattern pattern) {
  for (uint8_t i = 0; i < sizeof(kProfiles) / sizeof(kProfiles[0]); ++i) {
    if (kProfiles[i].pattern == pattern && pattern != SoundPattern::NONE) return kProfiles[i];
  }
  return kProfiles[0];
}
