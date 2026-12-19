#!/usr/bin/env python3
"""Metadata-only, fail-open Claude Code hook adapter; no daemon or pyserial."""
import hashlib
import argparse
import json
import os
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path, PureWindowsPath

try:
    from .compat import BASE_SUPPORTED_EVENTS
except ImportError:  # direct command hook execution
    from compat import BASE_SUPPORTED_EVENTS

MAX_STDIN = 2 * 1024 * 1024
HTTP_TIMEOUT_SECONDS = 0.25
DEFAULT_BRIDGE = "http://127.0.0.1:8765"
SAFE_FIELDS = ("tool_name", "tool_use_id", "agent_id", "notification_type")
KNOWN_EVENTS = set(BASE_SUPPORTED_EVENTS) | {"Interrupt"}


def _session_alias(raw_session_id):
    digest = hashlib.sha256(b"tinyphos:claude-code:session:" + raw_session_id.encode("utf-8")).hexdigest()
    return "cc-" + digest[:24]


def _loopback_base():
    base = os.environ.get("TINYPHOS_BRIDGE_URL", DEFAULT_BRIDGE).rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username is not None or parsed.password is not None):
        return None
    if parsed.port not in (None, 8765) or parsed.path not in ("", "/"):
        return None
    return f"http://{parsed.netloc}"


def _safe_optional(payload, field, max_length):
    value = payload.get(field)
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > max_length:
        return None
    if any(ord(char) < 32 for char in value):
        return None
    return value


def sanitized_event(payload):
    if not isinstance(payload, dict):
        return None
    raw_event = payload.get("hook_event_name")
    raw_session = payload.get("session_id")
    if not isinstance(raw_event, str) or not isinstance(raw_session, str):
        return None
    raw_event, raw_session = raw_event.strip(), raw_session.strip()
    if raw_event not in KNOWN_EVENTS or not raw_session or len(raw_session) > 256:
        return None
    event = {"source": "claude-code", "session_id": _session_alias(raw_session),
             "event": raw_event, "event_id": uuid.uuid4().hex}
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip() and len(cwd) <= 4096:
        candidate = PureWindowsPath(cwd).name if "\\" in cwd else Path(cwd).name
        label = "".join(char for char in candidate.strip() if char.isprintable())[:48].strip(" .")
        if label and label not in (".", ".."):
            event["project_name"] = label
    for field in SAFE_FIELDS:
        value = _safe_optional(payload, field, 96 if field != "tool_name" else 64)
        if value is not None:
            event[field] = value
    return event


def _debug(enabled, message):
    if enabled:
        print(f"[tinyPhos hook] {message}", file=sys.stderr, flush=True)


def _debug_exception(enabled):
    if enabled:
        traceback.print_exc(file=sys.stderr)


def _safe_url(base):
    parsed = urllib.parse.urlsplit(base)
    host = parsed.hostname or "invalid"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}"


def forward_event(event, base_url=None, debug=False):
    base = base_url or _loopback_base()
    _debug(debug, f"Bridge URL: {_safe_url(base) if base else 'INVALID/UNSET'}")
    if not base or event is None:
        _debug(debug, "GET /api/v1/session HTTP: NOT SENT")
        _debug(debug, "Token disponibile: NO")
        _debug(debug, "POST /api/v1/events HTTP: NOT SENT")
        _debug(debug, "Evento accettato: NO")
        return False
    try:
        token_request = urllib.request.Request(base + "/api/v1/session", headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(token_request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                session_status = response.status
                session_body = response.read(4096)
        except urllib.error.HTTPError as exc:
            _debug(debug, f"GET /api/v1/session HTTP: {exc.code}")
            _debug(debug, "Token disponibile: NO")
            _debug(debug, "POST /api/v1/events HTTP: NOT SENT")
            _debug(debug, "Evento accettato: NO")
            _debug_exception(debug)
            return False
        except Exception:
            _debug(debug, "GET /api/v1/session HTTP: NO RESPONSE")
            _debug(debug, "Token disponibile: NO")
            _debug(debug, "POST /api/v1/events HTTP: NOT SENT")
            _debug(debug, "Evento accettato: NO")
            _debug_exception(debug)
            return False
        _debug(debug, f"GET /api/v1/session HTTP: {session_status}")
        try:
            token_data = json.loads(session_body.decode("utf-8"))
        except Exception:
            _debug(debug, "Token disponibile: NO")
            _debug(debug, "POST /api/v1/events HTTP: NOT SENT")
            _debug(debug, "Evento accettato: NO")
            _debug_exception(debug)
            return False
        token = token_data.get("token") if isinstance(token_data, dict) else None
        _debug(debug, f"Token disponibile: {'YES' if isinstance(token, str) and bool(token) else 'NO'}")
        if not isinstance(token, str) or not token:
            _debug(debug, "POST /api/v1/events HTTP: NOT SENT")
            _debug(debug, "Evento accettato: NO")
            return False
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(base + "/api/v1/events", data=body, method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "X-TinyPhos-Token": token})
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                post_status = response.status
        except urllib.error.HTTPError as exc:
            _debug(debug, f"POST /api/v1/events HTTP: {exc.code}")
            _debug(debug, "Evento accettato: NO")
            _debug_exception(debug)
            return False
        except Exception:
            _debug(debug, "POST /api/v1/events HTTP: NO RESPONSE")
            _debug(debug, "Evento accettato: NO")
            _debug_exception(debug)
            return False
        accepted = post_status == 204
        _debug(debug, f"POST /api/v1/events HTTP: {post_status}")
        _debug(debug, f"Evento accettato: {'YES' if accepted else 'NO'}")
        return accepted
    except Exception:
        _debug(debug, "Evento accettato: NO")
        _debug_exception(debug)
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--debug", action="store_true")
    args, _ = parser.parse_known_args(argv)
    started = time.perf_counter()
    _debug(args.debug, "Adapter avviato")
    try:
        raw = sys.stdin.buffer.read(MAX_STDIN + 1)
        if len(raw) > MAX_STDIN:
            _debug(args.debug, "Evento ricevuto da stdin: INVALID")
            _debug(args.debug, "Validazione: NO (payload troppo grande)")
            _debug(args.debug, "Evento accettato: NO")
            return 0
        payload = json.loads(raw.decode("utf-8"))
        event = sanitized_event(payload)
        event_name = payload.get("hook_event_name") if isinstance(payload, dict) else None
        if not isinstance(event_name, str) or event_name not in KNOWN_EVENTS:
            event_name = "INVALID"
        _debug(args.debug, f"Evento ricevuto da stdin: {event_name}")
        _debug(args.debug, f"Validazione: {'YES' if event is not None else 'NO'}")
        if event is not None:
            forward_event(event, debug=args.debug)
        else:
            _debug(args.debug, "Bridge URL: NOT REQUESTED")
            _debug(args.debug, "Evento accettato: NO")
    except Exception:
        # Hooks are observational and fail open: never return a decision or
        # cause Claude Code to block on tinyPhos availability.
        _debug(args.debug, "Evento ricevuto da stdin: INVALID")
        _debug(args.debug, "Validazione: NO")
        _debug(args.debug, "Evento accettato: NO")
        _debug_exception(args.debug)
    finally:
        _debug(args.debug, f"Durata complessiva: {(time.perf_counter() - started) * 1000.0:.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
