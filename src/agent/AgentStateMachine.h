#pragma once
#include <stdint.h>

enum class AgentState : uint8_t {
  OFFLINE,
  IDLE,
  THINKING,
  WORKING,
  WAITING_USER,
  DONE,
  SUCCESS,
  ERROR,
  NOTIFICATION
};

class AgentStateMachine {
 public:
  AgentStateMachine() = default;
  bool setState(AgentState state);
  AgentState getState() const { return state_; }
  // Reserved for future timed lifecycle transitions; states are stable in M2.2.
  void update() {}

  static const char* stateToString(AgentState state);
  static bool parseState(const char* text, AgentState& state);

 private:
  AgentState state_ = AgentState::OFFLINE;
};
