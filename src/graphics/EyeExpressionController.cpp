#include "EyeExpressionController.h"
#include <math.h>

namespace {
constexpr uint32_t ExpressionTransitionMs = 170;
constexpr uint32_t DonePulseMs = 1050;
constexpr uint32_t SurprisePulseMs = 650;
constexpr uint32_t ThinkingGlanceMs = 900;
ExpressionPose makePose(float openness, float width, float gazeX = 0.0f,
                        float gazeY = 0.0f, float tilt = 0.0f, float smile = 0.0f) {
  ExpressionPose result = {openness, width, gazeX, gazeY, tilt, smile};
  return result;
}

float ease(float value) {
  value = value < 0.0f ? 0.0f : (value > 1.0f ? 1.0f : value);
  return value * value * (3.0f - 2.0f * value);
}

bool differs(const ExpressionPose& a, const ExpressionPose& b) {
  return fabsf(a.openness - b.openness) > 0.0005f ||
         fabsf(a.widthScale - b.widthScale) > 0.0005f ||
         fabsf(a.gazeX - b.gazeX) > 0.0005f ||
         fabsf(a.gazeY - b.gazeY) > 0.0005f ||
         fabsf(a.concernTilt - b.concernTilt) > 0.0005f ||
         fabsf(a.smile - b.smile) > 0.0005f;
}
}

void EyeExpressionController::begin(uint32_t now) {
  lastUpdate_ = now;
  expressionStarted_ = now;
  nextThinkingGlance_ = now + 2200;
  thinkingGlanceActive_ = false;
}

bool EyeExpressionController::setExpression(EyeExpression expression, uint32_t now) {
  if (expression_ == expression) return false;
  expression_ = expression;
  expressionStarted_ = now;
  if (expression == EyeExpression::Thinking) {
    nextThinkingGlance_ = now + 1200;
    thinkingGlanceActive_ = false;
  } else {
    thinkingGlanceActive_ = false;
  }
  return true;
}

ExpressionPose EyeExpressionController::targetPose(uint32_t now) {
  ExpressionPose target = makePose(1.0f, 1.0f);
  switch (expression_) {
    case EyeExpression::Thinking:
      target = makePose(0.94f, 1.0f);
      if (!thinkingGlanceActive_ && static_cast<int32_t>(now - nextThinkingGlance_) >= 0) {
        thinkingGlanceActive_ = true;
        glanceStarted_ = now;
      }
      if (thinkingGlanceActive_) {
        const uint32_t age = now - glanceStarted_;
        if (age >= ThinkingGlanceMs) {
          thinkingGlanceActive_ = false;
          nextThinkingGlance_ = now + 2600 + ((now * 17U) % 1500U);
        } else {
          const float in = ease(static_cast<float>(age) / 180.0f);
          const float out = ease(static_cast<float>(ThinkingGlanceMs - age) / 280.0f);
          const float amount = in < out ? in : out;
          target.gazeY = -0.42f * amount;
          target.gazeX = 0.16f * amount;
        }
      }
      break;
    case EyeExpression::Focused:
      target = makePose(0.82f, 0.98f, 0.0f, 0.18f);
      break;
    case EyeExpression::Satisfied: {
      const uint32_t age = now - expressionStarted_;
      target = age < DonePulseMs ? makePose(1.0f, 0.96f, 0.0f, 0.0f, 0.0f, 0.72f)
                                 : makePose(1.0f, 1.0f);
      break;
    }
    case EyeExpression::Happy:
      target = makePose(1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 1.0f);
      break;
    case EyeExpression::Concerned:
      target = makePose(0.86f, 0.98f, 0.0f, 0.0f, 1.0f);
      break;
    case EyeExpression::Sleepy:
      target = makePose(0.16f, 1.0f);
      break;
    case EyeExpression::Alert:
      target = makePose(1.08f, 1.02f);
      break;
    case EyeExpression::Surprised: {
      const uint32_t age = now - expressionStarted_;
      if (age < SurprisePulseMs) {
        const float amount = age < 140 ? ease(static_cast<float>(age) / 140.0f)
                                      : 1.0f - ease(static_cast<float>(age - 140) /
                                                    static_cast<float>(SurprisePulseMs - 140));
        target = makePose(1.0f + 0.30f * amount, 1.0f + 0.03f * amount);
      }
      break;
    }
    case EyeExpression::Neutral:
    default:
      break;
  }
  return target;
}

bool EyeExpressionController::update(uint32_t now) {
  const uint32_t elapsed = now - lastUpdate_;
  lastUpdate_ = now;
  if (elapsed == 0) return false;
  const ExpressionPose target = targetPose(now);
  const float alpha = 1.0f - expf(-static_cast<float>(elapsed) /
                                 static_cast<float>(ExpressionTransitionMs));
  ExpressionPose next = current_;
  next.openness += (target.openness - current_.openness) * alpha;
  next.widthScale += (target.widthScale - current_.widthScale) * alpha;
  next.gazeX += (target.gazeX - current_.gazeX) * alpha;
  next.gazeY += (target.gazeY - current_.gazeY) * alpha;
  next.concernTilt += (target.concernTilt - current_.concernTilt) * alpha;
  next.smile += (target.smile - current_.smile) * alpha;
  if (!differs(current_, next)) return false;
  current_ = next;
  return true;
}
