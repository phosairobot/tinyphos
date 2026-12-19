#include "mocks/Arduino.h"
#include "../src/transport/SerialTransport.h"
#include "../src/agent/AgentStateMachine.h"
#include "../include/AppConfig.h"
#include <cassert>
#include <cstring>
#include <iostream>

TestSerial Serial;
struct Context { AgentStateMachine machine; AgentIdentity identity=AgentIdentity::TinyPhos; unsigned calls=0; unsigned permissionCalls=0; unsigned noticeCalls=0; bool permissionActive=false; bool noticeActive=false; char request[25]{},session[25]{},category[24]{},displaySession[25]{},project[20]{},focus[16]{}; uint8_t count=0,position=0; };
bool handleState(AgentState state,AgentIdentity identity,const SerialProtocolMessage& message,void* context) {
  Context* value=static_cast<Context*>(context);
  value->machine.setState(state);
  value->identity=identity;
  if (message.hasSessionId) strncpy(value->displaySession,message.sessionId,sizeof(value->displaySession)-1);
  if (message.hasProject) strncpy(value->project,message.project,sizeof(value->project)-1);
  if (message.hasFocusMode) strncpy(value->focus,message.focusMode,sizeof(value->focus)-1);
  value->count=message.activeSessionCount; value->position=message.selectedSessionPosition;
  ++value->calls;
  return true;
}
bool handlePermission(const SerialProtocolMessage& message,void* context) {
  Context* value=static_cast<Context*>(context);
  if (!strcmp(message.type,"permission_cancel")) {
    if (value->permissionActive && !strcmp(value->request,message.requestId) && !strcmp(value->session,message.sessionId))
      value->permissionActive=false;
    if (value->noticeActive && !strcmp(value->request,message.requestId) && !strcmp(value->session,message.sessionId))
      value->noticeActive=false;
    return true; // Mismatched cancels are ignored safely.
  }
  if (!strcmp(message.type,"permission_notice")) {
    if (value->permissionActive) return true; // Approval UI has display priority.
    value->noticeActive=true; ++value->noticeCalls;
    strncpy(value->request,message.requestId,sizeof(value->request)-1);
    strncpy(value->session,message.sessionId,sizeof(value->session)-1);
    if (message.hasCategory) strncpy(value->category,message.category,sizeof(value->category)-1);
    return true;
  }
  if (value->noticeActive) value->noticeActive=false; // Interactive approval preempts an informational notice.
  if (value->permissionActive) return false;
  value->permissionActive=true; ++value->permissionCalls;
  strncpy(value->request,message.requestId,sizeof(value->request)-1);
  strncpy(value->session,message.sessionId,sizeof(value->session)-1);
  if (message.hasCategory) strncpy(value->category,message.category,sizeof(value->category)-1);
  else value->category[0]='\0';
  return true;
}

int main() {
  SerialTransport transport;
  Context context;
  transport.setStateHandler(handleState,&context);
  transport.setPermissionHandler(handlePermission,&context);
  transport.begin();
  Serial.feed("{\"v\":1,\"id\":\"h1\",\"type\":\"hello\"}\n");
  transport.update(1);
  const std::string expectedHelloAck=std::string("{\"v\":1,\"id\":\"h1\",\"type\":\"ack\",\"device\":\"tinyPhos\",\"firmware\":\"")+
    AppConfig::FirmwareVersion+"\",\"capabilities\":[\"agent_identity\",\"permission_ui\",\"permission_scope_display\",\"permission_review_only\",\"permission_categories\",\"permission_notice\",\"multi_session_display\"]}\n";
  assert(Serial.output==expectedHelloAck); // Full production parse -> queueAck -> TX queue -> USB flush path.
  Serial.clearOutput();
  const char* command="{\"v\":1,\"id\":\"s1\",\"type\":\"set_state\",\"state\":\"THINKING\"}\n";
  Serial.feed(command); transport.update(2);
  assert(context.machine.getState()==AgentState::THINKING);
  assert(context.identity==AgentIdentity::TinyPhos);
  assert(context.calls==1);
  assert(Serial.output.find("\"id\":\"s1\",\"type\":\"ack\",\"state\":\"THINKING\",\"agent\":\"tinyPhos\"")!=std::string::npos);
  Serial.clearOutput();

  Serial.feed(command); transport.update(3);
  assert(context.calls==1);
  assert(Serial.output.find("\"state\":\"THINKING\",\"agent\":\"tinyPhos\",\"duplicate\":true")!=std::string::npos);
  Serial.clearOutput();

  Serial.feed("{\"v\":1,\"id\":\"bad1\",\"type\":\"set_state\",\"state\":\"THINK\"}\n");
  transport.update(4);
  assert(context.machine.getState()==AgentState::THINKING);
  assert(context.calls==1);
  assert(Serial.output.find("\"code\":\"INVALID_STATE\"")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"s2\",\"type\":\"set_state\",\"state\":\"THINKING\",\"agent\":\"CODEX\"}\n");
  transport.update(5);
  transport.update(6);
  assert(context.machine.getState()==AgentState::THINKING);
  assert(context.identity==AgentIdentity::Codex);
  assert(context.calls==2);
  assert(Serial.output.find("\"state\":\"THINKING\",\"agent\":\"CODEX\"")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"bad-agent\",\"type\":\"set_state\",\"state\":\"IDLE\",\"agent\":\"OTHER\"}\n");
  transport.update(7);
  transport.update(8);
  assert(context.calls==2);
  assert(Serial.output.find("\"code\":\"INVALID_AGENT\"")!=std::string::npos);
  Serial.clearOutput();

  Serial.feed("{\"v\":1,\"id\":\"snap1\",\"type\":\"set_state\",\"state\":\"THINKING\",\"agent\":\"CODEX\",\"project\":\"sample-project\",\"session_id\":\"cx-first\",\"active_session_count\":2,\"selected_session_position\":1,\"focus_mode\":\"AUTO_FOCUS\"}\n");
  for (uint32_t now=9;now<14;++now) transport.update(now);
  assert(context.calls==3 && !strcmp(context.displaySession,"cx-first"));
  assert(!strcmp(context.project,"sample-project") && context.count==2 && context.position==1);
  assert(Serial.output.find("\"session_id\":\"cx-first\"")!=std::string::npos);
  assert(Serial.output.find("\"focus_mode\":\"AUTO_FOCUS\"")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"snap2\",\"type\":\"set_state\",\"state\":\"THINKING\",\"agent\":\"CODEX\",\"project\":\"sample-project\",\"session_id\":\"cx-second\",\"active_session_count\":2,\"selected_session_position\":2,\"focus_mode\":\"SESSION_LOCK\"}\n");
  for (uint32_t now=14;now<19;++now) transport.update(now);
  assert(context.calls==4 && !strcmp(context.displaySession,"cx-second"));
  assert(context.position==2 && !strcmp(context.focus,"SESSION_LOCK"));
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"snap-bad\",\"type\":\"set_state\",\"state\":\"IDLE\",\"focus_mode\":\"UNSAFE\"}\n");
  for (uint32_t now=19;now<24;++now) transport.update(now);
  assert(context.calls==4 && Serial.output.find("INVALID_DISPLAY")!=std::string::npos);
  Serial.clearOutput();

  const char* permission="{\"v\":1,\"id\":\"p1\",\"type\":\"permission_request\",\"request_id\":\"req1\",\"session_id\":\"sess1\",\"agent\":\"CLAUDE_CODE\",\"operation\":\"Review required\",\"project\":\"sample\",\"review_only\":true,\"category\":\"git_pull\",\"expires_in_s\":45}\n";
  Serial.feed(permission); for (uint32_t now=12;now<20;now++) transport.update(now);
  assert(context.permissionActive && context.permissionCalls==1);
  assert(std::strcmp(context.category,"git_pull")==0);
  assert(Serial.output.find("\"id\":\"p1\",\"type\":\"ack\",\"permission_request\":true")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed(permission); for (uint32_t now=20;now<28;now++) transport.update(now); // Duplicate USB transaction does not reopen the prompt.
  assert(context.permissionCalls==1 && Serial.output.find("\"duplicate\":true")!=std::string::npos);
  Serial.clearOutput();
  assert(transport.sendPermissionResponse("req1","sess1","review_on_computer"));
  transport.update(18);
  assert(Serial.output.find("\"type\":\"permission_response\"")!=std::string::npos);
  assert(Serial.output.find("\"choice\":\"review_on_computer\"")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"perm-req1\",\"type\":\"ack\"}\n");
  transport.update(19);
  assert(Serial.output.empty()); // Async response ACK is consumed without a reply loop.
  Serial.feed("{\"v\":1,\"id\":\"cx\",\"type\":\"permission_cancel\",\"request_id\":\"wrong\",\"session_id\":\"sess1\"}\n");
  transport.update(20); transport.update(21);
  assert(context.permissionActive);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"c1\",\"type\":\"permission_cancel\",\"request_id\":\"req1\",\"session_id\":\"sess1\"}\n");
  transport.update(22); transport.update(23);
  assert(!context.permissionActive && Serial.output.find("\"permission_cancel\":true")!=std::string::npos);
  Serial.clearOutput();
  const char* notice="{\"v\":1,\"id\":\"n1\",\"type\":\"permission_notice\",\"request_id\":\"notice1\",\"session_id\":\"sess1\",\"agent\":\"CLAUDE_CODE\",\"operation\":\"Review required\",\"project\":\"sample\",\"review_only\":true,\"category\":\"running_tests\",\"expires_in_s\":15}\n";
  Serial.feed(notice); for (uint32_t now=24;now<28;now++) transport.update(now);
  assert(context.noticeActive && context.noticeCalls==1 && context.permissionCalls==1);
  assert(Serial.output.find("\"permission_notice\":true")!=std::string::npos);
  assert(Serial.output.find("permission_response")==std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"old1\",\"type\":\"permission_request\",\"request_id\":\"req2\",\"session_id\":\"sess1\",\"agent\":\"CODEX\",\"description\":\"Legacy permission\",\"expires_in_s\":45}\n");
  for (uint32_t now=28;now<32;now++) transport.update(now);
  assert(context.permissionActive && context.permissionCalls==2);
  assert(!context.noticeActive); // Interactive approvals preempt informational notices.
  assert(context.category[0]=='\0'); // Older hosts omit categories and keep the generic review surface.
  assert(Serial.output.find("\"permission_request\":true")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"c2\",\"type\":\"permission_cancel\",\"request_id\":\"req2\",\"session_id\":\"sess1\"}\n");
  transport.update(28); transport.update(29);
  assert(!context.permissionActive);
  Serial.clearOutput();
  assert(!transport.sendPermissionResponse("bad id","sess1","allow_once"));

  Serial.feed("{\"v\":1,\"id\":\"bad2\",\"type\":\"set_state\"}\n");
  transport.update(9);
  assert(Serial.output.find("\"code\":\"INVALID_STATE\"")!=std::string::npos);
  Serial.clearOutput();
  Serial.feed("{\"v\":1,\"id\":\"bad3\",\"type\":\"set_state\",\"state\":\"THINKING_BUT_INVALID_AND_TOO_LONG\"}\n");
  transport.update(10);
  transport.update(11); // RX is deliberately budgeted across application iterations.
  assert(Serial.output.find("\"code\":\"INVALID_STATE\"")!=std::string::npos);
  std::cout << "Serial transport state command tests passed\n";
}
