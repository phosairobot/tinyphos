import threading
import time
import json
import tempfile
import unittest
from pathlib import Path

from lifecycle import AgentLifecycleManager, LifecycleEvent


def ev(name, kind, session="s1", event_id=None, tool="", tool_id="", agent=""):
    return LifecycleEvent("claude-code", session, event_id or f"{name}-{time.monotonic_ns()}",
                          kind, name, tool, tool_id, agent)


class LifecycleTests(unittest.TestCase):
    def manager(self, send=None, connected=lambda: False):
        sent = []
        def dispatch(state, timeout):
            sent.append((state, timeout))
            return send(state, timeout) if send else {"ok": True, "state": state}
        manager = AgentLifecycleManager(dispatch, connected, lambda: 1)
        self.addCleanup(manager.close)
        manager.configure("CLAUDE_CODE")
        return manager, sent

    def test_multi_session_priority_and_session_end(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", "a", "1"))
        manager.ingest(ev("SessionStart", "session_started", "b", "2"))
        manager.ingest(ev("UserPromptSubmit", "turn_started", "a", "3"))
        manager.ingest(ev("PreToolUse", "tool_started", "b", "4", "Bash", "t1"))
        manager.ingest(ev("PermissionRequest", "permission_waiting", "a", "5"))
        self.assertEqual(manager.status()["desired_state"], "WAITING_USER")
        manager.ingest(ev("SessionEnd", "session_ended", "a", "6"))
        self.assertEqual(manager.status()["active_sessions"], 1)
        self.assertEqual(manager.status()["desired_state"], "WORKING")
        manager.ingest(ev("SessionEnd", "session_ended", "b", "7"))
        self.assertEqual(manager.status()["desired_state"], "OFFLINE")

    def test_waiting_notification_and_ask_interaction(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        manager.ingest(ev("Notification", "notification_waiting", event_id="2"))
        self.assertEqual(manager.status()["desired_state"], "WAITING_USER")
        manager.ingest(ev("PostToolUse", "tool_finished", event_id="3", tool="AskUserQuestion"))
        self.assertNotEqual(manager.status()["desired_state"], "WAITING_USER")

    def test_disabled_integration_records_valid_event_without_dispatch(self):
        manager, sent = self.manager()
        manager.configure("MANUAL")
        event = ev("SessionStart", "session_started", event_id="manual-mode-event")
        self.assertTrue(manager.ingest(event))
        self.assertEqual(manager.status()["desired_state"], "OFFLINE")
        self.assertEqual(manager.status()["last_event"]["event"], "SessionStart")
        self.assertEqual(sent, [])

    def test_parallel_tools_remain_working_until_last_tool_finishes(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        manager.ingest(ev("PreToolUse", "tool_started", event_id="2", tool="Bash", tool_id="a"))
        manager.ingest(ev("PreToolUse", "tool_started", event_id="3", tool="Read", tool_id="b"))
        manager.ingest(ev("PostToolUse", "tool_finished", event_id="4", tool="Bash", tool_id="a"))
        self.assertEqual(manager.status()["desired_state"], "WORKING")
        manager.ingest(ev("PostToolUse", "tool_finished", event_id="5", tool="Read", tool_id="b"))
        self.assertEqual(manager.status()["desired_state"], "THINKING")

    def test_parallel_subagents_without_versioned_agent_ids_remain_working(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        manager.ingest(ev("SubagentStart", "agent_started", event_id="2"))
        manager.ingest(ev("SubagentStart", "agent_started", event_id="3"))
        manager.ingest(ev("SubagentStop", "agent_finished", event_id="4"))
        self.assertEqual(manager.status()["desired_state"], "WORKING")
        manager.ingest(ev("SubagentStop", "agent_finished", event_id="5"))
        self.assertEqual(manager.status()["desired_state"], "THINKING")

    def test_turn_end_transient_then_idle_and_deduplication(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        done = ev("Stop", "turn_finished", event_id="2")
        self.assertTrue(manager.ingest(done))
        self.assertTrue(manager.ingest(done))
        self.assertEqual(manager.status()["desired_state"], "DONE")
        manager.ingest(ev("Notification", "notification_idle", event_id="3"))
        self.assertEqual(manager.status()["desired_state"], "IDLE")

    def test_task_success_is_transient_and_new_turn_clears_stale_overlay(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        manager.ingest(ev("TaskCompleted", "task_completed", event_id="2"))
        self.assertEqual(manager.status()["desired_state"], "SUCCESS")
        manager.ingest(ev("UserPromptSubmit", "turn_started", event_id="3"))
        self.assertEqual(manager.status()["desired_state"], "THINKING")

    def test_interrupt_returns_to_idle_without_success_overlay(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", event_id="1"))
        manager.ingest(ev("UserPromptSubmit", "turn_started", event_id="2"))
        manager.ingest(ev("Interrupt", "interrupted", event_id="3"))
        self.assertEqual(manager.status()["desired_state"], "IDLE")
        self.assertIsNone(manager._overlay)

    def test_nonblocking_ingest_and_single_serial_worker(self):
        started = threading.Event()
        release = threading.Event()
        def delayed(state, timeout):
            started.set(); release.wait(1)
            return {"ok": True, "state": state}
        manager, _ = self.manager(delayed, lambda: True)
        manager.on_bridge_ready()
        self.assertTrue(started.wait(.5))
        before = time.monotonic()
        manager.ingest(ev("SessionStart", "session_started", event_id="a"))
        manager.ingest(ev("UserPromptSubmit", "turn_started", event_id="b"))
        self.assertLess(time.monotonic() - before, .1)
        release.set()

    def test_user_prompt_without_session_start_dispatches_thinking(self):
        sent = []
        manager, _ = self.manager(lambda state, timeout: sent.append(state) or {
            "ok": True, "state": state
        }, lambda: True)
        manager.on_bridge_ready()
        event = ev("UserPromptSubmit", "turn_started", event_id="prompt-without-start")
        manager.ingest(event)
        deadline = time.monotonic() + 1
        while "THINKING" not in sent and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIn("THINKING", sent)
        self.assertEqual(manager.status()["desired_state"], "THINKING")

    def test_diagnostic_prompt_uses_lifecycle_worker_without_persisting_session(self):
        sent = []
        manager, _ = self.manager(lambda state, timeout: sent.append(state) or {
            "ok": True, "state": state
        }, lambda: True)
        event = ev("UserPromptSubmit", "turn_started", session="dashboard-test",
                   event_id="diagnostic-prompt")
        manager.ingest(event, diagnostic=True)
        result = manager.wait_for_event(event.event_id, 1)
        self.assertEqual(result["desired_state"], "THINKING")
        self.assertEqual(result["command_sent"], "THINKING")
        self.assertTrue(result["ack_received"])
        self.assertIsNone(result["ignored_reason"])
        self.assertEqual(manager.status()["active_sessions"], 0)
        self.assertIn("THINKING", sent)

    def test_disabled_lifecycle_reports_event_ignored_reason(self):
        manager, sent = self.manager()
        manager.configure("MANUAL")
        event = ev("UserPromptSubmit", "turn_started", event_id="disabled-prompt")
        result = manager.ingest(event)
        self.assertEqual(result["desired_state"], "OFFLINE")
        self.assertIn("disabled", result["ignored_reason"].lower())
        self.assertEqual(sent, [])

    def test_agent_identity_follows_mode_and_selected_auto_session(self):
        manager, _ = self.manager()
        manager.configure("MANUAL")
        self.assertEqual(manager.status()["desired_agent"], "tinyPhos")
        manager.configure("CLAUDE_CODE")
        self.assertEqual(manager.status()["desired_agent"], "CLAUDE_CODE")
        manager.configure("CODEX")
        self.assertEqual(manager.status()["desired_agent"], "CODEX")
        manager.configure("AUTO")
        self.assertEqual(manager.status()["desired_agent"], "AUTO")
        manager.ingest(LifecycleEvent("codex", "cx", "cx-start", "session_started", "SessionStart"))
        manager.ingest(ev("SessionStart", "session_started", "cc", "cc-start"))
        self.assertEqual(manager.status()["desired_agent"], "CODEX")
        manager.ingest(ev("UserPromptSubmit", "turn_started", "cc", "cc-prompt"))
        self.assertEqual(manager.status()["desired_agent"], "CLAUDE_CODE")
        manager.ingest(LifecycleEvent("codex", "cx", "cx-tool", "tool_started", "PreToolUse",
                                      tool_name="Bash", tool_use_id="cx-tool-1"))
        self.assertEqual(manager.status()["desired_state"], "WORKING")
        self.assertEqual(manager.status()["desired_agent"], "CODEX")
        manager.ingest(ev("PermissionRequest", "permission_waiting", "cc", "cc-permission"))
        self.assertEqual(manager.status()["desired_state"], "WAITING_USER")
        self.assertEqual(manager.status()["desired_agent"], "CLAUDE_CODE")
        manager.ingest(ev("SessionEnd", "session_ended", "cc", "cc-end"))
        self.assertEqual(manager.status()["desired_state"], "WORKING")
        self.assertEqual(manager.status()["desired_agent"], "CODEX")
        manager.ingest(LifecycleEvent("codex", "cx", "cx-end", "session_ended", "SessionEnd"))
        self.assertEqual(manager.status()["desired_state"], "OFFLINE")
        self.assertEqual(manager.status()["desired_agent"], "AUTO")

    def test_agent_change_dispatches_when_lifecycle_state_is_unchanged(self):
        sent = []
        manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
            lambda: True, lambda: 1,
            send_agent_state=lambda state, agent, timeout:
                sent.append((state, agent)) or {"ok": True, "state": state, "agent": agent})
        self.addCleanup(manager.close)
        manager.configure("AUTO")
        deadline = time.monotonic() + 1
        while manager.status()["pending_state"] is not None and time.monotonic() < deadline:
            time.sleep(.005)
        manager.ingest(LifecycleEvent("codex", "cx", "cx-start", "session_started", "SessionStart"))
        manager.ingest(ev("SessionStart", "session_started", "cc", "cc-start"))
        manager.ingest(LifecycleEvent("codex", "cx", "turn-cx", "turn_started", "UserPromptSubmit"))
        manager.ingest(LifecycleEvent("codex", "cx", "tool-cx", "tool_started", "PreToolUse",
                                      tool_name="Bash", tool_use_id="tcx"))
        manager.ingest(ev("UserPromptSubmit", "turn_started", "cc", "cc-turn"))
        manager.ingest(ev("PreToolUse", "tool_started", "cc", "cc-tool", "Bash", "tcc"))
        deadline = time.monotonic() + 1
        while ("WORKING", "CODEX") not in sent and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIn(("WORKING", "CODEX"), sent)
        manager.ingest(LifecycleEvent("codex", "cx", "cx-end", "session_ended", "SessionEnd"))
        deadline = time.monotonic() + 1
        while ("WORKING", "CLAUDE_CODE") not in sent and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIn(("WORKING", "CLAUDE_CODE"), sent)

    def test_mode_preference_persists_and_restores_without_sessions_or_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "tinyphos" / "host.json"
            first = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                          lambda: False, lambda: 1,
                                          mode_config_path=config_path)
            try:
                self.assertEqual(first.status()["mode"], "MANUAL")
                first.configure("CLAUDE_CODE")
                first.ingest(ev("SessionStart", "session_started", event_id="not-persisted"))
                self.assertEqual(first.status()["integration_enabled"], True)
                self.assertEqual(json.loads(config_path.read_text()), {"mode": "CLAUDE_CODE"})
            finally:
                first.close()

            restored = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                             lambda: False, lambda: 1,
                                             mode_config_path=config_path)
            try:
                status = restored.status()
                self.assertEqual(status["mode"], "CLAUDE_CODE")
                self.assertTrue(status["integration_enabled"])
                self.assertEqual(status["active_sessions"], 0)
                self.assertIsNone(status["pending_state"])
                restored.configure("MANUAL")
                self.assertFalse(restored.status()["integration_enabled"])
                self.assertEqual(json.loads(config_path.read_text()), {"mode": "MANUAL"})
            finally:
                restored.close()

    def test_selecting_modes_does_not_send_an_unsolicited_usb_state(self):
        sent = []
        manager = AgentLifecycleManager(
            lambda state, timeout: sent.append(state) or {"ok": True, "state": state},
            lambda: True, lambda: 1)
        try:
            manager.configure("CLAUDE_CODE")
            manager.configure("MANUAL")
            time.sleep(.05)
            self.assertEqual(sent, [])
        finally:
            manager.close()

    def test_usb_timeout_clears_pending_without_retries_until_new_event(self):
        attempts = []
        def timeout(state, _):
            attempts.append(state)
            raise TimeoutError("USB ACK timeout")
        connection = {"ready": False}
        manager, _ = self.manager(timeout, lambda: connection["ready"])
        connection["ready"] = True
        manager.on_bridge_ready()
        deadline = time.monotonic() + .5
        while (not attempts or manager.status()["pending_state"] is not None) and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertIsNone(manager.status()["pending_state"])
        self.assertEqual(len(attempts), 1)
        time.sleep(.3)
        self.assertEqual(len(attempts), 1)
        manager.ingest(ev("SessionStart", "session_started", event_id="new-event"))
        deadline = time.monotonic() + .5
        while len(attempts) < 2 and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertEqual(attempts, ["OFFLINE", "IDLE"])


if __name__ == "__main__":
    unittest.main()
