"""Claude-specific hook schema allowlist and mapping to generic lifecycle signals."""
from __future__ import annotations

import re
import uuid

from lifecycle import LifecycleEvent
from .compat import BASE_SUPPORTED_EVENTS


ALLOWED_FIELDS = {"source", "session_id", "event", "event_id", "notification_type",
                  "tool_name", "tool_use_id", "agent_id", "project_name"}
KNOWN_EVENTS = set(BASE_SUPPORTED_EVENTS) | {"Interrupt"}
_SAFE_ID = re.compile(r"^[A-Za-z0-9_.:-]+$")
INTERACTION_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
WAITING_NOTIFICATIONS = {"permission_prompt", "elicitation_dialog", "elicitation_url_dialog",
                         "agent_needs_input"}
IDLE_NOTIFICATIONS = {"idle_prompt"}


def _bounded_string(payload, name, maximum, required=False, safe=False):
    value = payload.get(name, "")
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{name} is required")
    if len(value) > maximum:
        raise ValueError(f"{name} is too long")
    if safe and value and not _SAFE_ID.fullmatch(value):
        raise ValueError(f"{name} contains unsupported characters")
    return value


def normalize_claude_event(payload):
    if not isinstance(payload, dict):
        raise ValueError("event payload must be a JSON object")
    extra = set(payload) - ALLOWED_FIELDS
    if extra:
        raise ValueError("unsupported event fields")
    if payload.get("source") != "claude-code":
        raise ValueError("source must be claude-code")
    event_name = _bounded_string(payload, "event", 40, required=True)
    if event_name not in KNOWN_EVENTS:
        raise ValueError("unsupported Claude Code hook event")
    session_id = _bounded_string(payload, "session_id", 80, required=True, safe=True)
    event_id = _bounded_string(payload, "event_id", 80, safe=True) or uuid.uuid4().hex
    notification_type = _bounded_string(payload, "notification_type", 64, safe=True)
    tool_name = _bounded_string(payload, "tool_name", 64, safe=True)
    tool_use_id = _bounded_string(payload, "tool_use_id", 96, safe=True)
    agent_id = _bounded_string(payload, "agent_id", 96, safe=True)
    project_name = _bounded_string(payload, "project_name", 48)
    if any(ord(char) < 32 or char in "/\\" for char in project_name) or project_name in (".", ".."):
        raise ValueError("project_name contains unsupported characters")

    kind = _map_kind(event_name, notification_type, tool_name)
    return LifecycleEvent("claude-code", session_id, event_id, kind, event_name,
                          tool_name=tool_name, tool_use_id=tool_use_id, agent_id=agent_id,
                          project_name=project_name)


def _map_kind(event, notification_type, tool_name):
    if event == "SessionStart": return "session_started"
    if event == "UserPromptSubmit": return "turn_started"
    if event == "PreToolUse":
        return "interaction_waiting" if tool_name in INTERACTION_TOOLS else "tool_started"
    if event == "PostToolUse": return "tool_finished"
    if event == "PostToolUseFailure": return "tool_failed"
    if event == "PermissionRequest": return "permission_waiting"
    if event == "PermissionDenied": return "permission_denied"
    if event == "Elicitation": return "interaction_waiting"
    if event == "ElicitationResult": return "turn_started"
    if event == "Notification":
        if notification_type in WAITING_NOTIFICATIONS: return "notification_waiting"
        if notification_type in IDLE_NOTIFICATIONS: return "notification_idle"
        # A subagent completion notification is informational; only Claude's
        # Stop hook represents the end of the foreground assistant turn.
        if notification_type == "quota_auto_resume_fired": return "turn_started"
        return "notification"
    if event == "SubagentStart": return "agent_started"
    if event == "SubagentStop": return "agent_finished"
    if event == "TaskCompleted": return "task_completed"
    if event == "Stop": return "turn_finished"
    if event == "StopFailure": return "turn_failed"
    if event == "Interrupt": return "interrupted"
    if event == "SessionEnd": return "session_ended"
    raise ValueError("unsupported Claude Code hook event")
