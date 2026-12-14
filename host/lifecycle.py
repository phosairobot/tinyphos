"""Agent-independent, in-memory lifecycle aggregation and USB state dispatcher."""
from __future__ import annotations

import threading
import time
import json
import os
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path


VALID_STATES = {"OFFLINE", "IDLE", "THINKING", "WORKING", "WAITING_USER",
                "DONE", "SUCCESS", "ERROR", "NOTIFICATION"}
BASE_PRIORITY = {"OFFLINE": 0, "IDLE": 1, "THINKING": 2, "WORKING": 3,
                 "ERROR": 4, "WAITING_USER": 5}
IMPORTANT_STATES = {"WAITING_USER", "ERROR", "DONE", "SUCCESS"}
TRANSIENT_TTL = {"ERROR": 3.0, "DONE": 3.0, "SUCCESS": 4.0, "NOTIFICATION": 2.0}
QUEUE_LIMIT = 24


def default_mode_config_path(system=None, environ=None, home=None):
    system = system or ("windows" if os.name == "nt" else sys.platform)
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    if system == "darwin":
        return home / "Library" / "Application Support" / "tinyPhos" / "host.json"
    if system in ("windows", "win32", "nt"):
        config_home = Path(environ.get("APPDATA", home / "AppData" / "Roaming"))
        return config_home / "tinyPhos" / "host.json"
    config_home = Path(environ.get("XDG_CONFIG_HOME", home / ".config"))
    return config_home / "tinyphos" / "host.json"


def load_mode_preference(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        mode = data.get("mode") if isinstance(data, dict) else None
        return mode if mode in ("MANUAL", "CLAUDE_CODE", "CODEX", "AUTO") else "MANUAL"
    except (OSError, ValueError, TypeError):
        return "MANUAL"


def save_mode_preference(path, mode):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps({"mode": mode}, separators=(",", ":")) + "\n",
                          encoding="utf-8")
    os.replace(temporary, path)


@dataclass(frozen=True)
class LifecycleEvent:
    source: str
    session_id: str
    event_id: str
    kind: str
    original_event: str
    tool_name: str = ""
    tool_use_id: str = ""
    agent_id: str = ""


@dataclass
class Session:
    source: str
    session_id: str
    active: bool = False
    base_state: str = "OFFLINE"
    waiting_user: bool = False
    tools: dict[str, str] = field(default_factory=dict)
    agents: set[str] = field(default_factory=set)
    anonymous_agents: int = 0
    last_event: str = ""
    last_seen: float = 0.0

    def has_work(self):
        return bool(self.tools or self.agents or self.anonymous_agents)


class AgentLifecycleManager:
    """Coalesces routine state changes and preserves a bounded urgent-state queue.

    The caller maps integration-specific events to LifecycleEvent. One worker owns
    delivery; HTTP ingress only mutates in-memory state and never waits on USB.
    """

    def __init__(self, send_state, is_connected, get_timeout, mode_config_path=None,
                 log_event=None, send_agent_state=None):
        self._send_state = send_state
        self._send_agent_state = send_agent_state
        self._is_connected = is_connected
        self._get_timeout = get_timeout
        self._log_event = log_event
        self._condition = threading.Condition()
        self._sessions: dict[tuple[str, str], Session] = {}
        self._seen_ids: set[str] = set()
        self._seen_order = deque(maxlen=256)
        self._urgent: list[dict] = []
        self._overlay: dict | None = None
        self._mode_config_path = Path(mode_config_path) if mode_config_path else None
        self._mode = load_mode_preference(self._mode_config_path) if self._mode_config_path else "MANUAL"
        self._desired = "OFFLINE"
        self._desired_agent = self._mode_agent()
        self._confirmed = None
        self._confirmed_agent = None
        self._pending = None
        self._pending_agent = None
        self._mode_sync_pending = False
        self._last_event = None
        self._event_results = {}
        self._event_context = {}
        self._event_result_order = deque(maxlen=64)
        self._desired_event_id = None
        self._last_result = "NONE"
        self._last_error = ""
        self._integration_state = "BRIDGE_OFFLINE" if self._mode != "MANUAL" else "DISABLED"
        self._version = 0
        self._attempted_version = 0
        self._blocked_after_failure = False
        self._queue_drops = 0
        self._stopping = False
        self._worker = threading.Thread(target=self._run, name="tinyphos-lifecycle", daemon=True)
        self._worker.start()

    def close(self):
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
        self._worker.join(timeout=1.0)

    def configure(self, mode):
        with self._condition:
            if mode not in ("MANUAL", "CLAUDE_CODE", "CODEX", "AUTO"):
                raise ValueError("mode must be MANUAL, CLAUDE_CODE, CODEX, or AUTO")
            if self._pending is not None:
                raise RuntimeError("Wait for the pending USB state command before changing mode")
            changed = mode != self._mode
            if changed:
                if self._mode_config_path:
                    save_mode_preference(self._mode_config_path, mode)
                self._mode = mode
                for item in self._urgent:
                    self._finish_event(item.get("event_id"), "Lifecycle mode changed before dispatch")
                self._urgent.clear()
                self._overlay = None
                self._sessions.clear()
                self._seen_ids.clear()
                self._seen_order.clear()
                self._desired = "OFFLINE"
                self._desired_agent = self._mode_agent()
                self._mode_sync_pending = self._send_agent_state is not None
                self._blocked_after_failure = False
                self._last_result = "MODE CHANGED"
                self._version += 1
                self._desired_event_id = None
                self._integration_state = self._active_integration_state()
                self._condition.notify_all()
            return self.status()

    def ingest(self, event: LifecycleEvent, diagnostic=False):
        now = time.monotonic()
        with self._condition:
            if event.event_id in self._seen_ids:
                self._log_lifecycle(event, self._desired, self._desired,
                                    "ignored: duplicate event ID")
                return self._result(event.event_id) or {
                    "event_received": event.original_event, "desired_state": self._desired,
                    "command_sent": None, "ack_received": False,
                    "ignored_reason": "Duplicate event ID", "complete": True,
                }
            if len(self._seen_order) == self._seen_order.maxlen:
                old = self._seen_order.popleft()
                self._seen_ids.discard(old)
            self._seen_order.append(event.event_id)
            self._seen_ids.add(event.event_id)
            self._last_event = {"source": event.source, "event": event.original_event,
                                "session_id": event.session_id, "received_at": time.time()}
            record = {"event_received": event.original_event, "desired_state": None,
                      "command_sent": None, "ack_received": False,
                      "ignored_reason": None, "complete": False}
            self._store_result(event.event_id, record)
            self._event_context[event.event_id] = (event.source, event.original_event,
                                                   event.session_id)
            while len(self._event_context) > self._event_result_order.maxlen:
                self._event_context.pop(next(iter(self._event_context)))
            if not self._source_enabled(event.source):
                record["ignored_reason"] = ("This source is disabled"
                                             f" (mode={self._mode})")
                record["desired_state"] = self._desired
                record["complete"] = True
                self._log_lifecycle(event, self._desired, self._desired,
                                    "ignored: source disabled")
                self._condition.notify_all()
                return dict(record)

            if diagnostic:
                # Exercise the same event mapping and USB worker without
                # leaving a synthetic Claude session in the real aggregation.
                probe = Session(event.source, event.session_id)
                self._apply_event(probe, event, now)
                state = ("WAITING_USER" if probe.waiting_user else
                         "WORKING" if probe.has_work() else probe.base_state)
                record["desired_state"] = state
                source_agent = self._source_identity(event.source)
                self._log_lifecycle(event, "OFFLINE", state, "diagnostic event")
                if not self._is_connected():
                    record["ignored_reason"] = "Wio is not connected"
                    record["complete"] = True
                elif len(self._urgent) >= QUEUE_LIMIT:
                    record["ignored_reason"] = "Lifecycle event queue full"
                    record["complete"] = True
                else:
                    self._urgent.append({"state": state, "agent": source_agent, "session": None,
                                         "event_id": event.event_id, "created": now,
                                         "expires": now + 30.0, "diagnostic": True})
                self._condition.notify_all()
                return dict(record)

            key = (event.source, event.session_id)
            session = self._sessions.get(key)
            if session is None:
                session = Session(event.source, event.session_id)
                self._sessions[key] = session
            old_desired = self._effective_state(now)
            old_agent = self._effective_agent(now)
            previous_state = self._session_state(session)
            session.last_event = event.original_event
            session.last_seen = now
            generated_state = self._apply_event(session, event, now)
            if (self._overlay and self._overlay["session"] == key
                    and event.kind in {"turn_started", "tool_started", "tool_finished", "notification_idle"}):
                # New activity in the same session supersedes a stale transient
                # completion/notification cue.
                self._overlay = None
            if event.kind == "session_ended":
                if self._overlay and self._overlay["session"] == key:
                    self._overlay = None
            if generated_state == "WAITING_USER":
                self._overlay = None
            if generated_state in TRANSIENT_TTL:
                self._overlay = {"state": generated_state, "session": key,
                                 "expires": now + TRANSIENT_TTL[generated_state]}

            self._desired = self._effective_state(now)
            self._desired_agent = self._effective_agent(now)
            changed = self._desired != old_desired or self._desired_agent != old_agent
            if changed:
                self._version += 1
                self._desired_event_id = event.event_id
                self._blocked_after_failure = False
                if self._desired in IMPORTANT_STATES:
                    selected_session = self._selected_session(now)
                    self._enqueue_urgent(self._desired, selected_session, event.event_id, now,
                                         self._desired_agent)
            record["desired_state"] = self._desired
            if not changed:
                record["ignored_reason"] = "Event did not change the aggregated desired state"
                record["complete"] = True
            elif not self._is_connected():
                record["ignored_reason"] = "Wio is not connected; desired state will sync after connection"
                record["complete"] = True
            self._log_lifecycle(event, previous_state, self._desired,
                                record["ignored_reason"] or "accepted")
            self._integration_state = self._active_integration_state()
            self._condition.notify_all()
            return dict(record)

    def _store_result(self, event_id, value):
        if event_id not in self._event_results:
            if len(self._event_result_order) == self._event_result_order.maxlen:
                expired = self._event_result_order.popleft()
                self._event_results.pop(expired, None)
                self._event_context.pop(expired, None)
            self._event_result_order.append(event_id)
        self._event_results[event_id] = value

    def _result(self, event_id):
        value = self._event_results.get(event_id)
        return dict(value) if value else None

    def _finish_event(self, event_id, reason):
        result = self._event_results.get(event_id)
        if result and not result.get("complete"):
            result["ignored_reason"] = reason
            result["complete"] = True

    def wait_for_event(self, event_id, timeout):
        deadline = time.monotonic() + max(0.0, timeout)
        with self._condition:
            while True:
                result = self._result(event_id)
                if result is None or result.get("complete"):
                    return result
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    result["ignored_reason"] = "Timed out waiting for lifecycle dispatch result"
                    result["complete"] = True
                    return result
                self._condition.wait(remaining)

    @staticmethod
    def _session_state(session):
        if not session.active:
            return "OFFLINE"
        if session.waiting_user:
            return "WAITING_USER"
        if session.has_work():
            return "WORKING"
        return session.base_state

    def _log_lifecycle(self, event, previous, new, reason):
        if not self._log_event:
            return
        try:
            self._log_event("LIFECYCLE",
                f"source={event.source} event={event.original_event} "
                f"session={event.session_id} previous={previous} new={new} reason={reason}")
        except Exception:
            pass

    @staticmethod
    def _apply_event(session: Session, event: LifecycleEvent, now: float):
        kind = event.kind
        if kind == "session_started":
            session.active = True
            session.waiting_user = False
            session.base_state = "IDLE"
            session.tools.clear()
            session.agents.clear()
            session.anonymous_agents = 0
        elif kind == "turn_started":
            session.active = True
            session.waiting_user = False
            if event.source == "codex":
                # Codex tool hooks are turn scoped. Stop is the definitive end
                # of that turn, so discard any unmatched tool starts before
                # beginning a new Codex turn.
                session.tools.clear()
            session.base_state = "THINKING"
        elif kind == "tool_started":
            session.active = True
            session.waiting_user = False
            key = event.tool_use_id or f"anonymous:{event.tool_name}:{now:.6f}"
            session.tools[key] = event.tool_name
            session.base_state = "WORKING"
        elif kind in ("tool_finished", "tool_failed"):
            session.active = True
            if event.tool_use_id and event.tool_use_id in session.tools:
                session.tools.pop(event.tool_use_id, None)
            else:
                for tool_id, name in list(session.tools.items()):
                    if not event.tool_name or name == event.tool_name:
                        session.tools.pop(tool_id, None)
                        break
            if event.tool_name in ("AskUserQuestion", "ExitPlanMode") or kind == "tool_finished":
                session.waiting_user = False
            session.base_state = "WORKING" if session.has_work() else "THINKING"
            if kind == "tool_failed":
                return "ERROR"
        elif kind in ("permission_waiting", "interaction_waiting"):
            session.active = True
            session.waiting_user = True
            session.base_state = "WAITING_USER"
            return "WAITING_USER"
        elif kind == "notification_waiting":
            session.active = True
            session.waiting_user = True
            session.base_state = "WAITING_USER"
            return "WAITING_USER"
        elif kind == "permission_denied":
            session.active = True
            session.base_state = "WORKING" if session.has_work() else "THINKING"
            return "ERROR"
        elif kind == "notification_idle":
            if session.active and not session.has_work():
                session.waiting_user = False
                session.base_state = "IDLE"
        elif kind == "notification":
            session.active = True
            return "NOTIFICATION"
        elif kind == "task_completed":
            session.active = True
            return "SUCCESS"
        elif kind == "turn_finished":
            session.active = True
            session.waiting_user = False
            if event.source == "codex":
                session.tools.clear()
            session.base_state = "WORKING" if session.has_work() else "IDLE"
            return "DONE"
        elif kind == "turn_failed":
            session.active = True
            session.base_state = "WORKING" if session.has_work() else "IDLE"
            return "ERROR"
        elif kind == "interrupted":
            session.active = True
            session.waiting_user = False
            session.tools.clear()
            session.base_state = "WORKING" if session.agents or session.anonymous_agents else "IDLE"
        elif kind == "agent_started":
            session.active = True
            session.waiting_user = False
            if event.agent_id:
                session.agents.add(event.agent_id)
            else:
                session.anonymous_agents += 1
            session.base_state = "WORKING"
        elif kind == "agent_finished":
            if event.agent_id:
                session.agents.discard(event.agent_id)
            elif session.anonymous_agents:
                session.anonymous_agents -= 1
            session.base_state = "WORKING" if session.has_work() else "THINKING"
        elif kind == "session_ended":
            session.active = False
            session.waiting_user = False
            session.tools.clear()
            session.agents.clear()
            session.anonymous_agents = 0
            session.base_state = "OFFLINE"
        return None

    def _enqueue_urgent(self, state, session_key, event_id, now, agent):
        if not self._is_connected():
            # Keep only the current desired state while disconnected, never a
            # backlog of old tones/events. Connection-ready sync is coalesced.
            return
        if any(item["event_id"] == event_id for item in self._urgent):
            return
        item = {"state": state, "agent": agent, "session": session_key, "event_id": event_id,
                "created": now, "expires": None if state == "WAITING_USER" else now + TRANSIENT_TTL[state]}
        if len(self._urgent) >= QUEUE_LIMIT:
            priority = {"DONE": 1, "SUCCESS": 1, "ERROR": 2, "WAITING_USER": 3}
            candidates = [(priority.get(entry["state"], 0), i) for i, entry in enumerate(self._urgent)]
            lowest = min(candidates, default=(99, -1))[0]
            incoming = priority.get(state, 0)
            if incoming > lowest:
                index = next(i for score, i in candidates if score == lowest)
                removed = self._urgent.pop(index)
                self._finish_event(removed.get("event_id"), "Replaced by a higher-priority lifecycle event")
                self._queue_drops += 1
                self._last_error = f"Urgent event queue replaced stale {removed['state']} event"
            else:
                self._queue_drops += 1
                self._last_error = f"Urgent event queue full; dropped {state} event"
                self._finish_event(event_id, "Lifecycle event queue full")
                return
        self._urgent.append(item)

    def on_bridge_ready(self):
        with self._condition:
            for item in self._urgent:
                self._finish_event(item.get("event_id"), "Bridge handshake reset the queued event")
            self._urgent.clear()
            self._confirmed = None
            self._confirmed_agent = None
            self._blocked_after_failure = False
            self._desired = self._effective_state(time.monotonic())
            self._desired_agent = self._effective_agent(time.monotonic())
            self._mode_sync_pending = self._mode == "MANUAL" and self._send_agent_state is not None
            self._version += 1
            self._integration_state = self._active_integration_state()
            self._condition.notify_all()

    def on_bridge_disconnected(self):
        with self._condition:
            for item in self._urgent:
                self._finish_event(item.get("event_id"), "Wio disconnected before dispatch")
            self._urgent.clear()
            self._confirmed = None
            self._confirmed_agent = None
            self._pending = None
            self._pending_agent = None
            self._blocked_after_failure = True
            self._integration_state = "BRIDGE_OFFLINE" if self._mode != "MANUAL" else "DISABLED"
            self._condition.notify_all()

    def note_manual_confirmation(self, state, agent=None):
        with self._condition:
            self._confirmed = state
            self._confirmed_agent = agent if isinstance(agent, str) else None
            self._last_result = f"CONFIRMED {state}"
            self._condition.notify_all()

    def status(self):
        with self._condition:
            self._desired = self._effective_state(time.monotonic())
            return {
                "host_version": "0.10.0-multi-agent",
                "mode": self._mode,
                "integration_enabled": self._mode != "MANUAL",
                "enabled_integrations": self._enabled_integrations(),
                "active_agents": sorted({s.source for s in self._sessions.values() if s.active}),
                "integration_state": self._integration_state,
                "desired_state": self._desired,
                "desired_agent": self._effective_agent(time.monotonic()),
                "confirmed_state": self._confirmed,
                "confirmed_agent": self._confirmed_agent,
                "pending_state": self._pending,
                "pending_agent": self._pending_agent,
                "last_event": self._last_event,
                "active_sessions": sum(1 for session in self._sessions.values() if session.active),
                "last_command_result": self._last_result,
                "last_error": self._last_error,
                "urgent_queue_depth": len(self._urgent),
                "urgent_queue_drops": self._queue_drops,
            }

    def _mode_agent(self):
        if self._mode == "MANUAL": return "tinyPhos"
        if self._mode == "CLAUDE_CODE": return "CLAUDE_CODE"
        if self._mode == "CODEX": return "CODEX"
        return "AUTO"

    @staticmethod
    def _source_identity(source):
        if source == "claude-code": return "CLAUDE_CODE"
        if source == "codex": return "CODEX"
        return "AUTO"

    def _base_selection(self):
        winner = ("OFFLINE", None)
        for key, session in self._sessions.items():
            if not session.active:
                continue
            if session.waiting_user:
                state = "WAITING_USER"
            elif session.has_work():
                state = "WORKING"
            else:
                state = session.base_state if session.base_state != "OFFLINE" else "IDLE"
            if BASE_PRIORITY.get(state, 0) > BASE_PRIORITY.get(winner[0], 0):
                winner = (state, key)
        return winner

    def _selected_session(self, now):
        base, key = self._base_selection()
        if self._overlay and self._overlay["expires"] <= now:
            self._overlay = None
        if self._overlay and base != "WAITING_USER":
            return self._overlay["session"]
        return key

    def _effective_agent(self, now):
        if self._mode != "AUTO":
            return self._mode_agent()
        key = self._selected_session(now)
        return self._source_identity(key[0]) if key else "AUTO"

    def _base_aggregate(self):
        return self._base_selection()[0]

    def _effective_state(self, now):
        base = self._base_aggregate()
        if self._overlay and self._overlay["expires"] <= now:
            self._overlay = None
        if not self._overlay:
            return base
        if base == "WAITING_USER":
            return base
        overlay_state = self._overlay["state"]
        if overlay_state == "ERROR":
            return "ERROR"
        return overlay_state

    def _active_integration_state(self):
        if self._mode == "MANUAL":
            return "DISABLED"
        if self._pending:
            return "SENDING"
        try:
            if not self._is_connected():
                return "BRIDGE_OFFLINE"
        except Exception:
            return "BRIDGE_OFFLINE"
        if self._last_error:
            return "ERROR"
        return "READY"

    def _enabled_integrations(self):
        if self._mode == "MANUAL": return []
        if self._mode == "CLAUDE_CODE": return ["claude_code"]
        if self._mode == "CODEX": return ["codex"]
        return ["claude_code", "codex"]

    def _source_enabled(self, source):
        return source == "claude-code" and self._mode in ("CLAUDE_CODE", "AUTO") or \
               source == "codex" and self._mode in ("CODEX", "AUTO")

    def _purge_urgent(self, now):
        kept = []
        for item in self._urgent:
            if item.get("diagnostic"):
                if item["expires"] > now:
                    kept.append(item)
                else:
                    self._finish_event(item["event_id"], "Diagnostic event expired before USB dispatch")
                continue
            session = self._sessions.get(item["session"])
            valid_wait = item["state"] == "WAITING_USER" and session and session.active and session.waiting_user
            valid_overlay = (self._overlay and self._overlay["session"] == item["session"]
                             and self._overlay["state"] == item["state"] and self._overlay["expires"] > now)
            if valid_wait or valid_overlay:
                kept.append(item)
            else:
                self._finish_event(item.get("event_id"), "Lifecycle event expired or was superseded")
                self._queue_drops += 1
        self._urgent = kept
        self._condition.notify_all()

    def _run(self):
        while True:
            with self._condition:
                if self._stopping:
                    return
                now = time.monotonic()
                before = self._desired
                before_agent = self._desired_agent
                self._desired = self._effective_state(now)
                self._desired_agent = self._effective_agent(now)
                if self._desired != before or self._desired_agent != before_agent:
                    self._version += 1
                self._purge_urgent(now)
                if self._mode == "MANUAL" and not self._mode_sync_pending:
                    self._condition.wait(timeout=0.25)
                    continue
                if self._pending:
                    self._condition.wait(timeout=0.1)
                    continue
                try:
                    connected = self._is_connected()
                except Exception:
                    connected = False
                if not connected:
                    self._integration_state = "BRIDGE_OFFLINE"
                    self._condition.wait(timeout=0.25)
                    continue
                item = None
                if self._urgent:
                    priority = {"WAITING_USER": 4, "ERROR": 3, "DONE": 2, "SUCCESS": 2}
                    index = max(range(len(self._urgent)), key=lambda i: priority.get(self._urgent[i]["state"], 0))
                    item = self._urgent.pop(index)
                    state = item["state"]
                    agent = item.get("agent", self._desired_agent)
                    reason = "event"
                else:
                    state = self._desired
                    agent = self._desired_agent
                    reason = "sync"
                    if self._attempted_version >= self._version:
                        self._condition.wait(timeout=0.25)
                        continue
                dispatch_event_id = item["event_id"] if item else self._desired_event_id
                dispatch_context = self._event_context.get(dispatch_event_id)
                same_agent = self._send_agent_state is None or agent == self._confirmed_agent
                if state not in VALID_STATES or (state == self._confirmed and same_agent):
                    if item and item.get("diagnostic"):
                        result = self._event_results.get(item["event_id"])
                        if result:
                            result["ignored_reason"] = "Desired state is already confirmed by Wio"
                            result["complete"] = True
                    elif dispatch_event_id:
                        result = self._event_results.get(dispatch_event_id)
                        if result:
                            result["ignored_reason"] = "Desired state is already confirmed by Wio"
                            result["complete"] = True
                    self._attempted_version = max(self._attempted_version, self._version)
                    self._condition.notify_all()
                    continue
                self._pending = state
                self._pending_agent = agent
                if self._mode == "MANUAL":
                    self._mode_sync_pending = False
                self._integration_state = "SENDING"
                version = self._version
                result_record = self._event_results.get(dispatch_event_id) if dispatch_event_id else None
                if result_record:
                    result_record["command_sent"] = state
                timeout = self._get_timeout()

            try:
                result = (self._send_agent_state(state, agent, timeout)
                          if self._send_agent_state else self._send_state(state, timeout))
                confirmed = result.get("state") == state and result.get("ok") is True
                error = "" if confirmed else "USB state command returned no matching confirmation"
            except Exception as exc:
                confirmed = False
                error = str(exc)

            with self._condition:
                self._pending = None
                self._pending_agent = None
                self._attempted_version = max(self._attempted_version, version)
                self._last_result = f"CONFIRMED {state}" if confirmed else f"FAILED {state}"
                if result_record:
                    result_record["ack_received"] = confirmed
                    result_record["ignored_reason"] = None if confirmed else error[:240]
                    result_record["complete"] = True
                if confirmed:
                    self._confirmed = state
                    if self._send_agent_state:
                        returned_agent = result.get("agent")
                        self._confirmed_agent = returned_agent if isinstance(returned_agent, str) else None
                    self._last_error = ""
                    self._blocked_after_failure = False
                else:
                    self._last_error = error[:240]
                    self._blocked_after_failure = True
                    # Do not replay older transient sounds after a timeout or
                    # disconnect. The next accepted event or bridge-ready
                    # sync is the only trigger for another attempt.
                    self._queue_drops += len(self._urgent)
                    self._urgent.clear()
                if self._log_event:
                    source, event_name, session_id = dispatch_context or ("unknown", "sync", "unknown")
                    try:
                        self._log_event("LIFECYCLE USB",
                            f"source={source} event={event_name} session={session_id} "
                            f"state={state} result={'ACK' if confirmed else 'FAILED'}")
                    except Exception:
                        pass
                self._integration_state = self._active_integration_state()
                self._condition.notify_all()

