#!/usr/bin/env python3
"""Local tinyPhos hello and explicit agent-state USB bridge."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import threading
import time
import uuid
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from host_version import DIAGNOSTIC_SCHEMA, HOST_VERSION

from lifecycle import AgentLifecycleManager, default_mode_config_path
from integrations.claude_code.event_mapper import normalize_claude_event
from integrations.codex.event_mapper import normalize_codex_event
from permission_approval import PermissionApprovalManager
from permission_demo import PermissionDemo
from permission_notifications import PermissionNotificationQueue
from agent_configuration import (canonical_project_path, choose_project_directory,
                                 configure_agent, configuration_status)
from serial_ports import choose_port, enumerate_ports

try:
    from serial import Serial, SerialException
except ImportError as exc:
    raise SystemExit("pyserial missing. Use the VS Code Start Control Center task to create its venv.") from exc

ROOT = Path(__file__).resolve().parent
HOST, PORT, BAUD = "127.0.0.1", 8765, 115200
MAX_BODY = 4096
MAX_USB_LINE_BYTES = 320
DEFAULT_TIMEOUT = 30
SETTLE_SECONDS = 2.0
MAX_USB_WAITERS = 8
VALID_STATES = {"OFFLINE", "IDLE", "THINKING", "WORKING", "WAITING_USER", "DONE", "SUCCESS", "ERROR", "NOTIFICATION"}
PERMISSION_CATEGORIES = {
    "file_reading", "file_creation", "file_modification", "directory_creation",
    "running_tests", "building_projects", "installing_dependencies", "git_commit",
    "git_push", "git_pull", "network_requests", "shell_commands", "other_operations",
}


class RequestCancelled(Exception):
    pass


class UsbBusyError(RuntimeError):
    """A bounded USB command slot wait expired or the wait queue was full."""
    outcome = "USB_BUSY"


class DeviceBridge:
    def __init__(self):
        self.lock = threading.RLock()
        self._usb_condition = threading.Condition(self.lock)
        self._usb_waiters = []
        self._usb_waiter_sequence = 0
        self._active_command = None
        self.ser = None
        self.port = ""
        self.state = "DISCONNECTED"
        self.firmware = ""
        self.agent_identity_supported = False
        self.multi_session_display_supported = False
        self.permission_ui_supported = False
        self.permission_scope_display_supported = False
        self.permission_review_only_supported = False
        self.permission_notice_supported = False
        self.permission_categories_supported = False
        self.hello_command_json = None
        self.hello_ack_json = None
        self.hello_capabilities_received = None
        self.hello_capabilities_recognized = []
        self.identity_legacy_reason = "No hello ACK received in this connection"
        self.last_set_state_command_json = None
        self.confirmed_agent = None
        self.confirmed_display = None
        self.ack_latency_ms = None
        self.timeout_seconds = DEFAULT_TIMEOUT
        self.last_error = ""
        self.last_confirmed_state = None
        self.pending_state = None
        self.last_command_result = "NONE"
        self.request_pending = False
        self.active_event = None
        self.active_cancel = None
        self._wire_pending = None
        self._reader_stop = None
        self._reader_thread = None
        self.permission_event_handler = None
        self.generation = 0
        self.logs = deque(maxlen=80)
        self.token = secrets.token_urlsafe(24)
        self.lifecycle = None

    def log(self, category, message):
        with self.lock:
            self.logs.append({"time": time.strftime("%H:%M:%S"), "category": category, "message": message})

    def ports(self):
        return enumerate_ports()

    def status(self):
        with self.lock:
            snapshot = {
                "bridge": "online", "state": self.state,
                "connected": self.state == "CONNECTED",
                "port": self.port or None, "serial_open": bool(self.ser and self.ser.is_open),
                "firmware": self.firmware or None, "ack_latency_ms": self.ack_latency_ms,
                "agent_identity_supported": self.agent_identity_supported,
                "multi_session_display_supported": self.multi_session_display_supported,
                "permission_ui_supported": self.permission_ui_supported,
                "permission_scope_display_supported": self.permission_scope_display_supported,
                "permission_review_only_supported": self.permission_review_only_supported,
                "permission_notice_supported": self.permission_notice_supported,
                "permission_categories_supported": self.permission_categories_supported,
                "last_permission_command_json": getattr(self, "last_permission_command_json", None),
                "host_bridge_path": str(Path(__file__).resolve()),
                "hello_command_json": self.hello_command_json,
                "hello_ack_json": self.hello_ack_json,
                "hello_capabilities_received": self.hello_capabilities_received,
                "hello_capabilities_recognized": list(self.hello_capabilities_recognized),
                "identity_legacy_reason": self.identity_legacy_reason,
                "last_set_state_command_json": self.last_set_state_command_json,
                "confirmed_display": self.confirmed_display,
                "timeout_seconds": self.timeout_seconds, "last_error": self.last_error,
                "last_confirmed_state": self.last_confirmed_state,
                "pending_state": self.pending_state,
                "last_command_result": self.last_command_result,
                "request_pending": self.request_pending,
                "usb_active_command": self._active_command,
                "usb_queue_depth": len(self._usb_waiters),
                "usb_queue": [row[2] for row in sorted(self._usb_waiters)],
                "host_version": HOST_VERSION,
                "logs": list(self.logs),
            }
        snapshot["lifecycle"] = self.lifecycle.status() if self.lifecycle else {
            "host_version": HOST_VERSION, "mode": "MANUAL", "integration_enabled": False,
            "integration_state": "DISABLED", "desired_state": None,
            "confirmed_state": snapshot["last_confirmed_state"], "pending_state": None,
            "last_event": None, "active_sessions": 0,
            "last_command_result": "NONE", "last_error": "",
        }
        return snapshot

    def is_connected(self):
        with self.lock:
            return bool(self.ser and self.ser.is_open and self.state == "CONNECTED")

    def get_timeout(self):
        with self.lock:
            return self.timeout_seconds

    def set_timeout(self, value):
        try:
            timeout = int(value)
        except (TypeError, ValueError):
            raise ValueError("timeout_seconds must be an integer from 1 to 30")
        if not 1 <= timeout <= DEFAULT_TIMEOUT:
            raise ValueError("timeout_seconds must be from 1 to 30")
        with self.lock:
            self.timeout_seconds = timeout
        return {"timeout_seconds": timeout}

    def connect(self, requested="", timeout_seconds=None):
        if timeout_seconds is not None:
            self.set_timeout(timeout_seconds)
        with self.lock:
            if self.ser and self.ser.is_open:
                raise RuntimeError("Port already open; use Hello for a manual retry")
        ports = self.ports()
        try:
            port = choose_port(ports, requested)
        except RuntimeError as exc:
            with self.lock:
                self.state = "ERROR"
                self.last_error = str(exc)
            self.log("ERROR", self.last_error)
            raise RuntimeError(self.last_error) from exc
        try:
            ser = Serial(port=port, baudrate=BAUD, timeout=0.1, write_timeout=1.0)
        except (SerialException, OSError) as exc:
            with self.lock:
                self.state = "ERROR"
                self.last_error = f"Cannot open {port}: {exc}"
            self.log("ERROR", self.last_error)
            raise RuntimeError(self.last_error) from exc
        with self.lock:
            self.generation += 1
            generation = self.generation
            self.ser, self.port = ser, port
            self.state = "HANDSHAKING"
            self.firmware = ""
            self.agent_identity_supported = False
            self.multi_session_display_supported = False
            self.permission_ui_supported = False
            self.permission_scope_display_supported = False
            self.permission_review_only_supported = False
            self.permission_notice_supported = False
            self.permission_categories_supported = False
            self.hello_command_json = None
            self.hello_ack_json = None
            self.hello_capabilities_received = None
            self.hello_capabilities_recognized = []
            self.identity_legacy_reason = "Waiting for hello ACK"
            self.last_set_state_command_json = None
            self.last_permission_command_json = None
            self.confirmed_agent = None
            self.confirmed_display = None
            self.ack_latency_ms = None
            self.last_error = ""
            self.last_confirmed_state = None
            self.last_command_result = "NONE"
            event, cancel = self._prepare_request_locked("hello", None)
            self._active_command = "hello"
            timeout = self.timeout_seconds
            self._reader_stop = threading.Event()
            reader_stop = self._reader_stop
            self._reader_thread = threading.Thread(target=self._serial_reader,
                                                   args=(ser, generation, reader_stop), daemon=True)
            reader = self._reader_thread
        self.log("CONNECTION", f"Port opened: {port} at {BAUD} baud")
        reader.start()
        self._start_worker(generation, event, cancel, "hello", None, timeout, stabilize=True)
        return {"ok": True, "state": "HANDSHAKING", "port": port,
                "timeout_seconds": timeout, "stabilize_seconds": 2.0}

    def hello(self, timeout_seconds=None):
        if timeout_seconds is not None:
            self.set_timeout(timeout_seconds)
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise RuntimeError("USB port is closed; press Connect first")
            if self.request_pending or self._usb_waiters:
                raise UsbBusyError("USB_BUSY: another command is active or queued")
            self.state = "HANDSHAKING"
            self.firmware = ""
            self.agent_identity_supported = False
            self.multi_session_display_supported = False
            self.permission_ui_supported = False
            self.permission_scope_display_supported = False
            self.permission_review_only_supported = False
            self.permission_categories_supported = False
            self.hello_command_json = None
            self.hello_ack_json = None
            self.hello_capabilities_received = None
            self.hello_capabilities_recognized = []
            self.identity_legacy_reason = "Waiting for hello ACK"
            self.last_set_state_command_json = None
            self.last_permission_command_json = None
            self.confirmed_agent = None
            self.confirmed_display = None
            self.ack_latency_ms = None
            self.last_error = ""
            event, cancel = self._prepare_request_locked("hello", None)
            self._active_command = "hello"
            generation, timeout = self.generation, self.timeout_seconds
        self._start_worker(generation, event, cancel, "hello", None, timeout, stabilize=False)
        return {"ok": True, "state": "HANDSHAKING", "port": self.port, "timeout_seconds": timeout}

    def set_state(self, state, timeout_seconds=None, lifecycle=False, agent="tinyPhos", display=None):
        if not isinstance(state, str) or state not in VALID_STATES:
            raise ValueError("state must be one of the defined AgentState values")
        if agent not in ("tinyPhos", "CLAUDE_CODE", "CODEX", "AUTO"):
            raise ValueError("agent must be tinyPhos, CLAUDE_CODE, CODEX, or AUTO")
        if display is not None:
            if not self.multi_session_display_supported:
                raise RuntimeError("Connected firmware does not advertise multi_session_display")
            if not isinstance(display, dict) or set(display) != {
                    "project", "session_id", "active_session_count",
                    "selected_session_position", "focus_mode"}:
                raise ValueError("display snapshot has an invalid shape")
            project, session_id = display["project"], display["session_id"]
            count, position, focus = (display["active_session_count"],
                                      display["selected_session_position"], display["focus_mode"])
            if (not isinstance(project, str) or len(project) > 19 or
                    any(not (c.isascii() and 32 <= ord(c) < 127) for c in project) or
                    not isinstance(session_id, str) or len(session_id) > 39 or
                    any(not (c.isascii() and (c.isalnum() or c in "-_.")) for c in session_id) or
                    type(count) is not int or not 0 <= count <= 99 or
                    type(position) is not int or not 0 <= position <= count or
                    focus not in ("AUTO_FOCUS", "SESSION_LOCK", "MANUAL") or
                    (focus == "MANUAL" and (project or session_id or count or position))):
                raise ValueError("display snapshot contains invalid bounded fields")
        if timeout_seconds is not None:
            self.set_timeout(timeout_seconds)
        with self._usb_condition:
            generation, event, cancel, timeout = self._reserve_usb_slot_locked(
                "set_state", state, self.timeout_seconds, priority=10)
        try:
            self._start_worker(generation, event, cancel, "set_state", state, timeout,
                               stabilize=False, requested_agent=agent, display_snapshot=display)
            if not event.wait(timeout + 1.0):
                with self.lock:
                    # The worker normally owns timeout completion. This bounded
                    # fallback covers a worker that failed before signaling.
                    if self.active_event is event and generation == self.generation:
                        self.last_command_result = f"TIMEOUT set_state {state} after {int(timeout + .999)}s"
                        self.last_error = self.last_command_result
                        if self._wire_pending and self._wire_pending.get("event") is event:
                            self._wire_pending = None
                        cancel.set()
                event.set()
                self.log("TIMEOUT", f"set_state {state} ACK wait expired")
            with self.lock:
                if generation != self.generation:
                    raise RequestCancelled("State request cancelled by disconnect")
                result = self.last_command_result
                if result != f"CONFIRMED {state}":
                    if result.startswith("TIMEOUT"):
                        raise TimeoutError(result)
                    raise RuntimeError(result)
                return {"ok": True, "state": state, "result": result,
                        "ack_latency_ms": self.ack_latency_ms,
                        "agent": self.confirmed_agent,
                        "display": dict(display) if display is not None else None}
        finally:
            self._release_usb_slot(generation, event)

    def send_permission_request(self, request):
        if not isinstance(request, dict): raise ValueError("permission request must be an object")
        scoped = "operation" in request and "project" in request
        expiry = request.get("expires_in_s", self.get_timeout())
        if type(expiry) is not int or not 1 <= expiry <= 40:
            raise ValueError("permission request expires_in_s must be from 1 to 40")
        with self.lock:
            if not self.permission_ui_supported:
                raise RuntimeError("Connected firmware does not advertise permission_ui")
            if scoped and not self.permission_scope_display_supported:
                raise RuntimeError("Connected firmware does not advertise permission_scope_display")
            if request.get("review_only") is True and not self.permission_review_only_supported:
                raise RuntimeError("Connected firmware does not advertise permission_review_only")
            if not self.ser or not self.ser.is_open or self.state != "CONNECTED":
                raise RuntimeError("Wio is not connected")
            connection_generation = self.generation
        with self._usb_condition:
            generation, event, cancel, remaining = self._reserve_usb_slot_locked(
                "permission_request", None, expiry, priority=0,
                expected_generation=connection_generation)
            timeout = min(self.timeout_seconds, remaining)
            expires_in_s = max(1, min(expiry, int(remaining + .999)))
        payload = {"request_id": request["request_id"], "session_id": request["session_id"],
                   "agent": request["agent"], "expires_in_s": expires_in_s}
        if "operation" in request and "project" in request:
            payload.update(operation=request["operation"], project=request["project"])
            if request.get("review_only") is True:
                payload["review_only"] = True
                if self.permission_categories_supported:
                    category = request.get("presentation_category", "other_operations")
                    payload["category"] = category if category in PERMISSION_CATEGORIES else "other_operations"
        else:
            payload["description"] = request["description"]
        try:
            self._start_worker(generation, event, cancel, "permission_request", None, timeout,
                               stabilize=False, payload=payload)
            if not event.wait(timeout + 1.0):
                with self.lock:
                    if self.active_event is event:
                        self.last_command_result = "TIMEOUT permission_request"
                        self.last_error = self.last_command_result
                        if self._wire_pending and self._wire_pending.get("event") is event:
                            self._wire_pending = None
                cancel.set()
                event.set()
            with self.lock:
                if generation != self.generation:
                    raise RequestCancelled("Permission request cancelled by disconnect")
                if self.last_command_result != "CONFIRMED permission_request":
                    raise RuntimeError(self.last_command_result)
            return {"ok": True, "request_id": request["request_id"], "result": "ACKNOWLEDGED"}
        finally:
            self._release_usb_slot(generation, event)

    def send_permission_cancel(self, request_id, session_id, queue_timeout=None):
        with self._usb_condition:
            if not self.permission_ui_supported or not self.ser or self.state != "CONNECTED":
                raise RuntimeError("Permission UI firmware is not connected")
            slot_timeout = self.timeout_seconds if queue_timeout is None else max(
                0.001, min(self.timeout_seconds, float(queue_timeout)))
            generation, event, cancel, timeout = self._reserve_usb_slot_locked(
                "permission_cancel", None, slot_timeout, priority=0)
        try:
            self._start_worker(generation, event, cancel, "permission_cancel", None, timeout,
                               stabilize=False, payload={"request_id": request_id, "session_id": session_id})
            if not event.wait(timeout + 1.0):
                cancel.set()
                raise TimeoutError("Permission cancel ACK timed out")
            with self.lock:
                if generation != self.generation: raise RequestCancelled("Cancel request cancelled by disconnect")
                if self.last_command_result != "CONFIRMED permission_cancel":
                    raise RuntimeError(self.last_command_result)
            return {"ok": True, "result": "CANCEL_ACKNOWLEDGED"}
        finally:
            self._release_usb_slot(generation, event)

    def send_permission_notice(self, request):
        """Deliver a review-only display notice; never waits for a joystick choice."""
        if not isinstance(request, dict) or request.get("review_only") is not True:
            raise ValueError("permission notice must be informational")
        expiry = request.get("expires_in_s", 15)
        if type(expiry) is not int or not 1 <= expiry <= 30:
            raise ValueError("permission notice expiry must be from 1 to 30")
        with self.lock:
            if not self.permission_notice_supported:
                raise RuntimeError("Connected firmware does not advertise permission_notice")
            if not self.permission_scope_display_supported or not self.permission_categories_supported:
                raise RuntimeError("Connected firmware does not advertise review notice display")
            if not self.ser or not self.ser.is_open or self.state != "CONNECTED":
                raise RuntimeError("Wio is not connected")
            connection_generation = self.generation
        with self._usb_condition:
            generation, event, cancel, remaining = self._reserve_usb_slot_locked(
                "permission_notice", None, min(5.0, self.timeout_seconds), priority=5,
                expected_generation=connection_generation)
            timeout = min(self.timeout_seconds, remaining)
            expires_in_s = max(1, min(expiry, int(remaining + .999)))
        payload = {"request_id": request["request_id"], "session_id": request["session_id"],
                   "agent": request["agent"], "operation": "Review required",
                   "project": request["project"], "review_only": True,
                   "category": request["presentation_category"],
                   "expires_in_s": expires_in_s}
        try:
            self._start_worker(generation, event, cancel, "permission_notice", None, timeout,
                               stabilize=False, payload=payload)
            if not event.wait(timeout + .25):
                cancel.set()
                raise TimeoutError("Permission notice ACK timed out")
            with self.lock:
                if generation != self.generation:
                    raise RequestCancelled("Permission notice cancelled by disconnect")
                if self.last_command_result != "CONFIRMED permission_notice":
                    raise RuntimeError(self.last_command_result)
            return {"ok": True, "request_id": request["request_id"], "result": "NOTICE_ACKNOWLEDGED"}
        finally:
            self._release_usb_slot(generation, event)

    def _prepare_request_locked(self, kind, requested_state):
        self.request_pending = True
        self.pending_state = requested_state
        self.active_event = threading.Event()
        self.active_cancel = threading.Event()
        if kind == "set_state":
            self.last_command_result = f"PENDING {requested_state}"
        elif kind == "permission_request":
            self.last_command_result = "PENDING permission_request"
        elif kind == "permission_cancel":
            self.last_command_result = "PENDING permission_cancel"
        elif kind == "permission_notice":
            self.last_command_result = "PENDING permission_notice"
        return self.active_event, self.active_cancel

    def _reserve_usb_slot_locked(self, kind, requested_state, timeout, priority,
                                 expected_generation=None):
        """Reserve the sole command/ACK slot; approval requests outrank notices and states."""
        if not self.ser or not self.ser.is_open or self.state != "CONNECTED":
            raise RuntimeError("Wio is not connected")
        generation = self.generation
        if expected_generation is not None and generation != expected_generation:
            raise RequestCancelled("USB connection changed before the permission command was queued")
        started = time.monotonic()
        deadline = started + max(0.001, float(timeout))
        ticket = None
        if self.request_pending or self._usb_waiters:
            if len(self._usb_waiters) >= MAX_USB_WAITERS:
                self.log("USB BUSY", f"USB_BUSY: bounded queue full; command={kind}")
                raise UsbBusyError("USB_BUSY: bounded command queue is full")
            self._usb_waiter_sequence += 1
            ticket = (priority, self._usb_waiter_sequence, kind)
            self._usb_waiters.append(ticket)
            self._usb_waiters.sort()
            try:
                while self.request_pending or not self._usb_waiters or self._usb_waiters[0] != ticket:
                    if (generation != self.generation or not self.ser or not self.ser.is_open
                            or self.state != "CONNECTED"):
                        raise RequestCancelled("USB command cancelled by disconnect")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        active = self._active_command or "another USB command"
                        self.log("USB BUSY", f"USB_BUSY: {kind} waited for {active} ACK until timeout")
                        raise UsbBusyError(f"USB_BUSY: timed out waiting behind {active}")
                    self._usb_condition.wait(remaining)
                    self._usb_waiters.sort()
            finally:
                if ticket in self._usb_waiters:
                    self._usb_waiters.remove(ticket)
                    self._usb_condition.notify_all()

        if (generation != self.generation or not self.ser or not self.ser.is_open
                or self.state != "CONNECTED"):
            raise RequestCancelled("USB command cancelled by disconnect")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            self.log("USB BUSY", f"USB_BUSY: {kind} did not acquire the command slot before timeout")
            raise UsbBusyError("USB_BUSY: command slot wait expired")
        event, cancel = self._prepare_request_locked(kind, requested_state)
        self._active_command = kind
        if ticket:
            waited_ms = int((time.monotonic() - started) * 1000)
            self.log("USB QUEUE", f"priority command={kind} acquired slot after {waited_ms} ms")
        return generation, event, cancel, remaining

    def _release_usb_slot(self, generation, event):
        with self._usb_condition:
            if generation == self.generation and self.active_event is event:
                self.request_pending = False
                self.pending_state = None
                self.active_event = None
                self.active_cancel = None
                self._active_command = None
                self._usb_condition.notify_all()

    def _start_worker(self, generation, event, cancel, kind, requested_state, timeout, stabilize,
                      requested_agent=None, payload=None, display_snapshot=None):
        worker = threading.Thread(target=self._request_worker,
                                  args=(generation, event, cancel, kind, requested_state, timeout, stabilize,
                                        requested_agent, payload, display_snapshot),
                                  daemon=True)
        worker.start()

    def _request_worker(self, generation, event, cancel, kind, requested_state, timeout, stabilize,
                        requested_agent=None, payload=None, display_snapshot=None):
        with self.lock:
            ser = self.ser
        if ser is None:
            with self.lock:
                self.last_error = "Wio serial port is unavailable"
                self.last_command_result = f"ERROR {self.last_error}"
                if kind == "hello":
                    self._release_usb_slot(generation, event)
            event.set()
            return
        if stabilize:
            if cancel.wait(SETTLE_SECONDS):
                return
            if cancel.is_set():
                return
        try:
            with self.lock:
                if generation != self.generation or self.ser is not ser or cancel.is_set():
                    return
                msg_id = uuid.uuid4().hex[:12]
                message = {"v": 1, "id": msg_id, "type": kind}
                if kind == "set_state":
                    message["state"] = requested_state
                    if requested_agent is not None:
                        message["agent"] = requested_agent
                    if display_snapshot is not None:
                        message.update({
                            "project": display_snapshot["project"],
                            "session_id": display_snapshot["session_id"] or "none",
                            "active_session_count": display_snapshot["active_session_count"],
                            "selected_session_position": display_snapshot["selected_session_position"],
                            "focus_mode": display_snapshot["focus_mode"],
                        })
                if payload:
                    message.update(payload)
                wire = (json.dumps(message, separators=(",", ":")) + "\n").encode("ascii")
                if len(wire) > MAX_USB_LINE_BYTES:
                    raise RuntimeError("USB command exceeds the firmware's 319-byte line limit")
                raw_command_json = wire[:-1].decode("ascii")
                started = time.monotonic()
                self._wire_pending = {"id": msg_id, "event": event, "cancel": cancel,
                                      "kind": kind, "state": requested_state,
                                      "agent": requested_agent, "started": started,
                                      "display": display_snapshot,
                                      "generation": generation}
                written = ser.write(wire)
                if written != len(wire):
                    self._wire_pending = None
                    raise RuntimeError(f"Partial USB write: {written}/{len(wire)} bytes")
                if kind == "hello":
                    self.hello_command_json = raw_command_json
                    self.hello_ack_json = None
                    self.hello_capabilities_received = None
                    self.hello_capabilities_recognized = []
                    self.identity_legacy_reason = "Hello sent; waiting for matching ACK"
                elif kind == "set_state":
                    self.last_set_state_command_json = raw_command_json
                elif kind in ("permission_request", "permission_cancel", "permission_notice"):
                    self.last_permission_command_json = raw_command_json
            self.log("HELLO TX" if kind == "hello" else "STATE TX" if kind == "set_state" else "PERMISSION TX",
                     msg_id if kind == "hello" else f"id={msg_id} kind={kind}")
            if event.wait(timeout):
                return
            if cancel.is_set(): return
            with self.lock:
                if generation == self.generation and self.ser is ser:
                    if self._wire_pending and self._wire_pending.get("id") == msg_id:
                        self._wire_pending = None
                    if kind == "hello":
                        self.state = "TIMEOUT"
                        self.last_error = f"No matching hello ACK within {timeout}s"
                        self.identity_legacy_reason = self.last_error
                    elif kind == "set_state":
                        self.last_command_result = (
                            f"TIMEOUT set_state {requested_state} after {int(timeout + .999)}s")
                    elif kind == "permission_notice":
                        self.last_command_result = "TIMEOUT permission_notice"
                    else:
                        self.last_command_result = "TIMEOUT permission_request"
                    if kind == "hello":
                        self._release_usb_slot(generation, event)
            self.log("TIMEOUT", f"{kind} after {timeout}s")
            event.set()
        except (SerialException, OSError, RuntimeError) as exc:
            with self.lock:
                if generation == self.generation and self.ser is ser and not cancel.is_set():
                    if self._wire_pending and self._wire_pending.get("event") is event:
                        self._wire_pending = None
                    self.last_error = str(exc)
                    if kind == "hello":
                        self.state = "ERROR"
                        self.identity_legacy_reason = f"Handshake failed: {exc}"
                    elif kind == "set_state":
                        self.last_command_result = f"ERROR {exc}"
                    elif kind == "permission_notice":
                        self.last_command_result = f"ERROR {exc}"
                    else:
                        self.last_command_result = f"ERROR {exc}"
                    if kind == "hello":
                        self._release_usb_slot(generation, event)
            if not cancel.is_set():
                self.log("ERROR", str(exc))
            event.set()

    def _serial_reader(self, ser, generation, stop_event):
        buffer = bytearray()
        # A blocking line reader owns serial RX for this connection. The bridge
        # does not poll, emit heartbeats, or open a second serial reader.
        try: ser.timeout = None
        except AttributeError: pass
        while not stop_event.is_set():
            try:
                chunk = ser.read_until(b"\n")
            except (SerialException, OSError) as exc:
                if not stop_event.is_set(): self.log("SERIAL RX ERROR", str(exc))
                return
            if not chunk: continue
            buffer.extend(chunk)
            if len(buffer) > 4096:
                buffer.clear(); self.log("SERIAL RX", "discarded oversized line"); continue
            while b"\n" in buffer:
                raw, _, remainder = buffer.partition(b"\n"); buffer = bytearray(remainder)
                try: response = json.loads(raw.rstrip(b"\r").decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError): continue
                if not isinstance(response, dict) or response.get("v") != 1: continue
                if response.get("type") in ("permission_response", "permission_cancel"):
                    handler = self.permission_event_handler
                    if handler:
                        try:
                            handler(response)
                        except (ValueError, RuntimeError) as exc:
                            self.log("PERMISSION RX", str(exc))
                        try: self._ack_permission_event(ser, generation, response.get("id"))
                        except (SerialException, OSError, RuntimeError) as exc:
                            self.log("PERMISSION ACK TX", str(exc))
                    continue
                if response.get("type") != "ack": continue
                self._accept_ack(ser, generation, response, raw.rstrip(b"\r").decode("utf-8", "replace"))

    def _ack_permission_event(self, ser, generation, event_id):
        if (not isinstance(event_id, str) or not event_id or len(event_id) > 24 or
                any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for c in event_id)):
            self.log("PERMISSION RX", "ignored event with unsafe message ID")
            return
        wire = (json.dumps({"v": 1, "id": event_id, "type": "ack"}, separators=(",", ":")) + "\n").encode("ascii")
        with self.lock:
            if generation != self.generation or self.ser is not ser or not ser.is_open: return
            written = ser.write(wire)
            if written != len(wire): raise RuntimeError("Partial permission event ACK write")
        self.log("PERMISSION ACK TX", event_id)

    def _accept_ack(self, ser, generation, response, raw_json):
        with self.lock:
            pending = self._wire_pending
            if (not pending or response.get("id") != pending["id"] or
                    generation != self.generation or ser is not self.ser): return
            kind, state = pending["kind"], pending["state"]
            if kind == "hello":
                if response.get("device") != "tinyPhos":
                    error = "Hello ACK did not identify tinyPhos"
                else: error = None
            elif kind == "set_state" and response.get("state") != state:
                error = "ACK state does not match the requested state"
            elif kind == "set_state" and pending.get("display") is not None and any(
                    response.get(field) != expected for field, expected in (
                        ("session_id", pending["display"]["session_id"] or "none"),
                        ("active_session_count", pending["display"]["active_session_count"]),
                        ("selected_session_position", pending["display"]["selected_session_position"]),
                        ("focus_mode", pending["display"]["focus_mode"]))):
                error = "ACK display snapshot does not match the selected host session"
            elif kind == "permission_request" and response.get("permission_request") is not True:
                error = "Permission request ACK is invalid"
            elif kind == "permission_cancel" and response.get("permission_cancel") is not True:
                error = "Permission cancel ACK is invalid"
            elif kind == "permission_notice" and response.get("permission_notice") is not True:
                error = "Permission notice ACK is invalid"
            else: error = None
            event = pending["event"]
            if error:
                self.last_error = error
                self.last_command_result = f"ERROR {error}"
                self._wire_pending = None
                if kind == "hello":
                    self._release_usb_slot(generation, event)
                event.set()
                return
            latency = round((time.monotonic() - pending["started"]) * 1000.0, 2)
            self.ack_latency_ms = latency
            if kind == "hello":
                capabilities = response.get("capabilities", [])
                capability_list = capabilities if isinstance(capabilities, list) else []
                self.firmware = str(response.get("firmware") or "")
                self.agent_identity_supported = "agent_identity" in capability_list
                self.multi_session_display_supported = "multi_session_display" in capability_list
                self.permission_ui_supported = "permission_ui" in capability_list
                self.permission_scope_display_supported = "permission_scope_display" in capability_list
                self.permission_review_only_supported = "permission_review_only" in capability_list
                self.permission_notice_supported = "permission_notice" in capability_list
                self.permission_categories_supported = "permission_categories" in capability_list
                self.hello_ack_json = raw_json
                self.hello_capabilities_received = response.get("capabilities")
                self.hello_capabilities_recognized = [value for value in capability_list
                                                       if value in ("agent_identity", "permission_ui",
                                                                    "permission_scope_display",
                                                                    "permission_review_only",
                                                                    "permission_notice",
                                                                    "permission_categories",
                                                                    "multi_session_display")]
                if self.agent_identity_supported:
                    self.identity_legacy_reason = "Capability 'agent_identity' recognized in hello ACK"
                elif "capabilities" not in response:
                    self.identity_legacy_reason = "Hello ACK has no 'capabilities' field"
                elif not isinstance(capabilities, list):
                    self.identity_legacy_reason = "Hello ACK 'capabilities' field is not a JSON array"
                else:
                    self.identity_legacy_reason = "Hello ACK capabilities do not contain exact value 'agent_identity'"
                self.state = "CONNECTED"
            elif kind == "set_state":
                ack_agent = response.get("agent")
                if ack_agent is not None and ack_agent != pending["agent"]:
                    self.last_error = "ACK agent does not match the requested identity"
                    self.last_command_result = f"ERROR {self.last_error}"
                    self._wire_pending = None
                    event.set()
                    return
                self.last_confirmed_state = state; self.confirmed_agent = ack_agent
                if pending.get("display") is not None:
                    self.confirmed_display = dict(pending["display"])
                self.last_command_result = f"CONFIRMED {state}"
            else:
                self.last_command_result = f"CONFIRMED {kind}"
            self._wire_pending = None
            if kind == "hello":
                self._release_usb_slot(generation, event)
        self.log("ACK RX", f"id={response.get('id')} type={kind}")
        self.log("LATENCY", f"{latency:.2f} ms")
        if kind == "hello" and self.lifecycle: self.lifecycle.on_bridge_ready()
        event.set()

    def disconnect(self):
        handler = self.permission_event_handler
        owner = getattr(handler, "__self__", None)
        if self.is_connected() and owner and hasattr(owner, "status"):
            current = owner.status()
            if current.get("status") == "PENDING" and current.get("device_sent"):
                try: self.send_permission_cancel(current["request_id"], current["session_id"], queue_timeout=1)
                except (RuntimeError, TimeoutError, RequestCancelled) as exc:
                    self.log("PERMISSION CANCEL", f"could not notify Wio before disconnect: {exc}")
        with self.lock:
            self.generation += 1
            cancel, event = self.active_cancel, self.active_event
            was_pending_state = self.pending_state
            ser, self.ser = self.ser, None
            reader_stop, self._reader_stop = self._reader_stop, None
            self._reader_thread = None
            self._wire_pending = None
            self._usb_waiters.clear()
            self._active_command = None
            port, self.port = self.port, ""
            self.state = "DISCONNECTED"
            self.firmware = ""
            self.agent_identity_supported = False
            self.multi_session_display_supported = False
            self.permission_ui_supported = False
            self.permission_scope_display_supported = False
            self.permission_review_only_supported = False
            self.permission_notice_supported = False
            self.permission_categories_supported = False
            self.confirmed_agent = None
            self.confirmed_display = None
            self.ack_latency_ms = None
            self.last_error = ""
            self.request_pending = False
            self.pending_state = None
            self.active_event = self.active_cancel = None
            self._usb_condition.notify_all()
            if was_pending_state:
                self.last_command_result = f"CANCELLED {was_pending_state}"
        if cancel:
            cancel.set()
        if reader_stop: reader_stop.set()
        if event:
            event.set()
        if ser:
            try:
                ser.close()
            except Exception as exc:
                self.log("ERROR", f"Error closing serial port: {exc}")
        self.log("DISCONNECTION", f"Port closed: {port}" if port else "Disconnected")
        if self.lifecycle:
            self.lifecycle.on_bridge_disconnected()
        if owner and hasattr(owner, "cancel_on_disconnect"):
            owner.cancel_on_disconnect()
        return {"ok": True, "state": "DISCONNECTED"}


bridge = DeviceBridge()
lifecycle = AgentLifecycleManager(
    send_state=lambda state, timeout: bridge.set_state(state, timeout, lifecycle=True),
    send_agent_state=lambda state, agent, timeout: bridge.set_state(
        state, timeout, lifecycle=True, agent=agent),
    send_display_state=lambda state, agent, timeout, display: bridge.set_state(
        state, timeout, lifecycle=True, agent=agent, display=display),
    is_connected=bridge.is_connected,
    get_timeout=bridge.get_timeout,
    mode_config_path=default_mode_config_path(),
    log_event=bridge.log,
    permission_active=lambda: active_permission_session(),
)
bridge.lifecycle = lifecycle
permission_demo = PermissionDemo()
permission_notifications = PermissionNotificationQueue(
    send_notice=bridge.send_permission_notice,
    send_cancel=bridge.send_permission_cancel,
    is_connected=bridge.is_connected,
    log=bridge.log,
)
permission_approval = PermissionApprovalManager(
    send_request=bridge.send_permission_request,
    send_cancel=bridge.send_permission_cancel,
    is_connected=bridge.is_connected,
    capability_supported=lambda: bridge.permission_ui_supported,
    preference_path=default_mode_config_path(),
    log=bridge.log,
    scope_display_supported=lambda: bridge.permission_scope_display_supported,
    review_only_supported=lambda: bridge.permission_review_only_supported,
    notification_supported=lambda: bridge.permission_notice_supported,
    enqueue_notice=permission_notifications.enqueue,
)


def active_permission_session():
    active = permission_approval.active_request()
    if active.get("active"):
        return active
    notice = permission_notifications.status()
    if notice.get("displaying"):
        return {"active": True, "source": notice.get("source"),
                "session_id": notice.get("session_id"),
                "lifecycle_session_id": notice.get("lifecycle_session_id")}
    return {}


class PermissionMessageRouter:
    def handle_device_message(self, message):
        if permission_approval.handle_device_message(message):
            return True
        return permission_demo.handle_device_message(message)

    def status(self):
        current = permission_approval.status()
        if current.get("pending"):
            return {**current, "status": "PENDING", "device_sent": True}
        return permission_demo.status()

    def cancel_on_disconnect(self):
        permission_approval.cancel_on_disconnect()
        permission_notifications.cancel_on_disconnect()
        permission_demo.cancel_on_disconnect()


permission_message_router = PermissionMessageRouter()
bridge.permission_event_handler = permission_message_router.handle_device_message


class Handler(BaseHTTPRequestHandler):
    server_version = "tinyPhosLifecycle/1.0"

    def log_message(self, fmt, *args):
        return

    def _json(self, code, payload):
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _guard(self, app=False):
        host = self.headers.get("Host", "").split(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            self._json(403, {"error": "loopback host required"})
            return False
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc not in ("127.0.0.1:8765", "localhost:8765"):
            self._json(403, {"error": "cross-origin request rejected"})
            return False
        if app and self.headers.get("X-TinyPhos-Token") != bridge.token:
            self._json(403, {"error": "local token required"})
            return False
        return True

    def do_GET(self):
        if self.path == "/":
            body = (ROOT / "dashboard" / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/api/v1/agent-configuration":
            if not self._guard(app=True): return
            try:
                self._json(200, configuration_status(
                    preference_path=permission_approval.preference_path))
            except (OSError, RuntimeError, ValueError) as exc:
                self._json(500, {"error": f"Could not read agent configuration: {exc}"})
            return
        if not self._guard(): return
        if self.path == "/health":
            self._json(200, {"ok": True, "service": "tinyPhos", "pid": os.getpid(),
                             "host_version": HOST_VERSION,
                             "bridge_path": str(Path(__file__).resolve()),
                             "diagnostic_schema": DIAGNOSTIC_SCHEMA})
        elif self.path == "/api/v1/session": self._json(200, {"token": bridge.token})
        elif self.path == "/api/v1/devices": self._json(200, {"devices": bridge.ports()})
        elif self.path == "/api/v1/status":
            status = bridge.status()
            status["claude_interactive_approval"] = permission_approval.status()
            status["codex_interactive_approval"] = permission_approval.status("codex")
            status["permission_notifications"] = permission_notifications.status()
            self._json(200, status)
        elif self.path == "/api/v1/claude-permission":
            self._json(200, permission_approval.status())
        elif self.path == "/api/v1/codex-permission":
            self._json(200, permission_approval.status("codex"))
        elif self.path == "/api/v1/permission-demo": self._json(200, permission_demo.status())
        else: self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._guard(app=True): return
        try:
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self._json(415, {"error": "application/json required"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_BODY:
                self._json(413, {"error": "request too large"})
                return
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict): raise ValueError("JSON object required")
            if self.path == "/api/v1/agent-configuration/project-picker":
                if body:
                    raise ValueError("Project picker accepts no path or filesystem options")
                selected = choose_project_directory()
                self._json(200, {"selected": bool(selected), "project": selected})
                return
            if self.path == "/api/v1/agent-configuration":
                allowed = {"provider", "feature", "scope", "operation", "project", "confirmed"}
                if set(body) - allowed or not {"provider", "feature", "scope", "operation"}.issubset(body):
                    raise ValueError("Agent configuration request has invalid fields")
                confirmed = body.get("confirmed", False)
                if not isinstance(confirmed, bool):
                    raise ValueError("confirmed must be a boolean")
                project = (str(canonical_project_path(body["project"]))
                           if body.get("scope") == "project" and body.get("project") else None)
                try:
                    result = configure_agent(body["provider"], body["feature"], body["scope"],
                                             body["operation"], project=project,
                                             confirmed=confirmed,
                                             preference_path=permission_approval.preference_path)
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                    self._json(409, {"error": f"Agent configuration failed: {exc}"})
                    return
                self._json(200, result)
                return
            if self.path == "/api/v1/permission-demo":
                action = body.get("action")
                if action == "create" and set(body) in ({"action"}, {"action", "agent"}):
                    result = permission_demo.create(body.get("agent", "CODEX"))
                elif action == "send_to_device" and set(body) == {"action", "request_id"}:
                    current = permission_demo.status()
                    if current.get("request_id") != body["request_id"] or current.get("status") != "PENDING":
                        raise ValueError("permission request is no longer pending")
                    request = {**current, "expires_in_s": permission_demo.remaining_seconds()}
                    bridge.send_permission_request(request)
                    result = permission_demo.mark_device_sent(body["request_id"])
                elif action == "select" and set(body) == {"action", "request_id", "choice"}:
                    result = permission_demo.select(body["request_id"], body["choice"])
                elif action == "confirm" and set(body) == {"action", "request_id"}:
                    result = permission_demo.confirm(body["request_id"])
                elif action == "cancel" and set(body) == {"action", "request_id"}:
                    current = permission_demo.status()
                    if current.get("request_id") != body["request_id"]:
                        raise ValueError("unknown permission request")
                    if current.get("device_sent") and bridge.is_connected():
                        bridge.send_permission_cancel(current["request_id"], current["session_id"])
                    result = permission_demo.cancel(body["request_id"])
                else:
                    raise ValueError("invalid permission demo action")
                self._json(200, result)
                return
            if self.path in ("/api/v1/claude-interactive-approval", "/api/v1/codex-interactive-approval"):
                if set(body) != {"enabled"} or not isinstance(body["enabled"], bool):
                    raise ValueError("exactly one boolean field, enabled, is required")
                source = "codex" if self.path.endswith("codex-interactive-approval") else "claude-code"
                self._json(200, permission_approval.set_enabled(body["enabled"], source))
                return
            if self.path in ("/api/v1/claude-permission", "/api/v1/codex-permission"):
                source = "codex" if self.path.endswith("codex-permission") else "claude-code"
                expected = {"source", "request_id", "session_id", "lifecycle_session_id",
                            "agent", "classification", "project", "operation", "description",
                            "expires_in_s", "project_root"}
                optional = {"review_only", "presentation_category", "tool_name"}
                if not expected.issubset(body) or set(body) - expected - optional:
                    self._json(200, {"decision": None, "outcome": "INVALID_REQUEST"})
                    return
                if body.get("source") != source:
                    self._json(200, {"decision": None, "outcome": "INVALID_REQUEST"})
                    return
                try:
                    project = Path(body["project_root"]).expanduser().resolve(strict=True)
                    if not project.is_dir():
                        raise ValueError("project root is not a directory")
                    body["project_root"] = str(project)
                except (OSError, RuntimeError, TypeError, ValueError):
                    self._json(200, {"decision": None, "outcome": "INVALID_REQUEST"})
                    return
                result = permission_approval.process(body)
                self._json(200, result)
                return
            if self.path in ("/api/v1/claude-permission/cancel", "/api/v1/codex-permission/cancel"):
                source = "codex" if self.path.endswith("codex-permission/cancel") else "claude-code"
                if set(body) != {"event", "session_id", "project_root"}:
                    self._json(200, {"cancelled": False})
                    return
                if body["event"] not in ("Interrupt", "SessionEnd"):
                    self._json(200, {"cancelled": False})
                    return
                try:
                    project = Path(body["project_root"]).expanduser().resolve(strict=True)
                    session = body["session_id"]
                    prefix = "cx-" if source == "codex" else "cc-"
                    if (not project.is_dir() or not permission_approval.project_installed(str(project), source)
                            or not isinstance(session, str) or not session.startswith(prefix)
                            or len(session) > 32):
                        raise ValueError("untrusted cancellation")
                except (OSError, RuntimeError, TypeError, ValueError):
                    self._json(200, {"cancelled": False})
                    return
                cancelled = permission_approval.cancel_session(session)
                permission_notifications.clear_session(source, session)
                self._json(200, {"cancelled": bool(cancelled)})
                return
            if self.path == "/api/v1/events":
                source = body.get("source")
                event = normalize_codex_event(body) if source == "codex" else normalize_claude_event(body)
                if (event.source == "claude-code" and
                        event.original_event in ("Interrupt", "SessionEnd")):
                    permission_approval.cancel_session(event.session_id)
                permission_notifications.on_lifecycle_event(event)
                lifecycle.ingest(event)
                self.send_response(204)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            if self.path == "/api/v1/events/test":
                if set(body) - {"source"}:
                    raise ValueError("test event accepts only a source")
                event_id = "dashboard-" + uuid.uuid4().hex
                source = body.get("source", "claude-code")
                if source not in ("claude-code", "codex"):
                    raise ValueError("unsupported test event source")
                event_payload = {
                    "source": source, "session_id": "dashboard-test",
                    "event": "UserPromptSubmit", "event_id": event_id,
                }
                event = (normalize_codex_event({"hook_event_name": "UserPromptSubmit",
                         "session_id": "dashboard-test", "event_id": event_id})
                         if source == "codex" else normalize_claude_event(event_payload))
                lifecycle.ingest(event, diagnostic=True)
                result = lifecycle.wait_for_event(event_id, bridge.get_timeout() + 1.0)
                if result is None:
                    result = {"event_received": "UserPromptSubmit", "desired_state": None,
                              "command_sent": None, "ack_received": False,
                              "ignored_reason": "Lifecycle result expired"}
                result.pop("complete", None)
                self._json(200, result)
                return
            if self.path == "/api/v1/lifecycle/config":
                if set(body) != {"mode"}:
                    raise ValueError("exactly one field, mode, is required")
                result = lifecycle.configure(body["mode"])
                self._json(200, result)
                return
            if self.path == "/api/v1/session-focus":
                if set(body) != {"session"}:
                    raise ValueError("session focus request must contain session (or null to unlock)")
                session = body.get("session")
                if session is not None and (not isinstance(session, dict)
                        or set(session) != {"source", "session_id"}
                        or not all(isinstance(session[key], str) for key in session)):
                    raise ValueError("session must identify one available session")
                result = lifecycle.configure_focus(session)
                self._json(200, result)
                return
            if self.path == "/api/v1/sessions/remove":
                if set(body) != {"source", "session_id"}:
                    raise ValueError("session removal requires source and session_id")
                result = lifecycle.remove_ended_session(body["source"], body["session_id"])
                self._json(200, result)
                return
            if self.path == "/api/v1/sessions/clear-ended":
                if body:
                    raise ValueError("clearing ended sessions accepts an empty object")
                result = lifecycle.clear_ended_sessions()
                self._json(200, result)
                return
            if self.path == "/api/v1/connect": result = bridge.connect(body.get("port", ""), body.get("timeout_seconds"))
            elif self.path == "/api/v1/disconnect": result = bridge.disconnect()
            elif self.path == "/api/v1/hello": result = bridge.hello(body.get("timeout_seconds"))
            elif self.path == "/api/v1/config": result = bridge.set_timeout(body.get("timeout_seconds"))
            elif self.path == "/api/v1/state":
                if lifecycle.status()["mode"] != "MANUAL":
                    self._json(409, {"error": "Manual state control is disabled in automatic mode"})
                    return
                result = bridge.set_state(body.get("state"), body.get("timeout_seconds"),
                    agent="tinyPhos", display={"project": "", "session_id": "",
                        "active_session_count": 0, "selected_session_position": 0,
                        "focus_mode": "MANUAL"})
                lifecycle.note_manual_confirmation(result["state"], result.get("agent"))
            else:
                self._json(404, {"error": "not found"})
                return
            self._json(202 if result.get("state") == "HANDSHAKING" else 200, result)
        except TimeoutError as exc:
            self._json(504, {"error": str(exc)})
        except subprocess.SubprocessError as exc:
            self._json(409, {"error": f"Agent configuration command failed: {exc}"})
        except OSError:
            self._json(500, {"error": "Could not save local mode preference"})
        except RequestCancelled as exc:
            self._json(409, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc) or "invalid JSON"})
        except RuntimeError as exc:
            self._json(409, {"error": str(exc)})


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"tinyPhos dashboard: http://{HOST}:{PORT}", flush=True)
    if os.environ.get("TINYPHOS_OPEN_BROWSER", "1") == "1":
        threading.Timer(0.5, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.disconnect()
        lifecycle.close()
        server.server_close()


if __name__ == "__main__":
    main()
