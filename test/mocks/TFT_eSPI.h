#pragma once
#include <Arduino.h>
#include <stdint.h>
#include <string.h>

#define TFT_BLACK 0x0000
#define TFT_WHITE 0xFFFF
#define TFT_CYAN 0x07FF
#define MC_DATUM 4

class TFT_eSPI {
 public:
  void fillScreen(uint16_t) { ++fullScreenFills; }
  void fillRect(int32_t x, int32_t y, int32_t w, int32_t h, uint32_t) { ++rectFills; lastRectX=x;lastRectY=y;lastRectW=w;lastRectH=h; }
  void fillEllipse(int32_t, int32_t, int32_t, int32_t, uint32_t) { ++ellipseFills; }
  void fillRoundRect(int32_t, int32_t, int32_t, int32_t, int32_t, uint32_t) { ++roundRectFills; }
  void fillCircle(int32_t, int32_t, int32_t, uint32_t) { ++circleFills; }
  void drawCircle(int32_t, int32_t, int32_t, uint32_t) { ++circleDraws; }
  void drawRoundRect(int32_t, int32_t, int32_t, int32_t, int32_t, uint32_t) { ++roundRectDraws; }
  void drawLine(int32_t, int32_t, int32_t, int32_t, uint32_t) { ++lines; }
  void fillTriangle(int32_t,int32_t,int32_t,int32_t,int32_t,int32_t,uint32_t) { ++triangles; }
  void setTextColor(uint16_t,uint16_t) {}
  int16_t textWidth(const char* text,uint8_t font=1) const { return static_cast<int16_t>((text?strlen(text):0)*(font==2?12:6)); }
  int16_t drawString(const char* text,int32_t x,int32_t y,uint8_t=1) {
    if (strings<16) { strncpy(drawnText[strings],text?text:"",sizeof(drawnText[strings])-1); drawnY[strings]=y; }
    ++strings; lastTextX=x; return 0;
  }
  int32_t lastRectX=0,lastRectY=0,lastRectW=0,lastRectH=0;
  int32_t lastTextX=0; char drawnText[16][128]{}; int32_t drawnY[16]{};
  uint32_t fullScreenFills=0,rectFills=0,ellipseFills=0,roundRectFills=0,circleFills=0,circleDraws=0,roundRectDraws=0,lines=0,triangles=0,spritePushes=0,strings=0;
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
