"""Bounded, asynchronous informational permission notices for the Wio display."""
from __future__ import annotations

import threading
import time
from collections import deque


class PermissionNotificationQueue:
    """Queue review-only notices independently from the interactive approval slot."""

    def __init__(self, send_notice, send_cancel, is_connected, log=None,
                 display_seconds=15, queue_limit=8):
        self._send_notice = send_notice
        self._send_cancel = send_cancel
        self._is_connected = is_connected
        self._log = log
        self._display_seconds = max(1, min(30, int(display_seconds)))
        self._queue_limit = max(1, int(queue_limit))
        self._condition = threading.Condition()
        self._queue = deque()
        self._active = None
        self._seen = set()
        self._seen_order = deque()
        self._worker = None

    def enqueue(self, request):
        """Queue and return immediately; this never waits for a USB ACK or user input."""
        if not isinstance(request, dict) or request.get("review_only") is not True:
            return False
        item = dict(request)
        item["_deadline"] = time.monotonic() + self._display_seconds
        item["_sent"] = False
        item["_resolved"] = False
        item["_cancelled"] = False
        with self._condition:
            request_id = item.get("request_id")
            if not isinstance(request_id, str) or request_id in self._seen:
                self._diagnostic("duplicate or malformed notice", item)
                return False
            while len(self._seen_order) >= 128:
                self._seen.discard(self._seen_order.popleft())
            self._seen.add(request_id)
            self._seen_order.append(request_id)
            if len(self._queue) >= self._queue_limit:
                dropped = self._queue.popleft()
                self._diagnostic("notice queue full; oldest notice dropped", dropped)
            self._queue.append(item)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run,
                    name="tinyphos-permission-notices", daemon=True)
                self._worker.start()
            self._condition.notify_all()
        return True

    def on_lifecycle_event(self, event):
        """Resolve only notices associated with the same source/session and operation."""
        source = getattr(event, "source", None)
        session_id = getattr(event, "session_id", None)
        kind = getattr(event, "kind", None)
        tool_name = getattr(event, "tool_name", "")
        resolved_kinds = {"turn_started", "turn_finished", "session_ended", "interrupted"}
        with self._condition:
            retained = deque()
            removed = []
            for item in self._queue:
                if self._matches_event(item, source, session_id, kind, tool_name, resolved_kinds):
                    item["_resolved"] = True
                    removed.append(item)
                else:
                    retained.append(item)
            self._queue = retained
            active = self._active
            if active and self._matches_event(active, source, session_id, kind, tool_name, resolved_kinds):
                active["_resolved"] = True
                self._condition.notify_all()
                removed.append(active)
        for item in removed:
            self._diagnostic(f"notice resolved by {getattr(event, 'original_event', kind)}", item)
        return len(removed)

    @staticmethod
    def _matches_event(item, source, session_id, kind, tool_name, resolved_kinds):
        if item.get("source") != source or session_id != item.get("lifecycle_session_id"):
            return False
        if kind in resolved_kinds:
            return True
        return kind == "tool_finished" and bool(item.get("tool_name")) and item.get("tool_name") == tool_name

    def cancel_on_disconnect(self):
        with self._condition:
            if self._active:
                self._active["_cancelled"] = True
            self._queue.clear()
            self._condition.notify_all()

    def clear_session(self, source, lifecycle_session_id):
        class CorrelatedEvent:
            pass
        event = CorrelatedEvent()
        event.source = source
        event.session_id = lifecycle_session_id
        event.kind = "session_ended"
        event.original_event = "SessionEnd"
        event.tool_name = ""
        return self.on_lifecycle_event(event)

    def status(self):
        with self._condition:
            return {"queued": len(self._queue),
                    "displaying": bool(self._active and self._active.get("_sent")
                                        and not self._active.get("_resolved")),
                    "source": self._active.get("source") if self._active else None,
                    "session_id": self._active.get("session_id") if self._active else None,
                    "lifecycle_session_id": self._active.get("lifecycle_session_id") if self._active else None,
                    "request_id": self._active.get("request_id") if self._active else None}

    def _run(self):
        while True:
            action = None
            item = None
            with self._condition:
                while self._active is None and not self._queue:
                    self._condition.wait()
                if self._active is not None:
                    item = self._active
                    remaining = item["_deadline"] - time.monotonic()
                    if not item["_resolved"] and not item["_cancelled"] and remaining > 0:
                        self._condition.wait(remaining)
                        continue
                    action = "cancel" if item.get("_sent") and not item.get("_cancelled") else "finish"
                    self._active = None
                else:
                    item = self._queue.popleft()
                    remaining = item["_deadline"] - time.monotonic()
                    if remaining <= 0:
                        self._diagnostic("expired before USB dispatch", item)
                        continue
                    self._active = item
                    action = "send"

            if action == "send":
                try:
                    remaining = max(1, min(self._display_seconds,
                                           int(item["_deadline"] - time.monotonic() + .999)))
                    device_request = {key: item[key] for key in (
                        "request_id", "session_id", "agent", "operation", "project")}
                    device_request.update(review_only=True, presentation_category=item["presentation_category"],
                                          expires_in_s=remaining)
                    self._send_notice(device_request)
                    with self._condition:
                        item["_sent"] = True
                        self._condition.notify_all()
                except Exception as exc:
                    self._diagnostic(f"notice delivery failed: {type(exc).__name__}", item)
                    with self._condition:
                        item["_cancelled"] = True
                        if self._active is item:
                            self._active = None
                        self._condition.notify_all()
            elif action == "cancel":
                try:
                    if self._is_connected():
                        self._send_cancel(item["request_id"], item["session_id"])
                except Exception as exc:
                    self._diagnostic(f"notice clear failed: {type(exc).__name__}", item)

    def _diagnostic(self, reason, item):
        if self._log:
            self._log("PERMISSION NOTICE", f"{reason}; source={item.get('source')} "
                      f"request={item.get('request_id')} session={item.get('session_id')}")
