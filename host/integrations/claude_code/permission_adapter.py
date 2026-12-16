#!/usr/bin/env python3
"""Fail-open PermissionRequest adapter, independent of lifecycle events."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_STDIN = 2 * 1024 * 1024
HTTP_TIMEOUT_SECONDS = 75
DEFAULT_BRIDGE = "http://127.0.0.1:8765"
HOOK_EVENT = "PermissionRequest"
SAFE_COMMANDS = {
    "printf tinyPhos-approval-test": "Bash: printf tinyPhos-approval-test",
}


def session_alias(raw_session_id):
    digest = hashlib.sha256(b"tinyphos:claude-code:session:" + raw_session_id.encode("utf-8")).hexdigest()
    # Firmware stores a session ID in 24 bytes including the NUL terminator.
    return "cc-" + digest[:20]


def lifecycle_session_alias(raw_session_id):
    digest = hashlib.sha256(b"tinyphos:claude-code:session:" + raw_session_id.encode("utf-8")).hexdigest()
    return "cc-" + digest[:24]


def normalize_request(payload, project_root):
    if not isinstance(payload, dict) or payload.get("hook_event_name") != HOOK_EVENT:
        return None
    raw_session = payload.get("session_id")
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if (not isinstance(raw_session, str) or not raw_session.strip() or len(raw_session) > 256
            or any(ord(char) < 32 for char in raw_session)):
        return None
    if tool_name != "Bash" or not isinstance(tool_input, dict):
        return None
    if set(tool_input) - {"command", "description"}:
        return None
    command = tool_input.get("command")
    label = SAFE_COMMANDS.get(command) if isinstance(command, str) else None
    if not label or len(label) > 39 or not label.isascii():
        return None
    try:
        project = Path(project_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if not project.is_dir():
        return None
    return {
        "source": "claude-code",
        # Firmware reserves seven characters for the longest async event prefix
        # ("cancel-") inside its 25-byte ID field. Keep this ID at 17 chars.
        "request_id": "p-" + secrets.token_hex(8)[:15],
        "session_id": session_alias(raw_session.strip()),
        "lifecycle_session_id": lifecycle_session_alias(raw_session.strip()),
        "agent": "CLAUDE_CODE",
        "description": label,
        "expires_in_s": 40,
        "project_root": str(project),
    }


def normalize_cancel(payload, project_root):
    if not isinstance(payload, dict) or payload.get("hook_event_name") not in ("Interrupt", "SessionEnd"):
        return None
    raw_session = payload.get("session_id")
    if not isinstance(raw_session, str) or not raw_session.strip() or len(raw_session) > 256:
        return None
    try:
        project = Path(project_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if not project.is_dir():
        return None
    return {"event": payload["hook_event_name"],
            "session_id": lifecycle_session_alias(raw_session.strip()),
            "project_root": str(project)}


def decision_output(result):
    if not isinstance(result, dict):
        return ""
    decision = result.get("decision")
    if decision not in ("ALLOW_ONCE", "DENY"):
        return ""
    behavior = "allow" if decision == "ALLOW_ONCE" else "deny"
    output = {"hookSpecificOutput": {
        "hookEventName": HOOK_EVENT,
        "decision": {"behavior": behavior},
    }}
    if behavior == "deny":
        output["hookSpecificOutput"]["decision"]["message"] = "Denied on tinyPhos"
    return json.dumps(output, separators=(",", ":"))


def _loopback_base():
    base = os.environ.get("TINYPHOS_BRIDGE_URL", DEFAULT_BRIDGE).rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 8765) or parsed.path not in ("", "/")):
        return None
    return "http://" + parsed.netloc


def _post_local_json(path, value, base=None, timeout=HTTP_TIMEOUT_SECONDS):
    base = base or _loopback_base()
    if not base or not value:
        return None
    try:
        with urllib.request.urlopen(base + "/api/v1/session", timeout=1.0) as response:
            token_payload = json.loads(response.read(4096).decode("utf-8"))
        token = token_payload.get("token") if isinstance(token_payload, dict) else None
        if not isinstance(token, str) or not token:
            return ""
        encoded = json.dumps(value, separators=(",", ":")).encode("utf-8")
        http_request = urllib.request.Request(
            base + path, data=encoded, method="POST",
            headers={"Content-Type": "application/json", "X-TinyPhos-Token": token},
        )
        with urllib.request.urlopen(http_request, timeout=timeout) as response:
            return json.loads(response.read(4096).decode("utf-8"))
    except (OSError, ValueError, TypeError, urllib.error.URLError):
        return None


def request_decision(request, base=None):
    result = _post_local_json("/api/v1/claude-permission", request, base)
    return decision_output(result)


def cancel_session(payload, project_root, base=None):
    request = normalize_cancel(payload, project_root)
    if request is None:
        return False
    result = _post_local_json("/api/v1/claude-permission/cancel", request, base, timeout=1.0)
    return isinstance(result, dict) and result.get("cancelled") is True


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_STDIN + 1)
        if len(raw) > MAX_STDIN:
            return 0
        payload = json.loads(raw.decode("utf-8"))
        if isinstance(payload, dict) and payload.get("hook_event_name") in ("Interrupt", "SessionEnd"):
            cancel_session(payload, args.project_root)
            return 0
        request = normalize_request(payload, args.project_root)
        if not request:
            return 0
        if args.debug:
            print(f"[tinyPhos permission] event={HOOK_EVENT} session={request['session_id']}",
                  file=sys.stderr, flush=True)
        output = request_decision(request)
        if output:
            sys.stdout.write(output + "\n")
        return 0
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
