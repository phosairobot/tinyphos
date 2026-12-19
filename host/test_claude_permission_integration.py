"""Disposable-project native-fixture to adapter/HTTP/manager/mock-USB acceptance."""
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bridge as bridge_module
from integrations.claude_code import permission_adapter, permission_install
from permission_approval import PermissionApprovalManager
from permission_notifications import PermissionNotificationQueue


def web_configure_approval(base, project, provider, operation="install"):
    with urllib.request.urlopen(base + "/api/v1/session", timeout=2) as response:
        token = json.loads(response.read().decode())["token"]
    payload = {"provider": provider, "feature": "approval", "scope": "project",
               "operation": operation, "project": str(project), "confirmed": False}
    request = urllib.request.Request(base + "/api/v1/agent-configuration",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-TinyPhos-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        raise AssertionError(error.read().decode()) from error


class MockUsb:
    def __init__(self):
        self.is_open = True
        self.timeout = .1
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
        if command["type"] in ("permission_request", "permission_cancel", "permission_notice"):
            flag = "permission_request" if command["type"] == "permission_request" else "permission_cancel"
            ack = {"v": 1, "id": command["id"], "type": "ack", flag: True}
            self.rx.put((json.dumps(ack, separators=(",", ":")) + "\n").encode())
        return len(wire)

    def close(self):
        self.is_open = False


class ClaudePermissionIntegrationTests(unittest.TestCase):
    def test_native_fixture_to_mock_usb_and_exact_harmless_operation(self):
        with tempfile.TemporaryDirectory(prefix="tinyPhos approval café ") as temporary:
            project = Path(temporary).resolve() / "sample"
            project.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=project, check=True)
            prefs = project / "host-preferences.json"
            prefs.write_text(json.dumps({"claude_interactive_approval_enabled": True}), encoding="utf-8")
            device = bridge_module.DeviceBridge()
            usb = MockUsb()
            device.ser = usb
            device.port = "MOCK-USB"
            device.state = "CONNECTED"
            device.firmware = "0.9.4-informative-permissions"
            device.permission_ui_supported = True
            device.permission_scope_display_supported = True
            device.permission_review_only_supported = True
            device.permission_notice_supported = True
            device.permission_categories_supported = True
            device.generation = 1
            device.timeout_seconds = 2
            device._reader_stop = threading.Event()
            reader = threading.Thread(target=device._serial_reader,
                                      args=(usb, device.generation, device._reader_stop), daemon=True)
            reader.start()
            notifications = PermissionNotificationQueue(
                send_notice=device.send_permission_notice, send_cancel=device.send_permission_cancel,
                is_connected=device.is_connected, display_seconds=2)
            manager = PermissionApprovalManager(
                send_request=device.send_permission_request,
                send_cancel=device.send_permission_cancel,
                is_connected=device.is_connected,
                capability_supported=lambda: device.permission_ui_supported,
                preference_path=prefs, timeout_seconds=3,
                scope_display_supported=lambda: device.permission_scope_display_supported,
                notification_supported=lambda: device.permission_notice_supported,
                enqueue_notice=notifications.enqueue)
            device.permission_event_handler = manager.handle_device_message
            demo = bridge_module.PermissionDemo()

            fixture = {
                "session_id": "disposable-claude-session",
                "cwd": str(project),
                "hook_event_name": "PermissionRequest",
                "tool_name": "Bash",
                "tool_input": {"command": "git status --short",
                               "description": "Check the working tree"},
                "permission_suggestions": [{"type": "addRules", "rules": []}],
            }
            normalized = permission_adapter.normalize_request(fixture, project)
            self.assertIsNotNone(normalized)

            server = ThreadingHTTPServer(("127.0.0.1", 0), bridge_module.Handler)
            server.daemon_threads = True
            base = f"http://127.0.0.1:{server.server_port}"
            with patch.object(bridge_module, "bridge", device), \
                    patch.object(bridge_module, "permission_approval", manager), \
                    patch.object(bridge_module, "permission_demo", demo), \
                    patch.object(bridge_module, "permission_notifications", notifications):
                server_thread = threading.Thread(target=server.serve_forever, daemon=True)
                server_thread.start()
                with patch.object(permission_install, "claude_version", return_value="2.1.346"):
                    installed = web_configure_approval(base, project, "claude_code")
                self.assertTrue(installed["verified"])
                self.assertTrue(manager.project_installed(str(project)))
                self.assertTrue((project / ".claude" / "settings.local.json").is_file())
                # Reproduce the old web installer state: hook settings and the
                # Control Center project list exist, but the runtime allowlist is empty.
                from preferences import update_preferences
                update_preferences(prefs, claude_permission_projects=[])
                verify = web_configure_approval(base, project, "claude_code", "verify")
                self.assertFalse(verify["verified"])
                self.assertEqual(verify["status"], "Update Required")
                self.assertFalse(manager.project_installed(str(project)))
                repaired = web_configure_approval(base, project, "claude_code", "repair")
                self.assertTrue(repaired["verified"])
                self.assertTrue(manager.project_installed(str(project)),
                                "running manager must observe registry updates without restart")
                # A freshly constructed manager models bridge restart and must
                # load the same newly written project registry immediately.
                restarted = PermissionApprovalManager(device.send_permission_request,
                    device.send_permission_cancel, device.is_connected,
                    lambda: device.permission_ui_supported, prefs, timeout_seconds=3,
                    scope_display_supported=lambda: device.permission_scope_display_supported,
                    notification_supported=lambda: device.permission_notice_supported,
                    enqueue_notice=notifications.enqueue)
                self.assertTrue(restarted.project_installed(str(project)))
                result = []
                hook = threading.Thread(target=lambda: result.append(
                    permission_adapter.request_decision(normalized, base=base)), daemon=True)
                try:
                    hook.start()
                    deadline = time.monotonic() + 3
                    while not any(json.loads(wire).get("type") == "permission_request"
                                  for wire in usb.writes) and time.monotonic() < deadline:
                        time.sleep(.005)
                    request_wire = next(json.loads(wire) for wire in usb.writes
                                        if json.loads(wire).get("type") == "permission_request")
                    self.assertEqual(request_wire["request_id"], normalized["request_id"])
                    self.assertEqual(request_wire["session_id"], normalized["session_id"])
                    self.assertEqual(request_wire["operation"], "git status --short")
                    self.assertEqual(request_wire["project"], "sample")
                    self.assertNotIn("description", request_wire)
                    self.assertLessEqual(len(next(wire for wire in usb.writes
                                                  if json.loads(wire).get("type") == "permission_request").rstrip()), 255)
                    # A second live Claude session in an unconfigured project must
                    # fall back to Claude without taking over the physical slot.
                    other_project = project.parent / "other-project"
                    other_project.mkdir()
                    other_fixture = {**fixture, "session_id": "claude-second-live-session",
                                     "cwd": str(other_project)}
                    other_request = permission_adapter.normalize_request(other_fixture, other_project)
                    other_result = []
                    other_hook = threading.Thread(target=lambda: other_result.append(
                        permission_adapter.request_decision(other_request, base=base)), daemon=True)
                    other_hook.start()
                    other_hook.join(2)
                    self.assertFalse(other_hook.is_alive())
                    self.assertEqual(other_result, [""])
                    self.assertEqual(manager._last_by_source["claude-code"]["outcome"], "PROJECT_NOT_INSTALLED")
                    self.assertEqual(sum(json.loads(w).get("type") == "permission_request"
                                         for w in usb.writes), 1)
                    self.assertEqual(manager._active["request_id"], normalized["request_id"])
                    response = {"v": 1, "id": "perm-" + normalized["request_id"],
                                "type": "permission_response", "request_id": normalized["request_id"],
                                "session_id": normalized["session_id"], "choice": "allow_once"}
                    usb.rx.put((json.dumps(response, separators=(",", ":")) + "\n").encode())
                    hook.join(4)
                    self.assertFalse(hook.is_alive())
                    decoded = json.loads(result[0])
                    decision = decoded["hookSpecificOutput"]["decision"]
                    self.assertEqual(decision, {"behavior": "allow"})
                    operation = subprocess.run(["git", "status", "--short"], cwd=project,
                                               capture_output=True, text=True, check=True)
                    self.assertIn(".claude/", operation.stdout)
                    self.assertFalse(manager.status()["pending"])
                    self.assertEqual(manager.status()["outcome"], "PROJECT_NOT_INSTALLED",
                                     "older active approval completion must not hide a newer project error")
                    self.assertTrue(any(json.loads(wire).get("type") == "ack"
                                        and json.loads(wire).get("id") == response["id"]
                                        for wire in usb.writes))

                    write_fixture = {**fixture, "tool_name": "Write",
                                     "tool_input": {"file_path": str(project / "app.py"),
                                                    "content": "private test contents must not be forwarded"}}
                    review_request = permission_adapter.normalize_request(write_fixture, project)
                    self.assertTrue(review_request["review_only"])
                    self.assertNotIn("tool_input", review_request)
                    review_result = []
                    review_hook = threading.Thread(target=lambda: review_result.append(
                        permission_adapter.request_decision(review_request, base=base)), daemon=True)
                    review_hook.start()
                    review_hook.join(.5)
                    self.assertFalse(review_hook.is_alive(), "review-only hook waited for joystick input")
                    self.assertEqual(review_result, [""])
                    deadline = time.monotonic() + 3
                    while not any(json.loads(wire).get("type") == "permission_notice"
                                  for wire in usb.writes) and time.monotonic() < deadline:
                        time.sleep(.005)
                    review_wire = next(json.loads(wire) for wire in reversed(usb.writes)
                                       if json.loads(wire).get("type") == "permission_notice")
                    self.assertTrue(review_wire["review_only"])
                    self.assertEqual(review_wire["operation"], "Review required")
                    self.assertEqual(review_wire["category"], "file_creation")
                    self.assertEqual(review_wire["project"], "sample")
                    self.assertNotIn("private test contents", json.dumps(review_wire))
                    self.assertFalse(manager.status()["pending"])
                    self.assertEqual(manager.status()["outcome"], "NOTICE_QUEUED")
                    self.assertFalse(any(json.loads(wire).get("type") == "permission_response"
                                         for wire in usb.writes))
                finally:
                    server.shutdown()
                    server.server_close()
                    device._reader_stop.set()
                    usb.close()
                    hook.join(1)


if __name__ == "__main__":
    unittest.main()
