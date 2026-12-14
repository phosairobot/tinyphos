#pragma once
#include <Arduino.h>

// Milestone 2 boundary: platform independent metadata; no transport is active in M1.
enum class AgentState : uint8_t { Offline, Idle, Thinking, Working, WaitingUser, Success, Error, Notification };
struct AgentEvent { AgentState state; uint32_t receivedAt; uint32_t eventId; };
