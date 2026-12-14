#pragma once

#include <stdint.h>
#include "../../include/EyeTypes.h"

struct ExpressionPose {
  float openness;
  float widthScale;
  float gazeX;
  float gazeY;
  float concernTilt;
  float smile;
};

class EyeExpressionController {
 public:
  void begin(uint32_t now);
  bool setExpression(EyeExpression expression, uint32_t now);
  bool update(uint32_t now);
  EyeExpression expression() const { return expression_; }
  const ExpressionPose& pose() const { return current_; }

 private:
  EyeExpression expression_ = EyeExpression::Neutral;
  ExpressionPose current_{1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f};
  uint32_t lastUpdate_ = 0;
  uint32_t expressionStarted_ = 0;
  uint32_t nextThinkingGlance_ = 0;
  uint32_t glanceStarted_ = 0;
  bool thinkingGlanceActive_ = false;

  ExpressionPose targetPose(uint32_t now);
};
