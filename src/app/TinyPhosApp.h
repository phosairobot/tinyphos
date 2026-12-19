#pragma once
#include <TFT_eSPI.h>
#include <Wire.h>
#include "../graphics/EyeRenderer.h"
#include "../graphics/AgentDisplay.h"
#include "../graphics/PermissionScreen.h"
#include "../sensors/MotionController.h"
#include "../input/ButtonController.h"
#include "../input/JoystickController.h"
#include "../transport/SerialTransport.h"
#include "../agent/AgentStateMachine.h"
#include "../audio/BuzzerController.h"

enum class DiagnosticMode : uint8_t { Normal, I2cScan, RawImu, SyntheticGaze, MotionDebug, UsbDebug };
enum class DisplayMode : uint8_t { Normal, Permission, Notice };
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
  JoystickController joystick_;
  SerialTransport transport_;
  AgentStateMachine agentState_;
  BuzzerController buzzer_;
  Gaze gaze_{};
  MotionVector rawNeutral_{0,0,0};
  DiagnosticMode mode_=DiagnosticMode::Normal;
  DisplayMode displayMode_=DisplayMode::Normal;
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
  char permissionRequestId_[25]{},permissionSessionId_[25]{},permissionDescription_[65]{};
  char selectedSessionId_[40]{};
  char permissionOperation_[40]{},permissionProject_[20]{},permissionCategory_[24]{};
  AgentIdentity displayAgent_=AgentIdentity::TinyPhos;
  AgentIdentity permissionAgent_=AgentIdentity::TinyPhos;
  uint8_t permissionSelected_=2;
  bool permissionReviewOnly_=false;
  bool permissionNotice_=false;
  uint32_t permissionExpiresAt_=0;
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
  static bool handleRemoteState(AgentState state,AgentIdentity agent,
                                const SerialProtocolMessage& message,void* context);
  static bool handlePermissionMessage(const SerialProtocolMessage& message,void* context);
  bool onPermissionMessage(const SerialProtocolMessage& message);
  bool applyAgentState(AgentState state,AgentIdentity agent,const SerialProtocolMessage& message);
  void closePermission(bool sendCancel);
  void closeNotice();
  void drawPermissionScreen();
  bool permissionActive() const { return displayMode_==DisplayMode::Permission; }
  bool noticeActive() const { return displayMode_==DisplayMode::Notice; }
};
