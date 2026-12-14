#pragma once
#include <Arduino.h>
#include <stdint.h>

#define TFT_BLACK 0x0000
#define TFT_WHITE 0xFFFF

class TFT_eSPI {
 public:
  void fillScreen(uint16_t) { ++fullScreenFills; }
  void fillRect(int32_t, int32_t, int32_t, int32_t, uint32_t) { ++rectFills; }
  void fillEllipse(int32_t, int32_t, int32_t, int32_t, uint32_t) { ++ellipseFills; }
  void fillRoundRect(int32_t, int32_t, int32_t, int32_t, int32_t, uint32_t) { ++roundRectFills; }
  void fillCircle(int32_t, int32_t, int32_t, uint32_t) { ++circleFills; }
  void drawLine(int32_t, int32_t, int32_t, int32_t, uint32_t) { ++lines; }
  void fillTriangle(int32_t,int32_t,int32_t,int32_t,int32_t,int32_t,uint32_t) { ++triangles; }
  uint32_t fullScreenFills=0,rectFills=0,ellipseFills=0,roundRectFills=0,circleFills=0,lines=0,triangles=0,spritePushes=0;
};

class TFT_eSprite : public TFT_eSPI {
 public:
  explicit TFT_eSprite(TFT_eSPI* parent) : parent_(parent) {}
  void* setColorDepth(int8_t) { return this; }
  void* createSprite(int16_t,int16_t,uint8_t=1) { return this; }
  void deleteSprite() {}
  void fillSprite(uint32_t) { ++spriteClears; }
  void pushSprite(int32_t,int32_t) { if (parent_) ++parent_->spritePushes; }
  uint32_t spriteClears=0;
 private:
  TFT_eSPI* parent_;
};
