import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from permission_approval import PermissionApprovalManager
from preferences import update_preferences


class PermissionApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = str(Path(self.temp.name).resolve())
        self.preference_path = Path(self.temp.name) / "preferences.json"
        update_preferences(self.preference_path, claude_interactive_approval_enabled=True,
                           claude_permission_projects=[self.root],
                           claude_permission_hook_version="2.1.346")
        self.connected = True
        self.capable = True
        self.notifications = []
        self.manager = PermissionApprovalManager(
            self.send_request, self.send_cancel, lambda: self.connected,
            lambda: self.capable, self.preference_path, timeout_seconds=.06,
            notification_supported=lambda: True,
            enqueue_notice=lambda request: self.notifications.append(dict(request)) or True)
        self.sent = []
        self.cancelled = []

    def tearDown(self):
        self.temp.cleanup()

    def request(self, rid="p-0123456789abcde", sid="cc-01234567890123456789"):
        return {"source": "claude-code", "request_id": rid, "session_id": sid,
                "lifecycle_session_id": "cc-012345678901234567890123",
                "agent": "CLAUDE_CODE", "description": "git status --short",
                "classification": "git_status_short", "operation": "git status --short",
                "presentation_category": None,
                "project": Path(self.root).name,
                "expires_in_s": 40, "project_root": self.root}

    def send_request(self, data):
        self.sent.append(data)

    def send_cancel(self, rid, sid):
        self.cancelled.append((rid, sid))

    def respond(self, request, choice="allow_once", **changes):
        message = {"type": "permission_response", "request_id": request["request_id"],
                   "session_id": request["session_id"], "choice": choice}
        message.update(changes)
        return self.manager.handle_device_message(message)

    def test_explicit_allow_once_and_deny_are_correlated(self):
        for choice, expected in (("allow_once", "ALLOW_ONCE"), ("deny", "DENY")):
            request = self.request(rid="p-" + ("a" if choice == "allow_once" else "b") * 15)
            result = []
            worker = threading.Thread(target=lambda: result.append(self.manager.process(request)))
            worker.start()
            deadline = time.monotonic() + 1
            while not self.manager.status()["pending"] and time.monotonic() < deadline:
                time.sleep(.001)
            self.assertTrue(self.respond(request, choice))
            worker.join(1)
            self.assertFalse(worker.is_alive())
            self.assertEqual(result[0]["decision"], expected)
            self.assertEqual(result[0]["outcome"], expected)

    def test_review_timeout_disconnect_and_bridge_failure_abstain(self):
        req = self.request()
        result = []
        thread = threading.Thread(target=lambda: result.append(self.manager.process(req)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        self.respond(req, "review_on_computer")
        thread.join(2)
        self.assertIsNone(result[0]["decision"])

        req = self.request(rid="p-" + "c" * 15)
        timed_out = self.manager.process(req)
        self.assertEqual(timed_out["outcome"], "TIMED_OUT")
        self.assertTrue(self.respond(req))  # a late Allow Once remains a duplicate, never an allow
        self.assertEqual(self.manager.status()["outcome"], "TIMED_OUT")

        req = self.request(rid="p-" + "d" * 15)
        result = []
        thread = threading.Thread(target=lambda: result.append(self.manager.process(req)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        self.connected = False
        self.manager.cancel_on_disconnect()
        thread.join(1)
        self.assertIsNone(result[0]["decision"])
        self.assertEqual(result[0]["outcome"], "CANCELLED")

        self.connected = True
        req = self.request(rid="p-" + "f" * 15)
        result = []
        thread = threading.Thread(target=lambda: result.append(self.manager.process(req)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        self.assertTrue(self.manager.cancel_session(req["lifecycle_session_id"]))
        thread.join(1)
        self.assertIsNone(result[0]["decision"])
        self.assertEqual(result[0]["outcome"], "CANCELLED")

        self.connected = True
        self.manager._send_request = lambda request: (_ for _ in ()).throw(OSError("offline"))
        req = self.request(rid="p-" + "e" * 15)
        self.assertIsNone(self.manager.process(req)["decision"])
        self.assertEqual(self.manager.status()["outcome"], "DEVICE_UNAVAILABLE")

    def test_invalid_expired_duplicate_and_session_mismatch_never_allow(self):
        req = self.request()
        result = []
        thread = threading.Thread(target=lambda: result.append(self.manager.process(req)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        self.assertTrue(self.respond(req, session_id="cc-" + "f" * 20))
        self.assertTrue(self.manager.status()["pending"])
        self.assertTrue(self.respond(req, choice="unknown"))
        thread.join(2)
        self.assertIsNone(result[0]["decision"])
        self.assertFalse(self.manager.status()["pending"])
        self.assertTrue(self.respond(req))  # duplicate from the completed request is ignored

        self.assertEqual(self.manager.process({**req, "description": "Bash: rm -rf /"})["decision"], None)
        self.assertEqual(self.manager.process({**req, "request_id": "bad"})["decision"], None)

    def test_concurrent_session_is_abstained_without_replacing_pending_request(self):
        first = self.request()
        output = []
        thread = threading.Thread(target=lambda: output.append(self.manager.process(first)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        second = self.request(rid="p-" + "b" * 15, sid="cc-" + "b" * 20)
        self.assertEqual(self.manager.process(second)["outcome"], "BUSY")
        self.assertEqual(self.manager.status()["request_id"], first["request_id"])
        self.respond(first, "deny")
        thread.join(1)
        self.assertEqual(output[0]["decision"], "DENY")

    def test_review_only_request_queues_notice_immediately_without_decision_or_pending_slot(self):
        request = self.request()
        request.update(classification="review_only", operation="Review required",
                       description="Review required", review_only=True,
                       presentation_category="other_operations")
        started = time.monotonic()
        result = self.manager.process(request)
        self.assertLess(time.monotonic() - started, .02)
        self.assertIsNone(result["decision"])
        self.assertEqual(result["outcome"], "NOTICE_QUEUED")
        self.assertFalse(self.manager.status()["pending"])
        self.assertEqual(self.sent, [])
        self.assertEqual(len(self.notifications), 1)
        self.assertTrue(self.notifications[0]["review_only"])
        self.assertFalse(self.manager.handle_device_message({
            "type": "permission_response", "request_id": request["request_id"],
            "session_id": request["session_id"], "choice": "allow_once"}))

    def test_mkdir_directory_requires_safe_display_classification(self):
        request = self.request()
        request.update(classification="mkdir_directory", operation="mkdir app",
                       description="mkdir app")
        self.assertEqual(self.manager.process(request)["outcome"], "TIMED_OUT")
        unsafe = {**request, "operation": "mkdir ../../escape", "description": "mkdir ../../escape"}
        self.assertEqual(self.manager.process(unsafe)["outcome"], "INVALID_REQUEST")

    def test_review_only_fails_open_when_firmware_lacks_dedicated_ui_capability(self):
        request = self.request()
        request.update(classification="review_only", operation="Review required",
                       description="Review required", review_only=True,
                       presentation_category="other_operations")
        manager = PermissionApprovalManager(
            self.send_request, self.send_cancel, lambda: self.connected,
            lambda: self.capable, self.preference_path,
            review_only_supported=lambda: False)
        self.assertEqual(manager.process(request)["outcome"], "REVIEW_ONLY_UNSUPPORTED")
        self.assertEqual(self.sent, [])

    def test_usb_busy_is_distinct_from_device_unavailable_and_logs_reason(self):
        class BusyError(RuntimeError):
            outcome = "USB_BUSY"

        logs = []
        manager = PermissionApprovalManager(
            lambda _request: (_ for _ in ()).throw(BusyError("USB_BUSY: timed out behind set_state")),
            self.send_cancel, lambda: self.connected, lambda: self.capable,
            self.preference_path, log=lambda category, message: logs.append((category, message)))
        result = manager.process(self.request())
        self.assertIsNone(result["decision"])
        self.assertEqual(result["outcome"], "USB_BUSY")
        self.assertEqual(manager.status()["outcome"], "USB_BUSY")
        self.assertTrue(any("USB_BUSY: timed out behind set_state" in message for _, message in logs))

    def test_disabled_default_and_project_registry_fail_closed(self):
        update_preferences(self.preference_path, claude_interactive_approval_enabled=False)
        self.assertEqual(self.manager.process(self.request())["outcome"], "DISABLED")
        update_preferences(self.preference_path, claude_interactive_approval_enabled=True,
                           claude_permission_projects=[])
        self.assertEqual(self.manager.process(self.request())["outcome"], "PROJECT_NOT_INSTALLED")

    def test_unregistered_canonical_project_abstains_before_usb_and_keeps_native_fallback(self):
        other_root = str((Path(self.temp.name) / "other project").resolve())
        request = {**self.request(), "project_root": other_root}
        result = self.manager.process(request)
        self.assertEqual(result["outcome"], "PROJECT_NOT_INSTALLED")
        self.assertIsNone(result["decision"])
        self.assertEqual(self.sent, [])
        self.assertFalse(self.manager.status()["pending"])

    def test_codex_is_independently_disabled_and_shares_single_pending_device_request(self):
        from integrations.codex.permission_adapter import normalize_request
        native = {"hook_event_name": "PermissionRequest", "session_id": "codex-session",
                  "cwd": self.root, "tool_name": "Bash",
                  "tool_input": {"command": "mkdir -p tests"}}
        codex = normalize_request(native, self.root)
        self.assertEqual(self.manager.process(codex)["outcome"], "DISABLED")
        update_preferences(self.preference_path, codex_interactive_approval_enabled=True,
                           codex_permission_projects=[self.root])
        self.assertTrue(self.manager.status()["enabled"])
        self.assertTrue(self.manager.status("codex")["enabled"])
        result = []
        thread = threading.Thread(target=lambda: result.append(self.manager.process(codex)))
        thread.start()
        deadline = time.monotonic() + 1
        while not self.manager.status("codex")["pending"] and time.monotonic() < deadline:
            time.sleep(.001)
        self.assertTrue(self.manager.status("codex")["pending"])
        self.assertFalse(self.manager.status()["pending"])
        self.assertEqual(self.sent[-1]["agent"], "CODEX")
        self.assertTrue(self.manager.handle_device_message({
            "type": "permission_response", "request_id": codex["request_id"],
            "session_id": codex["session_id"], "choice": "allow_once"}))
        thread.join(1)
        self.assertEqual(result[0]["decision"], "ALLOW_ONCE")

    def test_concurrent_claude_and_codex_share_one_physical_request_without_cross_decision(self):
        from integrations.codex.permission_adapter import normalize_request
        update_preferences(self.preference_path, codex_interactive_approval_enabled=True,
                           codex_permission_projects=[self.root])
        claude = self.request()
        codex = normalize_request({"hook_event_name": "PermissionRequest", "session_id": "cx-session",
            "cwd": self.root, "tool_name": "Bash", "tool_input": {"command": "mkdir -p tests"}}, self.root)
        output = []
        thread = threading.Thread(target=lambda: output.append(self.manager.process(claude)))
        thread.start()
        while not self.manager.status()["pending"]:
            time.sleep(.001)
        self.assertEqual(self.manager.process(codex)["outcome"], "BUSY")
        self.assertTrue(self.manager.status()["pending"])
        self.assertFalse(self.manager.status("codex")["pending"])
        self.manager.handle_device_message({"type": "permission_response", "request_id": claude["request_id"],
            "session_id": claude["session_id"], "choice": "deny"})
        thread.join(1)
        self.assertEqual(output[0]["decision"], "DENY")


if __name__ == "__main__":
    unittest.main()
