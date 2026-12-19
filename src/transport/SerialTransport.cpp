#include "SerialTransport.h"
#include "AppConfig.h"
#include <stdio.h>
#include <string.h>

namespace {
constexpr uint32_t PartialLineTimeoutMs=2000;
constexpr uint32_t HandshakeTimeoutMs=5000;
constexpr uint32_t HeartbeatTimeoutMs=6500;
}

void SerialTransport::begin() {
  Serial.begin(115200);
  started_=true;
  bridgeState_=BridgeState::Disconnected;
}

void SerialTransport::setStatusInfo(const char* imuState,uint32_t uptimeSeconds) {
  if (imuState) {
    strncpy(imuState_,imuState,sizeof(imuState_)-1);
    imuState_[sizeof(imuState_)-1]='\0';
  }
  uptimeSeconds_=uptimeSeconds;
}

void SerialTransport::setRenderMetrics(float fps,uint32_t maxFrameUs,uint32_t fullScreenClears,uint32_t renders,uint32_t invalidations) {
  fps_=fps; maxFrameUs_=maxFrameUs; fullScreenClears_=fullScreenClears;
  renderCount_=renders; invalidationCount_=invalidations;
}

const char* SerialTransport::bridgeStateName() const {
  switch (bridgeState_) {
    case BridgeState::Handshaking: return "HANDSHAKING";
    case BridgeState::Connected: return "CONNECTED";
    default: return "DISCONNECTED";
  }
}

void SerialTransport::update(uint32_t now) {
  if (!started_) return;
  size_t budget=RxBudgetPerUpdate;
  while (budget-- && Serial.available()>0) receiveByte(static_cast<char>(Serial.read()),now);
  if ((rxLength_ || discardingLine_) && now-lastRxAt_>=PartialLineTimeoutMs) {
    const bool overflow=discardingLine_;
    rxLength_=0; discardingLine_=false; ++rxErrors_;
    ++timeoutCount_;
    queueError("",overflow?"RX_OVERFLOW":"INCOMPLETE_LINE");
  }
  if (bridgeState_==BridgeState::Handshaking && pendingHeartbeat_ && now-handshakeAt_>=250) bridgeState_=BridgeState::Connected;
  if (bridgeState_==BridgeState::Handshaking && now-handshakeAt_>=HandshakeTimeoutMs) {
    bridgeState_=BridgeState::Disconnected;
    ++timeoutCount_;
  } else if (bridgeState_==BridgeState::Connected && now-lastHeartbeatAt_>=HeartbeatTimeoutMs) {
    bridgeState_=BridgeState::Disconnected;
    ++timeoutCount_;
  }
  flushTx();
}

void SerialTransport::receiveByte(char c,uint32_t now) {
  lastRxAt_=now;
  if (c=='\n') {
    if (discardingLine_) { discardingLine_=false; rxLength_=0; ++rxErrors_; queueError("","RX_OVERFLOW"); }
    else {
      if (rxLength_ && rx_[rxLength_-1]=='\r') --rxLength_;
      rx_[rxLength_]='\0';
      if (rxLength_) { ++serialRxCount_; processLine(now); }
      rxLength_=0;
    }
    return;
  }
  if (discardingLine_) return;
  if (rxLength_>=RxCapacity-1) { discardingLine_=true; rxLength_=0; return; }
  if (c=='\0') { discardingLine_=true; rxLength_=0; return; }
  rx_[rxLength_++]=c;
}

void SerialTransport::processLine(uint32_t now) {
  SerialProtocolMessage message{};
  if (!serialProtocolParse(rx_,rxLength_,message)) {
    ++rxErrors_; queueError("","INVALID_JSON"); return;
  }
  if (message.version!=1) { ++rxErrors_; queueError(message.id,"VERSION_UNSUPPORTED"); return; }

  if (!strcmp(message.type,"hello")) {
    recentCount_=recentNext_=0;
    for (auto& request : recent_) request = RecentRequest{};
    remember(message.id);
    bridgeState_=BridgeState::Handshaking; handshakeAt_=now; pendingHeartbeat_=false;
    ++handshakeCount_;
    queueAck(message.id,false,true);
    return;
  }
  if (!strcmp(message.type,"ack")) {
    if (pendingPermissionEventAck_ && !strcmp(message.id,pendingPermissionEventId_)) {
      pendingPermissionEventAck_=false;
      pendingPermissionEventId_[0]='\0';
      remember(message.id);
    }
    return;
  }
  const int8_t duplicateIndex=findRecent(message.id);
  if (duplicateIndex>=0) {
    const RecentRequest& previous=recent_[duplicateIndex];
    if (previous.error[0]) queueError(message.id,previous.error);
    else if (previous.state[0]) queueStateAck(message.id,previous.state,previous.agent,true);
    else queueAck(message.id,true);
    return;
  }

  if (!strcmp(message.type,"heartbeat")) {
    if (bridgeState_==BridgeState::Handshaking && now-handshakeAt_<=HandshakeTimeoutMs) {
      pendingHeartbeat_=true;
      lastHeartbeatAt_=now;
      remember(message.id);
      queueAck(message.id);
    } else if (bridgeState_==BridgeState::Connected) {
      lastHeartbeatAt_=now; remember(message.id); queueAck(message.id);
    } else { remember(message.id,nullptr,"HANDSHAKE_REQUIRED"); queueError(message.id,"HANDSHAKE_REQUIRED"); }
    return;
  }
  if (!strcmp(message.type,"get_status")) { remember(message.id); queueStatus(message.id); return; }
  if (!strcmp(message.type,"set_state")) {
    AgentState nextState;
    if (!message.hasState || !AgentStateMachine::parseState(message.state,nextState)) {
      remember(message.id,nullptr,"INVALID_STATE");
      queueError(message.id,"INVALID_STATE");
      return;
    }
    AgentIdentity identity=AgentIdentity::TinyPhos;
    if (message.hasAgent && !parseAgentIdentity(message.agent,identity)) {
      remember(message.id,nullptr,"INVALID_AGENT");
      queueError(message.id,"INVALID_AGENT");
      return;
    }
    const uint8_t displayFields=(message.hasProject?1:0)+(message.hasSessionId?1:0)+
        (message.hasFocusMode?1:0)+(message.hasActiveSessionCount?1:0)+
        (message.hasSelectedSessionPosition?1:0);
    if (displayFields && displayFields!=5) {
      remember(message.id,nullptr,"INVALID_DISPLAY"); queueError(message.id,"INVALID_DISPLAY"); return;
    }
    if (message.hasFocusMode && strcmp(message.focusMode,"AUTO_FOCUS") &&
        strcmp(message.focusMode,"SESSION_LOCK") && strcmp(message.focusMode,"MANUAL")) {
      remember(message.id,nullptr,"INVALID_DISPLAY"); queueError(message.id,"INVALID_DISPLAY"); return;
    }
    if (displayFields && (message.selectedSessionPosition>message.activeSessionCount ||
        (!strcmp(message.focusMode,"MANUAL") &&
         (message.project[0] || strcmp(message.sessionId,"none") || message.activeSessionCount ||
          message.selectedSessionPosition)) ||
        (strcmp(message.focusMode,"MANUAL") && !strcmp(message.sessionId,"none") &&
         message.selectedSessionPosition!=0))) {
      remember(message.id,nullptr,"INVALID_DISPLAY"); queueError(message.id,"INVALID_DISPLAY"); return;
    }
    if (message.hasSessionId && (!serialProtocolSafeId(message.sessionId) || strlen(message.sessionId)>39)) {
      remember(message.id,nullptr,"INVALID_DISPLAY"); queueError(message.id,"INVALID_DISPLAY"); return;
    }
    if (message.hasProject) for (const unsigned char* p=reinterpret_cast<const unsigned char*>(message.project);*p;p++)
      if (*p<32 || *p>=127) { remember(message.id,nullptr,"INVALID_DISPLAY"); queueError(message.id,"INVALID_DISPLAY"); return; }
    if (!stateHandler_ || !stateHandler_(nextState,identity,message,stateHandlerContext_)) {
      remember(message.id,nullptr,"STATE_HANDLER_UNAVAILABLE");
      queueError(message.id,"STATE_HANDLER_UNAVAILABLE");
      return;
    }
    const char* canonical=AgentStateMachine::stateToString(nextState);
    const char* wireAgent=agentIdentityWireName(identity);
    remember(message.id,canonical,nullptr,wireAgent);
    queueStateAck(message.id,canonical,wireAgent,false,&message);
    return;
  }
  if (!strcmp(message.type,"permission_request") || !strcmp(message.type,"permission_notice")) {
    const bool notice=!strcmp(message.type,"permission_notice");
    if (!message.hasRequestId || !message.hasSessionId || strlen(message.sessionId)>24 || !message.hasAgent ||
        !serialProtocolSafeId(message.requestId) || !serialProtocolSafeId(message.sessionId) ||
        (strcmp(message.agent,"CODEX") && strcmp(message.agent,"CLAUDE_CODE")) ||
        message.hasChoice || (notice && (!message.hasOperation || !message.hasProject ||
          !message.hasReviewOnly || !message.reviewOnly || !message.hasCategory)) ||
        !message.hasExpires || !permissionHandler_ || !permissionHandler_(message,permissionHandlerContext_)) {
      remember(message.id,nullptr,notice?"INVALID_PERMISSION_NOTICE":"INVALID_PERMISSION_REQUEST");
      queueError(message.id,notice?"INVALID_PERMISSION_NOTICE":"INVALID_PERMISSION_REQUEST");
      return;
    }
    remember(message.id);
    queuePermissionAck(message.id,false,false,notice);
    return;
  }
  if (!strcmp(message.type,"permission_cancel")) {
    if (!message.hasRequestId || !message.hasSessionId || strlen(message.sessionId)>24 || !serialProtocolSafeId(message.requestId) ||
        !serialProtocolSafeId(message.sessionId) || !permissionHandler_ ||
        !permissionHandler_(message,permissionHandlerContext_)) {
      remember(message.id,nullptr,"INVALID_PERMISSION_CANCEL"); queueError(message.id,"INVALID_PERMISSION_CANCEL");
      return;
    }
    remember(message.id); queuePermissionAck(message.id,false,true); return;
  }
  if (!strcmp(message.type,"agent_event") || !strcmp(message.type,"set_state") ||
      !strcmp(message.type,"notify") || !strcmp(message.type,"buzz")) {
    remember(message.id,nullptr,"NOT_IMPLEMENTED_IN_M2_1");
    queueError(message.id,"NOT_IMPLEMENTED_IN_M2_1"); return;
  }
  ++rxErrors_;
  remember(message.id,nullptr,"UNKNOWN_TYPE");
  queueError(message.id,"UNKNOWN_TYPE");
}

int8_t SerialTransport::findRecent(const char* id) const {
  for (uint8_t i=0;i<recentCount_;i++) if (!strcmp(recent_[i].id,id)) return static_cast<int8_t>(i);
  return -1;
}

void SerialTransport::remember(const char* id,const char* state,const char* error,const char* agent) {
  RecentRequest& entry=recent_[recentNext_];
  strncpy(entry.id,id,sizeof(entry.id)-1); entry.id[sizeof(entry.id)-1]='\0';
  if (state) { strncpy(entry.state,state,sizeof(entry.state)-1); entry.state[sizeof(entry.state)-1]='\0'; }
  if (agent) { strncpy(entry.agent,agent,sizeof(entry.agent)-1); entry.agent[sizeof(entry.agent)-1]='\0'; }
  if (error) { strncpy(entry.error,error,sizeof(entry.error)-1); entry.error[sizeof(entry.error)-1]='\0'; }
  recentNext_=(recentNext_+1)%8;
  if (recentCount_<8) ++recentCount_;
}

void SerialTransport::queueAck(const char* id,bool duplicate,bool hello) {
  char out[TxMessageCapacity];
  if (duplicate) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"duplicate\":true}",id);
  else if (hello) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"device\":\"tinyPhos\",\"firmware\":\"%s\",\"capabilities\":[\"agent_identity\",\"permission_ui\",\"permission_scope_display\",\"permission_review_only\",\"permission_categories\",\"permission_notice\",\"multi_session_display\"]}",id,AppConfig::FirmwareVersion);
  else snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"device\":\"tinyPhos\",\"firmware\":\"%s\"}",id,AppConfig::FirmwareVersion);
  queueText(out);
}

void SerialTransport::queuePermissionAck(const char* id,bool duplicate,bool cancel,bool notice) {
  char out[TxMessageCapacity];
  if (duplicate) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"duplicate\":true}",id);
  else if (cancel) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"permission_cancel\":true}",id);
  else if (notice) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"permission_notice\":true}",id);
  else snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"permission_request\":true}",id);
  queueText(out);
}

bool SerialTransport::sendPermissionResponse(const char* requestId,const char* sessionId,const char* choice) {
  if (!serialProtocolSafeId(requestId) || !serialProtocolSafeId(sessionId) || !choice) return false;
  if (strcmp(choice,"allow_once") && strcmp(choice,"deny") && strcmp(choice,"review_on_computer")) return false;
  char out[TxMessageCapacity];
  snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"perm-%s\",\"type\":\"permission_response\",\"request_id\":\"%s\",\"session_id\":\"%s\",\"choice\":\"%s\"}",requestId,requestId,sessionId,choice);
  if (strlen(out)>=sizeof(out)-1) return false;
  if (txCount_>=TxCapacity) { ++txDrops_; return false; }
  strncpy(pendingPermissionEventId_,"perm-",sizeof(pendingPermissionEventId_)-1);
  strncat(pendingPermissionEventId_,requestId,sizeof(pendingPermissionEventId_)-strlen(pendingPermissionEventId_)-1);
  pendingPermissionEventAck_=true;
  queueText(out);
  return true;
}

bool SerialTransport::sendPermissionCancel(const char* requestId,const char* sessionId) {
  if (!serialProtocolSafeId(requestId) || !serialProtocolSafeId(sessionId)) return false;
  char out[TxMessageCapacity];
  snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"cancel-%s\",\"type\":\"permission_cancel\",\"request_id\":\"%s\",\"session_id\":\"%s\"}",requestId,requestId,sessionId);
  if (strlen(out)>=sizeof(out)-1 || txCount_>=TxCapacity) { ++txDrops_; return false; }
  strncpy(pendingPermissionEventId_,"cancel-",sizeof(pendingPermissionEventId_)-1);
  strncat(pendingPermissionEventId_,requestId,sizeof(pendingPermissionEventId_)-strlen(pendingPermissionEventId_)-1);
  pendingPermissionEventAck_=true;
  queueText(out);
  return true;
}

void SerialTransport::queueStateAck(const char* id,const char* state,const char* agent,bool duplicate,
                                    const SerialProtocolMessage* display) {
  char out[TxMessageCapacity];
  if (display && display->hasFocusMode && display->hasActiveSessionCount &&
      display->hasSelectedSessionPosition && display->hasSessionId)
    snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"state\":\"%s\",\"agent\":\"%s\",\"session_id\":\"%s\",\"active_session_count\":%u,\"selected_session_position\":%u,\"focus_mode\":\"%s\"%s}",id,state,agent,display->sessionId,display->activeSessionCount,display->selectedSessionPosition,display->focusMode,duplicate?",\"duplicate\":true":"");
  else if (duplicate) snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"state\":\"%s\",\"agent\":\"%s\",\"duplicate\":true}",id,state,agent);
  else snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"ack\",\"state\":\"%s\",\"agent\":\"%s\"}",id,state,agent);
  queueText(out);
}

void SerialTransport::queueStatus(const char* id) {
  char out[TxMessageCapacity];
  snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"status\",\"device\":\"tinyPhos\",\"firmware\":\"%s\",\"bridge\":\"%s\",\"imu\":\"%s\",\"uptime_s\":%lu,\"rx_errors\":%lu,\"metrics\":{\"fps\":%.1f,\"max_frame_us\":%lu,\"full_screen_clears\":%lu,\"render_count\":%lu,\"render_invalidations\":%lu,\"serial_tx_count\":%lu,\"serial_rx_count\":%lu,\"handshake_count\":%lu,\"timeout_count\":%lu}}",
    id,AppConfig::FirmwareVersion,bridgeStateName(),imuState_,static_cast<unsigned long>(uptimeSeconds_),static_cast<unsigned long>(rxErrors_),
    static_cast<double>(fps_),static_cast<unsigned long>(maxFrameUs_),static_cast<unsigned long>(fullScreenClears_),
    static_cast<unsigned long>(renderCount_),static_cast<unsigned long>(invalidationCount_),static_cast<unsigned long>(serialTxCount_),
    static_cast<unsigned long>(serialRxCount_),static_cast<unsigned long>(handshakeCount_),static_cast<unsigned long>(timeoutCount_));
  queueText(out);
}

void SerialTransport::queueError(const char* id,const char* code) {
  char out[TxMessageCapacity];
  snprintf(out,sizeof(out),"{\"v\":1,\"id\":\"%s\",\"type\":\"error\",\"code\":\"%s\"}",id,code);
  queueText(out);
}

void SerialTransport::queueText(const char* text) {
  if (txCount_>=TxCapacity) { ++txDrops_; return; }
  TxMessage& message=tx_[txHead_];
  const size_t length=strlen(text);
  if (length>=sizeof(message.data)) { ++txDrops_; return; }
  memcpy(message.data,text,length); message.data[length]='\n'; message.length=length+1; message.offset=0;
  txHead_=(txHead_+1)%TxCapacity; ++txCount_;
}

void SerialTransport::flushTx() {
  if (!Serial || !txCount_) return;
  TxMessage& message=tx_[txTail_];
  const int writable=Serial.availableForWrite();
  if (writable<=0) return;
  const size_t remaining=message.length-message.offset;
  const size_t chunk=static_cast<size_t>(writable)<remaining?static_cast<size_t>(writable):remaining;
  const size_t sent=Serial.write(reinterpret_cast<const uint8_t*>(message.data+message.offset),chunk);
  message.offset+=sent;
  if (message.offset>=message.length) { txTail_=(txTail_+1)%TxCapacity; --txCount_; ++serialTxCount_; }
}
