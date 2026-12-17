#!/usr/bin/env python3
"""Fail-open Codex PermissionRequest adapter for tinyPhos interactive review."""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integrations.claude_code.permission_classifier import classify_permission

MAX_STDIN = 2 * 1024 * 1024
HOOK_EVENT = "PermissionRequest"
DEFAULT_BRIDGE = "http://127.0.0.1:8765"


def _digest(raw_session_id):
    return hashlib.sha256(b"tinyphos:codex:session:" + raw_session_id.encode("utf-8")).hexdigest()


def session_alias(raw_session_id):
    return "cx-" + _digest(raw_session_id)[:20]


def lifecycle_session_alias(raw_session_id):
    return "cx-" + _digest(raw_session_id)[:24]


def normalize_request(payload, project_root):
    if not isinstance(payload, dict) or payload.get("hook_event_name") != HOOK_EVENT:
        return None
    raw_session = payload.get("session_id")
    if (not isinstance(raw_session, str) or not raw_session.strip() or len(raw_session) > 256
            or any(ord(char) < 32 for char in raw_session)):
        return None
    try:
        project = Path(project_root).expanduser().resolve(strict=True)
        if not project.is_dir():
            return None
        classified = classify_permission(payload, project)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if classified is None:
        return None
    operation = classified["operation"]
    return {
        "source": "codex", "request_id": "p-" + secrets.token_hex(8)[:15],
        "session_id": session_alias(raw_session.strip()),
        "lifecycle_session_id": lifecycle_session_alias(raw_session.strip()),
        "agent": "CODEX", "classification": classified["classification"],
        "presentation_category": classified["presentation_category"],
        "project": classified["project"], "operation": operation,
        "description": operation, "review_only": classified["review_only"],
        "expires_in_s": 40, "project_root": str(project),
        "tool_name": payload.get("tool_name") if isinstance(payload.get("tool_name"), str)
        and len(payload["tool_name"]) <= 64
        and all(char.isalnum() or char in "_.:-" for char in payload["tool_name"]) else None,
    }


def normalize_cancel(payload, project_root):
    if not isinstance(payload, dict) or payload.get("hook_event_name") not in ("Interrupt", "SessionEnd"):
        return None
    raw_session = payload.get("session_id")
    if (not isinstance(raw_session, str) or not raw_session.strip() or len(raw_session) > 256
            or any(ord(char) < 32 for char in raw_session)):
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
    output = {"hookSpecificOutput": {"hookEventName": HOOK_EVENT,
                                     "decision": {"behavior": behavior}}}
    if behavior == "deny":
        output["hookSpecificOutput"]["decision"]["message"] = "Denied on tinyPhos"
    return json.dumps(output, separators=(",", ":"))


def _loopback_base():
    base = __import__("os").environ.get("TINYPHOS_BRIDGE_URL", DEFAULT_BRIDGE).rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 8765) or parsed.path not in ("", "/")):
        return None
    return "http://" + parsed.netloc


def _post(path, value, base=None, timeout=45.0, token_timeout=1.0):
    base = base or _loopback_base()
    if not base or not value:
        return None
    try:
        with urllib.request.urlopen(base + "/api/v1/session", timeout=token_timeout) as response:
            token_payload = json.loads(response.read(4096).decode("utf-8"))
        token = token_payload.get("token") if isinstance(token_payload, dict) else None
        if not isinstance(token, str) or not token:
            return None
        request = urllib.request.Request(base + path,
            data=json.dumps(value, separators=(",", ":")).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "X-TinyPhos-Token": token})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(4096).decode("utf-8"))
    except (OSError, ValueError, TypeError, urllib.error.URLError):
        return None


def request_decision(request, base=None):
    if isinstance(request, dict) and request.get("review_only") is True:
        _post("/api/v1/codex-permission", request, base, timeout=0.75, token_timeout=0.25)
        return ""
    return decision_output(_post("/api/v1/codex-permission", request, base))


def cancel_session(payload, project_root, base=None):
    request = normalize_cancel(payload, project_root)
    if request is None:
        return False
    result = _post("/api/v1/codex-permission/cancel", request, base, timeout=1.0)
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
        if request is None:
            return 0
        if args.debug:
            print(f"tinyPhos Codex permission: event={HOOK_EVENT} session={request['session_id']}",
                  file=sys.stderr, flush=True)
        output = request_decision(request)
        if output:
            sys.stdout.write(output + "\n")
    except (OSError, UnicodeDecodeError, ValueError, TypeError) as exc:
        if args.debug:
            print(f"tinyPhos Codex permission: {type(exc).__name__}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
