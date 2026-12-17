#pragma once
#include <TFT_eSPI.h>
#include "EyeTypes.h"
#include "EyeExpressionController.h"

struct EyeBounds {
  int16_t x=0, y=0, width=0, height=0;
  bool valid=false;
  EyeBounds() = default;
  EyeBounds(int16_t left,int16_t top,int16_t w,int16_t h,bool isValid)
      : x(left),y(top),width(w),height(h),valid(isValid) {}
};

class EyeRenderer {
 public:
  EyeRenderer();
  ~EyeRenderer();
  void begin(TFT_eSPI& display);
  // Advances expression and blink scheduling even when the display is occupied
  // by another UI; draw=false leaves all pending eye damage invalidated.
  void update(uint32_t now,bool draw=true);
  void render();
  void setColor(uint16_t color);
  void setStyle(EyeStyle style);
  void setGaze(float x, float y);
  void setExpression(EyeExpression expression);
  void blink();
  void clearAndInvalidate();
  int16_t pupilPixelX() const { return pupilPixelX_; }
  int16_t pupilPixelY() const { return pupilPixelY_; }
  int16_t pupilOffsetX() const { return pupilOffsetX_; }
  int16_t pupilOffsetY() const { return pupilOffsetY_; }
  float effectiveGazeX() const { return effectiveGazeX_; }
  float effectiveGazeY() const { return effectiveGazeY_; }
  uint32_t renderCount() const { return renderCount_; }
  uint32_t invalidationCount() const { return invalidationCount_; }
  uint32_t fullScreenClearCount() const { return fullScreenClearCount_; }
  static constexpr int16_t EyeTileWidth=116;
  static constexpr int16_t EyeTileHeight=160;
  static constexpr int16_t EyeTileTop=40;
  // Exposed for renderer regression tests and diagnostics, not used by the app UI.
  EyeBounds renderedEyeBounds(uint8_t index) const { return index<2 ? renderedBounds_[index] : EyeBounds{}; }
  EyeBounds lastCompositeBounds(uint8_t index) const { return index<2 ? compositeBounds_[index] : EyeBounds{}; }

 private:
  struct PupilPixel { int16_t x=0,y=0,radius=0; bool valid=false; };
  TFT_eSPI* tft_ = nullptr;
  alignas(TFT_eSprite) uint8_t eyeSpriteStorage_[sizeof(TFT_eSprite)]{};
  TFT_eSprite* eyeSprite_=nullptr;
  bool spriteReady_=false;
  EyeConfig config_;
  EyeExpressionController expressionController_;
  Gaze gaze_{};
  uint32_t nextBlink_ = 0;
  uint32_t blinkStarted_ = 0;
  bool blinking_ = false;
  bool baseDirty_ = true;
  bool pupilDirty_ = false;
  PupilPixel pupils_[2]{};
  EyeBounds renderedBounds_[2]{};
  EyeBounds compositeBounds_[2]{};
  uint32_t renderCount_=0,invalidationCount_=0,fullScreenClearCount_=0;
  int16_t pupilPixelX_=0, pupilPixelY_=0;
  int16_t pupilOffsetX_=0, pupilOffsetY_=0;
  float effectiveGazeX_=0.0f, effectiveGazeY_=0.0f;
  int16_t lastPoseWidth_=-1,lastPoseHeight_=-1,lastPoseTilt_=-1,lastPoseSmile_=-1;
  EyeExpression lastRenderedExpression_=EyeExpression::Neutral;
  void drawEyeBase(TFT_eSPI& target,int16_t cx,int16_t cy,float blinkScale);
  void drawExpression(TFT_eSPI& target,int16_t cx,int16_t cy,int16_t w,int16_t h,bool rightEye);
  void drawSmile(TFT_eSPI& target,int16_t cx,int16_t cy,int16_t w,float amount,float blinkScale);
  PupilPixel pupilPosition(int16_t cx,int16_t cy) const;
  void drawPupil(uint8_t index,TFT_eSPI& target,int16_t cx,int16_t cy,int16_t originX,int16_t originY);
  void invalidateBase();
  void invalidatePupilsIfMoved();
  int16_t eyeWidth() const;
  int16_t eyeHeight() const;
  int16_t pupilRadius() const;
  EyeBounds geometryBounds(int16_t cx,int16_t cy,float blinkScale) const;
  void updateExpressionRendering();
  void compositeEye(uint8_t index,int16_t cx,int16_t cy,float blinkScale);
};
