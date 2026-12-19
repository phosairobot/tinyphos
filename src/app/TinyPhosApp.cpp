#include "TinyPhosApp.h"
#include "AppConfig.h"
#include "../../include/AgentVisualProfiles.h"
#include "../audio/SoundProfiles.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

namespace {
const uint16_t Colors[]={TFT_CYAN,TFT_BLUE,TFT_GREEN,TFT_MAGENTA,TFT_ORANGE};
void drawLine(TFT_eSPI& display,const char* text,int16_t y) { display.drawString(text,2,y,1); }
I2CProbeResult& probeFor(I2CBusScanResult& scan,uint8_t address) { return address==0x18 ? scan.address18 : scan.address19; }
const I2CProbeResult& probeFor(const I2CBusScanResult& scan,uint8_t address) { return address==0x18 ? scan.address18 : scan.address19; }
void formatProbePair(char* out,size_t size,const char* busName,const I2CBusScanResult& scan) {
  const I2CProbeResult& p18=scan.address18;
  const I2CProbeResult& p19=scan.address19;
  char left[32],right[32];
  const I2CProbeResult* probes[]={&p18,&p19}; const uint8_t addresses[]={0x18,0x19};
  char* fields[]={left,right};
  for (uint8_t i=0;i<2;i++) {
    const I2CProbeResult& p=*probes[i];
    if (p.scanResult==0xFF) snprintf(fields[i],32,"%02X S:--",addresses[i]);
    else if (p.scanResult!=0) snprintf(fields[i],32,"%02X S:%u NOACK",addresses[i],static_cast<unsigned>(p.scanResult));
    else if (p.registerResult!=0) snprintf(fields[i],32,"%02X S:0 R:%u",addresses[i],static_cast<unsigned>(p.registerResult));
    else if (!p.readOk) snprintf(fields[i],32,"%02X S:0 R:0 READERR",addresses[i]);
    else snprintf(fields[i],32,"%02X S:0 R:0 ID:%02X %s",addresses[i],p.whoAmI,p.whoAmI==0x33?"OK":"BAD");
  }
  snprintf(out,size,"%s %s | %s",busName,left,right);
}
}

void TinyPhosApp::begin() {
  display_.begin(); display_.setRotation(3);
  randomSeed(analogRead(A0));
  const AgentVisualProfile& initialProfile=agentVisualProfile(agentState_.getState());
  eyes_.setColor(initialProfile.orbitColor565());
  eyes_.setExpression(toEyeExpression(initialProfile.futureExpression));
  eyes_.begin(display_);
  agentDisplay_.setState(agentState_.getState(),initialProfile.orbitColor565());
  agentDisplay_.begin(display_);
  buttons_.begin();
  joystick_.begin();
  if (AppConfig::BuzzerEnabled) buzzer_.begin(AppConfig::BuzzerPin);
  transport_.setStateHandler(&TinyPhosApp::handleRemoteState,this);
  transport_.setPermissionHandler(&TinyPhosApp::handlePermissionMessage,this);
  if (AppConfig::SerialTransportDiagnosticEnabled) transport_.begin();
  mode_=DiagnosticMode::Normal;
  motionInitialized_=initializeSensor();
  const uint32_t now=millis();
  syntheticStarted_=now; lastFrame_=now; lastFpsAt_=now;
  lastStatusDraw_=now;
}

bool TinyPhosApp::handleRemoteState(AgentState state,AgentIdentity agent,
                                    const SerialProtocolMessage& message,void* context) {
  return static_cast<TinyPhosApp*>(context)->applyAgentState(state,agent,message);
}

bool TinyPhosApp::handlePermissionMessage(const SerialProtocolMessage& message,void* context) {
  return static_cast<TinyPhosApp*>(context)->onPermissionMessage(message);
}

bool TinyPhosApp::onPermissionMessage(const SerialProtocolMessage& message) {
  if (!strcmp(message.type,"permission_cancel")) {
    if ((!permissionActive() && !noticeActive()) || strcmp(permissionRequestId_,message.requestId) ||
        strcmp(permissionSessionId_,message.sessionId)) return true;
    if (noticeActive()) closeNotice();
    else closePermission(false);
    return true;
  }
  if (mode_!=DiagnosticMode::Normal) return false;
  const bool informationalNotice=!strcmp(message.type,"permission_notice");
  if (permissionActive()) return informationalNotice; // Approval remains visible; informational notices are safely dropped.
  if (message.descriptionTruncated || (message.hasOperation!=message.hasProject)) return false;
  AgentIdentity agent;
  if (!parseAgentIdentity(message.agent,agent) || agent==AgentIdentity::TinyPhos || agent==AgentIdentity::Auto) return false;
  const char* operation=message.hasOperation?message.operation:(message.hasDescription?message.description:"Review on Computer");
  const char* project=message.hasProject?message.project:"Control Center";
  const bool reviewOnly=message.hasReviewOnly && message.reviewOnly;
  const char* category=message.hasCategory?PermissionScreen::categoryLabel(message.category):nullptr;
  if (reviewOnly && (!message.hasOperation || !message.hasProject || strcmp(operation,"Review required"))) return false;
  if (informationalNotice && (!reviewOnly || !message.hasCategory || !category)) return false;
  if (message.hasCategory && (!reviewOnly || !category)) return false;
  if (!*operation || !*project || strlen(operation)>39 || strlen(project)>19) return false;
  for (const unsigned char* p=reinterpret_cast<const unsigned char*>(operation);*p;p++)
    if (*p<32 || *p>=127) return false;
  for (const unsigned char* p=reinterpret_cast<const unsigned char*>(project);*p;p++)
    if (*p<32 || *p>=127) return false;
  strncpy(permissionRequestId_,message.requestId,sizeof(permissionRequestId_)-1);
  strncpy(permissionSessionId_,message.sessionId,sizeof(permissionSessionId_)-1);
  strncpy(permissionDescription_,message.hasDescription?message.description:operation,sizeof(permissionDescription_)-1);
  strncpy(permissionOperation_,operation,sizeof(permissionOperation_)-1);
  strncpy(permissionProject_,project,sizeof(permissionProject_)-1);
  if (category) strncpy(permissionCategory_,category,sizeof(permissionCategory_)-1);
  else permissionCategory_[0]='\0';
  permissionAgent_=agent;
  permissionReviewOnly_=reviewOnly;
  permissionNotice_=informationalNotice;
  permissionSelected_=reviewOnly?0:2; // Review is the only choice for undisplayable operations.
  permissionExpiresAt_=millis()+static_cast<uint32_t>(message.expiresInSeconds)*1000UL;
  displayMode_=informationalNotice?DisplayMode::Notice:DisplayMode::Permission;
  agentDisplay_.setAgent(permissionAgent_);
  display_.fillScreen(TFT_BLACK);
  drawPermissionScreen();
  return true;
}

void TinyPhosApp::closePermission(bool sendCancel) {
  if (!permissionActive()) return;
  if (sendCancel) transport_.sendPermissionCancel(permissionRequestId_,permissionSessionId_);
  displayMode_=DisplayMode::Normal;
  permissionRequestId_[0]=permissionSessionId_[0]=permissionDescription_[0]='\0';
  permissionOperation_[0]=permissionProject_[0]=permissionCategory_[0]='\0';
  permissionReviewOnly_=false;
  permissionNotice_=false;
  eyes_.clearAndInvalidate();
  eyes_.update(millis());
  agentDisplay_.setAgent(displayAgent_);
  agentDisplay_.invalidate();
  agentDisplay_.update();
}

void TinyPhosApp::closeNotice() {
  if (!noticeActive()) return;
  displayMode_=DisplayMode::Normal;
  permissionRequestId_[0]=permissionSessionId_[0]=permissionDescription_[0]='\0';
  permissionOperation_[0]=permissionProject_[0]=permissionCategory_[0]='\0';
  permissionReviewOnly_=false;
  permissionNotice_=false;
  eyes_.clearAndInvalidate();
  eyes_.update(millis());
  agentDisplay_.setAgent(displayAgent_);
  agentDisplay_.invalidate();
  agentDisplay_.update();
}

void TinyPhosApp::drawPermissionScreen() {
  PermissionScreen::draw(display_,permissionAgent_,permissionProject_,permissionOperation_,permissionSelected_,permissionReviewOnly_,
                         permissionCategory_[0]?permissionCategory_:nullptr,permissionNotice_);
}

bool TinyPhosApp::applyAgentState(AgentState state,AgentIdentity agent,
                                  const SerialProtocolMessage& message) {
  const bool changed=agentState_.setState(state);
  const bool applyProfile=shouldApplyAgentVisualProfile(changed,remoteProfileActive_);
  remoteProfileActive_=true;
  displayAgent_=agent;
  if (message.hasSessionId) {
    strncpy(selectedSessionId_,message.sessionId,sizeof(selectedSessionId_)-1);
    selectedSessionId_[sizeof(selectedSessionId_)-1]='\0';
  } else {
    selectedSessionId_[0]='\0';
  }
  agentDisplay_.setAgent(agent);
  agentDisplay_.setState(state,agentVisualProfile(state).orbitColor565());
  if (message.hasProject) agentDisplay_.setProject(message.project);
  else agentDisplay_.setProject("");
  if (message.hasActiveSessionCount && message.hasSelectedSessionPosition && message.hasFocusMode)
    agentDisplay_.setSessions(message.activeSessionCount,message.selectedSessionPosition,message.focusMode);
  else
    agentDisplay_.setSessions(0,0,"MANUAL");
  if (applyProfile) {
    const AgentVisualProfile& profile=agentVisualProfile(state);
    eyes_.setColor(profile.orbitColor565());
    eyes_.setExpression(toEyeExpression(profile.futureExpression));
  }
  if (changed && AppConfig::BuzzerEnabled) {
    pendingSoundPattern_=soundProfileForState(state).pattern;
    pendingAudioTransition_=true;
  }
  return true;
}

void TinyPhosApp::scanI2CBus(TwoWire& bus,I2CBusScanResult& result) {
  result=I2CBusScanResult();
  bus.begin();
  bus.setClock(100000UL);
  for (uint8_t address=0x01;address<=0x7E;address++) {
    bus.beginTransmission(address);
    const uint8_t endResult=bus.endTransmission();
    if (address==0x18 || address==0x19) probeFor(result,address).scanResult=endResult;
    if (endResult!=0) continue;
    ++result.foundCount;
    if (result.storedCount<sizeof(result.addresses)) result.addresses[result.storedCount++]=address;
    else result.overflow=true;
    if (address==0x18 || address==0x19) probeWhoAmI(bus,address,probeFor(result,address));
  }
}

void TinyPhosApp::probeWhoAmI(TwoWire& bus,uint8_t address,I2CProbeResult& result) {
  bus.beginTransmission(address);
  bus.write(0x0F);
  result.registerResult=bus.endTransmission(false);
  if (result.registerResult!=0) return;
  const uint8_t received=bus.requestFrom(address,static_cast<uint8_t>(1));
  if (received!=1 || !bus.available()) return;
  result.whoAmI=static_cast<uint8_t>(bus.read());
  result.readOk=true;
}

void TinyPhosApp::selectSensorFromScan() {
  const I2CBusScanResult* scans[]={&wire1Scan_,&wireScan_};
  for (uint8_t b=0;b<2;b++) {
    for (uint8_t a=0;a<2;a++) {
      const uint8_t address=a==0 ? 0x18 : 0x19;
      const I2CProbeResult& p=probeFor(*scans[b],address);
      if (b==0 && address==AppConfig::Lis3dhAddress && p.scanResult==0 && p.readOk && p.whoAmI==0x33) {
        sensorBus_=&Wire1; sensorAddress_=AppConfig::Lis3dhAddress; imuCode_=ImuDiagnosticCode::NotInitialized; return;
      }
    }
  }
  for (uint8_t b=0;b<2;b++) for (uint8_t a=0;a<2;a++) {
    const I2CProbeResult& p=probeFor(*scans[b],a==0?0x18:0x19);
    if (p.scanResult==0 && (!p.readOk || p.registerResult!=0)) { imuCode_=ImuDiagnosticCode::I2cReadFailed; return; }
  }
  for (uint8_t b=0;b<2;b++) for (uint8_t a=0;a<2;a++) {
    const I2CProbeResult& p=probeFor(*scans[b],a==0?0x18:0x19);
    if (p.scanResult==0 && p.readOk && p.whoAmI!=0x33) { imuCode_=ImuDiagnosticCode::WhoMismatch; return; }
  }
  imuCode_=ImuDiagnosticCode::I2cNoDevice;
}

bool TinyPhosApp::initializeSensor() {
  if (motionInitialized_) return true;
  // The collaudato unit is fixed at Wire1 / 0x18. Scanning every I2C
  // address is a maintenance action and must not delay the normal boot path.
  sensorBus_=&Wire1; sensorAddress_=AppConfig::Lis3dhAddress;
  if (!motion_.begin(Wire1,AppConfig::Lis3dhAddress)) { imuCode_=ImuDiagnosticCode::InitFailed; return false; }
  motionInitialized_=true;
  imuCode_=ImuDiagnosticCode::NoSamples;
  return true;
}

void TinyPhosApp::dumpScanToSerial() {
  if (serialScanDumped_ || !Serial) return;
  serialScanDumped_=true;
  Serial.println("# tinyPhos I2C scan @100kHz");
  const I2CBusScanResult* scans[]={&wire1Scan_,&wireScan_};
  const char* names[]={"Wire1","Wire"};
  for (uint8_t b=0;b<2;b++) {
    Serial.print("# "); Serial.print(names[b]); Serial.print(" ACK count="); Serial.println(scans[b]->foundCount);
    Serial.print("#   addresses:");
    for (uint8_t i=0;i<scans[b]->storedCount;i++) { Serial.print(" 0x"); Serial.print(scans[b]->addresses[i],HEX); }
    if (scans[b]->overflow) Serial.print(" ...");
    Serial.println();
    const uint8_t candidates[]={0x18,0x19};
    for (uint8_t i=0;i<2;i++) {
      const uint8_t a=candidates[i]; const I2CProbeResult& p=probeFor(*scans[b],a);
      Serial.print("#   0x"); Serial.print(a,HEX); Serial.print(" scan endTransmission="); Serial.print(p.scanResult);
      if (p.scanResult==0) {
        Serial.print(" WHO pointer endTransmission="); Serial.print(p.registerResult);
        if (p.readOk) { Serial.print(" WHO_AM_I=0x"); Serial.print(p.whoAmI,HEX); Serial.print(p.whoAmI==0x33?" LIS3DH":" MISMATCH"); }
        else Serial.print(" WHO read failed");
      }
      Serial.println();
    }
  }
  Serial.print("# Selected sensor: ");
  if (sensorBus_) { Serial.print(sensorBus_==&Wire1?"Wire1":"Wire"); Serial.print(" 0x"); Serial.println(sensorAddress_,HEX); }
  else Serial.println("none");
}

const char* TinyPhosApp::imuCodeName() const {
  switch (imuCode_) {
    case ImuDiagnosticCode::I2cNoDevice: return "I2C_NO_DEVICE";
    case ImuDiagnosticCode::I2cReadFailed: return "I2C_READ_FAILED";
    case ImuDiagnosticCode::WhoMismatch: return "WHO_AM_I_MISMATCH";
    case ImuDiagnosticCode::InitFailed: return "IMU_INIT_FAILED";
    case ImuDiagnosticCode::NotInitialized: return "SCAN_ONLY_NOT_INIT";
    case ImuDiagnosticCode::NoSamples: return "IMU_NO_SAMPLES";
    default: return "IMU_OK";
  }
}

const char* TinyPhosApp::modeName() const {
  switch (mode_) {
    case DiagnosticMode::Normal: return "NORMAL";
    case DiagnosticMode::I2cScan: return "I2C_SCAN";
    case DiagnosticMode::RawImu: return "RAW_IMU";
    case DiagnosticMode::SyntheticGaze: return "SYNTHETIC_GAZE";
    case DiagnosticMode::MotionDebug: return "MOTION_DEBUG";
    default: return "USB_DEBUG";
  }
}

void TinyPhosApp::setDiagnosticMode(DiagnosticMode mode,uint32_t now) {
  const DiagnosticMode previous=mode_;
  mode_=mode;
  if (mode_==DiagnosticMode::I2cScan) {
    scanI2CBus(Wire1,wire1Scan_);
    scanI2CBus(Wire,wireScan_);
    selectSensorFromScan();
    if (sensorBus_) imuCode_=ImuDiagnosticCode::NotInitialized;
  }
  if (mode_==DiagnosticMode::Normal && previous!=DiagnosticMode::Normal) {
    eyes_.clearAndInvalidate();
    eyes_.setStyle(static_cast<EyeStyle>(style_));
    eyes_.update(now);
    agentDisplay_.invalidate();
  }
  if (mode_==DiagnosticMode::SyntheticGaze) syntheticStarted_=now;
  if (mode_==DiagnosticMode::RawImu) rawNeutralCaptured_=false;
  if (mode_==DiagnosticMode::Normal || mode_==DiagnosticMode::RawImu || mode_==DiagnosticMode::MotionDebug) initializeSensor();
}

void TinyPhosApp::makeSyntheticGaze(uint32_t now) {
  static const float positions[][2]={{0,0},{1,0},{0,0},{-1,0},{0,0},{0,-1},{0,0},{0,1}};
  const uint32_t elapsed=(now-syntheticStarted_)%16000UL;
  if (elapsed<8000) { const uint8_t i=elapsed/1000; gaze_.x=positions[i][0]; gaze_.y=positions[i][1]; }
  else if (elapsed<12000) { const float phase=(elapsed-8000)*6.2831853f/4000.0f; gaze_.x=cosf(phase); gaze_.y=sinf(phase); }
  else { const float phase=(elapsed-12000)*6.2831853f*4.0f/1000.0f; gaze_.x=sinf(phase); gaze_.y=0.0f; }
}

void TinyPhosApp::makeRawGaze(uint32_t now) {
  if (!motion_.hasSample()) { gaze_.x=0; gaze_.y=0; return; }
  if (!rawNeutralCaptured_) {
    if (motion_.sampleAgeMs(now)>AppConfig::RawNeutralFreshnessMs) { gaze_.x=0; gaze_.y=0; return; }
    rawNeutral_=motion_.raw(); rawNeutralCaptured_=true;
  }
  const float sensorX=constrain((motion_.raw().at(AppConfig::GazeXAxis)-rawNeutral_.at(AppConfig::GazeXAxis))*2.0f*AppConfig::GazeXSign,-1.0f,1.0f);
  const float sensorY=constrain((motion_.raw().at(AppConfig::GazeYAxis)-rawNeutral_.at(AppConfig::GazeYAxis))*2.0f*AppConfig::GazeYSign,-1.0f,1.0f);
  MotionConfig mapping; mapping.swapXY=AppConfig::GazeSwapXY;
  const GazePair mapped=motionApplyGazeMapping(sensorX,sensorY,mapping);
  gaze_.x=mapped.x; gaze_.y=mapped.y;
  if (motion_.output().flatNeutral) gaze_.x=gaze_.y=0.0f;
}

void TinyPhosApp::update(uint32_t now) {
  agentState_.update();
  if (AppConfig::BuzzerEnabled) {
    if (pendingAudioTransition_) {
      // Start audio on the next loop pass. The state ACK was queued and
      // handed to USB by SerialTransport in the previous pass.
      buzzer_.playPattern(pendingSoundPattern_,now);
      pendingAudioTransition_=false;
    }
    buzzer_.update(now);
  }
  if (mode_==DiagnosticMode::I2cScan) dumpScanToSerial();
  else if (mode_==DiagnosticMode::SyntheticGaze) makeSyntheticGaze(now);
  else if (motionInitialized_) {
    if (mode_==DiagnosticMode::RawImu) {
      const bool sampled=motion_.readDirectAxes(now);
      if (sampled) imuCode_=ImuDiagnosticCode::Ok;
      else if (motion_.directReadFailed()) imuCode_=ImuDiagnosticCode::I2cReadFailed;
      makeRawGaze(now);
      if (rawCalibrationPending_ && motion_.calibrationStatus()!=CalibrationStatus::Calibrating) {
        if (motion_.calibrationStatus()==CalibrationStatus::CalOk) { rawNeutral_=motion_.rawNeutral(); rawNeutralCaptured_=true; }
        rawCalibrationPending_=false;
      }
      if (!motion_.directReadFailed() && (!motion_.hasSample() || motion_.sampleAgeMs(now)>1000)) imuCode_=ImuDiagnosticCode::NoSamples;
      if (sampled && now-lastRawLogAt_>=250 && Serial) {
        lastRawLogAt_=now;
        const MotionVector& raw=motion_.raw();
        Serial.print("# RAW_IMU X:"); Serial.print(raw.x,3); Serial.print(" Y:"); Serial.print(raw.y,3);
        Serial.print(" Z:"); Serial.print(raw.z,3); Serial.print(" MAG:"); Serial.print(sqrtf(raw.x*raw.x+raw.y*raw.y+raw.z*raw.z),3);
        Serial.print(" g COUNT:"); Serial.print(motion_.sampleCount()); Serial.print(" RATE:"); Serial.print(motion_.sampleRateHz(),1); Serial.println(" Hz");
        const Lis3dhRegisters& regs=motion_.registers();
        Serial.print("# LIS3DH ID:"); Serial.print(regs.whoAmI,HEX); Serial.print(" CTRL1:"); Serial.print(regs.ctrl1,HEX);
        Serial.print(" CTRL4:"); Serial.print(regs.ctrl4,HEX); Serial.print(" STATUS:"); Serial.println(regs.status,HEX);
      }
    } else {
      Gaze processed; processed.x=0; processed.y=0;
      if (motion_.update(now,processed)) imuCode_=ImuDiagnosticCode::Ok;
      gaze_.x=motion_.output().targetX; gaze_.y=motion_.output().targetY;
      if (!motion_.hasSample() || motion_.sampleAgeMs(now)>1000) imuCode_=ImuDiagnosticCode::NoSamples;
    }
  } else {
    gaze_.x=0; gaze_.y=0;
  }
  eyes_.setGaze(gaze_.x,gaze_.y);

  ButtonEvent event{};
  while (buttons_.update(now,event)) {
    if (event.id==ButtonId::A && event.type==ButtonEventType::LongPress) {
      const uint8_t next=(static_cast<uint8_t>(mode_)+1)%6;
      setDiagnosticMode(static_cast<DiagnosticMode>(next),now);
    } else if (event.type==ButtonEventType::ShortPress) {
      if (event.id==ButtonId::A) { style_=(style_+1)%static_cast<uint8_t>(EyeStyle::Count); eyes_.setStyle(static_cast<EyeStyle>(style_)); }
      else if (event.id==ButtonId::B) {
        color_=(color_+1)%5;
        if (!remoteProfileActive_) {
          eyes_.setColor(Colors[color_]);
          agentDisplay_.setState(agentState_.getState(),Colors[color_]);
        }
      }
      else if (event.id==ButtonId::C) {
        if ((mode_==DiagnosticMode::RawImu || mode_==DiagnosticMode::Normal || mode_==DiagnosticMode::MotionDebug) && motion_.hasSample()) {
          motion_.calibrate();
          rawCalibrationPending_=mode_==DiagnosticMode::RawImu;
        }
      }
    } else if (event.id==ButtonId::C && event.type==ButtonEventType::LongPress) {
      if (AppConfig::BuzzerEnabled) buzzer_.setMuted(!buzzer_.isMuted());
    }
  }

  const JoystickEvent joystickEvent=joystick_.update(now);
  if (noticeActive()) {
    if (joystickEvent==JoystickEvent::Press || joystickEvent==JoystickEvent::Left) closeNotice();
    if (noticeActive() && static_cast<int32_t>(now-permissionExpiresAt_)>=0) closeNotice();
  } else if (permissionActive()) {
    if (joystickEvent==JoystickEvent::Up && permissionSelected_>0) {
      const uint8_t previous=permissionSelected_--;
      PermissionScreen::drawSelection(display_,previous,permissionSelected_);
    }
    else if (joystickEvent==JoystickEvent::Down && permissionSelected_<(permissionReviewOnly_?0:2)) {
      const uint8_t previous=permissionSelected_++;
      PermissionScreen::drawSelection(display_,previous,permissionSelected_,permissionReviewOnly_?1:3);
    }
    else if (joystickEvent==JoystickEvent::Left) closePermission(true);
    else if (joystickEvent==JoystickEvent::Press) {
      const char* choices[]={"allow_once","deny","review_on_computer"};
      const char* choice=permissionReviewOnly_?"review_on_computer":choices[permissionSelected_];
      if (transport_.sendPermissionResponse(permissionRequestId_,permissionSessionId_,choice)) closePermission(false);
    }
    if (permissionActive() && static_cast<int32_t>(now-permissionExpiresAt_)>=0) closePermission(true);
  }

  if (now-lastFrame_>=AppConfig::FrameIntervalMs) {
    lastFrame_=now;
    const uint32_t rendersBefore=eyes_.renderCount();
    const uint32_t frameStartedUs=micros();
    eyes_.update(now,displayMode_==DisplayMode::Normal);
    const uint32_t frameTimeUs=micros()-frameStartedUs;
    if (frameTimeUs>maxFrameTimeUs_) maxFrameTimeUs_=frameTimeUs;
    if (eyes_.renderCount()!=rendersBefore) ++framesSinceFps_;
  }
  if (now-lastFpsAt_>=1000) { fps_=framesSinceFps_*1000.0f/(now-lastFpsAt_); framesSinceFps_=0; lastFpsAt_=now; }
  if (AppConfig::SerialTransportDiagnosticEnabled) {
    transport_.setStatusInfo(imuCodeName(),now/1000UL);
    transport_.setRenderMetrics(fps_,maxFrameTimeUs_,eyes_.fullScreenClearCount(),eyes_.renderCount(),eyes_.invalidationCount());
    transport_.update(now);
  }
  if (displayMode_==DisplayMode::Normal && mode_==DiagnosticMode::Normal) agentDisplay_.update();
  if (displayMode_==DisplayMode::Normal && mode_!=DiagnosticMode::Normal && now-lastStatusDraw_>=200) { lastStatusDraw_=now; drawStatus(now); }
}

void TinyPhosApp::drawStatus(uint32_t now) {
  if (mode_==DiagnosticMode::Normal) return;
  display_.setTextColor(TFT_WHITE,TFT_BLACK);
  display_.fillRect(0,0,320,40,TFT_BLACK); display_.fillRect(0,196,320,44,TFT_BLACK);
  char line[112];
  snprintf(line,sizeof(line),"tinyPhos %s",AppConfig::FirmwareVersion); drawLine(display_,line,0);
  snprintf(line,sizeof(line),"BUILD %s %s",__DATE__,__TIME__); drawLine(display_,line,8);
  snprintf(line,sizeof(line),"MODE %s | %s",modeName(),imuCodeName()); drawLine(display_,line,16);
  snprintf(line,sizeof(line),"USB BRIDGE %s",transport_.bridgeStateName()); drawLine(display_,line,24);
  snprintf(line,sizeof(line),"RX ERRORS %lu TX DROPS %lu",static_cast<unsigned long>(transport_.rxErrors()),static_cast<unsigned long>(transport_.txDrops())); drawLine(display_,line,32);

  if (mode_==DiagnosticMode::I2cScan) {
    char w1[66],w[66]; uint8_t used=0;
    used=snprintf(w1,sizeof(w1),"Wire1 ACK %u:",wire1Scan_.foundCount);
    for (uint8_t i=0;i<wire1Scan_.storedCount && used<sizeof(w1)-8;i++) used+=snprintf(w1+used,sizeof(w1)-used," %02X",wire1Scan_.addresses[i]);
    if (wire1Scan_.overflow && used<sizeof(w1)-5) snprintf(w1+used,sizeof(w1)-used," ...");
    used=snprintf(w,sizeof(w),"Wire ACK %u:",wireScan_.foundCount);
    for (uint8_t i=0;i<wireScan_.storedCount && used<sizeof(w)-8;i++) used+=snprintf(w+used,sizeof(w)-used," %02X",wireScan_.addresses[i]);
    if (wireScan_.overflow && used<sizeof(w)-5) snprintf(w+used,sizeof(w)-used," ...");
    drawLine(display_,w1,198); drawLine(display_,w,206);
    formatProbePair(line,sizeof(line),"W1",wire1Scan_); drawLine(display_,line,214);
    formatProbePair(line,sizeof(line),"W",wireScan_); drawLine(display_,line,222);
    if (sensorBus_) snprintf(line,sizeof(line),"LIS3DHTR %s 0x%02X | A long: RAW_IMU",sensorBus_==&Wire1?"Wire1":"Wire",sensorAddress_);
    else snprintf(line,sizeof(line),"Sensor not identified | A long: RAW_IMU");
    drawLine(display_,line,230);
    return;
  }

  if (mode_==DiagnosticMode::UsbDebug) {
    snprintf(line,sizeof(line),"BRIDGE %s",transport_.bridgeStateName()); drawLine(display_,line,198);
    snprintf(line,sizeof(line),"RX ERRORS %lu",static_cast<unsigned long>(transport_.rxErrors())); drawLine(display_,line,206);
    snprintf(line,sizeof(line),"TX DROPS %lu",static_cast<unsigned long>(transport_.txDrops())); drawLine(display_,line,214);
    snprintf(line,sizeof(line),"USB CDC 115200 JSONL v1"); drawLine(display_,line,222);
    snprintf(line,sizeof(line),"A long: next | C short: calibrate"); drawLine(display_,line,230);
    return;
  }

  const MotionVector& r=motion_.raw();
  const MotionOutput& o=motion_.output();
  const float magnitude=sqrtf(r.x*r.x+r.y*r.y+r.z*r.z);
  const uint32_t age=motion_.sampleAgeMs(now);
  if (mode_==DiagnosticMode::RawImu) {
    const Lis3dhRegisters& regs=motion_.registers();
    snprintf(line,sizeof(line),"XYZ %+.2f %+.2f %+.2f | %.2f g",r.x,r.y,r.z,magnitude); drawLine(display_,line,198);
    snprintf(line,sizeof(line),"READ TRY %lu | NEW VALID %lu",(unsigned long)motion_.readAttemptCount(),(unsigned long)motion_.sampleCount()); drawLine(display_,line,206);
    snprintf(line,sizeof(line),"RATE %.1fHz AGE %lums | G %+.1f %+.1f",motion_.sampleRateHz(),(unsigned long)age,gaze_.x,gaze_.y); drawLine(display_,line,214);
    snprintf(line,sizeof(line),"ID %02X CTRL1 %02X CTRL4 %02X ST %02X",regs.whoAmI,regs.ctrl1,regs.ctrl4,regs.status); drawLine(display_,line,222);
    const char* cal=motion_.calibrationStatus()==CalibrationStatus::Calibrating?"CALIBRATING":
      (motion_.calibrationStatus()==CalibrationStatus::CalFailed?"CAL_FAILED":"CAL_OK");
    snprintf(line,sizeof(line),"%s | %s%s",imuCodeName(),cal,motion_.output().flatNeutral?" | FLAT":""); drawLine(display_,line,230);
  } else if (mode_==DiagnosticMode::MotionDebug) {
    snprintf(line,sizeof(line),"R %+.1f %+.1f %+.1f | G %+.1f %+.1f %+.1f",r.x,r.y,r.z,o.gravity.x,o.gravity.y,o.gravity.z); drawLine(display_,line,198);
    snprintf(line,sizeof(line),"D %+.1f %+.1f %+.1f | T %+.2f %+.2f",o.dynamic.x,o.dynamic.y,o.dynamic.z,o.tiltX,o.tiltY); drawLine(display_,line,206);
    snprintf(line,sizeof(line),"S %+.2f %+.2f | TG %+.2f %+.2f",o.shakeX,o.shakeY,o.targetX,o.targetY); drawLine(display_,line,214);
    snprintf(line,sizeof(line),"RENDER %+.2f %+.2f | PX %d %d",eyes_.effectiveGazeX(),eyes_.effectiveGazeY(),eyes_.pupilOffsetX(),eyes_.pupilOffsetY()); drawLine(display_,line,222);
    snprintf(line,sizeof(line),"%s %s | %.1fHz %.0fFPS",imuCodeName(),motion_.output().flatNeutral?"FLAT":"",motion_.sampleRateHz(),fps_); drawLine(display_,line,230);
  } else {
    snprintf(line,sizeof(line),"RAW %+.2f %+.2f %+.2f | MAG %.2f g",r.x,r.y,r.z,magnitude); drawLine(display_,line,198);
    snprintf(line,sizeof(line),"SAMPLES %lu | RATE %.1f Hz",(unsigned long)motion_.sampleCount(),motion_.sampleRateHz()); drawLine(display_,line,206);
    snprintf(line,sizeof(line),"AGE %lu ms | %s",(unsigned long)age,imuCodeName()); drawLine(display_,line,214);
    snprintf(line,sizeof(line),"GAZE %+.2f %+.2f | PX %d %d",eyes_.effectiveGazeX(),eyes_.effectiveGazeY(),eyes_.pupilOffsetX(),eyes_.pupilOffsetY()); drawLine(display_,line,222);
    snprintf(line,sizeof(line),"FPS %.1f | A long: scan/synthetic",fps_); drawLine(display_,line,230);
  }
}
