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
  const char* displayState="{\"v\":1,\"id\":\"snap1\",\"type\":\"set_state\",\"state\":\"WORKING\",\"agent\":\"CODEX\",\"project\":\"tinyphos\",\"session_id\":\"cx-opaque\",\"active_session_count\":5,\"selected_session_position\":3,\"focus_mode\":\"SESSION_LOCK\"}";
  assert(serialProtocolParse(displayState,std::strlen(displayState),message));
  assert(message.hasProject && message.hasSessionId && message.hasFocusMode);
  assert(message.activeSessionCount==5 && message.selectedSessionPosition==3);
  assert(!strcmp(message.project,"tinyphos") && !strcmp(message.focusMode,"SESSION_LOCK"));
  const char* outOfBounds="{\"v\":1,\"id\":\"snap2\",\"type\":\"set_state\",\"active_session_count\":100}";
  assert(!serialProtocolParse(outOfBounds,std::strlen(outOfBounds),message));
  const char* fractionalCount="{\"v\":1,\"id\":\"snap3\",\"type\":\"set_state\",\"active_session_count\":1.5}";
  assert(!serialProtocolParse(fractionalCount,std::strlen(fractionalCount),message));
  const char* longState="{\"v\":1,\"id\":\"s2\",\"type\":\"set_state\",\"state\":\"THINKING_BUT_INVALID_AND_TOO_LONG\"}";
  assert(serialProtocolParse(longState,std::strlen(longState),message));
  assert(message.hasState);
  assert(std::strcmp(message.state,"THINKING")!=0);
  const char* duplicateState="{\"v\":1,\"id\":\"s1\",\"type\":\"set_state\",\"state\":\"IDLE\",\"state\":\"ERROR\"}";
  assert(!serialProtocolParse(duplicateState,std::strlen(duplicateState),message));

  const char* escaped="{\"v\":1,\"id\":\"h1\",\"type\":\"hello\"}";
  assert(serialProtocolParse(escaped,std::strlen(escaped),message));
  assert(std::strcmp(message.type,"hello")==0);

  const char* permission="{\"v\":1,\"id\":\"usb-7\",\"type\":\"permission_request\",\"request_id\":\"req-7\",\"session_id\":\"sess-2\",\"agent\":\"CODEX\",\"description\":\"Simulated request\",\"expires_in_s\":45}";
  assert(serialProtocolParse(permission,std::strlen(permission),message));
  assert(message.hasRequestId && message.hasSessionId && message.hasAgent && message.hasDescription && message.hasExpires);
  assert(std::strcmp(message.requestId,"req-7")==0 && message.expiresInSeconds==45);
  const char* scopedPermission="{\"v\":1,\"id\":\"usb-9\",\"type\":\"permission_request\",\"request_id\":\"req-9\",\"session_id\":\"sess-2\",\"agent\":\"CLAUDE_CODE\",\"operation\":\"Read: src/main.py\",\"project\":\"sample\",\"description\":\"Read: src/main.py\",\"expires_in_s\":40}";
  assert(serialProtocolParse(scopedPermission,std::strlen(scopedPermission),message));
  assert(message.hasOperation && message.hasProject);
  assert(std::strcmp(message.operation,"Read: src/main.py")==0 && std::strcmp(message.project,"sample")==0);
  const char* reviewPermission="{\"v\":1,\"id\":\"usb-10\",\"type\":\"permission_request\",\"request_id\":\"req-10\",\"session_id\":\"sess-2\",\"agent\":\"CLAUDE_CODE\",\"operation\":\"Review required\",\"project\":\"sample\",\"review_only\":true,\"expires_in_s\":40}";
  assert(serialProtocolParse(reviewPermission,std::strlen(reviewPermission),message));
  assert(message.hasReviewOnly && message.reviewOnly);
  const char* categorizedReview="{\"v\":1,\"id\":\"usb-12\",\"type\":\"permission_request\",\"operation\":\"Review required\",\"project\":\"sample\",\"review_only\":true,\"category\":\"running_tests\"}";
  assert(serialProtocolParse(categorizedReview,std::strlen(categorizedReview),message));
  assert(message.hasCategory && std::strcmp(message.category,"running_tests")==0);
  const char* notice="{\"v\":1,\"id\":\"usb-13\",\"type\":\"permission_notice\",\"request_id\":\"notice-13\",\"session_id\":\"sess-2\",\"agent\":\"CODEX\",\"operation\":\"Review required\",\"project\":\"sample\",\"review_only\":true,\"category\":\"running_tests\",\"expires_in_s\":15}";
  assert(serialProtocolParse(notice,std::strlen(notice),message));
  assert(std::strcmp(message.type,"permission_notice")==0 && message.hasCategory && message.reviewOnly);
  const char* invalidReviewPermission="{\"v\":1,\"id\":\"usb-11\",\"type\":\"permission_request\",\"review_only\":\"true\"}";
  assert(!serialProtocolParse(invalidReviewPermission,std::strlen(invalidReviewPermission),message));
  const char* duplicateReviewPermission="{\"v\":1,\"id\":\"usb-12\",\"type\":\"permission_request\",\"review_only\":true,\"review_only\":false}";
  assert(!serialProtocolParse(duplicateReviewPermission,std::strlen(duplicateReviewPermission),message));
  const char* oversizedOperation="{\"v\":1,\"id\":\"usb-9\",\"type\":\"permission_request\",\"operation\":\"1234567890123456789012345678901234567890\"}";
  assert(!serialProtocolParse(oversizedOperation,std::strlen(oversizedOperation),message));
  const char* oversizedProject="{\"v\":1,\"id\":\"usb-9\",\"type\":\"permission_request\",\"project\":\"12345678901234567890\"}";
  assert(!serialProtocolParse(oversizedProject,std::strlen(oversizedProject),message));
  const char* duplicateRequest="{\"v\":1,\"id\":\"usb-8\",\"type\":\"permission_request\",\"request_id\":\"a\",\"request_id\":\"b\",\"session_id\":\"s\"}";
  assert(!serialProtocolParse(duplicateRequest,std::strlen(duplicateRequest),message));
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
