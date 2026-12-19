#!/usr/bin/env python3
"""Metadata-only, observational Codex hook adapter. Always fails open."""
import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PureWindowsPath

MAX_STDIN = 1024 * 1024
EVENTS = {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
          "PermissionRequest", "Stop", "SessionEnd", "Interrupt"}


def _session_alias(raw):
    return "cx-" + hashlib.sha256(b"tinyphos:codex:session:" + raw.encode("utf-8")).hexdigest()[:24]


def sanitized_event(payload):
    if not isinstance(payload, dict): return None
    name, session = payload.get("hook_event_name"), payload.get("session_id")
    if name not in EVENTS or not isinstance(session, str) or not session or len(session) > 256: return None
    turn_id = payload.get("turn_id", "")
    tool_id = payload.get("tool_use_id", "")
    discriminator = tool_id if isinstance(tool_id, str) and tool_id else turn_id if isinstance(turn_id, str) else ""
    key = f"{name}:{session}:{discriminator}".encode("utf-8")
    event = {"source": "codex", "session_id": _session_alias(session), "hook_event_name": name,
             "event_id": "cxevt-" + hashlib.sha256(key).hexdigest()[:24]}
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip() and len(cwd) <= 4096:
        candidate = PureWindowsPath(cwd).name if "\\" in cwd else Path(cwd).name
        label = "".join(char for char in candidate.strip() if char.isprintable())[:48].strip(" .")
        if label and label not in (".", ".."):
            event["project_name"] = label
    for field in ("tool_name", "tool_use_id"):
        value = payload.get(field)
        if isinstance(value, str) and value and len(value) <= (64 if field == "tool_name" else 96):
            if all(ord(c) >= 32 for c in value): event[field] = value
    return event


def forward(event):
    base = os.environ.get("TINYPHOS_BRIDGE_URL", "http://127.0.0.1:8765").rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port not in (None, 8765):
        return False
    try:
        with urllib.request.urlopen(base + "/api/v1/session", timeout=.25) as response:
            token = json.loads(response.read(4096)).get("token")
        if not isinstance(token, str) or not token: return False
        data = json.dumps(event, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(base + "/api/v1/events", data=data, method="POST",
            headers={"Content-Type": "application/json", "X-TinyPhos-Token": token})
        with urllib.request.urlopen(request, timeout=.25) as response: return response.status == 204
    except (OSError, ValueError, urllib.error.URLError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--debug", action="store_true")
    args, _ = parser.parse_known_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_STDIN + 1)
        if len(raw) > MAX_STDIN: return 0
        event = sanitized_event(json.loads(raw.decode("utf-8")))
        delivered = forward(event) if event else False
        if args.debug: print("tinyPhos Codex hook: " + ("delivered" if delivered else "ignored/unavailable"), file=sys.stderr)
    except Exception as exc:
        if args.debug: print(f"tinyPhos Codex hook: {type(exc).__name__}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
