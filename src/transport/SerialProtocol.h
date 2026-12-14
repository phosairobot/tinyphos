#pragma once
#include <stddef.h>
#include <stdint.h>

struct SerialProtocolMessage {
  char id[25];
  char type[25];
  char state[25];
  char agent[25];
  int version;
  bool hasState;
  bool hasAgent;
};

// Parses the common protocol envelope from a bounded, single-line JSON object.
// Unknown scalar or nested fields are skipped; duplicate envelope fields fail.
bool serialProtocolParse(const char* json,size_t length,SerialProtocolMessage& out);
bool serialProtocolSafeId(const char* id);
