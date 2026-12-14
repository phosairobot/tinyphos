#pragma once
#include <stdint.h>

enum class EyeStyle : uint8_t { Classic, Robot, Cute, Count };
enum class EyeExpression : uint8_t {
  Neutral, Thinking, Focused, Satisfied, Happy, Concerned, Sleepy, Alert, Surprised
};

struct EyeConfig {
  EyeStyle style = EyeStyle::Classic;
  uint16_t color = 0x07FF;
  uint8_t eyeWidth = 104;
  uint8_t eyeHeight = 132;
  uint8_t eyeGap = 20;
  uint8_t pupilRadius = 20;
  uint8_t highlightRadius = 5;
  bool highlight = true;
};

struct Gaze { float x = 0.0f; float y = 0.0f; };
