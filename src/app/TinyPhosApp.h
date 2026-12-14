#pragma once
#include <TFT_eSPI.h>
#include <Wire.h>
#include "../graphics/EyeRenderer.h"
#include "../graphics/AgentDisplay.h"
#include "../sensors/MotionController.h"
#include "../input/ButtonController.h"
#include "../transport/SerialTransport.h"
#include "../agent/AgentStateMachine.h"
#include "../audio/BuzzerController.h"

enum class DiagnosticMode : uint8_t { Normal, I2cScan, RawImu, SyntheticGaze, MotionDebug, UsbDebug };
enum class ImuDiagnosticCode : uint8_t { I2cNoDevice, I2cReadFailed, WhoMismatch, InitFailed, NotInitialized, NoSamples, Ok };

struct I2CProbeResult {
  uint8_t scanResult=0xFF;
  uint8_t registerResult=0xFF;
  uint8_t whoAmI=0;
  bool readOk=false;
};
struct I2CBusScanResult {
  uint8_t addresses[16]{};
  uint8_t storedCount=0;
  uint8_t foundCount=0;
  bool overflow=false;
  I2CProbeResult address18{};
  I2CProbeResult address19{};
};

class TinyPhosApp {
 public:
  void begin();
  void update(uint32_t now);
 private:
  TFT_eSPI display_;
  EyeRenderer eyes_;
  AgentDisplay agentDisplay_;
  MotionController motion_;
  ButtonController buttons_;
  SerialTransport transport_;
  AgentStateMachine agentState_;
  BuzzerController buzzer_;
  Gaze gaze_{};
  MotionVector rawNeutral_{0,0,0};
  DiagnosticMode mode_=DiagnosticMode::Normal;
  ImuDiagnosticCode imuCode_=ImuDiagnosticCode::I2cNoDevice;
  I2CBusScanResult wire1Scan_{},wireScan_{};
  TwoWire* sensorBus_=nullptr;
  uint8_t sensorAddress_=0;
  uint32_t lastFrame_=0,lastStatusDraw_=0,syntheticStarted_=0,lastFpsAt_=0,lastRawLogAt_=0;
  uint32_t maxFrameTimeUs_=0;
  uint16_t framesSinceFps_=0;
  float fps_=0.0f;
  bool rawNeutralCaptured_=false,rawCalibrationPending_=false,motionInitialized_=false,serialScanDumped_=false;
  bool remoteProfileActive_=false;
  bool pendingAudioTransition_=false;
  SoundPattern pendingSoundPattern_=SoundPattern::NONE;
  uint8_t style_=0,color_=0;
  void scanI2CBus(TwoWire& bus,I2CBusScanResult& result);
  void probeWhoAmI(TwoWire& bus,uint8_t address,I2CProbeResult& result);
  void selectSensorFromScan();
  bool initializeSensor();
  void dumpScanToSerial();
  void setDiagnosticMode(DiagnosticMode mode,uint32_t now);
  void makeSyntheticGaze(uint32_t now);
  void makeRawGaze(uint32_t now);
  void drawStatus(uint32_t now);
  const char* modeName() const;
  const char* imuCodeName() const;
  static bool handleRemoteState(AgentState state,AgentIdentity agent,void* context);
  bool applyAgentState(AgentState state,AgentIdentity agent);
};
