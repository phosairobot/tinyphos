#include "../../include/AgentVisualProfiles.h"

namespace {
const AgentVisualProfile Profiles[] = {
  {0x737B86, AgentExpressionProfile::Sleepy, AgentAnimationProfile::Static, AgentSoundProfile::None, 4500, 7500}, // OFFLINE
  {0x30CCE9, AgentExpressionProfile::Neutral, AgentAnimationProfile::Static, AgentSoundProfile::None, 3000, 6000}, // IDLE
  {0xAD80F5, AgentExpressionProfile::Thinking, AgentAnimationProfile::Thinking, AgentSoundProfile::None, 3600, 7000}, // THINKING
  {0x4089FA, AgentExpressionProfile::Focused, AgentAnimationProfile::Working, AgentSoundProfile::None, 2800, 5200}, // WORKING
  {0xF3C64E, AgentExpressionProfile::Alert, AgentAnimationProfile::Attention, AgentSoundProfile::Waiting, 1800, 3200}, // WAITING_USER
  {0x43DC83, AgentExpressionProfile::Satisfied, AgentAnimationProfile::Success, AgentSoundProfile::Done, 2200, 4200}, // DONE
  {0x43DC83, AgentExpressionProfile::Happy, AgentAnimationProfile::Success, AgentSoundProfile::Success, 2200, 4200}, // SUCCESS
  {0xF04B55, AgentExpressionProfile::Concerned, AgentAnimationProfile::Error, AgentSoundProfile::Error, 2000, 3600}, // ERROR
  {0xF08C38, AgentExpressionProfile::Surprised, AgentAnimationProfile::Notification, AgentSoundProfile::Notification, 1600, 2800} // NOTIFICATION
};
}

const AgentVisualProfile& agentVisualProfile(AgentState state) {
  const uint8_t index = static_cast<uint8_t>(state);
  if (index >= sizeof(Profiles) / sizeof(Profiles[0])) return Profiles[static_cast<uint8_t>(AgentState::OFFLINE)];
  return Profiles[index];
}

EyeExpression toEyeExpression(AgentExpressionProfile expression) {
  switch (expression) {
    case AgentExpressionProfile::Thinking: return EyeExpression::Thinking;
    case AgentExpressionProfile::Focused: return EyeExpression::Focused;
    case AgentExpressionProfile::Satisfied: return EyeExpression::Satisfied;
    case AgentExpressionProfile::Alert: return EyeExpression::Alert;
    case AgentExpressionProfile::Happy: return EyeExpression::Happy;
    case AgentExpressionProfile::Sleepy: return EyeExpression::Sleepy;
    case AgentExpressionProfile::Concerned: return EyeExpression::Concerned;
    case AgentExpressionProfile::Surprised: return EyeExpression::Surprised;
    case AgentExpressionProfile::Neutral:
    default: return EyeExpression::Neutral;
  }
}

bool shouldApplyAgentVisualProfile(bool stateChanged,bool remoteProfileActive) {
  return stateChanged || !remoteProfileActive;
}
