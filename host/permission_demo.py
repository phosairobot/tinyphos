"""Isolated Control Center permission-flow prototype; never connected to agent hooks."""
from __future__ import annotations

import secrets
import threading
import time


CHOICES = ("ALLOW_ONCE", "DENY", "REVIEW_ON_COMPUTER")
LABELS = {
    "ALLOW_ONCE": "Allow Once",
    "DENY": "Deny",
    "REVIEW_ON_COMPUTER": "Review on Computer",
}


class PermissionDemo:
    """One bounded, in-memory simulated request requiring a separate confirmation."""

    def __init__(self, timeout_seconds=60):
        self._lock = threading.RLock()
        self._timeout_seconds = timeout_seconds
        self._request = None

    def _expire_locked(self):
        request = self._request
        if request and request["status"] == "PENDING" and time.monotonic() >= request["deadline"]:
            request["status"] = "TIMED_OUT"
            request["selected"] = None

    def status(self):
        with self._lock:
            self._expire_locked()
            if not self._request:
                return {"status": "NONE", "choices": list(CHOICES)}
            request = self._request
            return {key: request[key] for key in (
                "request_id", "session_id", "agent", "description", "status", "selected", "result", "device_sent")
                    } | {"choices": list(CHOICES), "choice_labels": LABELS.copy()}

    def remaining_seconds(self):
        with self._lock:
            self._expire_locked()
            if not self._request or self._request["status"] != "PENDING":
                return 1
            return max(1, min(300, int(self._request["deadline"] - time.monotonic() + 0.999)))

    def mark_device_send_failed(self, request_id):
        with self._lock:
            if self._request and self._request["request_id"] == request_id:
                self._request["device_sent"] = False
            return self.status()

    def remaining_seconds(self):
        with self._lock:
            self._expire_locked()
            if not self._request or self._request["status"] != "PENDING":
                return 1
            return max(1, min(300, int(self._request["deadline"] - time.monotonic() + 0.999)))

    def mark_device_send_failed(self, request_id):
        with self._lock:
            if self._request and self._request["request_id"] == request_id:
                self._request["device_sent"] = False
            return self.status()

    def create(self, agent="CODEX"):
        if agent not in ("CODEX", "CLAUDE_CODE"):
            raise ValueError("agent must be CODEX or CLAUDE_CODE")
        with self._lock:
            self._expire_locked()
            if self._request and self._request["status"] == "PENDING":
                raise RuntimeError("A simulated permission request is already pending")
            request_id = secrets.token_hex(8)
            self._request = {
                "request_id": request_id,
                "session_id": "demo-" + secrets.token_hex(6),
                "agent": agent, "description": "Simulated tool permission request",
                "status": "PENDING", "selected": None, "result": None,
                "device_sent": False,
                "deadline": time.monotonic() + self._timeout_seconds,
            }
            return self.status()

    def select(self, request_id, choice):
        if choice not in CHOICES:
            raise ValueError("unsupported permission choice")
        with self._lock:
            self._expire_locked()
            request = self._require_pending(request_id)
            request["selected"] = choice
            return self.status()

    def confirm(self, request_id):
        with self._lock:
            self._expire_locked()
            request = self._require_pending(request_id)
            if not request["selected"]:
                raise ValueError("select an option before confirming")
            request["status"] = "COMPLETED"
            # This result is display-only. It is never returned to Claude Code or Codex.
            request["result"] = request["selected"]
            return self.status()

    def cancel(self, request_id):
        with self._lock:
            self._expire_locked()
            request = self._require_pending(request_id)
            request["status"] = "CANCELLED"
            request["selected"] = None
            return self.status()

    def mark_device_sent(self, request_id):
        with self._lock:
            self._expire_locked()
            request = self._require_pending(request_id)
            request["device_sent"] = True
            return self.status()

    def handle_device_message(self, message):
        with self._lock:
            self._expire_locked()
            request = self._request
            if (not request or request["status"] != "PENDING" or not request["device_sent"] or
                    message.get("request_id") != request["request_id"] or
                    message.get("session_id") != request["session_id"]):
                raise ValueError("ignored stale or mismatched device permission response")
            if message.get("type") == "permission_cancel":
                request["status"] = "CANCELLED"
                request["selected"] = None
                return self.status()
            wire_choice = message.get("choice")
            choice_map = {"allow_once": "ALLOW_ONCE", "deny": "DENY",
                          "review_on_computer": "REVIEW_ON_COMPUTER"}
            if message.get("type") != "permission_response" or wire_choice not in choice_map:
                raise ValueError("invalid device permission response")
            choice = choice_map[wire_choice]
            request["selected"] = choice
            request["result"] = choice
            request["status"] = "COMPLETED"
            return self.status()

    def cancel_on_disconnect(self):
        with self._lock:
            self._expire_locked()
            if self._request and self._request["status"] == "PENDING" and self._request["device_sent"]:
                self._request["status"] = "CANCELLED"
                self._request["selected"] = None
            return self.status()

    def _require_pending(self, request_id):
        request = self._request
        if not request or not secrets.compare_digest(request["request_id"], str(request_id or "")):
            raise ValueError("unknown permission request")
        if request["status"] != "PENDING":
            raise RuntimeError("permission request is no longer pending")
        return request
