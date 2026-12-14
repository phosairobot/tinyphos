#include "MotionController.h"
#include "AppConfig.h"
#include <Wire.h>
#include "LIS3DHTR.h"

namespace {
LIS3DHTR<TwoWire> accelerometer;
MotionConfig makeMotionConfig() {
  MotionConfig c;
  c.tiltTau=AppConfig::TiltFilterTauSeconds;
  c.tiltDeadzone=AppConfig::TiltDeadzoneG;
  c.tiltFullRange=AppConfig::TiltFullRangeG;
  c.tiltGain=AppConfig::TiltGain;
  c.shakeThreshold=AppConfig::ShakeThresholdG;
  c.shakeGain=AppConfig::ShakeGain;
  c.shakeAttackTau=AppConfig::ShakeAttackTauSeconds;
  c.shakeDecayTau=AppConfig::ShakeDecayTauSeconds;
  c.maxGaze=AppConfig::MaxGazeNormalized;
  c.shakeZGain=AppConfig::ShakeZGain;
  c.neutralOffsetX=AppConfig::NeutralGazeOffsetX;
  c.neutralOffsetY=AppConfig::NeutralGazeOffsetY;
  c.xSign=AppConfig::GazeXSign; c.ySign=AppConfig::GazeYSign;
  c.xAxis=AppConfig::GazeXAxis; c.yAxis=AppConfig::GazeYAxis;
  c.swapXY=AppConfig::GazeSwapXY;
  c.flatPlaneXAxis=AppConfig::FlatPlaneXAxis; c.flatPlaneYAxis=AppConfig::FlatPlaneYAxis;
  c.flatNormalAxis=AppConfig::FlatNormalAxis; c.flatNormalSign=AppConfig::FlatNormalSign;
  c.flatThreshold=AppConfig::FlatThresholdG; c.flatGravityMin=AppConfig::FlatGravityMinG;
  c.flatGravityMax=AppConfig::FlatGravityMaxG; c.flatStableTimeMs=AppConfig::FlatStableTimeMs;
  c.defaultNeutralX=AppConfig::DefaultNeutralXG; c.defaultNeutralY=AppConfig::DefaultNeutralYG;
  c.defaultNeutralZ=AppConfig::DefaultNeutralZG;
  return c;
}
}

MotionController::MotionController() : processor_(makeMotionConfig()) {}

bool MotionController::begin(TwoWire& bus,uint8_t address) {
  bus_=&bus;
  address_=address;
  accelerometer.begin(bus,address);
  accelerometer.setOutputDataRate(LIS3DHTR_DATARATE_25HZ);
  accelerometer.setFullScaleRange(LIS3DHTR_RANGE_2G);
  uint8_t who=0;
  if (!readRegister(0x0F,who) || who!=0x33) return false;
  // Explicit known-good LIS3DH setup: 25 Hz, normal mode, XYZ enabled;
  // block-data-update and high-resolution mode, ±2 g.
  bus_->beginTransmission(address_); bus_->write(0x20); bus_->write(0x37);
  if (bus_->endTransmission()!=0) return false;
  uint8_t ctrl1=0;
  if (!readRegister(0x20,ctrl1) || ctrl1!=0x37) return false;
  bus_->beginTransmission(address_); bus_->write(0x23); bus_->write(0x88);
  if (bus_->endTransmission()!=0) return false;
  uint8_t ctrl4=0;
  if (!readRegister(0x23,ctrl4) || ctrl4!=0x88) return false;
  if (!accelerometer) return false;
  readDiagnosticRegisters();
  available_=true;
  return true;
}

bool MotionController::update(uint32_t now, Gaze& gaze) {
  if (calibrationPending_ && now-calibrationStartedAt_>=AppConfig::CalibrationTimeoutMs) {
    calibrationPending_=false;
    calibrationStatus_=CalibrationStatus::CalFailed;
  }
  if (!available_ || now-lastSample_<AppConfig::MotionIntervalMs) return false;
  if (!accelerometer.available()) return false;
  const uint32_t elapsed=lastSample_==0 ? AppConfig::MotionIntervalMs : now-lastSample_;
  lastSample_=now;
  accelerometer.getAcceleration(&raw_.x,&raw_.y,&raw_.z);
  if (!isfinite(raw_.x)||!isfinite(raw_.y)||!isfinite(raw_.z)) return false;
  recordSample(now);
  const float dt=elapsed*0.001f;
  if (!initialized_) {
    processor_.reset(raw_,motionDefaultNeutral(makeMotionConfig())); rawNeutral_=motionDefaultNeutral(makeMotionConfig()); initialized_=true;
    calibrationStatus_=CalibrationStatus::CalOk;
  }
  const MotionOutput& result=processor_.update(raw_,dt);
  if (calibrationPending_) addCalibrationSample();
  gaze.x=result.targetX; gaze.y=result.targetY;
  return true;
}

bool MotionController::readDirectAxes(uint32_t now) {
  if (!available_ || now-lastSample_<40) return false; // 25 Hz direct read; deliberately no available() gate.
  if (calibrationPending_ && now-calibrationStartedAt_>=AppConfig::CalibrationTimeoutMs) {
    calibrationPending_=false;
    calibrationStatus_=CalibrationStatus::CalFailed;
  }
  const uint32_t elapsed=lastSample_==0 ? 40 : now-lastSample_;
  lastSample_=now;
  ++readAttemptCount_;
  directReadFailed_=false;
  if (!readDiagnosticRegisters()) { directReadFailed_=true; return false; }
  if ((registers_.status&0x08)==0) return false; // ZYXDA: no newly verified sample yet.
  const float getterX=accelerometer.getAccelerationX();
  const float getterY=accelerometer.getAccelerationY();
  const float getterZ=accelerometer.getAccelerationZ();
  MotionVector burst{};
  if (!readOutputBurst(burst)) { directReadFailed_=true; return false; }
  // The getters are sampled as requested; the checked burst is authoritative if
  // a library single-axis transaction silently returned a bad value.
  raw_={getterX,getterY,getterZ};
  if (!isfinite(raw_.x)||!isfinite(raw_.y)||!isfinite(raw_.z) ||
      fabsf(raw_.x-burst.x)>0.10f || fabsf(raw_.y-burst.y)>0.10f || fabsf(raw_.z-burst.z)>0.10f) raw_=burst;
  recordSample(now);
  if (!initialized_) {
    processor_.reset(raw_,motionDefaultNeutral(makeMotionConfig())); rawNeutral_=motionDefaultNeutral(makeMotionConfig()); initialized_=true;
    calibrationStatus_=CalibrationStatus::CalOk;
  }
  processor_.update(raw_,elapsed*0.001f);
  if (calibrationPending_) addCalibrationSample();
  return true;
}

bool MotionController::readRegister(uint8_t reg,uint8_t& value) {
  if (!bus_) return false;
  bus_->beginTransmission(address_); bus_->write(reg);
  if (bus_->endTransmission(false)!=0) return false;
  if (bus_->requestFrom(address_,static_cast<uint8_t>(1))!=1 || !bus_->available()) return false;
  value=static_cast<uint8_t>(bus_->read());
  return true;
}

bool MotionController::readDiagnosticRegisters() {
  registers_.valid=readRegister(0x0F,registers_.whoAmI) && readRegister(0x20,registers_.ctrl1) &&
                   readRegister(0x23,registers_.ctrl4) && readRegister(0x27,registers_.status);
  return registers_.valid && registers_.whoAmI==0x33 && registers_.ctrl1==0x37 && registers_.ctrl4==0x88;
}

bool MotionController::readOutputBurst(MotionVector& value) {
  if (!bus_) return false;
  bus_->beginTransmission(address_); bus_->write(static_cast<uint8_t>(0x28|0x80));
  if (bus_->endTransmission(false)!=0 || bus_->requestFrom(address_,static_cast<uint8_t>(6))!=6) return false;
  uint8_t bytes[6];
  for (uint8_t i=0;i<6;i++) { if (!bus_->available()) return false; bytes[i]=static_cast<uint8_t>(bus_->read()); }
  const int16_t rawX=static_cast<int16_t>((static_cast<uint16_t>(bytes[1])<<8)|bytes[0]);
  const int16_t rawY=static_cast<int16_t>((static_cast<uint16_t>(bytes[3])<<8)|bytes[2]);
  const int16_t rawZ=static_cast<int16_t>((static_cast<uint16_t>(bytes[5])<<8)|bytes[4]);
  // HR mode is 12-bit, left aligned in the 16-bit output registers; 1 mg/LSB at ±2 g.
  value={static_cast<float>(rawX>>4)*0.001f,static_cast<float>(rawY>>4)*0.001f,static_cast<float>(rawZ>>4)*0.001f};
  return true;
}

void MotionController::recordSample(uint32_t now) {
  if (hasSample_) {
    const uint32_t interval=now-lastValidAt_;
    if (interval>0) {
      meanSampleIntervalMs_=meanSampleIntervalMs_==0.0f ? interval : meanSampleIntervalMs_+0.2f*(interval-meanSampleIntervalMs_);
      sampleRateHz_=1000.0f/meanSampleIntervalMs_;
    }
  }
  hasSample_=true; ++sampleCount_; lastValidAt_=now;
}

void MotionController::calibrate() {
  calibrationPending_=true;
  calibrationStatus_=CalibrationStatus::Calibrating;
  calibrationStartedAt_=millis();
  calibrationCount_=0;
  calibrationSum_={0,0,0};
  calibrationAnchor_=raw_;
}

void MotionController::addCalibrationSample() {
  const float stable=AppConfig::CalibrationStableRangeG;
  if (fabsf(raw_.x-calibrationAnchor_.x)>stable || fabsf(raw_.y-calibrationAnchor_.y)>stable || fabsf(raw_.z-calibrationAnchor_.z)>stable) {
    calibrationCount_=0; calibrationSum_={0,0,0}; calibrationAnchor_=raw_;
  }
  calibrationSum_.x+=raw_.x; calibrationSum_.y+=raw_.y; calibrationSum_.z+=raw_.z;
  if (++calibrationCount_ < AppConfig::CalibrationSamples) return;
  const float count=static_cast<float>(calibrationCount_);
  MotionVector average={calibrationSum_.x/count,calibrationSum_.y/count,calibrationSum_.z/count};
  processor_.setNeutral(average);
  rawNeutral_=average;
  calibrationPending_=false;
  calibrationStatus_=CalibrationStatus::CalOk;
}
