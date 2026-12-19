#pragma once
#include <Arduino.h>
#include "SerialProtocol.h"
#include "../agent/AgentStateMachine.h"
#include "../../include/AgentIdentity.h"

enum class BridgeState : uint8_t { Disconnected, Handshaking, Connected };

class SerialTransport {
 public:
  using StateHandler = bool (*)(AgentState state,AgentIdentity agent,const SerialProtocolMessage& message,void* context);
  using PermissionHandler = bool (*)(const SerialProtocolMessage& message,void* context);
  void begin();
  void update(uint32_t now);
  void setStateHandler(StateHandler handler,void* context) { stateHandler_=handler; stateHandlerContext_=context; }
  void setPermissionHandler(PermissionHandler handler,void* context) { permissionHandler_=handler; permissionHandlerContext_=context; }
  bool sendPermissionResponse(const char* requestId,const char* sessionId,const char* choice);
  bool sendPermissionCancel(const char* requestId,const char* sessionId);
  void setStatusInfo(const char* imuState,uint32_t uptimeSeconds);
  void setRenderMetrics(float fps,uint32_t maxFrameUs,uint32_t fullScreenClears,uint32_t renders,uint32_t invalidations);
  BridgeState bridgeState() const { return bridgeState_; }
  const char* bridgeStateName() const;
  uint32_t rxErrors() const { return rxErrors_; }
  uint32_t txDrops() const { return txDrops_; }
  uint32_t serialTxCount() const { return serialTxCount_; }
  uint32_t serialRxCount() const { return serialRxCount_; }
  uint32_t handshakeCount() const { return handshakeCount_; }
  uint32_t timeoutCount() const { return timeoutCount_; }
 private:
  static constexpr size_t RxCapacity=320;
  static constexpr size_t TxCapacity=4;
  static constexpr size_t TxMessageCapacity=448;
  static constexpr size_t RxBudgetPerUpdate=64;
  struct TxMessage { char data[TxMessageCapacity]; uint16_t length,offset; };
  char rx_[RxCapacity]{};
  TxMessage tx_[TxCapacity]{};
  struct RecentRequest { char id[25]{}; char state[25]{}; char agent[25]{}; char error[24]{}; };
  RecentRequest recent_[8]{};
  uint8_t txHead_=0,txTail_=0,txCount_=0,recentCount_=0,recentNext_=0;
  size_t rxLength_=0;
  uint32_t lastRxAt_=0,lastHeartbeatAt_=0,handshakeAt_=0,rxErrors_=0,txDrops_=0;
  uint32_t serialTxCount_=0,serialRxCount_=0,handshakeCount_=0,timeoutCount_=0;
  uint32_t maxFrameUs_=0,fullScreenClears_=0,renderCount_=0,invalidationCount_=0;
  char pendingPermissionEventId_[25]{};
  bool pendingPermissionEventAck_=false;
  float fps_=0.0f;
  bool started_=false,discardingLine_=false,pendingHeartbeat_=false;
  char imuState_[20]="IMU_UNKNOWN";
  uint32_t uptimeSeconds_=0;
  BridgeState bridgeState_=BridgeState::Disconnected;
  StateHandler stateHandler_=nullptr;
  void* stateHandlerContext_=nullptr;
  PermissionHandler permissionHandler_=nullptr;
  void* permissionHandlerContext_=nullptr;

  void receiveByte(char c,uint32_t now);
  void processLine(uint32_t now);
  void queueError(const char* id,const char* code);
  void queueAck(const char* id,bool duplicate=false,bool hello=false);
  void queueStateAck(const char* id,const char* state,const char* agent,bool duplicate=false,
                     const SerialProtocolMessage* display=nullptr);
  void queuePermissionAck(const char* id,bool duplicate=false,bool cancel=false,bool notice=false);
  void queueStatus(const char* id);
  void queueText(const char* text);
  int8_t findRecent(const char* id) const;
  void remember(const char* id,const char* state=nullptr,const char* error=nullptr,const char* agent=nullptr);
  void flushTx();
};
