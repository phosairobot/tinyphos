#pragma once
#include <Arduino.h>
#include <Wire.h>
#include "EyeTypes.h"
#include "MotionMath.h"

enum class CalibrationStatus : uint8_t { WaitingForSample, Calibrating, CalOk, CalFailed };
struct Lis3dhRegisters { uint8_t whoAmI=0,ctrl1=0,ctrl4=0,status=0; bool valid=false; };

class MotionController {
 public:
  MotionController();
  bool begin(TwoWire& bus, uint8_t address);
  bool update(uint32_t now, Gaze& gaze);
  bool readDirectAxes(uint32_t now);
  bool directReadFailed() const { return directReadFailed_; }
  void calibrate(); // Starts stationary calibration; never blocks.
  bool available() const { return available_; }
  bool hasSample() const { return hasSample_; }
  uint32_t sampleCount() const { return sampleCount_; }
  uint32_t readAttemptCount() const { return readAttemptCount_; }
  const Lis3dhRegisters& registers() const { return registers_; }
  float sampleRateHz() const { return sampleRateHz_; }
  uint32_t sampleAgeMs(uint32_t now) const { return hasSample_ ? now-lastValidAt_ : 0xFFFFFFFFUL; }
  CalibrationStatus calibrationStatus() const { return calibrationStatus_; }
  const MotionVector& rawNeutral() const { return rawNeutral_; }
  const MotionVector& raw() const { return raw_; }
  const MotionOutput& output() const { return processor_.output(); }
 private:
  bool available_ = false, initialized_ = false, calibrationPending_ = false, hasSample_=false, directReadFailed_=false;
  uint8_t calibrationCount_=0;
  uint32_t lastSample_=0,lastValidAt_=0,sampleCount_=0,readAttemptCount_=0,calibrationStartedAt_=0;
  float sampleRateHz_=0.0f,meanSampleIntervalMs_=0.0f;
  MotionVector raw_{0,0,0}, rawNeutral_{0,0,0}, calibrationSum_{0,0,0}, calibrationAnchor_{0,0,0};
  MotionProcessor processor_;
  CalibrationStatus calibrationStatus_=CalibrationStatus::WaitingForSample;
  TwoWire* bus_=nullptr;
  uint8_t address_=0;
  Lis3dhRegisters registers_{};
  void recordSample(uint32_t now);
  void addCalibrationSample();
  bool readRegister(uint8_t reg,uint8_t& value);
  bool readOutputBurst(MotionVector& value);
  bool readDiagnosticRegisters();
};
