#pragma once
#include <stdint.h>
#include "EyeTypes.h"
#include "../src/agent/AgentStateMachine.h"

enum class AgentExpressionProfile : uint8_t {
  Neutral, Thinking, Focused, Satisfied, Alert, Happy, Sleepy, Concerned, Surprised
};
enum class AgentAnimationProfile : uint8_t { Static, Thinking, Working, Attention, Success, Error, Notification };
enum class AgentSoundProfile : uint8_t { None, Start, Waiting, Done, Success, Error, Notification };

struct AgentVisualProfile {
  uint32_t orbitRgb888;
  AgentExpressionProfile futureExpression;
  AgentAnimationProfile futureAnimation;
  AgentSoundProfile futureSound;
  uint16_t blinkMinMs;
  uint16_t blinkMaxMs;

  uint16_t orbitColor565() const {
    const uint8_t r = static_cast<uint8_t>(orbitRgb888 >> 16);
    const uint8_t g = static_cast<uint8_t>(orbitRgb888 >> 8);
    const uint8_t b = static_cast<uint8_t>(orbitRgb888);
    return static_cast<uint16_t>(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
  }
};

const AgentVisualProfile& agentVisualProfile(AgentState state);
EyeExpression toEyeExpression(AgentExpressionProfile expression);
bool shouldApplyAgentVisualProfile(bool stateChanged,bool remoteProfileActive);
