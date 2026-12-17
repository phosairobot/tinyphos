#include "EyeRenderer.h"
#include "GazeGeometry.h"
#include <math.h>
#include <new>

namespace {
constexpr uint16_t Black=TFT_BLACK;
constexpr int16_t DisplayCenterX=160;
constexpr int16_t EyeCenterY=120;
constexpr uint8_t LeftEye=0;
constexpr uint8_t RightEye=1;

EyeBounds unite(const EyeBounds& a,const EyeBounds& b) {
  if (!a.valid) return b;
  if (!b.valid) return a;
  const int16_t left=min(a.x,b.x), top=min(a.y,b.y);
  const int16_t right=max<int16_t>(a.x+a.width,b.x+b.width);
  const int16_t bottom=max<int16_t>(a.y+a.height,b.y+b.height);
  return {left,top,static_cast<int16_t>(right-left),static_cast<int16_t>(bottom-top),true};
}

}

EyeRenderer::EyeRenderer() = default;

EyeRenderer::~EyeRenderer() {
  if (eyeSprite_) {
    eyeSprite_->deleteSprite();
    eyeSprite_->~TFT_eSprite();
  }
}

void EyeRenderer::begin(TFT_eSPI& display) {
  tft_=&display;
  if (!eyeSprite_) eyeSprite_=new (eyeSpriteStorage_) TFT_eSprite(tft_);
  spriteReady_=eyeSprite_ && eyeSprite_->createSprite(EyeTileWidth,EyeTileHeight)!=nullptr;
  expressionController_.begin(millis());
  clearAndInvalidate();
  nextBlink_=millis()+1800;
  render();
}

void EyeRenderer::clearAndInvalidate() {
  if (!tft_) return;
  tft_->fillScreen(Black);
  ++fullScreenClearCount_;
  renderedBounds_[0].valid=renderedBounds_[1].valid=false;
  invalidateBase();
}

void EyeRenderer::invalidateBase() {
  if (!baseDirty_) ++invalidationCount_;
  baseDirty_=true;
  pupilDirty_=false;
}

int16_t EyeRenderer::eyeWidth() const {
  const int16_t natural=config_.style==EyeStyle::Cute
      ? min(config_.eyeWidth,config_.eyeHeight) : config_.eyeWidth;
  return max<int16_t>(8,lroundf(natural*expressionController_.pose().widthScale));
}

int16_t EyeRenderer::eyeHeight() const {
  const int16_t natural=config_.style==EyeStyle::Cute
      ? min(config_.eyeWidth,config_.eyeHeight) : config_.eyeHeight;
  return max<int16_t>(8,lroundf(natural*expressionController_.pose().openness));
}

int16_t EyeRenderer::pupilRadius() const {
  return expressionController_.expression()==EyeExpression::Surprised
      ? max<int16_t>(7,config_.pupilRadius*3/5) : config_.pupilRadius;
}

EyeBounds EyeRenderer::geometryBounds(int16_t cx,int16_t cy,float blinkScale) const {
  const int16_t w=eyeWidth();
  const int16_t h=max<int16_t>(2,lroundf(eyeHeight()*blinkScale));
  const ExpressionPose& pose=expressionController_.pose();
  const EyeExpression expression=expressionController_.expression();
  if ((expression==EyeExpression::Happy || expression==EyeExpression::Satisfied) && pose.smile>0.02f) {
    const int16_t half=max<int16_t>(12,w/2-3);
    const int16_t arch=max<int16_t>(1,lroundf((12.0f+pose.smile*(config_.style==EyeStyle::Cute?17.0f:14.0f))*blinkScale));
    const int16_t thickness=max<int16_t>(1,lroundf((6.0f+pose.smile*(config_.style==EyeStyle::Cute?9.0f:6.0f))*blinkScale));
    return {static_cast<int16_t>(cx-half-3),static_cast<int16_t>(cy-arch-3),
            static_cast<int16_t>(half*2+6),static_cast<int16_t>(arch+thickness+6),true};
  }
  return {static_cast<int16_t>(cx-w/2-4),static_cast<int16_t>(cy-h/2-4),
          static_cast<int16_t>(w+8),static_cast<int16_t>(h+8),true};
}

void EyeRenderer::updateExpressionRendering() {
  const ExpressionPose& pose=expressionController_.pose();
  const int16_t width=eyeWidth(),height=eyeHeight();
  const int16_t tilt=lroundf(pose.concernTilt*10.0f);
  const int16_t smile=lroundf(pose.smile*12.0f);
  const EyeExpression expression=expressionController_.expression();
  if (width!=lastPoseWidth_ || height!=lastPoseHeight_ || tilt!=lastPoseTilt_ ||
      smile!=lastPoseSmile_ || expression!=lastRenderedExpression_) {
    lastPoseWidth_=width; lastPoseHeight_=height; lastPoseTilt_=tilt; lastPoseSmile_=smile;
    lastRenderedExpression_=expression;
    invalidateBase();
  } else {
    invalidatePupilsIfMoved();
  }
}

void EyeRenderer::update(uint32_t now,bool draw) {
  if (expressionController_.update(now)) updateExpressionRendering();
  if (!blinking_ && static_cast<int32_t>(now-nextBlink_)>=0) blink();
  if (blinking_ && now-blinkStarted_>=150) {
    blinking_=false;
    nextBlink_=now+random(1800,5200);
    invalidateBase();
  }
  if (draw && (baseDirty_ || pupilDirty_)) render();
}

void EyeRenderer::render() {
  if (!tft_ || (!baseDirty_ && !pupilDirty_)) return;
  const int16_t left=DisplayCenterX-config_.eyeGap/2-config_.eyeWidth/2;
  const int16_t right=DisplayCenterX+config_.eyeGap/2+config_.eyeWidth/2;
  if (baseDirty_) {
    const float scale=blinking_?0.08f:1.0f;
    compositeEye(LeftEye,left,EyeCenterY,scale);
    compositeEye(RightEye,right,EyeCenterY,scale);
    baseDirty_=false;
    pupilDirty_=false;
  } else if (pupilDirty_ && !blinking_) {
    for (uint8_t i=0;i<2;i++) {
      if (pupils_[i].valid) tft_->fillCircle(pupils_[i].x,pupils_[i].y,pupils_[i].radius,config_.color);
    }
    const bool smiling=(expressionController_.expression()==EyeExpression::Happy ||
                        expressionController_.expression()==EyeExpression::Satisfied) &&
                       expressionController_.pose().smile>0.02f;
    if (!smiling && expressionController_.pose().openness>=0.24f) {
      drawPupil(LeftEye,*tft_,left,EyeCenterY,0,0);
      drawPupil(RightEye,*tft_,right,EyeCenterY,0,0);
      drawExpression(*tft_,left,EyeCenterY,eyeWidth(),eyeHeight(),false);
      drawExpression(*tft_,right,EyeCenterY,eyeWidth(),eyeHeight(),true);
    } else {
      pupils_[0].valid=pupils_[1].valid=false;
    }
    pupilDirty_=false;
  }
  ++renderCount_;
}

void EyeRenderer::compositeEye(uint8_t index,int16_t cx,int16_t cy,float blinkScale) {
  const EyeBounds current=geometryBounds(cx,cy,blinkScale);
  compositeBounds_[index]=unite(renderedBounds_[index],current);
  if (spriteReady_) {
    const int16_t originX=cx-EyeTileWidth/2;
    const int16_t originY=EyeTileTop;
    const int16_t localCx=EyeTileWidth/2,localCy=EyeTileHeight/2;
      eyeSprite_->fillSprite(Black);
    drawEyeBase(*eyeSprite_,localCx,localCy,blinkScale);
    const bool smiling=(expressionController_.expression()==EyeExpression::Happy ||
                        expressionController_.expression()==EyeExpression::Satisfied) &&
                       expressionController_.pose().smile>0.02f;
    if (!blinking_ && !smiling && expressionController_.pose().openness>=0.24f)
      drawPupil(index,*eyeSprite_,localCx,localCy,originX,originY);
    if (!blinking_) drawExpression(*eyeSprite_,localCx,localCy,eyeWidth(),eyeHeight(),index==RightEye);
    eyeSprite_->pushSprite(originX,originY);
  } else {
    // Low-memory fallback still erases the entire old/current geometry union locally.
    if (compositeBounds_[index].valid)
      tft_->fillRect(compositeBounds_[index].x,compositeBounds_[index].y,
                     compositeBounds_[index].width,compositeBounds_[index].height,Black);
    drawEyeBase(*tft_,cx,cy,blinkScale);
    const bool smiling=(expressionController_.expression()==EyeExpression::Happy ||
                        expressionController_.expression()==EyeExpression::Satisfied) &&
                       expressionController_.pose().smile>0.02f;
    if (!blinking_ && !smiling && expressionController_.pose().openness>=0.24f)
      drawPupil(index,*tft_,cx,cy,0,0);
    if (!blinking_) drawExpression(*tft_,cx,cy,eyeWidth(),eyeHeight(),index==RightEye);
  }
  if (blinking_ || expressionController_.pose().openness<0.24f ||
      ((expressionController_.expression()==EyeExpression::Happy ||
        expressionController_.expression()==EyeExpression::Satisfied) &&
       expressionController_.pose().smile>0.02f)) {
    pupils_[index].valid=false;
    if (index==LeftEye) { pupilPixelX_=cx; pupilPixelY_=cy; pupilOffsetX_=pupilOffsetY_=0; }
  }
  renderedBounds_[index]=current;
}

void EyeRenderer::drawEyeBase(TFT_eSPI& target,int16_t cx,int16_t cy,float blinkScale) {
  const int16_t w=eyeWidth();
  const int16_t h=max<int16_t>(2,lroundf(eyeHeight()*blinkScale));
  const EyeExpression expression=expressionController_.expression();
  const ExpressionPose& pose=expressionController_.pose();
  if ((expression==EyeExpression::Happy || expression==EyeExpression::Satisfied) && pose.smile>0.02f) {
    drawSmile(target,cx,cy,w,pose.smile,blinkScale);
    return;
  }
  const int16_t top=cy-h/2;
  if (config_.style==EyeStyle::Classic) target.fillEllipse(cx,cy,w/2,max<int16_t>(1,h/2),config_.color);
  else if (config_.style==EyeStyle::Robot) target.fillRoundRect(cx-w/2,top,w,h,min<int16_t>(18,h/2),config_.color);
  else target.fillEllipse(cx,cy,w/2,h/2,config_.color);
}

void EyeRenderer::drawSmile(TFT_eSPI& target,int16_t cx,int16_t cy,int16_t w,float amount,float blinkScale) {
  const int16_t half=max<int16_t>(12,w/2-3);
  const float styleBias=config_.style==EyeStyle::Cute?1.18f:(config_.style==EyeStyle::Robot?0.78f:1.0f);
  const int16_t arch=max<int16_t>(1,lroundf((12.0f+amount*14.0f)*styleBias*blinkScale));
  const int16_t thickness=max<int16_t>(1,lroundf((6.0f+amount*6.0f)*styleBias*blinkScale));
  const uint8_t segments=config_.style==EyeStyle::Robot?6:(config_.style==EyeStyle::Cute?16:12);
  int16_t prevX=cx-half;
  int16_t prevOuter=cy;
  int16_t prevInner=cy+thickness;
  for (uint8_t i=1;i<=segments;i++) {
    const float u=-1.0f+2.0f*static_cast<float>(i)/segments;
    const int16_t x=static_cast<int16_t>(cx-half+lroundf((2.0f*half*i)/segments));
    const int16_t outer=static_cast<int16_t>(cy-lroundf(arch*(1.0f-u*u)));
    const int16_t inner=static_cast<int16_t>(outer+thickness);
    target.fillTriangle(prevX,prevOuter,x,outer,x,inner,config_.color);
    target.fillTriangle(prevX,prevOuter,x,inner,prevX,prevInner,config_.color);
    prevX=x; prevOuter=outer; prevInner=inner;
  }
  if (config_.style==EyeStyle::Cute) {
    target.fillCircle(cx-half,cy+thickness/2,max<int16_t>(1,thickness/2),config_.color);
    target.fillCircle(cx+half,cy+thickness/2,max<int16_t>(1,thickness/2),config_.color);
  }
}

void EyeRenderer::drawExpression(TFT_eSPI& target,int16_t cx,int16_t cy,int16_t w,int16_t h,bool rightEye) {
  const EyeExpression expression=expressionController_.expression();
  const ExpressionPose& pose=expressionController_.pose();
  const int16_t top=cy-h/2;
  if (expression==EyeExpression::Sleepy) {
    // An almost closed horizontal lid; pupils are omitted at this openness.
    target.fillRoundRect(cx-w/2,top,w,max<int16_t>(2,h/5),min<int16_t>(5,h/10),Black);
  } else if (expression==EyeExpression::Focused) {
    target.fillRect(cx-w/2,top,w,max<int16_t>(1,h/12),Black);
  } else if (expression==EyeExpression::Concerned && pose.concernTilt>0.02f) {
    // Cut one upper inner corner on each eye to make the worried asymmetry visible.
    const int16_t depth=static_cast<int16_t>(8.0f+pose.concernTilt*10.0f);
    if (!rightEye) {
      target.fillTriangle(cx+w/2-depth,top,cx+w/2,top,cx+w/2,top+depth,Black);
    } else {
      target.fillTriangle(cx-w/2,top,cx-w/2+depth,top,cx-w/2,top+depth,Black);
    }
  } else if (expression==EyeExpression::Surprised && pose.openness>1.08f) {
    target.fillCircle(cx,cy+h/3,3,Black);
  }
}

EyeRenderer::PupilPixel EyeRenderer::pupilPosition(int16_t cx,int16_t cy) const {
  const int16_t w=eyeWidth(),h=eyeHeight();
  const float rx=w/2.0f-3.0f,ry=h/2.0f-3.0f;
  const ExpressionPose& pose=expressionController_.pose();
  const int16_t radius=pupilRadius();
  const GazeOffset offset=constrainPupilToEllipse(gaze_.x+pose.gazeX,gaze_.y+pose.gazeY,
                                                   rx,ry,radius);
  PupilPixel p;
  p.x=cx+lroundf(offset.x); p.y=cy+lroundf(offset.y); p.radius=radius; p.valid=true;
  return p;
}

void EyeRenderer::drawPupil(uint8_t index,TFT_eSPI& target,int16_t cx,int16_t cy,int16_t originX,int16_t originY) {
  const PupilPixel p=pupilPosition(cx+originX,cy+originY);
  const int16_t localX=p.x-originX,localY=p.y-originY,radius=pupilRadius();
  target.fillCircle(localX,localY,radius,Black);
  if (config_.highlight) target.fillCircle(localX-radius/3,localY-radius/3,
                                            max<int16_t>(2,config_.highlightRadius*radius/config_.pupilRadius),TFT_WHITE);
  pupils_[index]=p;
  if (index==LeftEye) {
    pupilPixelX_=p.x; pupilPixelY_=p.y; pupilOffsetX_=p.x-(cx+originX); pupilOffsetY_=p.y-(cy+originY);
    const float rx=eyeWidth()/2.0f-3.0f,ry=eyeHeight()/2.0f-3.0f;
    effectiveGazeX_=rx>radius?(p.x-(cx+originX))/(rx-radius):0.0f;
    effectiveGazeY_=ry>radius?(p.y-(cy+originY))/(ry-radius):0.0f;
  }
}

void EyeRenderer::invalidatePupilsIfMoved() {
  const bool smiling=(expressionController_.expression()==EyeExpression::Happy ||
                      expressionController_.expression()==EyeExpression::Satisfied) &&
                     expressionController_.pose().smile>0.02f;
  if (baseDirty_ || blinking_ || smiling || expressionController_.pose().openness<0.24f ||
      !pupils_[0].valid || !pupils_[1].valid) return;
  const int16_t left=DisplayCenterX-config_.eyeGap/2-config_.eyeWidth/2;
  const int16_t right=DisplayCenterX+config_.eyeGap/2+config_.eyeWidth/2;
  const PupilPixel nextLeft=pupilPosition(left,EyeCenterY),nextRight=pupilPosition(right,EyeCenterY);
  if (nextLeft.x!=pupils_[0].x || nextLeft.y!=pupils_[0].y ||
      nextRight.x!=pupils_[1].x || nextRight.y!=pupils_[1].y) {
    if (!pupilDirty_) ++invalidationCount_;
    pupilDirty_=true;
  }
}

void EyeRenderer::setColor(uint16_t color) {
  if (config_.color!=color) { config_.color=color; invalidateBase(); }
}
void EyeRenderer::setStyle(EyeStyle style) {
  if (config_.style!=style) { config_.style=style; invalidateBase(); }
}
void EyeRenderer::setGaze(float x,float y) {
  x=constrain(x,-1.0f,1.0f); y=constrain(y,-1.0f,1.0f);
  if (gaze_.x==x && gaze_.y==y) return;
  gaze_.x=x; gaze_.y=y;
  invalidatePupilsIfMoved();
}
void EyeRenderer::setExpression(EyeExpression expression) {
  if (expressionController_.setExpression(expression,millis())) invalidateBase();
}
void EyeRenderer::blink() {
  if (blinking_) return;
  blinking_=true; blinkStarted_=millis(); invalidateBase();
}
