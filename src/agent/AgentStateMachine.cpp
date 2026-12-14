#include "AgentStateMachine.h"
#include <string.h>

bool AgentStateMachine::setState(AgentState state) {
  if (strcmp(stateToString(state), "UNKNOWN") == 0) return false;
  if (state_ == state) return false;
  state_ = state;
  return true;
}

const char* AgentStateMachine::stateToString(AgentState state) {
  switch (state) {
    case AgentState::OFFLINE: return "OFFLINE";
    case AgentState::IDLE: return "IDLE";
    case AgentState::THINKING: return "THINKING";
    case AgentState::WORKING: return "WORKING";
    case AgentState::WAITING_USER: return "WAITING_USER";
    case AgentState::DONE: return "DONE";
    case AgentState::SUCCESS: return "SUCCESS";
    case AgentState::ERROR: return "ERROR";
    case AgentState::NOTIFICATION: return "NOTIFICATION";
    default: return "UNKNOWN";
  }
}

bool AgentStateMachine::parseState(const char* text, AgentState& state) {
  if (!text) return false;
  for (uint8_t raw = static_cast<uint8_t>(AgentState::OFFLINE);
       raw <= static_cast<uint8_t>(AgentState::NOTIFICATION); ++raw) {
    const AgentState candidate = static_cast<AgentState>(raw);
    if (strcmp(text, stateToString(candidate)) == 0) {
      state = candidate;
      return true;
    }
  }
  return false;
}
