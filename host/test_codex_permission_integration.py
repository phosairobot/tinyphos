"""Codex native fixture through HTTP, shared manager and mock USB dispatch."""
import json
import queue
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bridge as bridge_module
from integrations.codex import permission_adapter
from permission_approval import PermissionApprovalManager


def web_configure_approval(base, project, operation="install"):
    with urllib.request.urlopen(base + "/api/v1/session", timeout=2) as response:
        token = json.loads(response.read().decode())["token"]
    payload = {"provider": "codex", "feature": "approval", "scope": "project",
               "operation": operation, "project": str(project), "confirmed": False}
    request = urllib.request.Request(base + "/api/v1/agent-configuration",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-TinyPhos-Token": token})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode())


class MockUsb:
    is_open = True
    timeout = .1

    def __init__(self):
        self.rx = queue.Queue()
        self.writes = []

    def read_until(self, expected=b"\n"):
        try:
            return self.rx.get(timeout=.05)
        except queue.Empty:
            return b""

    def write(self, wire):
        self.writes.append(wire)
        command = json.loads(wire)
        ack_key = command["type"]
        if ack_key in ("permission_request", "permission_cancel"):
            self.rx.put((json.dumps({"v": 1, "id": command["id"], "type": "ack",
                                     ack_key: True}, separators=(",", ":")) + "\n").encode())
        return len(wire)

    def close(self):
        self.is_open = False


class CodexPermissionIntegrationTests(unittest.TestCase):
    def test_native_codex_fixture_routes_to_usb_and_correlated_allow_response(self):
        with tempfile.TemporaryDirectory(prefix="tinyphos codex project ") as tmp:
            project = Path(tmp).resolve() / "sample"
            project.mkdir()
            pref = project / "host.json"
            pref.write_text(json.dumps({"codex_interactive_approval_enabled": True}), encoding="utf-8")
            device = bridge_module.DeviceBridge()
            usb = MockUsb()
            device.ser, device.port, device.state = usb, "MOCK-USB", "CONNECTED"
            device.firmware = "0.9.4-informative-permissions"
            device.permission_ui_supported = True
            device.permission_scope_display_supported = True
            device.permission_review_only_supported = True
            device.permission_categories_supported = True
            device.generation = 1
            device.timeout_seconds = 2
            device._reader_stop = threading.Event()
            reader = threading.Thread(target=device._serial_reader,
                args=(usb, device.generation, device._reader_stop), daemon=True)
            reader.start()
            notices = []
            manager = PermissionApprovalManager(device.send_permission_request,
                device.send_permission_cancel, device.is_connected,
                lambda: device.permission_ui_supported, pref, timeout_seconds=2,
                scope_display_supported=lambda: device.permission_scope_display_supported,
                notification_supported=lambda: True, enqueue_notice=lambda item: notices.append(item) or True)
            device.permission_event_handler = manager.handle_device_message
            fixture = {"hook_event_name": "PermissionRequest", "session_id": "codex-live-fixture",
                       "turn_id": "turn-fixture", "cwd": str(project), "tool_name": "Bash",
                       "tool_input": {"command": "mkdir -p tests"}, "prompt": "do not forward"}
            request = permission_adapter.normalize_request(fixture, project)
            server = ThreadingHTTPServer(("127.0.0.1", 0), bridge_module.Handler)
            server.daemon_threads = True
            base = f"http://127.0.0.1:{server.server_port}"
            with patch.object(bridge_module, "bridge", device), \
                 patch.object(bridge_module, "permission_approval", manager):
                serving = threading.Thread(target=server.serve_forever, daemon=True)
                serving.start()
                installed = web_configure_approval(base, project)
                self.assertTrue(installed["verified"])
                self.assertTrue(manager.project_installed(str(project), "codex"))
                from preferences import update_preferences
                update_preferences(pref, codex_permission_projects=[])
                verify = web_configure_approval(base, project, "verify")
                self.assertFalse(verify["verified"])
                self.assertEqual(verify["status"], "Update Required")
                self.assertFalse(manager.project_installed(str(project), "codex"))
                repaired = web_configure_approval(base, project, "repair")
                self.assertTrue(repaired["verified"])
                self.assertTrue(manager.project_installed(str(project), "codex"))
                restarted = PermissionApprovalManager(device.send_permission_request,
                    device.send_permission_cancel, device.is_connected,
                    lambda: device.permission_ui_supported, pref, timeout_seconds=2,
                    scope_display_supported=lambda: device.permission_scope_display_supported,
                    notification_supported=lambda: True, enqueue_notice=lambda item: notices.append(item) or True)
                self.assertTrue(restarted.project_installed(str(project), "codex"))
                hook_result = []
                hook = threading.Thread(target=lambda: hook_result.append(
                    permission_adapter.request_decision(request, base=base)), daemon=True)
                try:
                    hook.start()
                    deadline = time.monotonic() + 3
                    while not any(json.loads(w).get("type") == "permission_request" for w in usb.writes) and time.monotonic() < deadline:
                        time.sleep(.005)
                    dispatched = next(json.loads(w) for w in usb.writes
                                     if json.loads(w).get("type") == "permission_request")
                    self.assertEqual(dispatched["agent"], "CODEX")
                    self.assertEqual(dispatched["request_id"], request["request_id"])
                    self.assertEqual(dispatched["session_id"], request["session_id"])
                    self.assertEqual(dispatched["operation"], "mkdir -p tests")
                    # A concurrent Codex session outside the configured project
                    # gets native fallback and cannot replace the active request.
                    other_project = project.parent / "other-project"
                    other_project.mkdir()
                    other_fixture = {**fixture, "session_id": "codex-second-live-session",
                                     "cwd": str(other_project)}
                    other_request = permission_adapter.normalize_request(other_fixture, other_project)
                    other_result = []
                    other_hook = threading.Thread(target=lambda: other_result.append(
                        permission_adapter.request_decision(other_request, base=base)), daemon=True)
                    other_hook.start()
                    other_hook.join(2)
                    self.assertFalse(other_hook.is_alive())
                    self.assertEqual(other_result, [""])
                    self.assertEqual(manager._last_by_source["codex"]["outcome"], "PROJECT_NOT_INSTALLED")
                    self.assertEqual(sum(json.loads(w).get("type") == "permission_request"
                                         for w in usb.writes), 1)
                    self.assertEqual(manager._active["request_id"], request["request_id"])
                    device.permission_event_handler({"type": "permission_response",
                        "request_id": request["request_id"], "session_id": request["session_id"],
                        "choice": "allow_once"})
                    hook.join(2)
                    self.assertFalse(hook.is_alive())
                    self.assertEqual(json.loads(hook_result[0])["hookSpecificOutput"]["decision"]["behavior"], "allow")
                    self.assertEqual(manager.status("codex")["outcome"], "PROJECT_NOT_INSTALLED",
                                     "older active approval completion must not hide a newer project error")
                    self.assertNotIn("do not forward", json.dumps(dispatched))

                    review_fixture = {**fixture, "tool_name": "Write",
                                      "tool_input": {"file_path": str(project / "app.py"),
                                                     "content": "private source must not be sent"}}
                    review = permission_adapter.normalize_request(review_fixture, project)
                    self.assertTrue(review["review_only"])
                    review_output = []
                    review_hook = threading.Thread(target=lambda: review_output.append(
                        permission_adapter.request_decision(review, base=base)), daemon=True)
                    started = time.monotonic()
                    review_hook.start()
                    review_hook.join(.5)
                    self.assertFalse(review_hook.is_alive(), "review-only Codex hook waited for input")
                    self.assertLess(time.monotonic() - started, .5)
                    self.assertEqual(review_output, [""])
                    self.assertEqual(len(notices), 1)
                    self.assertFalse(manager.status("codex")["pending"])
                    self.assertFalse(any(json.loads(w).get("type") == "permission_request"
                                         and json.loads(w).get("request_id") == review["request_id"]
                                         for w in usb.writes))
                    self.assertNotIn("private source", json.dumps(notices[0]))
                finally:
                    server.shutdown()
                    server.server_close()
                    device._reader_stop.set()
                    reader.join(1)


if __name__ == "__main__":
    unittest.main()
