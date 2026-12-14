#pragma once
#include <math.h>
#include <stdint.h>

struct MotionVector {
  float x, y, z;
  float& at(uint8_t i) { return i == 0 ? x : (i == 1 ? y : z); }
  float at(uint8_t i) const { return i == 0 ? x : (i == 1 ? y : z); }
};

struct MotionConfig {
  float tiltTau = 0.18f;
  float tiltDeadzone = 0.025f;
  float tiltFullRange = 0.45f;
  float tiltGain = 1.0f;
  float shakeThreshold = 0.12f;
  float shakeGain = 1.8f;
  float shakeAttackTau = 0.025f;
  float shakeDecayTau = 0.10f;
  float maxGaze = 1.0f;
  float shakeZGain = 0.70f;
  float neutralOffsetX = 0.0f, neutralOffsetY = 0.0f;
  int8_t xSign = 1, ySign = -1;
  uint8_t xAxis = 0, yAxis = 1;
  bool swapXY = false;
  uint8_t flatPlaneXAxis=0, flatPlaneYAxis=1, flatNormalAxis=2;
  int8_t flatNormalSign=1;
  float flatThreshold=0.05f, flatGravityMin=0.90f, flatGravityMax=1.10f;
  float defaultNeutralX=0.0f,defaultNeutralY=0.0f,defaultNeutralZ=1.0f;
  uint32_t flatStableTimeMs=250;
};

struct MotionOutput {
  MotionVector gravity{0,0,0};
  MotionVector dynamic{0,0,0};
  float tiltX=0, tiltY=0, shakeX=0, shakeY=0, targetX=0, targetY=0;
  bool flatNeutral=false;
};

struct GazePair { float x,y; };
inline GazePair motionApplyGazeMapping(float x,float y,const MotionConfig& c) {
  return c.swapXY ? GazePair{y,x} : GazePair{x,y};
}
inline MotionVector motionDefaultNeutral(const MotionConfig& c) {
  return {c.defaultNeutralX,c.defaultNeutralY,c.defaultNeutralZ};
}

inline float motionClamp(float v, float low, float high) {
  return v < low ? low : (v > high ? high : v);
}
inline float motionAlpha(float dt, float tau) {
  return tau <= 0.0f ? 1.0f : 1.0f - expf(-dt / tau);
}
inline float motionMapTilt(float delta, const MotionConfig& c) {
  const float magnitude = fabsf(delta);
  if (magnitude <= c.tiltDeadzone) return 0.0f;
  const float span = c.tiltFullRange - c.tiltDeadzone;
  if (span <= 0.0f) return delta > 0 ? c.maxGaze : -c.maxGaze;
  const float mapped = (magnitude - c.tiltDeadzone) / span * c.tiltGain;
  return (delta < 0 ? -1.0f : 1.0f) * motionClamp(mapped, 0.0f, c.maxGaze);
}
inline float motionMapShake(float delta, const MotionConfig& c) {
  const float magnitude = fabsf(delta) - c.shakeThreshold;
  if (magnitude <= 0.0f) return 0.0f;
  return (delta < 0 ? -1.0f : 1.0f) * motionClamp(magnitude * c.shakeGain, 0.0f, c.maxGaze);
}

class MotionProcessor {
 public:
  explicit MotionProcessor(const MotionConfig& config = MotionConfig()) : config_(config) {}
  void reset(const MotionVector& initial,const MotionVector& neutral) {
    out_.gravity = initial; neutral_ = neutral;
    out_.dynamic = {0,0,0}; out_.tiltX=out_.tiltY=out_.shakeX=out_.shakeY=0;
    out_.targetX=out_.targetY=0; out_.flatNeutral=false; flatStableMs_=0; initialized_=true;
  }
  void reset(const MotionVector& initial) { reset(initial,initial); }
  const MotionOutput& update(const MotionVector& raw, float dt) {
    if (!initialized_) reset(raw,motionDefaultNeutral(config_));
    const float a=motionAlpha(dt, config_.tiltTau);
    out_.gravity.x += a*(raw.x-out_.gravity.x);
    out_.gravity.y += a*(raw.y-out_.gravity.y);
    out_.gravity.z += a*(raw.z-out_.gravity.z);
    out_.dynamic={raw.x-out_.gravity.x,raw.y-out_.gravity.y,raw.z-out_.gravity.z};
    const uint8_t xa=config_.xAxis, ya=config_.yAxis;
    const float sensorTiltX=motionClamp(motionMapTilt(out_.gravity.at(xa)-neutral_.at(xa),config_)*config_.xSign+config_.neutralOffsetX,-config_.maxGaze,config_.maxGaze);
    const float sensorTiltY=motionClamp(motionMapTilt(out_.gravity.at(ya)-neutral_.at(ya),config_)*config_.ySign+config_.neutralOffsetY,-config_.maxGaze,config_.maxGaze);
    const GazePair tilt=motionApplyGazeMapping(sensorTiltX,sensorTiltY,config_);
    out_.tiltX=tilt.x; out_.tiltY=tilt.y;
    const float zx=out_.dynamic.z*config_.shakeZGain;
    const float rawShakeX=motionMapShake(out_.dynamic.at(xa)+zx,config_)*config_.xSign;
    const float rawShakeY=motionMapShake(out_.dynamic.at(ya)+zx,config_)*config_.ySign;
    const GazePair shake=motionApplyGazeMapping(rawShakeX,rawShakeY,config_);
    const float tauX=((shake.x-out_.shakeX)*shake.x>0.0f) ? config_.shakeAttackTau : config_.shakeDecayTau;
    const float tauY=((shake.y-out_.shakeY)*shake.y>0.0f) ? config_.shakeAttackTau : config_.shakeDecayTau;
    out_.shakeX += motionAlpha(dt,tauX)*(shake.x-out_.shakeX);
    out_.shakeY += motionAlpha(dt,tauY)*(shake.y-out_.shakeY);
    const float gravityMagnitude=sqrtf(out_.gravity.x*out_.gravity.x+out_.gravity.y*out_.gravity.y+out_.gravity.z*out_.gravity.z);
    const float dynamicMagnitude=sqrtf(out_.dynamic.x*out_.dynamic.x+out_.dynamic.y*out_.dynamic.y+out_.dynamic.z*out_.dynamic.z);
    const float normal=out_.gravity.at(config_.flatNormalAxis)*config_.flatNormalSign;
    const bool flatCandidate=fabsf(out_.gravity.at(config_.flatPlaneXAxis))<=config_.flatThreshold &&
      fabsf(out_.gravity.at(config_.flatPlaneYAxis))<=config_.flatThreshold &&
      normal>=config_.flatGravityMin && normal<=config_.flatGravityMax &&
      gravityMagnitude>=config_.flatGravityMin && gravityMagnitude<=config_.flatGravityMax &&
      dynamicMagnitude<=config_.flatThreshold;
    if (flatCandidate) {
      const uint32_t step=static_cast<uint32_t>(dt*1000.0f+0.5f);
      flatStableMs_+=step;
    } else flatStableMs_=0;
    out_.flatNeutral=flatStableMs_>=config_.flatStableTimeMs && fabsf(out_.shakeX)<0.02f && fabsf(out_.shakeY)<0.02f;
    if (out_.flatNeutral) { out_.tiltX=out_.tiltY=0.0f; out_.shakeX=out_.shakeY=0.0f; }
    out_.targetX=motionClamp(out_.tiltX+out_.shakeX,-config_.maxGaze,config_.maxGaze);
    out_.targetY=motionClamp(out_.tiltY+out_.shakeY,-config_.maxGaze,config_.maxGaze);
    return out_;
  }
  void setNeutral(const MotionVector& neutral) {
    neutral_=neutral; out_.gravity=neutral; out_.dynamic={0,0,0};
    out_.tiltX=out_.tiltY=out_.shakeX=out_.shakeY=out_.targetX=out_.targetY=0;
    out_.flatNeutral=false; flatStableMs_=0; initialized_=true;
  }
  const MotionVector& neutral() const { return neutral_; }
  const MotionOutput& output() const { return out_; }
 private:
  MotionConfig config_;
  MotionVector neutral_{0,0,0};
  MotionOutput out_{};
  uint32_t flatStableMs_=0;
  bool initialized_=false;
};
