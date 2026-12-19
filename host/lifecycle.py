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
from preferences import load_preferences, update_preferences
from host_version import HOST_VERSION


VALID_STATES = {"OFFLINE", "IDLE", "THINKING", "WORKING", "WAITING_USER",
                "DONE", "SUCCESS", "ERROR", "NOTIFICATION"}
IMPORTANT_STATES = {"WAITING_USER", "ERROR", "DONE", "SUCCESS"}
TRANSIENT_TTL = {"ERROR": 3.0, "DONE": 3.0, "SUCCESS": 4.0, "NOTIFICATION": 2.0}
QUEUE_LIMIT = 24
FOCUS_STATES = ("WAITING_USER", "ERROR", "NOTIFICATION", "WORKING", "THINKING",
                "DONE", "IDLE")
FOCUS_PRIORITY = {state: index for index, state in enumerate(FOCUS_STATES)}
FOCUS_PRIORITY["SUCCESS"] = FOCUS_PRIORITY["DONE"]
SESSION_STALE_SECONDS = 15 * 60
SESSION_RETENTION_SECONDS = 24 * 60 * 60
_FOCUS_UNCHANGED = object()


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
    mode = load_preferences(path).get("mode")
    return mode if mode in ("MANUAL", "CLAUDE_CODE", "CODEX", "AUTO") else "MANUAL"


def save_mode_preference(path, mode):
    update_preferences(path, mode=mode)


def load_focus_preference(path):
    preferences = load_preferences(path)
    dwell = preferences.get("session_focus_dwell_ms", 1200)
    if type(dwell) is not int or not 0 <= dwell <= 10000:
        dwell = 1200
    return dwell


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
    project_name: str = ""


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
    project_name: str = "Project"
    display_label: str = "Session 1"
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)

    def has_work(self):
        return bool(self.tools or self.agents or self.anonymous_agents)


class AgentLifecycleManager:
    """Coalesces routine state changes and preserves a bounded urgent-state queue.

    The caller maps integration-specific events to LifecycleEvent. One worker owns
    delivery; HTTP ingress only mutates in-memory state and never waits on USB.
    """

    def __init__(self, send_state, is_connected, get_timeout, mode_config_path=None,
                 log_event=None, send_agent_state=None, permission_active=None,
                 send_display_state=None):
        self._send_state = send_state
        self._send_agent_state = send_agent_state
        self._send_display_state = send_display_state
        self._is_connected = is_connected
        self._get_timeout = get_timeout
        self._log_event = log_event
        self._permission_active = permission_active or (lambda: False)
        self._condition = threading.Condition()
        self._sessions: dict[tuple[str, str], Session] = {}
        self._retired_sessions: dict[tuple[str, str], float] = {}
        self._seen_ids: set[str] = set()
        self._seen_order = deque(maxlen=256)
        self._urgent: list[dict] = []
        self._overlay: dict | None = None
        self._mode_config_path = Path(mode_config_path) if mode_config_path else None
        self._mode = load_mode_preference(self._mode_config_path) if self._mode_config_path else "MANUAL"
        self._focus_dwell_ms = (load_focus_preference(self._mode_config_path)
                                if self._mode_config_path else 1200)
        # A lock is always in-memory and is never restored after restart.
        self._locked_session = None
        self._auto_session = None
        self._auto_candidate = None
        self._auto_candidate_since = 0.0
        self._session_counter = {}
        self._desired = "OFFLINE"
        self._desired_agent = self._mode_agent()
        self._desired_selection = None
        self._desired_display = None
        self._confirmed = None
        self._confirmed_agent = None
        self._confirmed_selection = None
        self._confirmed_display = None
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
                self._drop_ineligible_lock()
                self._desired = self._effective_state(time.monotonic())
                self._desired_agent = self._mode_agent()
                self._mode_sync_pending = self._send_agent_state is not None or self._send_display_state is not None
                self._blocked_after_failure = False
                self._last_result = "MODE CHANGED"
                self._version += 1
                self._desired_event_id = None
                self._integration_state = self._active_integration_state()
                self._condition.notify_all()
            return self.status()

    def configure_focus(self, session=_FOCUS_UNCHANGED, dwell_ms=None):
        with self._condition:
            if dwell_ms is not None:
                if type(dwell_ms) is not int or not 0 <= dwell_ms <= 10000:
                    raise ValueError("dwell_ms must be an integer from 0 to 10000")
                self._focus_dwell_ms = dwell_ms
            if session is not _FOCUS_UNCHANGED and session is not None:
                if not isinstance(session, dict) or set(session) != {"source", "session_id"}:
                    raise ValueError("session must identify one available session")
                source, session_id = session.get("source"), session.get("session_id")
                key = (source, session_id)
                if key not in self._sessions or not self._session_eligible(self._sessions[key], time.monotonic()):
                    raise ValueError("That session is no longer available for focus")
                self._locked_session = key
            elif session is None:
                self._locked_session = None
            if self._mode_config_path:
                update_preferences(self._mode_config_path,
                                   session_focus_dwell_ms=self._focus_dwell_ms)
            self._drop_ineligible_lock()
            self._reselect(time.monotonic())
            self._condition.notify_all()
            return self._focus_status()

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

            key = (event.source, event.session_id)
            retired_until = self._retired_sessions.get(key, 0)
            if retired_until > now:
                record["desired_state"] = self._desired
                record["ignored_reason"] = "This ended session was removed from the session list"
                record["complete"] = True
                self._log_lifecycle(event, self._desired, self._desired,
                                    "ignored: removed session tombstone")
                self._condition.notify_all()
                return dict(record)
            self._retired_sessions.pop(key, None)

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

            session = self._sessions.get(key)
            if session is None:
                project_name = event.project_name or "Project"
                label_key = project_name.casefold()
                self._session_counter[label_key] = self._session_counter.get(label_key, 0) + 1
                session = Session(event.source, event.session_id, project_name=project_name,
                                  display_label=f"Session {self._session_counter[label_key]}")
                self._sessions[key] = session
            old_desired = self._effective_state(now)
            old_agent = self._effective_agent(now)
            previous_state = self._session_state(session)
            session.last_event = event.original_event
            session.last_seen = now
            session.last_activity = time.time()
            if event.project_name:
                session.project_name = event.project_name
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
            self._confirmed_selection = None
            self._confirmed_display = None
            self._blocked_after_failure = False
            self._desired = self._effective_state(time.monotonic())
            self._desired_agent = self._effective_agent(time.monotonic())
            self._mode_sync_pending = self._mode == "MANUAL" and (
                self._send_agent_state is not None or self._send_display_state is not None)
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
            self._confirmed_selection = None
            self._confirmed_display = None
            self._pending = None
            self._pending_agent = None
            self._blocked_after_failure = True
            self._integration_state = "BRIDGE_OFFLINE" if self._mode != "MANUAL" else "DISABLED"
            self._condition.notify_all()

    def note_manual_confirmation(self, state, agent=None):
        with self._condition:
            self._confirmed = state
            self._confirmed_agent = agent if isinstance(agent, str) else None
            self._confirmed_selection = None
            self._confirmed_display = None
            self._last_result = f"CONFIRMED {state}"
            self._condition.notify_all()

    def status(self):
        with self._condition:
            now = time.monotonic()
            self._purge_old_sessions(now)
            self._reselect(now)
            self._desired = self._effective_state(now)
            pending_permission = self._permission_details()
            sessions, ended_sessions = self._session_cards(now, pending_permission)
            displayed = self._confirmed_selection if not pending_permission.get("active") else None
            return {
                "host_version": HOST_VERSION,
                "mode": self._mode,
                "integration_enabled": self._mode != "MANUAL",
                "enabled_integrations": self._enabled_integrations(),
                "active_agents": sorted({s.source for s in self._sessions.values() if s.active}),
                "integration_state": self._integration_state,
                "desired_state": self._desired,
                "desired_agent": self._effective_agent(time.monotonic()),
                "displayed_session": ({"source": displayed[0], "session_id": displayed[1]}
                                      if displayed else None),
                "confirmed_state": self._confirmed,
                "confirmed_agent": self._confirmed_agent,
                "pending_state": self._pending,
                "pending_agent": self._pending_agent,
                "last_event": self._last_event,
                "active_sessions": sum(1 for session in self._sessions.values() if session.active),
                "sessions": sessions if self._mode != "MANUAL" else [],
                "ended_sessions": ended_sessions if self._mode != "MANUAL" else [],
                "session_focus": self._focus_status(),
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

    def _permission_details(self):
        try:
            value = self._permission_active()
            return value if isinstance(value, dict) else ({"active": True} if value else {})
        except Exception:
            return {}

    def _focus_status(self):
        now = time.monotonic()
        selected = self._selected_session(now)
        locked = self._locked_session is not None and self._session_eligible(
            self._sessions.get(self._locked_session), now)
        return {"mode": "SESSION_LOCK" if locked else "AUTO_FOCUS",
                "dwell_ms": self._focus_dwell_ms,
                "selected_session": ({"source": selected[0], "session_id": selected[1]}
                                     if selected else None),
                "locked": bool(locked),
                "permission_override": bool(self._permission_details().get("active"))}

    def _display_snapshot(self, selected):
        """Build the bounded, privacy-safe metadata sent with the selected state."""
        if self._mode == "MANUAL":
            return {"project": "", "session_id": "", "active_session_count": 0,
                    "selected_session_position": 0, "focus_mode": "MANUAL"}
        now = time.monotonic()
        sessions = [(key, session) for key, session in self._sessions.items()
                    if self._session_eligible(session, now)]
        sessions.sort(key=lambda row: (row[1].project_name.casefold(),
                                       self._source_identity(row[0][0]), row[1].display_label))
        position = next((index for index, (key, _) in enumerate(sessions, 1)
                         if key == selected), 0)
        session = self._sessions.get(selected) if selected else None
        project = session.project_name if session else ""
        project = "".join(c for c in project if 32 <= ord(c) < 127)[:19]
        session_id = selected[1] if selected and position else ""
        session_id = "".join(c for c in session_id if c.isascii() and (c.isalnum() or c in "-_."))[:39]
        locked = self._locked_session is not None and self._session_eligible(
            self._sessions.get(self._locked_session), now)
        return {"project": project, "session_id": session_id,
                "active_session_count": min(len(sessions), 99),
                "selected_session_position": min(position, 99),
                "focus_mode": "SESSION_LOCK" if locked else "AUTO_FOCUS"}

    def _session_cards(self, now, pending):
        pending_id = pending.get("lifecycle_session_id") or pending.get("session_id")
        pending_source = pending.get("source")
        active_cards, ended_cards = [], []
        for (source, session_id), session in self._sessions.items():
            if not self._source_enabled(source):
                continue
            state = self._session_display_state(session, now)
            stale = session.active and now - session.last_seen > SESSION_STALE_SECONDS
            card = {"source": source, "session_id": session_id,
                          "agent": self._source_identity(source),
                          "project": session.project_name, "label": session.display_label,
                          "state": state, "last_activity": session.last_activity,
                          "pending_permission": bool(session.waiting_user or (pending.get("active")
                              and (not pending_source or pending_source == source)
                              and pending_id in (session_id,))),
                          "stale": stale, "terminated": not session.active,
                          "eligible": self._session_eligible(session, now)}
            (active_cards if session.active else ended_cards).append(card)
        selected = self._selected_session(now)
        displayed = self._confirmed_selection if not pending.get("active") else None
        for card in active_cards + ended_cards:
            card["selected"] = (card["source"], card["session_id"]) == selected
            card["displayed"] = (card["source"], card["session_id"]) == displayed
            card["locked"] = (card["source"], card["session_id"]) == self._locked_session
        sort_key = lambda card: (card["project"].casefold(), card["agent"], card["label"])
        active_cards.sort(key=sort_key)
        ended_cards.sort(key=sort_key)
        return active_cards, ended_cards

    def _session_eligible(self, session, now):
        return (session is not None and self._mode != "MANUAL" and session.active
                and self._source_enabled(session.source)
                and now - session.last_seen <= SESSION_STALE_SECONDS)

    def _session_display_state(self, session, now):
        key = (session.source, session.session_id)
        if self._overlay and self._overlay["session"] == key:
            if self._overlay["expires"] > now:
                return self._overlay["state"]
            self._overlay = None
        return self._session_state(session)

    def _candidate_sessions(self, now):
        return [item[-1] for item in self._candidate_rows(now)]

    def _candidate_rows(self, now):
        candidates = []
        for key, session in self._sessions.items():
            if not self._session_eligible(session, now):
                continue
            state = self._session_display_state(session, now)
            rank = FOCUS_PRIORITY.get(state)
            if rank is None:
                continue
            candidates.append((rank, session.created_at, session.source,
                               session.display_label, key))
        candidates.sort()
        return candidates

    def _selected_session(self, now):
        pending = self._permission_details()
        if pending.get("active"):
            source = pending.get("source")
            session_id = pending.get("lifecycle_session_id") or pending.get("session_id")
            key = (source, session_id)
            if key in self._sessions and self._session_eligible(self._sessions[key], now):
                return key
        if self._locked_session in self._sessions and self._session_eligible(
                self._sessions[self._locked_session], now):
            return self._locked_session
        if self._locked_session is not None:
            self._locked_session = None
        candidates = self._candidate_sessions(now)
        candidate = candidates[0] if candidates else None
        current = self._auto_session
        if current not in candidates:
            self._auto_session = candidate
            self._auto_candidate = candidate
            self._auto_candidate_since = now
            return candidate
        if candidate == current:
            self._auto_candidate = candidate
            self._auto_candidate_since = now
            return current
        if candidate != self._auto_candidate:
            self._auto_candidate = candidate
            self._auto_candidate_since = now
        ranks = {item[-1]: item[0] for item in self._candidate_rows(now)}
        if candidate is not None and ranks.get(candidate, 99) < ranks.get(current, 99):
            self._auto_session = candidate
            return candidate
        dwell = self._focus_dwell_ms / 1000
        if now - self._auto_candidate_since >= dwell:
            self._auto_session = candidate
        return self._auto_session

    def _drop_ineligible_lock(self):
        if self._locked_session:
            session = self._sessions.get(self._locked_session)
            if not session or not self._session_eligible(session, time.monotonic()):
                self._locked_session = None

    def _reselect(self, now):
        self._selected_session(now)

    def _purge_old_sessions(self, now):
        cutoff = now - SESSION_RETENTION_SECONDS
        expired = [key for key, session in self._sessions.items()
                   if session.last_seen < cutoff]
        for key in expired:
            if not self._permission_matches_session(key):
                self._remove_session(key, now)
        for key, expiry in list(self._retired_sessions.items()):
            if expiry <= now:
                self._retired_sessions.pop(key, None)

    def remove_ended_session(self, source, session_id):
        with self._condition:
            if not isinstance(source, str) or not isinstance(session_id, str):
                raise ValueError("source and session_id are required")
            key = (source, session_id)
            session = self._sessions.get(key)
            if session is None or session.active:
                raise ValueError("Only an ended session can be removed")
            if self._permission_matches_session(key):
                raise ValueError("This session has an active permission request and cannot be removed")
            self._remove_session(key, time.monotonic())
            now = time.monotonic()
            self._reselect(now)
            self._condition.notify_all()
            return {"removed": 1, "session_focus": self._focus_status()}

    def clear_ended_sessions(self):
        with self._condition:
            now = time.monotonic()
            removed = 0
            protected = 0
            for key, session in list(self._sessions.items()):
                if session.active or not self._source_enabled(session.source):
                    continue
                if self._permission_matches_session(key):
                    protected += 1
                    continue
                self._remove_session(key, now)
                removed += 1
            self._reselect(now)
            self._condition.notify_all()
            return {"removed": removed, "protected": protected,
                    "session_focus": self._focus_status()}

    def _permission_matches_session(self, key):
        pending = self._permission_details()
        if not pending.get("active"):
            return False
        source = pending.get("source")
        session_id = pending.get("lifecycle_session_id") or pending.get("session_id")
        if not session_id:
            return True
        return (source in (None, key[0])) and session_id == key[1]

    def _remove_session(self, key, now):
        self._sessions.pop(key, None)
        self._retired_sessions[key] = now + SESSION_RETENTION_SECONDS
        while len(self._retired_sessions) > 1024:
            self._retired_sessions.pop(next(iter(self._retired_sessions)))
        if self._locked_session == key:
            self._locked_session = None

    def _effective_agent(self, now):
        key = self._selected_session(now)
        return self._source_identity(key[0]) if key else self._mode_agent()

    def _effective_state(self, now):
        key = self._selected_session(now)
        if not key:
            return "OFFLINE"
        session = self._sessions.get(key)
        return self._session_display_state(session, now) if session else "OFFLINE"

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
        selected = self._selected_session(now)
        for item in self._urgent:
            if item.get("diagnostic"):
                if item["expires"] > now:
                    kept.append(item)
                else:
                    self._finish_event(item["event_id"], "Diagnostic event expired before USB dispatch")
                continue
            session = self._sessions.get(item["session"])
            valid_wait = (item["state"] == "WAITING_USER" and session and session.active
                          and session.waiting_user and item["session"] == selected)
            valid_overlay = (self._overlay and self._overlay["session"] == item["session"]
                             and self._overlay["state"] == item["state"] and self._overlay["expires"] > now
                             and item["session"] == selected)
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
                before_selection = self._desired_selection
                before_display = self._desired_display
                before = self._desired
                before_agent = self._desired_agent
                self._desired_selection = self._selected_session(now)
                self._desired = self._effective_state(now)
                self._desired_agent = self._effective_agent(now)
                self._desired_display = self._display_snapshot(self._desired_selection)
                if (self._desired != before or self._desired_agent != before_agent
                        or self._desired_selection != before_selection
                        or self._desired_display != before_display):
                    self._version += 1
                self._purge_urgent(now)
                if self._permission_details().get("active"):
                    # The permission renderer owns the Wio until its correlated
                    # decision resolves. Keep only the latest desired lifecycle state.
                    self._condition.wait(timeout=0.1)
                    continue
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
                has_display_dispatch = self._send_agent_state is not None or self._send_display_state is not None
                same_agent = not has_display_dispatch or agent == self._confirmed_agent
                selected = (item.get("session") if item and not item.get("diagnostic")
                            else self._desired_selection)
                display_snapshot = self._display_snapshot(selected)
                same_selection = not has_display_dispatch or selected == self._confirmed_selection
                same_display = self._send_display_state is None or display_snapshot == self._confirmed_display
                if state not in VALID_STATES or (state == self._confirmed and same_agent and same_selection and same_display):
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
                dispatch_selection = selected
                dispatch_display = display_snapshot
                result_record = self._event_results.get(dispatch_event_id) if dispatch_event_id else None
                if result_record:
                    result_record["command_sent"] = state
                timeout = self._get_timeout()

            try:
                if self._send_display_state:
                    result = self._send_display_state(state, agent, timeout, dispatch_display)
                elif self._send_agent_state:
                    result = self._send_agent_state(state, agent, timeout)
                else:
                    result = self._send_state(state, timeout)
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
                    if self._send_agent_state or self._send_display_state:
                        returned_agent = result.get("agent")
                        self._confirmed_agent = returned_agent if isinstance(returned_agent, str) else None
                        self._confirmed_selection = dispatch_selection
                    if self._send_display_state:
                        self._confirmed_display = dispatch_display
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

