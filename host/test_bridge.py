import json
import queue
import threading
import tempfile
import time
import unittest
import io
from types import SimpleNamespace
from unittest.mock import patch

import bridge
from integrations.codex.hook_adapter import sanitized_event
from integrations.claude_code.hook_adapter import sanitized_event as sanitized_claude_event
from integrations.codex.hook_adapter import sanitized_event as sanitized_codex_event
from permission_demo import PermissionDemo


class FakeSerial:
    instances = []

    def __init__(self, respond=True, ack_delay=0.0, wrong_id=False, wrong_state=False,
                 agent_capable=False, scope_display=False, firmware=None):
        self.is_open = True
        self.respond = respond
        self.ack_delay = ack_delay
        self.wrong_id = wrong_id
        self.wrong_state = wrong_state
        self.agent_capable = agent_capable
        self.scope_display = scope_display
        self.review_only = False
        self.categories = False
        self.permission_notice = False
        self.firmware = firmware or ("0.9.0-agent-display" if agent_capable else "0.5.0-lifecycle")
        self.rx = queue.Queue()
        self.writes = []
        FakeSerial.instances.append(self)

    def reset_input_buffer(self): pass

    def write(self, data):
        self.writes.append(data)
        request = json.loads(data)
        if self.respond:
            reply = {"v": 1, "id": "wrong-id" if self.wrong_id else request["id"],
                     "type": "ack", "device": "tinyPhos", "firmware": self.firmware}
            if request["type"] == "hello" and self.agent_capable:
                reply["capabilities"] = ["agent_identity", "permission_ui", "multi_session_display"]
                if self.scope_display:
                    reply["capabilities"].append("permission_scope_display")
                if self.review_only:
                    reply["capabilities"].append("permission_review_only")
                if self.categories:
                    reply["capabilities"].append("permission_categories")
                if self.permission_notice:
                    reply["capabilities"].append("permission_notice")
            if request["type"] == "permission_request":
                reply["permission_request"] = True
            if request["type"] == "permission_cancel":
                reply["permission_cancel"] = True
            if request["type"] == "permission_notice":
                reply["permission_notice"] = True
            if request["type"] == "set_state":
                reply["state"] = "IDLE" if self.wrong_state else request.get("state")
                if self.agent_capable:
                    reply["agent"] = request.get("agent")
                if "focus_mode" in request:
                    for field in ("session_id", "active_session_count",
                                  "selected_session_position", "focus_mode"):
                        reply[field] = request[field]
            payload = (json.dumps(reply, separators=(",", ":")) + "\n").encode()
            if self.ack_delay:
                timer = threading.Timer(self.ack_delay, self.rx.put, args=(payload,))
                timer.daemon = True
                timer.start()
            else:
                self.rx.put(payload)
        return len(data)

    def read(self, size):
        if not self.is_open: raise bridge.SerialException("port closed")
        try: return self.rx.get(timeout=.01)
        except queue.Empty: return b""

    def read_until(self, expected=b"\n"):
        return self.read(4096)

    def read_until(self, expected=b"\n"):
        return self.read(4096)

    def close(self): self.is_open = False


class BridgeTests(unittest.TestCase):
    def setUp(self):
        FakeSerial.instances.clear()
        self.device = None
        self.bridge = bridge.DeviceBridge()
        self.permission_demo = PermissionDemo()
        self.bridge.permission_event_handler = self.permission_demo.handle_device_message
        self.port = SimpleNamespace(device="PORT-WIO-01", description="Wio Terminal", hwid="test")
        port_record = {"device": self.port.device, "description": self.port.description, "hwid": self.port.hwid,
                       "vid": None, "pid": None}
        self.ports_patch = patch.object(bridge, "enumerate_ports", return_value=[port_record])
        self.serial_patch = patch.object(bridge, "Serial", side_effect=self.make_device)
        self.settle_patch = patch.object(bridge, "SETTLE_SECONDS", .02, create=True)
        self.ports_patch.start(); self.serial_patch.start(); self.settle_patch.start()

    def make_device(self, **kwargs):
        self.device = FakeSerial(agent_capable=getattr(self, "agent_capable", False),
                                 scope_display=getattr(self, "scope_display_capable", False),
                                 firmware=getattr(self, "fake_firmware", None))
        self.device.review_only = getattr(self, "review_only_capable", False)
        self.device.categories = getattr(self, "categories_capable", False)
        self.device.permission_notice = getattr(self, "permission_notice_capable", False)
        return self.device

    def tearDown(self):
        self.bridge.disconnect()
        self.ports_patch.stop(); self.serial_patch.stop(); self.settle_patch.stop()

    def wait_for(self, predicate, timeout=1.5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate(): return True
            time.sleep(.005)
        return predicate()

    def connect(self):
        self.bridge.connect(self.port.device, 1)
        self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))

    def post_native_lifecycle_event(self, payload, manager):
        handler = bridge.Handler.__new__(bridge.Handler)
        encoded = json.dumps(payload).encode()
        handler.headers = {"Content-Type": "application/json", "Content-Length": str(len(encoded))}
        handler.path = "/api/v1/events"
        handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
        handler._guard = lambda app=False: True
        handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
        handler.send_header = lambda *args: None; handler.end_headers = lambda: None
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", manager):
            handler.do_POST()
        self.assertEqual(handler.response_code, 204)
        return manager.status()

    def make_lifecycle_manager(self, mode, focus_path=None):
        self.agent_capable = True
        manager = bridge.AgentLifecycleManager(
            lambda state, timeout: self.bridge.set_state(state, timeout, lifecycle=True),
            self.bridge.is_connected, self.bridge.get_timeout,
            mode_config_path=focus_path,
            send_agent_state=lambda state, agent, timeout: self.bridge.set_state(
                state, timeout, lifecycle=True, agent=agent),
            send_display_state=lambda state, agent, timeout, display: self.bridge.set_state(
                state, timeout, lifecycle=True, agent=agent, display=display))
        self.addCleanup(manager.close)
        self.bridge.lifecycle = manager
        manager.configure(mode)
        self.connect()
        return manager

    def assert_native_usb_delivery(self, manager, source, hook_event, state, agent,
                                   session_id="opaque-session"):
        raw = {"hook_event_name": hook_event, "session_id": session_id,
               "cwd": "/Users/example/work/project"}
        payload = sanitized_claude_event(raw) if source == "claude-code" else sanitized_codex_event(raw)
        self.assertNotIn("/Users/example", json.dumps(payload))
        self.post_native_lifecycle_event(payload, manager)
        self.assertTrue(self.wait_for(lambda: manager.status()["confirmed_state"] == state and
                                     manager.status()["confirmed_agent"] == agent),
                        manager.status())
        writes = [json.loads(data) for data in self.device.writes]
        matching = [item for item in writes if item.get("type") == "set_state" and
                    item.get("state") == state and item.get("agent") == agent]
        self.assertTrue(matching, writes)
        status = manager.status()
        self.assertEqual(status["desired_state"], state)
        self.assertEqual(status["desired_agent"], agent)
        self.assertIsNotNone(status["displayed_session"])
        self.assertTrue(any(card["displayed"] for card in status["sessions"]))

    def test_auto_selection_uses_serial_metadata_not_mac_port_names(self):
        self.bridge.connect(timeout_seconds=1)
        self.assertEqual(self.bridge.status()["port"], self.port.device)
        self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))
        self.assertTrue(self.wait_for(lambda: self.bridge.state in ("CONNECTED", "TIMEOUT", "ERROR")))
        self.assertEqual(self.bridge.state, "CONNECTED")

    def test_connect_hello_and_idle_link_has_no_automatic_traffic(self):
        self.connect()
        self.assertEqual(self.bridge.firmware, "0.5.0-lifecycle")
        self.assertEqual(len(self.device.writes), 1)
        self.assertEqual(json.loads(self.device.writes[0])["type"], "hello")
        time.sleep(.25)
        self.assertEqual(len(self.device.writes), 1)

    def test_state_ack_confirms_only_matching_requested_state(self):
        self.connect()
        result = self.bridge.set_state("THINKING", 1)
        self.assertEqual(result["state"], "THINKING")
        self.assertEqual(self.bridge.status()["last_confirmed_state"], "THINKING")
        self.assertEqual(self.bridge.status()["last_command_result"], "CONFIRMED THINKING")
        command = json.loads(self.device.writes[-1])
        self.assertEqual(command["type"], "set_state")
        self.assertEqual(command["state"], "THINKING")
        self.assertEqual(command["agent"], "tinyPhos")
        self.assertIsNone(result["agent"])  # Legacy firmware ignores the optional extension.
        self.assertTrue(self.device.writes[-1].endswith(b"\n"))

    def test_agent_identity_extension_and_ack_are_atomic_with_state(self):
        self.agent_capable = True
        self.connect()
        self.assertTrue(self.bridge.status()["agent_identity_supported"])
        for identity in ("CODEX", "CLAUDE_CODE"):
            result = self.bridge.set_state("THINKING", 1, agent=identity)
            command = json.loads(self.device.writes[-1])
            self.assertEqual(command, {"v": 1, "id": command["id"], "type": "set_state",
                                       "state": "THINKING", "agent": identity})
            self.assertEqual(result["agent"], identity)
        with self.assertRaisesRegex(ValueError, "agent must be"):
            self.bridge.set_state("THINKING", 1, agent="MCP")

    def test_permission_request_ack_and_asynchronous_device_choice(self):
        self.agent_capable = True
        self.connect()
        request = self.permission_demo.create("CODEX")
        result = self.bridge.send_permission_request({**request, "expires_in_s": 30})
        self.permission_demo.mark_device_sent(request["request_id"])
        self.assertEqual(result["result"], "ACKNOWLEDGED")
        wire = json.loads(self.device.writes[-1])
        self.assertEqual(wire["type"], "permission_request")
        self.assertEqual(wire["request_id"], request["request_id"])
        self.assertEqual(wire["session_id"], request["session_id"])
        self.assertEqual(self.bridge.last_command_result, "CONFIRMED permission_request")

        response = {"v": 1, "id": "perm-" + request["request_id"],
                    "type": "permission_response", "request_id": request["request_id"],
                    "session_id": request["session_id"], "choice": "deny"}
        self.device.rx.put((json.dumps(response) + "\n").encode())
        self.assertTrue(self.wait_for(lambda: self.permission_demo.status()["status"] == "COMPLETED"))
        self.assertEqual(self.permission_demo.status()["result"], "DENY")
        self.device.rx.put((json.dumps(response) + "\n").encode())
        time.sleep(.04)
        self.assertEqual(self.permission_demo.status()["result"], "DENY")

    def test_permission_cancel_and_mismatched_response_are_ignored(self):
        self.agent_capable = True
        self.connect()
        request = self.permission_demo.create("CLAUDE_CODE")
        self.bridge.send_permission_request({**request, "expires_in_s": 30})
        self.permission_demo.mark_device_sent(request["request_id"])
        mismatched = {"v": 1, "id": "perm-wrong", "type": "permission_response",
                      "request_id": "wrong", "session_id": request["session_id"], "choice": "allow_once"}
        self.device.rx.put((json.dumps(mismatched) + "\n").encode())
        self.assertTrue(self.wait_for(lambda: any("mismatched" in row["message"]
                                                   for row in self.bridge.logs)))
        self.assertEqual(self.permission_demo.status()["status"], "PENDING")
        self.bridge.send_permission_cancel(request["request_id"], request["session_id"])
        self.assertEqual(json.loads(self.device.writes[-1])["type"], "permission_cancel")
        cancel_event = {"v": 1, "id": "cancel-" + request["request_id"],
                        "type": "permission_cancel", "request_id": request["request_id"],
                        "session_id": request["session_id"]}
        self.device.rx.put((json.dumps(cancel_event) + "\n").encode())
        self.assertTrue(self.wait_for(lambda: self.permission_demo.status()["status"] == "CANCELLED"))

    def test_old_firmware_never_receives_permission_request(self):
        self.connect()
        self.assertFalse(self.bridge.permission_ui_supported)
        before = len(self.device.writes)
        with self.assertRaisesRegex(RuntimeError, "does not advertise permission_ui"):
            self.bridge.send_permission_request({})
        self.assertEqual(len(self.device.writes), before)

    def test_disconnect_sends_cancel_and_clears_device_request(self):
        self.agent_capable = True
        self.connect()
        request = self.permission_demo.create("CODEX")
        self.bridge.send_permission_request({**request, "expires_in_s": 30})
        self.permission_demo.mark_device_sent(request["request_id"])
        self.bridge.disconnect()
        commands = [json.loads(row) for row in self.device.writes]
        self.assertIn("permission_cancel", [item["type"] for item in commands])
        self.assertEqual(self.permission_demo.status()["status"], "CANCELLED")

    def test_legacy_and_agent_display_firmware_capabilities_end_to_end(self):
        self.fake_firmware = "0.8.1"
        self.connect()
        self.assertEqual(self.bridge.firmware, "0.8.1")
        self.assertFalse(self.bridge.status()["agent_identity_supported"])
        legacy_status = self.bridge.status()
        self.assertIn('"type":"hello"', legacy_status["hello_command_json"])
        self.assertIn('"firmware":"0.8.1"', legacy_status["hello_ack_json"])
        self.assertEqual(legacy_status["identity_legacy_reason"], "Hello ACK has no 'capabilities' field")
        self.assertTrue(legacy_status["host_bridge_path"].replace("\\", "/").endswith("host/bridge.py"))
        legacy_result = self.bridge.set_state("IDLE", 1, agent="CODEX")
        self.assertIsNone(legacy_result["agent"])
        legacy_status = self.bridge.status()
        self.assertEqual(json.loads(legacy_status["last_set_state_command_json"])["agent"], "CODEX")
        self.bridge.disconnect()

        self.fake_firmware = "0.9.0-agent-display"
        self.agent_capable = True
        self.connect()
        self.assertEqual(self.bridge.firmware, "0.9.0-agent-display")
        self.assertTrue(self.bridge.status()["agent_identity_supported"])
        self.assertEqual(self.bridge.status()["hello_capabilities_received"],
                         ["agent_identity", "permission_ui", "multi_session_display"])
        self.assertEqual(self.bridge.status()["hello_capabilities_recognized"],
                         ["agent_identity", "permission_ui", "multi_session_display"])
        self.assertFalse(self.bridge.permission_scope_display_supported)
        codex = self.bridge.set_state("THINKING", 1, agent="CODEX")
        claude = self.bridge.set_state("THINKING", 1, agent="CLAUDE_CODE")
        self.assertEqual(codex["agent"], "CODEX")
        self.assertEqual(claude["agent"], "CLAUDE_CODE")

    def test_scope_display_capability_is_recognized_only_when_firmware_advertises_it(self):
        self.fake_firmware = "0.9.2-interactive-companion"
        self.agent_capable = True
        self.scope_display_capable = True
        self.connect()
        self.assertTrue(self.bridge.permission_ui_supported)
        self.assertTrue(self.bridge.permission_scope_display_supported)
        self.assertEqual(self.bridge.status()["hello_capabilities_recognized"],
                         ["agent_identity", "permission_ui", "multi_session_display",
                          "permission_scope_display"])

    def test_review_only_permission_is_capability_gated_and_transmitted(self):
        self.fake_firmware = "0.9.3-interactive-companion"
        self.agent_capable = True
        self.scope_display_capable = True
        self.review_only_capable = True
        self.connect()
        self.assertTrue(self.bridge.permission_review_only_supported)
        request = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                   "agent": "CLAUDE_CODE", "operation": "Review required",
                   "project": "sample", "review_only": True, "expires_in_s": 30}
        self.bridge.send_permission_request(request)
        wire = json.loads(self.device.writes[-1])
        self.assertTrue(wire["review_only"])
        self.assertEqual(wire["operation"], "Review required")

    def test_presentation_category_is_sent_only_after_capability_negotiation(self):
        self.agent_capable = True
        self.scope_display_capable = True
        self.review_only_capable = True
        self.categories_capable = True
        self.connect()
        self.assertTrue(self.bridge.permission_categories_supported)
        request = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                   "agent": "CLAUDE_CODE", "operation": "Review required", "project": "sample",
                   "review_only": True, "presentation_category": "running_tests", "expires_in_s": 30}
        self.bridge.send_permission_request(request)
        wire = next(json.loads(row) for row in self.device.writes
                    if json.loads(row).get("type") == "permission_request")
        self.assertEqual(wire["category"], "running_tests")

    def test_permission_notice_is_acknowledged_without_approval_response(self):
        self.agent_capable = self.scope_display_capable = True
        self.review_only_capable = self.categories_capable = self.permission_notice_capable = True
        self.connect()
        request = {"request_id": "p-notice123456789", "session_id": "cc-01234567890123456789",
                   "agent": "CODEX", "operation": "Review required", "project": "sample",
                   "review_only": True, "presentation_category": "running_tests", "expires_in_s": 15}
        result = self.bridge.send_permission_notice(request)
        wire = json.loads(self.device.writes[-1])
        self.assertEqual(wire["type"], "permission_notice")
        self.assertEqual(wire["category"], "running_tests")
        self.assertEqual(wire["agent"], "CODEX")
        self.assertEqual(result["result"], "NOTICE_ACKNOWLEDGED")
        self.assertEqual(self.bridge.last_command_result, "CONFIRMED permission_notice")

    def test_interactive_permission_request_precedes_queued_notice(self):
        self.agent_capable = self.scope_display_capable = True
        self.review_only_capable = self.categories_capable = self.permission_notice_capable = True
        self.connect()
        with self.bridge._usb_condition:
            generation, event, _, _ = self.bridge._reserve_usb_slot_locked(
                "set_state", "IDLE", 2, priority=10)
        notice = {"request_id": "p-notice123456789", "session_id": "cc-01234567890123456789",
                  "agent": "CODEX", "operation": "Review required", "project": "sample",
                  "review_only": True, "presentation_category": "running_tests", "expires_in_s": 15}
        approval = {"request_id": "p-approval1234567", "session_id": "cc-01234567890123456789",
                    "agent": "CODEX", "operation": "mkdir -p tests", "project": "sample", "expires_in_s": 15}
        errors = []
        notice_thread = threading.Thread(target=lambda: self._capture(
            errors, self.bridge.send_permission_notice, notice))
        notice_thread.start()
        self.assertTrue(self.wait_for(lambda: len(self.bridge._usb_waiters) == 1))
        approval_thread = threading.Thread(target=lambda: self._capture(
            errors, self.bridge.send_permission_request, approval))
        approval_thread.start()
        self.assertTrue(self.wait_for(lambda: len(self.bridge._usb_waiters) == 2))
        with self.bridge._usb_condition:
            self.assertEqual(self.bridge._usb_waiters[0][2], "permission_request")
            self.bridge._release_usb_slot(generation, event)
        approval_thread.join(2)
        notice_thread.join(2)
        self.assertFalse(errors, errors)
        commands = [json.loads(row)["type"] for row in self.device.writes
                    if json.loads(row)["type"] in ("permission_request", "permission_notice")]
        self.assertEqual(commands, ["permission_request", "permission_notice"])

    @staticmethod
    def _capture(errors, function, request):
        try:
            function(request)
        except Exception as exc:
            errors.append(exc)

    def test_old_firmware_receives_generic_review_without_category(self):
        self.agent_capable = True
        self.scope_display_capable = True
        self.review_only_capable = True
        self.connect()
        request = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                   "agent": "CLAUDE_CODE", "operation": "Review required", "project": "sample",
                   "review_only": True, "presentation_category": "running_tests", "expires_in_s": 30}
        self.bridge.send_permission_request(request)
        wire = next(json.loads(row) for row in self.device.writes
                    if json.loads(row).get("type") == "permission_request")
        self.assertNotIn("category", wire)

    def test_review_only_is_not_sent_to_older_scope_display_firmware(self):
        self.fake_firmware = "0.9.2-interactive-companion"
        self.agent_capable = True
        self.scope_display_capable = True
        self.connect()
        with self.assertRaisesRegex(RuntimeError, "permission_review_only"):
            self.bridge.send_permission_request({"operation": "Review required",
                                                 "project": "sample", "review_only": True})
        self.assertFalse(self.bridge.request_pending)

    def test_longest_supported_permission_frames_fit_firmware_rx_buffer(self):
        self.fake_firmware = "0.9.3-interactive-companion"
        self.agent_capable = True
        self.scope_display_capable = True
        self.review_only_capable = True
        self.categories_capable = True
        self.connect()
        base = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                "agent": "CLAUDE_CODE", "project": "p" * 19, "expires_in_s": 40}
        self.bridge.send_permission_request({**base, "operation": "mkdir -p " + "a" * 30})
        self.assertLessEqual(len(self.device.writes[-1]), bridge.MAX_USB_LINE_BYTES)
        self.bridge.send_permission_request({**base, "operation": "Review required", "review_only": True,
                                             "presentation_category": "running_tests"})
        self.assertLessEqual(len(self.device.writes[-1]), bridge.MAX_USB_LINE_BYTES)

    def test_reconnect_clears_previous_firmware_capabilities(self):
        self.agent_capable = True
        self.connect()
        self.assertTrue(self.bridge.status()["agent_identity_supported"])
        self.bridge.disconnect()
        self.agent_capable = False
        self.fake_firmware = "0.8.1"
        self.connect()
        self.assertFalse(self.bridge.status()["agent_identity_supported"])

    def test_invalid_state_is_rejected_without_serial_write(self):
        self.connect()
        before = len(self.device.writes)
        with self.assertRaisesRegex(ValueError, "defined AgentState"):
            self.bridge.set_state("PURPLE", 1)
        self.assertEqual(len(self.device.writes), before)

    def test_state_mismatch_or_wrong_id_never_confirms(self):
        self.connect()
        self.device.wrong_state = True
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            self.bridge.set_state("WORKING", 1)
        self.assertIsNone(self.bridge.status()["last_confirmed_state"])
        self.device.wrong_state = False
        self.device.wrong_id = True
        with self.assertRaises(TimeoutError):
            self.bridge.set_state("IDLE", 1)
        self.assertIsNone(self.bridge.status()["last_confirmed_state"])

    def test_state_timeout_does_not_retry_or_close_port(self):
        self.connect()
        self.device.respond = False
        with self.assertRaises(TimeoutError):
            self.bridge.set_state("ERROR", 1)
        count = len(self.device.writes)
        self.assertTrue(self.device.is_open)
        self.assertEqual(self.bridge.status()["last_command_result"], "TIMEOUT set_state ERROR after 1s")
        time.sleep(.15)
        self.assertEqual(len(self.device.writes), count)

    def test_waiter_timeout_clears_pending_and_keeps_connected_port(self):
        self.connect()
        with patch.object(self.bridge, "_start_worker", return_value=None):
            with self.assertRaises(TimeoutError):
                self.bridge.set_state("WAITING_USER", 1)
        status = self.bridge.status()
        self.assertFalse(status["request_pending"])
        self.assertIsNone(status["pending_state"])
        self.assertEqual(status["last_command_result"], "TIMEOUT set_state WAITING_USER after 1s")
        self.assertEqual(status["state"], "CONNECTED")
        self.assertTrue(self.device.is_open)

    def test_concurrent_state_commands_are_serialized(self):
        self.connect()
        self.device.ack_delay = .25
        result = []
        worker = threading.Thread(target=lambda: result.append(self.bridge.set_state("WORKING", 1)), daemon=True)
        worker.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["request_pending"]))
        second_result = []
        second = threading.Thread(target=lambda: second_result.append(
            self.bridge.set_state("THINKING", 2)), daemon=True)
        second.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["usb_queue"] == ["set_state"]))
        worker.join(timeout=2.0)
        second.join(timeout=2.0)
        self.assertFalse(worker.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(result[0]["state"], "WORKING")
        self.assertEqual(second_result[0]["state"], "THINKING")
        self.assertEqual(self.bridge.status()["last_confirmed_state"], "THINKING")
        states = [json.loads(row)["state"] for row in self.device.writes
                  if json.loads(row)["type"] == "set_state"]
        self.assertEqual(states, ["WORKING", "THINKING"])

    def test_waiting_user_ack_is_serialized_before_priority_permission_request(self):
        self.agent_capable = True
        self.connect()
        self.device.ack_delay = .2
        state_result, permission_result, deferred_state_result, errors = [], [], [], []

        def capture(target, call):
            try: target.append(call())
            except Exception as exc: errors.append(exc)

        state = threading.Thread(target=capture, args=(state_result, lambda: self.bridge.set_state(
            "WAITING_USER", 2, lifecycle=True, agent="CLAUDE_CODE")), daemon=True)
        state.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["usb_active_command"] == "set_state"))

        request = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                   "agent": "CLAUDE_CODE", "description": "mkdir -p tests", "expires_in_s": 5}
        permission = threading.Thread(target=capture, args=(permission_result,
                                    lambda: self.bridge.send_permission_request(request)), daemon=True)
        permission.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["usb_queue"] == ["permission_request"]))
        self.assertEqual(self.bridge.status()["usb_active_command"], "set_state")
        deferred_state = threading.Thread(target=capture, args=(deferred_state_result,
                                         lambda: self.bridge.set_state("THINKING", 2, lifecycle=True,
                                                                       agent="CLAUDE_CODE")), daemon=True)
        deferred_state.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["usb_queue"] ==
                                      ["permission_request", "set_state"]))

        state.join(timeout=2.0)
        permission.join(timeout=2.0)
        deferred_state.join(timeout=2.0)
        self.assertFalse(state.is_alive())
        self.assertFalse(permission.is_alive())
        self.assertFalse(deferred_state.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(state_result[0]["result"], "CONFIRMED WAITING_USER")
        self.assertEqual(permission_result[0]["result"], "ACKNOWLEDGED")
        self.assertEqual(deferred_state_result[0]["result"], "CONFIRMED THINKING")
        commands = [json.loads(row) for row in self.device.writes]
        commands = [row for row in commands if row["type"] in ("set_state", "permission_request")]
        self.assertEqual([row["type"] for row in commands],
                         ["set_state", "permission_request", "set_state"])
        self.assertEqual(commands[0]["state"], "WAITING_USER")
        self.assertEqual(commands[1]["request_id"], request["request_id"])
        self.assertEqual(commands[2]["state"], "THINKING")
        self.assertTrue(any(row["category"] == "USB QUEUE" for row in self.bridge.logs))
        self.assertEqual(self.bridge.status()["usb_queue_depth"], 0)

    def test_permission_queue_expiry_is_bounded_and_reports_usb_busy(self):
        self.agent_capable = True
        self.connect()
        self.device.respond = False
        state_errors = []
        state = threading.Thread(target=lambda: self._capture_error(
            state_errors, lambda: self.bridge.set_state("WAITING_USER", 2, lifecycle=True)), daemon=True)
        state.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["usb_active_command"] == "set_state"))
        request = {"request_id": "p-0123456789abcde", "session_id": "cc-01234567890123456789",
                   "agent": "CLAUDE_CODE", "description": "mkdir -p tests", "expires_in_s": 1}
        started = time.monotonic()
        with self.assertRaises(bridge.UsbBusyError):
            self.bridge.send_permission_request(request)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertTrue(any("USB_BUSY" in row["message"] and "set_state" in row["message"]
                            for row in self.bridge.logs))
        state.join(timeout=3.0)
        self.assertFalse(state.is_alive())
        self.assertEqual(len(state_errors), 1)
        self.assertIsInstance(state_errors[0], TimeoutError)
        self.assertEqual(len([row for row in self.device.writes
                              if json.loads(row)["type"] == "permission_request"]), 0)

    @staticmethod
    def _capture_error(errors, call):
        try: call()
        except Exception as exc: errors.append(exc)

    def test_disconnect_cancels_pending_state_and_closes_port(self):
        self.connect()
        self.device.respond = False
        result = []
        def send_state():
            try: self.bridge.set_state("WAITING_USER", 10)
            except Exception as exc: result.append(exc)
        worker = threading.Thread(target=send_state, daemon=True)
        worker.start()
        self.assertTrue(self.wait_for(lambda: self.bridge.status()["request_pending"]))
        self.bridge.disconnect()
        worker.join(timeout=.5)
        self.assertFalse(worker.is_alive())
        self.assertIsInstance(result[0], bridge.RequestCancelled)
        self.assertFalse(self.device.is_open)
        self.assertEqual(self.bridge.state, "DISCONNECTED")

    def test_consecutive_states_are_acknowledged_and_manual_hello_uses_same_port(self):
        self.connect()
        self.bridge.set_state("IDLE", 1)
        self.bridge.set_state("SUCCESS", 1)
        self.assertEqual(self.bridge.status()["last_confirmed_state"], "SUCCESS")
        port_instances = len(FakeSerial.instances)
        self.bridge.hello(1)
        self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))
        self.assertEqual(len(FakeSerial.instances), port_instances)

    def test_no_device_and_timeout_limits(self):
        with self.assertRaisesRegex(ValueError, "1 to 30"):
            self.bridge.set_timeout(31)
        with patch.object(bridge, "enumerate_ports", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "No serial ports"):
                self.bridge.connect()

    def test_rest_state_route_waits_for_device_ack(self):
        class ManualLifecycle:
            @staticmethod
            def status(): return {"mode": "MANUAL"}
            @staticmethod
            def note_manual_confirmation(state, agent=None): pass
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", ManualLifecycle):
            self.agent_capable = True
            self.bridge.connect(self.port.device, 1)
            self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))
            def invoke(payload):
                handler = bridge.Handler.__new__(bridge.Handler)
                encoded = json.dumps(payload).encode()
                handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
                handler.path = "/api/v1/state"
                handler.rfile = io.BytesIO(encoded)
                handler.wfile = io.BytesIO()
                handler._guard = lambda app=False: True
                handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
                handler.send_header = lambda *args: None
                handler.end_headers = lambda: None
                handler.do_POST()
                return handler.response_code, json.loads(handler.wfile.getvalue())
            code, body = invoke({"state":"WORKING","timeout_seconds":1})
            self.assertEqual(code, 200, body)
            self.assertEqual(body["result"], "CONFIRMED WORKING")
            before = len(self.device.writes)
            code, body = invoke({"state":"PURPLE"})
            self.assertEqual(code, 400)
            self.assertIn("defined AgentState", body["error"])
            self.assertEqual(len(self.device.writes), before)
            self.bridge.disconnect()

    def test_rest_claude_event_is_accepted_without_usb_wait(self):
        class FakeLifecycle:
            def __init__(self): self.events = []
            def ingest(self, event): self.events.append(event); return True
            def status(self): return {"mode": "MANUAL"}
        manager = FakeLifecycle()
        def invoke(payload):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = json.dumps(payload).encode()
            handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
            handler.path = "/api/v1/events"
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            handler._guard = lambda app=False: True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            handler.do_POST()
            return handler.response_code, handler.wfile.getvalue()
        payload = {"source":"claude-code", "session_id":"cc-opaque", "event":"PermissionRequest", "event_id":"e1"}
        with patch.object(bridge, "lifecycle", manager), patch.object(bridge, "bridge", self.bridge), \
             patch.object(self.bridge, "set_state", side_effect=AssertionError("HTTP must not wait for USB")):
            started = time.monotonic()
            code, body = invoke(payload)
            self.assertLess(time.monotonic() - started, .05)
            self.assertEqual(code, 204)
            self.assertEqual(body, b"")
            self.assertEqual(manager.events[0].kind, "permission_waiting")
            code, _ = invoke({**payload, "prompt":"sensitive"})
            self.assertEqual(code, 400)
            self.assertEqual(len(manager.events), 1)

    def test_rest_codex_hook_event_is_normalized_without_usb_wait(self):
        class FakeLifecycle:
            def __init__(self): self.events = []
            def ingest(self, event): self.events.append(event)
        manager = FakeLifecycle()
        handler = bridge.Handler.__new__(bridge.Handler)
        native = {"session_id": "actual-session", "hook_event_name": "PermissionRequest",
                  "tool_name": "Bash", "tool_use_id": "t-1", "tool_input": {"command": "private"}}
        payload = sanitized_event(native)
        self.assertNotIn("tool_input", payload)
        encoded = json.dumps(payload).encode()
        handler.headers = {"Content-Type": "application/json", "Content-Length": str(len(encoded))}
        handler.path = "/api/v1/events"
        handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
        handler._guard = lambda app=False: True
        handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
        handler.send_header = lambda *args: None; handler.end_headers = lambda: None
        with patch.object(bridge, "lifecycle", manager), patch.object(bridge, "bridge", self.bridge), \
             patch.object(self.bridge, "set_state", side_effect=AssertionError("HTTP must not wait for USB")):
            handler.do_POST()
        self.assertEqual(handler.response_code, 204)
        self.assertEqual(manager.events[0].source, "codex")
        self.assertEqual(manager.events[0].kind, "permission_waiting")

    def test_dashboard_claude_event_uses_lifecycle_dispatch_and_reports_ack(self):
        manager = bridge.AgentLifecycleManager(
            self.bridge.set_state, self.bridge.is_connected, self.bridge.get_timeout)
        self.addCleanup(manager.close)
        self.bridge.lifecycle = manager
        manager.configure("CLAUDE_CODE")
        self.bridge.connect(self.port.device, 1)
        self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))
        self.assertTrue(self.wait_for(lambda: manager.status()["confirmed_state"] == "OFFLINE"))
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", manager):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = b"{}"
            handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
            handler.path = "/api/v1/events/test"
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            handler._guard = lambda app=False: True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            handler.do_POST()
        self.assertEqual(handler.response_code, 200)
        result = json.loads(handler.wfile.getvalue())
        self.assertEqual(result["event_received"], "UserPromptSubmit")
        self.assertEqual(result["desired_state"], "THINKING")
        self.assertEqual(result["command_sent"], "THINKING")
        self.assertTrue(result["ack_received"])
        self.assertIsNone(result["ignored_reason"])
        self.assertEqual(self.bridge.status()["last_confirmed_state"], "THINKING")

    def test_codex_hook_adapter_to_http_lifecycle_and_mock_usb_ack(self):
        manager = bridge.AgentLifecycleManager(
            self.bridge.set_state, self.bridge.is_connected, self.bridge.get_timeout)
        self.addCleanup(manager.close)
        self.bridge.lifecycle = manager
        manager.configure("CODEX")
        self.bridge.connect(self.port.device, 1)
        self.assertTrue(self.wait_for(lambda: self.bridge.state == "CONNECTED"))
        self.assertTrue(self.wait_for(lambda: manager.status()["confirmed_state"] == "OFFLINE"))
        native = {"hook_event_name": "UserPromptSubmit", "session_id": "codex-session",
                  "turn_id": "turn-1", "prompt": "must not leave adapter"}
        payload = sanitized_event(native)
        self.assertNotIn("prompt", payload)
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", manager):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = json.dumps(payload).encode()
            handler.headers = {"Content-Type": "application/json", "Content-Length": str(len(encoded))}
            handler.path = "/api/v1/events"
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            handler._guard = lambda app=False: True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            handler.do_POST()
        self.assertEqual(handler.response_code, 204)
        self.assertTrue(self.wait_for(lambda: manager.status()["confirmed_state"] == "THINKING"))
        self.assertEqual(self.bridge.status()["last_confirmed_state"], "THINKING")

    def test_native_claude_payload_reaches_serialized_usb_ack(self):
        manager = self.make_lifecycle_manager("CLAUDE_CODE")
        self.assert_native_usb_delivery(manager, "claude-code", "UserPromptSubmit",
                                        "THINKING", "CLAUDE_CODE")

    def test_native_codex_payload_reaches_serialized_usb_ack(self):
        manager = self.make_lifecycle_manager("CODEX")
        self.assert_native_usb_delivery(manager, "codex", "UserPromptSubmit",
                                        "THINKING", "CODEX")

    def test_auto_focus_initializes_and_dispatches_native_claude_event(self):
        with tempfile.TemporaryDirectory() as directory:
            self.agent_capable = True
            manager = self.make_lifecycle_manager("AUTO", directory + "/preferences.json")
            manager.configure_focus(dwell_ms=0)
            self.assertEqual(manager.status()["session_focus"]["mode"], "AUTO_FOCUS")
            self.assert_native_usb_delivery(manager, "claude-code", "UserPromptSubmit",
                                            "THINKING", "CLAUDE_CODE")

    def test_auto_focus_prioritizes_waiting_codex_and_dispatches_it(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = self.make_lifecycle_manager("AUTO", directory + "/preferences.json")
            manager.configure_focus(dwell_ms=0)
            self.assert_native_usb_delivery(manager, "claude-code", "UserPromptSubmit",
                                            "THINKING", "CLAUDE_CODE", "claude-session")
            self.assert_native_usb_delivery(manager, "codex", "PermissionRequest",
                                            "WAITING_USER", "CODEX", "codex-session")

    def test_session_lock_persists_preference_and_dispatches_locked_session(self):
        with tempfile.TemporaryDirectory() as directory:
            config = directory + "/preferences.json"
            manager = self.make_lifecycle_manager("AUTO", config)
            manager.configure_focus(dwell_ms=0)
            raw = {"hook_event_name": "UserPromptSubmit", "session_id": "claude-session"}
            payload = sanitized_claude_event(raw)
            self.post_native_lifecycle_event(payload, manager)
            self.assertTrue(self.wait_for(lambda: manager.status()["sessions"]))
            card = manager.status()["sessions"][0]
            manager.configure_focus(session={"source": "claude-code", "session_id": card["session_id"]})
            self.assertEqual(manager.status()["session_focus"]["mode"], "SESSION_LOCK")
            self.assert_native_usb_delivery(manager, "claude-code", "UserPromptSubmit",
                                            "THINKING", "CLAUDE_CODE", "claude-session")
            self.assert_native_usb_delivery(manager, "claude-code", "Stop",
                                            "DONE", "CLAUDE_CODE", "claude-session")

    def test_session_lock_change_dispatches_even_when_agent_and_state_match(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = self.make_lifecycle_manager("CLAUDE_CODE", directory + "/preferences.json")
            manager.configure_focus(dwell_ms=0)
            first = sanitized_claude_event({"hook_event_name": "UserPromptSubmit", "session_id": "first"})
            self.post_native_lifecycle_event(first, manager)
            self.assertTrue(self.wait_for(lambda: manager.status()["confirmed_state"] == "THINKING"))
            second = sanitized_claude_event({"hook_event_name": "UserPromptSubmit", "session_id": "second"})
            self.post_native_lifecycle_event(second, manager)
            self.assertTrue(self.wait_for(lambda: len(manager.status()["sessions"]) == 2))
            cards = manager.status()["sessions"]
            target = next(card for card in cards if card["session_id"] == second["session_id"])
            before = len([data for data in self.device.writes
                          if json.loads(data).get("type") == "set_state"])
            manager.configure_focus(session={"source": "claude-code", "session_id": target["session_id"]})
            self.assertTrue(self.wait_for(lambda: len([data for data in self.device.writes
                if json.loads(data).get("type") == "set_state"]) > before))
            command = [json.loads(data) for data in self.device.writes
                       if json.loads(data).get("type") == "set_state"][-1]
            self.assertEqual(command["state"], "THINKING")
            self.assertEqual(command["agent"], "CLAUDE_CODE")
            self.assertEqual(command["session_id"], target["session_id"])
            self.assertEqual(command["active_session_count"], 2)
            self.assertEqual(command["selected_session_position"], 2)
            self.assertEqual(command["focus_mode"], "SESSION_LOCK")
            self.assertTrue(command["project"])
            self.assertEqual(manager.status()["session_focus"]["selected_session"]["session_id"],
                             target["session_id"])
            third = sanitized_claude_event({"hook_event_name": "UserPromptSubmit",
                                             "session_id": "third", "cwd": "/Users/example/work/project"})
            self.post_native_lifecycle_event(third, manager)
            self.assertTrue(self.wait_for(lambda: json.loads(self.device.writes[-1]).get(
                "active_session_count") == 3))
            count_only_update = json.loads(self.device.writes[-1])
            self.assertEqual(count_only_update["session_id"], target["session_id"])
            self.assertEqual(count_only_update["focus_mode"], "SESSION_LOCK")

    def test_empty_registry_manual_mode_and_usb_reconnect_sync_full_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            self.agent_capable = True
            manager = self.make_lifecycle_manager("AUTO", directory + "/preferences.json")
            self.assertTrue(self.wait_for(lambda: any(
                json.loads(row).get("type") == "set_state" for row in self.device.writes)))
            empty = [json.loads(row) for row in self.device.writes
                     if json.loads(row).get("type") == "set_state"][-1]
            self.assertEqual((empty["active_session_count"], empty["selected_session_position"],
                              empty["session_id"], empty["focus_mode"]),
                             (0, 0, "none", "AUTO_FOCUS"))
            self.assertTrue(self.wait_for(lambda: manager.status()["pending_state"] is None))
            manager.configure("MANUAL")
            self.assertTrue(self.wait_for(lambda: json.loads(self.device.writes[-1]).get(
                "focus_mode") == "MANUAL"))
            manual = json.loads(self.device.writes[-1])
            self.assertEqual((manual["project"], manual["session_id"],
                              manual["active_session_count"], manual["selected_session_position"]),
                             ("", "none", 0, 0))

            manager.configure("AUTO")
            manager.configure_focus(dwell_ms=0)
            event = sanitized_claude_event({"hook_event_name": "UserPromptSubmit",
                                             "session_id": "reconnect-session",
                                             "cwd": "/tmp/reconnect-project"})
            self.post_native_lifecycle_event(event, manager)
            self.assertTrue(self.wait_for(lambda: manager.status()["displayed_session"] is not None))
            selected = manager.status()["displayed_session"]["session_id"]
            self.bridge.disconnect()
            self.connect()
            self.assertTrue(self.wait_for(lambda: manager.status()["displayed_session"] is not None))
            sync = [json.loads(row) for row in self.device.writes
                    if json.loads(row).get("type") == "set_state"][-1]
            self.assertEqual(sync["session_id"], selected)
            self.assertEqual(sync["project"], "reconnect-project")

    def test_display_snapshot_bounds_reject_oversized_and_invalid_positions(self):
        self.agent_capable = True
        self.connect()
        base = {"project": "sample", "session_id": "cc-opaque",
                "active_session_count": 2, "selected_session_position": 2,
                "focus_mode": "AUTO_FOCUS"}
        result = self.bridge.set_state("WORKING", 1, agent="CLAUDE_CODE", display=base)
        self.assertEqual(result["display"], base)
        for invalid in (
                dict(base, project="x" * 20),
                dict(base, active_session_count=1, selected_session_position=2),
                dict(base, focus_mode="MANUAL"),
                dict(base, session_id="x" * 40)):
            with self.assertRaises(ValueError):
                self.bridge.set_state("WORKING", 1, display=invalid)

    def test_mode_filters_other_agent_events_without_serial_dispatch(self):
        manager = self.make_lifecycle_manager("CLAUDE_CODE")
        before = len([item for item in self.device.writes if json.loads(item).get("type") == "set_state"])
        payload = sanitized_codex_event({"hook_event_name": "UserPromptSubmit", "session_id": "x"})
        self.post_native_lifecycle_event(payload, manager)
        self.assertEqual(manager.status()["active_sessions"], 0)
        self.assertEqual(len([item for item in self.device.writes if json.loads(item).get("type") == "set_state"]), before)

    def test_lifecycle_mode_endpoint_accepts_one_backend_mode(self):
        class FakeLifecycle:
            def __init__(self): self.mode = "MANUAL"
            def configure(self, mode): self.mode = mode; return {"mode": mode}
            def status(self): return {"mode": self.mode}
        manager = FakeLifecycle()
        def invoke(payload):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = json.dumps(payload).encode()
            handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
            handler.path = "/api/v1/lifecycle/config"
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            handler._guard = lambda app=False: True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            handler.do_POST()
            return handler.response_code, json.loads(handler.wfile.getvalue())
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", manager):
            code, result = invoke({"mode":"CLAUDE_CODE"})
            self.assertEqual(code, 200)
            self.assertEqual(result["mode"], "CLAUDE_CODE")
            self.assertEqual(manager.mode, "CLAUDE_CODE")
            code, error = invoke({"mode":"MANUAL", "enabled":False})
            self.assertEqual(code, 400)
            self.assertIn("exactly one field", error["error"])

    def test_session_focus_endpoint_uses_authenticated_application_guard(self):
        class FakeLifecycle:
            def __init__(self): self.request = None
            def configure_focus(self, session=None):
                self.request = session
                return {"mode": "SESSION_LOCK" if session else "AUTO_FOCUS"}
        manager = FakeLifecycle()
        def invoke(payload):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = json.dumps(payload).encode()
            handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
            handler.path = "/api/v1/session-focus"
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            guarded = []
            handler._guard = lambda app=False: guarded.append(app) or True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            handler.do_POST()
            return handler.response_code, json.loads(handler.wfile.getvalue()), guarded
        with patch.object(bridge, "bridge", self.bridge), patch.object(bridge, "lifecycle", manager):
            code, result, guarded = invoke({
                "session":{"source":"claude-code", "session_id":"cc-pseudonymous"}})
            self.assertEqual(code, 200)
            self.assertEqual(guarded, [True])
            self.assertEqual(manager.request,
                {"source":"claude-code", "session_id":"cc-pseudonymous"})
            code, error, _ = invoke({"session":{"source":"claude-code", "path":"/"}})
            self.assertEqual(code, 400)
            self.assertIn("session must identify", error["error"])

    def test_ended_session_endpoints_require_authenticated_requests(self):
        class FakeLifecycle:
            def __init__(self): self.calls = []
            def remove_ended_session(self, source, session_id):
                self.calls.append(("remove", source, session_id)); return {"removed": 1}
            def clear_ended_sessions(self):
                self.calls.append(("clear",)); return {"removed": 2}
        manager = FakeLifecycle()
        def invoke(path, payload):
            handler = bridge.Handler.__new__(bridge.Handler)
            encoded = json.dumps(payload).encode()
            handler.headers = {"Content-Type":"application/json", "Content-Length":str(len(encoded))}
            handler.path = path
            handler.rfile = io.BytesIO(encoded); handler.wfile = io.BytesIO()
            guarded = []
            handler._guard = lambda app=False: guarded.append(app) or True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None; handler.end_headers = lambda: None
            with patch.object(bridge, "lifecycle", manager): handler.do_POST()
            return handler.response_code, json.loads(handler.wfile.getvalue()), guarded
        code, result, guarded = invoke("/api/v1/sessions/remove",
                                       {"source":"codex", "session_id":"cx-ended"})
        self.assertEqual((code, result["removed"], guarded), (200, 1, [True]))
        code, result, guarded = invoke("/api/v1/sessions/clear-ended", {})
        self.assertEqual((code, result["removed"], guarded), (200, 2, [True]))

    def test_application_rest_api_requires_loopback_and_local_token(self):
        handler = bridge.Handler.__new__(bridge.Handler)
        handler.headers = {"Host":"127.0.0.1:8765"}
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
        handler.send_header = lambda *args: None; handler.end_headers = lambda: None
        with patch.object(bridge, "bridge", self.bridge):
            self.assertFalse(handler._guard(app=True))
            self.assertEqual(handler.response_code, 403)
            handler.headers["X-TinyPhos-Token"] = self.bridge.token
            self.assertTrue(handler._guard(app=True))
            handler.headers["Host"] = "evil.example"
            self.assertFalse(handler._guard(app=False))
            self.assertEqual(handler.response_code, 403)

    def test_running_backend_serves_m42_dashboard_and_permission_routes(self):
        def invoke(path):
            handler = bridge.Handler.__new__(bridge.Handler)
            handler.path = path
            handler.headers = {"Host": "127.0.0.1:8765"}
            handler.wfile = io.BytesIO()
            handler._guard = lambda app=False: True
            handler.send_response = lambda code, message=None: setattr(handler, "response_code", code)
            handler.send_header = lambda *args: None
            handler.end_headers = lambda: None
            handler.do_GET()
            return handler.response_code, handler.wfile.getvalue()

        for path in ("/api/v1/status", "/api/v1/permission-demo"):
            with self.subTest(path=path):
                code, body = invoke(path)
                self.assertEqual(code, 200)
                self.assertTrue(body)


if __name__ == "__main__": unittest.main()
