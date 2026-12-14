#include "mocks/Arduino.h"
#include "../src/transport/SerialTransport.h"
#include "../src/agent/AgentStateMachine.h"
#include "../include/AppConfig.h"
#include <cassert>
#include <cstring>
#include <iostream>

TestSerial Serial;
struct Context { AgentStateMachine machine; AgentIdentity identity=AgentIdentity::TinyPhos; unsigned calls=0; };
bool handleState(AgentState state,AgentIdentity identity,void* context) {
  Context* value=static_cast<Context*>(context);
  value->machine.setState(state);
  value->identity=identity;
  ++value->calls;
  return true;
}

int main() {
  SerialTransport transport;
  Context context;
  transport.setStateHandler(handleState,&context);
  transport.begin();
  Serial.feed("{\"v\":1,\"id\":\"h1\",\"type\":\"hello\"}\n");
  transport.update(1);
  const std::string expectedHelloAck=std::string("{\"v\":1,\"id\":\"h1\",\"type\":\"ack\",\"device\":\"tinyPhos\",\"firmware\":\"")+
    AppConfig::FirmwareVersion+"\",\"capabilities\":[\"agent_identity\"]}\n";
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
