#include "../src/transport/SerialProtocol.h"
#include <cassert>
#include <cstring>
#include <iostream>

int main() {
  SerialProtocolMessage message{};
  const char* valid="{\"event\":\"PermissionRequest\",\"v\":1,\"session_id\":\"s1\",\"type\":\"agent_event\",\"id\":\"evt-01\",\"meta\":{\"nested\":[true,2,null]}}";
  assert(serialProtocolParse(valid,std::strlen(valid),message));
  assert(message.version==1);
  assert(std::strcmp(message.id,"evt-01")==0);
  assert(std::strcmp(message.type,"agent_event")==0);

  const char* stateCommand="{\"v\":1,\"id\":\"s1\",\"type\":\"set_state\",\"state\":\"THINKING\"}";
  assert(serialProtocolParse(stateCommand,std::strlen(stateCommand),message));
  assert(message.hasState);
  assert(std::strcmp(message.state,"THINKING")==0);
  assert(!message.hasAgent);
  const char* identifiedState="{\"v\":1,\"id\":\"s2\",\"type\":\"set_state\",\"state\":\"IDLE\",\"agent\":\"CLAUDE_CODE\"}";
  assert(serialProtocolParse(identifiedState,std::strlen(identifiedState),message));
  assert(message.hasState && message.hasAgent);
  assert(std::strcmp(message.agent,"CLAUDE_CODE")==0);
  const char* longState="{\"v\":1,\"id\":\"s2\",\"type\":\"set_state\",\"state\":\"THINKING_BUT_INVALID_AND_TOO_LONG\"}";
  assert(serialProtocolParse(longState,std::strlen(longState),message));
  assert(message.hasState);
  assert(std::strcmp(message.state,"THINKING")!=0);
  const char* duplicateState="{\"v\":1,\"id\":\"s1\",\"type\":\"set_state\",\"state\":\"IDLE\",\"state\":\"ERROR\"}";
  assert(!serialProtocolParse(duplicateState,std::strlen(duplicateState),message));

  const char* escaped="{\"v\":1,\"id\":\"h1\",\"type\":\"hello\"}";
  assert(serialProtocolParse(escaped,std::strlen(escaped),message));
  assert(std::strcmp(message.type,"hello")==0);
  const char* version2="{\"v\":2,\"id\":\"h2\",\"type\":\"hello\"}";
  assert(serialProtocolParse(version2,std::strlen(version2),message));
  assert(message.version==2);

  const char* truncated="{\"v\":1,\"id\":\"x\",\"type\":\"hello\"";
  assert(!serialProtocolParse(truncated,std::strlen(truncated),message));
  const char* duplicate="{\"v\":1,\"id\":\"x\",\"id\":\"y\",\"type\":\"hello\"}";
  assert(!serialProtocolParse(duplicate,std::strlen(duplicate),message));
  const char* leadingZero="{\"v\":01,\"id\":\"x\",\"type\":\"hello\"}";
  assert(!serialProtocolParse(leadingZero,std::strlen(leadingZero),message));
  const char* unsafeId="{\"v\":1,\"id\":\"x\\nInjected\",\"type\":\"hello\"}";
  assert(!serialProtocolParse(unsafeId,std::strlen(unsafeId),message));
  assert(!serialProtocolSafeId("bad\\\"id"));

  std::cout << "Serial protocol envelope tests passed\n";
  return 0;
}
