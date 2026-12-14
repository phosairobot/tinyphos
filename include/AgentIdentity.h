#pragma once
#include <stdint.h>
#include <string.h>

enum class AgentIdentity : uint8_t { TinyPhos, ClaudeCode, Codex, Auto };

inline const char* agentIdentityName(AgentIdentity identity) {
  switch (identity) {
    case AgentIdentity::ClaudeCode: return "CLAUDE CODE";
    case AgentIdentity::Codex: return "CODEX";
    case AgentIdentity::Auto: return "AUTO";
    case AgentIdentity::TinyPhos:
    default: return "tinyPhos";
  }
}

inline const char* agentIdentityWireName(AgentIdentity identity) {
  switch (identity) {
    case AgentIdentity::ClaudeCode: return "CLAUDE_CODE";
    case AgentIdentity::Codex: return "CODEX";
    case AgentIdentity::Auto: return "AUTO";
    case AgentIdentity::TinyPhos:
    default: return "tinyPhos";
  }
}

inline bool parseAgentIdentity(const char* text, AgentIdentity& identity) {
  if (!text) return false;
  if (!strcmp(text, "tinyPhos")) identity=AgentIdentity::TinyPhos;
  else if (!strcmp(text, "CLAUDE_CODE")) identity=AgentIdentity::ClaudeCode;
  else if (!strcmp(text, "CODEX")) identity=AgentIdentity::Codex;
  else if (!strcmp(text, "AUTO")) identity=AgentIdentity::Auto;
  else return false;
  return true;
}
