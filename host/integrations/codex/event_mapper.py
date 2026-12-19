"""Allowlisted Codex hook schema and lifecycle mapping."""
import re
import uuid

from lifecycle import LifecycleEvent

EVENTS = {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
          "PermissionRequest", "Stop", "SessionEnd", "Interrupt"}
ALLOWED_FIELDS = {"source", "session_id", "event_id", "hook_event_name", "tool_name",
                  "tool_use_id", "project_name"}
SAFE = re.compile(r"^[A-Za-z0-9_.:-]+$")


def normalize_codex_event(payload):
    if not isinstance(payload, dict):
        raise ValueError("Codex event must be a JSON object")
    if set(payload) - ALLOWED_FIELDS:
        raise ValueError("unsupported Codex event fields")
    if payload.get("source") != "codex":
        raise ValueError("source must be codex")
    if set(payload) - ALLOWED_FIELDS:
        raise ValueError("unsupported Codex event fields")
    if payload.get("source") != "codex":
        raise ValueError("source must be codex")
    name, session = payload.get("hook_event_name"), payload.get("session_id")
    if name not in EVENTS:
        raise ValueError("unsupported Codex hook event")
    if not isinstance(session, str) or not session or len(session) > 80 or not SAFE.fullmatch(session):
        raise ValueError("invalid Codex session identifier")
    tool_id = payload.get("tool_use_id", "")
    if not isinstance(tool_id, str) or len(tool_id) > 96 or (tool_id and not SAFE.fullmatch(tool_id)):
        tool_id = ""
    tool_name = payload.get("tool_name", "")
    if not isinstance(tool_name, str) or len(tool_name) > 64 or not SAFE.fullmatch(tool_name):
        tool_name = ""
    project_name = payload.get("project_name", "")
    if (not isinstance(project_name, str) or len(project_name) > 48
            or any(ord(char) < 32 or char in "/\\" for char in project_name)
            or project_name in (".", "..")):
        raise ValueError("invalid project name")
    kind = {
        "SessionStart": "session_started", "UserPromptSubmit": "turn_started",
        "PreToolUse": "tool_started", "PostToolUse": "tool_finished",
        "PermissionRequest": "permission_waiting", "Stop": "turn_finished",
        "SessionEnd": "session_ended", "Interrupt": "interrupted",
    }[name]
    event_id = payload.get("event_id")
    if not isinstance(event_id, str) or not SAFE.fullmatch(event_id): event_id = uuid.uuid4().hex
    return LifecycleEvent("codex", session, event_id, kind, name,
                          tool_name=tool_name, tool_use_id=tool_id,
                          project_name=project_name)
