"""One-shot, fail-closed routing for native agent permission hooks."""
from __future__ import annotations

import secrets
import re
import threading
import time
from collections import deque

from integrations.claude_code.permission_classifier import (
    PRESENTATION_LABELS, classification_is_supported, operation_matches_classification,
)
from permission_registry import project_is_registered


class PermissionApprovalManager:
    def __init__(self, send_request, send_cancel, is_connected, capability_supported,
                 preference_path, log=None, timeout_seconds=40,
                 scope_display_supported=lambda: True,
                 review_only_supported=lambda: True,
                 notification_supported=lambda: False, enqueue_notice=None):
        self._send_request = send_request
        self._send_cancel = send_cancel
        self._is_connected = is_connected
        self._capability_supported = capability_supported
        self._scope_display_supported = scope_display_supported
        self._review_only_supported = review_only_supported
        self._notification_supported = notification_supported
        self._enqueue_notice = enqueue_notice
        self._preference_path = preference_path
        self._log = log
        self._timeout_seconds = max(1, min(40, int(timeout_seconds)))
        self._condition = threading.Condition()
        self._active = None
        self._completed_order = deque()
        self._last = {"outcome": "NONE", "request_id": None, "session_id": None,
                      "description": None, "operation": None, "project": None,
                      "review_only": False, "started_at": None, "duration_ms": None}
        self._last_by_source = {}
        self._last_sequence_by_source = {}
        self._request_sequence = 0
        self._completed_ids = set()

    def _prefs(self):
        from preferences import load_preferences
        return load_preferences(self._preference_path)

    @property
    def preference_path(self):
        return self._preference_path

    @staticmethod
    def _source_config(source):
        return {"claude-code": ("CLAUDE_CODE", "claude_interactive_approval_enabled",
                                "claude_permission_projects", "cc"),
                "codex": ("CODEX", "codex_interactive_approval_enabled",
                          "codex_permission_projects", "cx")}.get(source)

    def enabled(self, source="claude-code"):
        config = self._source_config(source)
        return bool(config and self._prefs().get(config[1]) is True)

    def project_installed(self, project_root, source="claude-code"):
        config = self._source_config(source)
        return bool(config and project_is_registered(project_root, source, self._preference_path))

    def set_enabled(self, value, source="claude-code"):
        if not isinstance(value, bool):
            raise ValueError("enabled must be boolean")
        config = self._source_config(source)
        if not config:
            raise ValueError("unsupported permission source")
        from preferences import update_preferences
        update_preferences(self._preference_path, **{config[1]: value})
        if not value:
            self._cancel_active(source=source)
        return self.status(source)

    def status(self, source="claude-code"):
        preferences = self._prefs()
        config = self._source_config(source)
        if not config:
            raise ValueError("unsupported permission source")
        with self._condition:
            pending = self._active if self._active and self._active.get("source") == source else None
            result = dict(self._last_by_source.get(source, {"outcome": "NONE", "request_id": None,
                "session_id": None, "lifecycle_session_id": None, "source": source,
                "description": None, "operation": None, "project": None,
                "review_only": False, "started_at": None, "duration_ms": None}))
            if pending:
                result.update({
                    "outcome": "PENDING", "request_id": pending["request_id"],
                    "session_id": pending["session_id"], "description": pending["description"],
                    "lifecycle_session_id": pending.get("lifecycle_session_id"),
                    "source": pending.get("source"),
                    "operation": pending["operation"], "project": pending["project"],
                    "review_only": pending.get("review_only", False),
                    "started_at": pending["started_at"],
                    "remaining_seconds": max(0, int(pending["deadline"] - time.monotonic())),
                })
            result.update({
                "enabled": preferences.get(config[1]) is True,
                "hook_api_supported": bool(preferences.get(
                    "claude_permission_hook_version" if source == "claude-code"
                    else "codex_permission_hook_version")) and bool(preferences.get(config[2], [])),
                "hook_version": preferences.get("claude_permission_hook_version" if source == "claude-code"
                                                  else "codex_permission_hook_version"),
                "installed_project_count": (len(preferences.get(config[2], []))
                                            if isinstance(preferences.get(config[2], []), list) else 0),
                "firmware_supported": bool(self._capability_supported()),
                "scope_display_supported": bool(self._scope_display_supported()),
                "review_only_supported": bool(self._review_only_supported()),
                "permission_notice_supported": bool(self._notification_supported()),
                "device_connected": bool(self._is_connected()),
                "pending": bool(pending),
                "physical_request_pending": self._active is not None,
                "pending_agent": self._active.get("agent") if self._active else None,
            })
            return result

    def active_request(self):
        """Return only the current physical request correlation for display focus."""
        with self._condition:
            if self._active is None:
                return {}
            return {"active": True, "source": self._active.get("source"),
                    "session_id": self._active.get("session_id"),
                    "lifecycle_session_id": self._active.get("lifecycle_session_id")}

    def process(self, request):
        if isinstance(request, dict):
            request = dict(request)
            with self._condition:
                self._request_sequence += 1
                request["_manager_sequence"] = self._request_sequence
        source = request.get("source") if isinstance(request, dict) else None
        config = self._source_config(source)
        if not config or not self.enabled(source):
            self._record(request, "DISABLED")
            self._diagnostic("disabled: interactive approval is off", request)
            return {"decision": None, "outcome": "DISABLED"}
        if not self.project_installed(request.get("project_root"), source):
            self._record(request, "PROJECT_NOT_INSTALLED")
            self._diagnostic("project not registered for interactive approval", request)
            return {"decision": None, "outcome": "PROJECT_NOT_INSTALLED"}
        if not self._capability_supported() or not self._is_connected():
            self._record(request, "DEVICE_UNAVAILABLE")
            self._diagnostic("DEVICE_UNAVAILABLE: permission UI firmware or USB connection unavailable", request)
            return {"decision": None, "outcome": "DEVICE_UNAVAILABLE"}
        if not self._scope_display_supported():
            self._record(request, "DISPLAY_UNSUPPORTED")
            self._diagnostic("display scope capability unavailable", request)
            return {"decision": None, "outcome": "DISPLAY_UNSUPPORTED"}
        if request.get("review_only") is True and not self._review_only_supported():
            self._record(request, "REVIEW_ONLY_UNSUPPORTED")
            self._diagnostic("review-only capability unavailable", request)
            return {"decision": None, "outcome": "REVIEW_ONLY_UNSUPPORTED"}
        if request.get("review_only") is True and not self._notification_supported():
            self._record(request, "NOTICE_UNSUPPORTED")
            self._diagnostic("permission notice capability unavailable", request)
            return {"decision": None, "outcome": "NOTICE_UNSUPPORTED"}
        if not self._valid_request(request):
            self._record(request, "INVALID_REQUEST")
            self._diagnostic("invalid permission request metadata or scope", request)
            return {"decision": None, "outcome": "INVALID_REQUEST"}

        if request.get("review_only") is True:
            queued = bool(self._enqueue_notice and self._enqueue_notice(request))
            outcome = "NOTICE_QUEUED" if queued else "NOTICE_UNAVAILABLE"
            self._record(request, outcome)
            if not queued:
                self._diagnostic("permission notice was not queued; native prompt remains available", request)
            return {"decision": None, "outcome": outcome}

        started = time.monotonic()
        pending = dict(request)
        if pending.get("review_only") and not pending.get("presentation_category"):
            pending["presentation_category"] = "other_operations"
        pending.update({"started_at": time.strftime("%H:%M:%S"),
                        "deadline": started + self._timeout_seconds,
                        "_started_monotonic": started,
                        "result": None})
        with self._condition:
            if self._active is not None or request["request_id"] in self._completed_ids:
                self._record_locked(request, "BUSY")
                busy = True
            else:
                busy = False
                self._active = pending
                self._last = {key: pending.get(key) for key in (
                    "request_id", "session_id", "description", "operation", "project",
                    "review_only", "started_at")}
                self._last.update({"outcome": "PENDING", "duration_ms": None})
                self._last_by_source[source] = dict(self._last)
                self._last_sequence_by_source[source] = pending["_manager_sequence"]
        if busy:
            self._diagnostic("BUSY: another permission request is active or already completed", request)
            return {"decision": None, "outcome": "BUSY"}

        try:
            device_request = {key: pending[key] for key in (
                "request_id", "session_id", "agent", "description", "operation", "project")}
            if pending.get("review_only"):
                device_request["review_only"] = True
            device_request["expires_in_s"] = self._timeout_seconds
            if pending.get("review_only"):
                device_request["presentation_category"] = pending["presentation_category"]
            self._send_request(device_request)
        except Exception as exc:
            outcome = getattr(exc, "outcome", None)
            outcome = "USB_BUSY" if outcome == "USB_BUSY" else "DEVICE_UNAVAILABLE"
            reason = " ".join(str(exc).split())[:160] or type(exc).__name__
            self._finish(pending, outcome, None)
            self._diagnostic(f"{outcome}: permission request not sent: {reason}", request)
            return {"decision": None, "outcome": outcome, "reason": reason}

        with self._condition:
            if self._active is pending and pending["result"] is None:
                # The bounded user decision period starts once the device has ACKed
                # and shown the request, rather than while USB delivery is in flight.
                pending["deadline"] = time.monotonic() + self._timeout_seconds
            while self._active is pending and pending["result"] is None:
                remaining = pending["deadline"] - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            result = pending["result"] if self._active is pending else None
            outcome = {"allow_once": "ALLOW_ONCE", "deny": "DENY",
                       "review_on_computer": "REVIEW_ON_COMPUTER",
                       "cancelled": "CANCELLED"}.get(result, "TIMED_OUT")
            if self._active is pending:
                self._active = None
                if result is None:
                    self._record_locked(request, "TIMED_OUT", started)
                else:
                    self._record_locked(request, outcome, started)
                self._remember_completed(request["request_id"])

        if result is None:
            threading.Thread(target=self._cancel_device, args=(request,),
                             name="tinyphos-permission-timeout-cancel", daemon=True).start()
            return {"decision": None, "outcome": outcome}
        decision = {"allow_once": "ALLOW_ONCE", "deny": "DENY"}.get(result)
        outcome = {"allow_once": "ALLOW_ONCE", "deny": "DENY",
                   "review_on_computer": "REVIEW_ON_COMPUTER",
                   "cancelled": "CANCELLED"}.get(result, "REVIEW_ON_COMPUTER")
        return {"decision": decision, "outcome": outcome}

    @classmethod
    def _valid_request(cls, request):
        config = cls._source_config(request.get("source")) if isinstance(request, dict) else None
        if not config:
            return False
        agent, _, _, prefix = config
        return (isinstance(request, dict)
                and request.get("agent") == agent
                and isinstance(request.get("request_id"), str)
                and re.fullmatch(r"p-[0-9a-f]{15}", request["request_id"]) is not None
                and isinstance(request.get("session_id"), str)
                and re.fullmatch(prefix + r"-[0-9a-f]{20}", request["session_id"]) is not None
                and isinstance(request.get("lifecycle_session_id"), str)
                and re.fullmatch(prefix + r"-[0-9a-f]{24}", request["lifecycle_session_id"]) is not None
                and classification_is_supported(request.get("classification"))
                and operation_matches_classification(request.get("classification"), request.get("operation"))
                and type(request.get("review_only", False)) is bool
                and ((request.get("classification") == "review_only")
                     == request.get("review_only", False))
                and ((not request.get("review_only") and request.get("presentation_category") is None)
                     or (request.get("review_only") and (request.get("presentation_category") is None
                         or request.get("presentation_category") in PRESENTATION_LABELS)))
                and request.get("description") == request.get("operation")
                and isinstance(request.get("project"), str)
                and re.fullmatch(r"[A-Za-z0-9_.-]{1,19}", request["project"]) is not None
                and isinstance(request.get("description"), str)
                and isinstance(request.get("project_root"), str)
                and (request.get("tool_name") is None or
                     (isinstance(request.get("tool_name"), str)
                      and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", request["tool_name"]) is not None))
                and type(request.get("expires_in_s")) is int
                and 1 <= request["expires_in_s"] <= 40)

    def handle_device_message(self, message):
        request_id = message.get("request_id")
        with self._condition:
            pending = self._active
            if pending is None:
                return request_id in self._completed_ids
            if request_id != pending["request_id"]:
                return False
            if pending["result"] is not None:
                self._diagnostic("ignored duplicate response", pending)
                return True
            if not secrets.compare_digest(str(message.get("session_id", "")), pending["session_id"]):
                self._diagnostic("ignored session mismatch", pending)
                return True
            if time.monotonic() >= pending["deadline"]:
                pending["result"] = None
                self._record_locked(pending, "TIMED_OUT", pending.get("_started_monotonic"))
                self._active = None
                self._remember_completed(request_id)
                self._condition.notify_all()
                return True
            if message.get("type") == "permission_cancel":
                pending["result"] = "cancelled"
            elif message.get("type") == "permission_response" and message.get("choice") in (
                    "allow_once", "deny", "review_on_computer"):
                if pending.get("review_only") and message.get("choice") != "review_on_computer":
                    self._diagnostic("ignored decision on review-only request", pending)
                    return True
                pending["result"] = message["choice"]
            else:
                self._diagnostic("ignored malformed response", pending)
                return True
            self._condition.notify_all()
            return True

    def cancel_session(self, session_id):
        return self._cancel_active(session_id)

    def _cancel_active(self, session_id=None, source=None):
        with self._condition:
            pending = self._active
            if not pending or (source is not None and pending.get("source") != source) or (session_id is not None and
                               session_id not in (pending["session_id"], pending.get("lifecycle_session_id"))):
                return False
            pending["result"] = "cancelled"
            self._condition.notify_all()
        threading.Thread(target=self._cancel_device, args=(pending,),
                         name="tinyphos-permission-cancel", daemon=True).start()
        return True

    def cancel_on_disconnect(self):
        with self._condition:
            pending = self._active
            if not pending:
                return
            pending["result"] = "cancelled"
            self._condition.notify_all()

    def _cancel_device(self, request):
        try:
            if self._is_connected():
                self._send_cancel(request["request_id"], request["session_id"])
        except Exception:
            self._diagnostic("device cancel failed", request)

    def _finish(self, pending, outcome, result):
        started = pending.get("_started_monotonic")
        with self._condition:
            if self._active is pending:
                self._active = None
            self._record_locked(pending, outcome, started)
            self._remember_completed(pending["request_id"])

    def _remember_completed(self, request_id):
        if request_id in self._completed_ids:
            return
        if len(self._completed_order) >= 128:
            self._completed_ids.discard(self._completed_order.popleft())
        self._completed_order.append(request_id)
        self._completed_ids.add(request_id)

    def _record(self, request, outcome):
        with self._condition:
            self._record_locked(request, outcome)

    def _record_locked(self, request, outcome, started=None):
        record = {
            "outcome": outcome, "request_id": request.get("request_id"),
            "session_id": request.get("session_id"),
            "description": request.get("description"), "operation": request.get("operation"),
            "project": request.get("project"), "review_only": request.get("review_only", False),
            "started_at": time.strftime("%H:%M:%S"),
            "duration_ms": int(max(0, time.monotonic() - started) * 1000) if started else None,
        }
        source = request.get("source", "claude-code")
        sequence = request.get("_manager_sequence", 0)
        if sequence >= self._last_sequence_by_source.get(source, -1):
            self._last_by_source[source] = record
            self._last_sequence_by_source[source] = sequence
            if source == "claude-code":
                self._last = record

    def _diagnostic(self, reason, request):
        if self._log:
            self._log("PERMISSION", f"{reason}; event=PermissionRequest request={request.get('request_id')} "
                      f"session={request.get('session_id')}")
