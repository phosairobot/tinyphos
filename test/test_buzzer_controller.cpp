#include "../src/audio/BuzzerController.h"
#include "../src/audio/SoundProfiles.h"
#include "../src/agent/AgentStateMachine.h"
#include <cassert>
#include <iostream>

uint32_t testNow = 0;
uint8_t testPinValues[128] = {};
uint32_t testToneFrequency = 0;
uint8_t testTonePin = 0;
uint32_t testToneCalls = 0;
uint32_t testNoToneCalls = 0;

static void checkPattern(SoundPattern pattern, const uint16_t* expectedHz,
                         const uint16_t* expectedMs, uint8_t count, uint32_t& now) {
  BuzzerController buzzer;
  buzzer.begin(12);
  buzzer.playPattern(pattern, now);
  const SoundProfile& profile = soundProfileForPattern(pattern);
  assert(profile.stepCount == count);
  for (uint8_t i = 0; i < count; ++i) {
    assert(profile.steps[i].frequencyHz == expectedHz[i]);
    assert(profile.steps[i].durationMs == expectedMs[i]);
    assert(testToneFrequency == expectedHz[i]);
    now += expectedMs[i];
    buzzer.update(now);
    if (i + 1 < count) assert(testToneFrequency == expectedHz[i + 1]);
  }
  assert(!buzzer.isPlaying() && testToneFrequency == 0);
}

int main() {
  assert(soundProfileForState(AgentState::OFFLINE).pattern == SoundPattern::NONE);
  assert(soundProfileForState(AgentState::IDLE).pattern == SoundPattern::NONE);
  assert(soundProfileForState(AgentState::THINKING).pattern == SoundPattern::NONE);
  assert(soundProfileForState(AgentState::WORKING).pattern == SoundPattern::NONE);
  assert(soundProfileForState(AgentState::WAITING_USER).pattern == SoundPattern::WAITING_USER);
  assert(soundProfileForState(AgentState::DONE).pattern == SoundPattern::DONE);
  assert(soundProfileForState(AgentState::SUCCESS).pattern == SoundPattern::SUCCESS);
  assert(soundProfileForState(AgentState::ERROR).pattern == SoundPattern::ERROR);
  assert(soundProfileForState(AgentState::NOTIFICATION).pattern == SoundPattern::NOTIFICATION);

  uint32_t patternNow = 0;
  const uint16_t waitingHz[] = {1200, 0, 1200}, waitingMs[] = {100, 100, 100};
  const uint16_t doneHz[] = {800, 0, 1200}, doneMs[] = {100, 50, 150};
  const uint16_t successHz[] = {800, 0, 1200, 0, 1600}, successMs[] = {100, 40, 100, 40, 150};
  const uint16_t errorHz[] = {1200, 0, 800, 0, 400}, errorMs[] = {150, 60, 150, 60, 200};
  const uint16_t notifyHz[] = {1400}, notifyMs[] = {100};
  checkPattern(SoundPattern::WAITING_USER, waitingHz, waitingMs, 3, patternNow);
  checkPattern(SoundPattern::DONE, doneHz, doneMs, 3, patternNow);
  checkPattern(SoundPattern::SUCCESS, successHz, successMs, 5, patternNow);
  checkPattern(SoundPattern::ERROR, errorHz, errorMs, 5, patternNow);
  checkPattern(SoundPattern::NOTIFICATION, notifyHz, notifyMs, 1, patternNow);

  BuzzerController buzzer;
  buzzer.begin(12);
  assert(testPinValues[12] == LOW);
  buzzer.playPattern(SoundPattern::WAITING_USER, 0);
  assert(buzzer.isPlaying() && testToneFrequency == 1200 && testTonePin == 12);
  buzzer.update(99);
  assert(testToneFrequency == 1200);
  buzzer.update(100);
  assert(testToneFrequency == 0 && buzzer.isPlaying());
  buzzer.update(199);
  assert(testToneFrequency == 0);
  buzzer.update(200);
  assert(testToneFrequency == 1200);
  buzzer.update(300);
  assert(!buzzer.isPlaying() && testToneFrequency == 0);

  buzzer.playPattern(SoundPattern::SUCCESS, 400);
  assert(testToneFrequency == 800);
  buzzer.update(450);
  buzzer.playPattern(SoundPattern::ERROR, 450); // New state interrupts old pattern.
  assert(buzzer.isPlaying() && testToneFrequency == 1200);
  buzzer.setMuted(true);
  assert(buzzer.isMuted() && !buzzer.isPlaying() && testToneFrequency == 0);
  buzzer.playPattern(SoundPattern::NOTIFICATION, 500);
  assert(!buzzer.isPlaying());
  buzzer.setMuted(false);
  assert(!buzzer.isPlaying()); // Unmute does not replay a prior state.

  AgentStateMachine states;
  assert(states.setState(AgentState::WAITING_USER));
  const uint32_t tonesBeforeTransition = testToneCalls;
  buzzer.playPattern(soundProfileForState(states.getState()).pattern, 700);
  assert(testToneCalls == tonesBeforeTransition + 1);
  assert(!states.setState(AgentState::WAITING_USER)); // Duplicate state has no new transition.
  if (states.setState(AgentState::WAITING_USER))
    buzzer.playPattern(soundProfileForState(states.getState()).pattern, 701);
  assert(testToneCalls == tonesBeforeTransition + 1);
  buzzer.update(1000); // Controller progresses only when the cooperative loop calls update.

  std::cout << "Buzzer profiles and non-blocking scheduler tests passed\n";
}
