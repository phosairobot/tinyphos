#pragma once
#include <stddef.h>
#include <stdint.h>

struct SerialProtocolMessage {
  char id[25];
  char type[25];
  char state[25];
  char agent[25];
  char requestId[25];
  char sessionId[40];
  char description[65];
  char operation[40];
  char project[20];
  char category[24];
  char choice[25];
  char focusMode[16];
  uint16_t expiresInSeconds;
  uint8_t activeSessionCount,selectedSessionPosition;
  int version;
  bool hasState,hasAgent,hasRequestId,hasSessionId,hasDescription,hasOperation,hasProject,hasChoice,hasExpires;
  bool hasReviewOnly,reviewOnly,hasCategory;
  bool hasFocusMode,hasActiveSessionCount,hasSelectedSessionPosition;
  bool descriptionTruncated;
};

// Parses the common protocol envelope from a bounded, single-line JSON object.
// Unknown scalar or nested fields are skipped; duplicate envelope fields fail.
bool serialProtocolParse(const char* json,size_t length,SerialProtocolMessage& out);
bool serialProtocolSafeId(const char* id);
