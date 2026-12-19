import threading
import time
import json
import tempfile
import unittest
from pathlib import Path

from lifecycle import (AgentLifecycleManager, FOCUS_PRIORITY, LifecycleEvent,
                       SESSION_RETENTION_SECONDS, SESSION_STALE_SECONDS)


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
        manager.configure_focus(dwell_ms=0)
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
        # Pin the deterministic tie-break input instead of relying on OS timer resolution.
        manager._sessions[("codex", "cx")].created_at = min(
            manager._sessions[("codex", "cx")].created_at,
            manager._sessions[("claude-code", "cc")].created_at) - 1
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

    def test_session_cards_keep_concurrent_sessions_and_same_project_labels(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        manager.ingest(LifecycleEvent("claude-code", "cc-a", "a1", "session_started",
                                      "SessionStart", project_name="tinyphos"))
        manager.ingest(LifecycleEvent("claude-code", "cc-b", "b1", "session_started",
                                      "SessionStart", project_name="tinyphos"))
        manager.ingest(LifecycleEvent("codex", "cx-a", "c1", "session_started",
                                      "SessionStart", project_name="tinyphos"))
        cards = manager.status()["sessions"]
        self.assertEqual(len(cards), 3)
        self.assertEqual({card["agent"] for card in cards}, {"CLAUDE_CODE", "CODEX"})
        self.assertEqual(len({card["label"] for card in cards if card["agent"] == "CLAUDE_CODE"}), 2)
        self.assertTrue(all(card["project"] == "tinyphos" for card in cards))
        self.assertNotIn("raw-claude-session-id", json.dumps(cards))
        manager.configure("CLAUDE_CODE")
        self.assertEqual({card["agent"] for card in manager.status()["sessions"]}, {"CLAUDE_CODE"})
        manager.configure("MANUAL")
        self.assertEqual(manager.status()["sessions"], [])

    def test_auto_focus_uses_documented_priority_and_deterministic_tie_break(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        events = [
            LifecycleEvent("claude-code", "cc-work", "w1", "session_started", "SessionStart",
                           project_name="p"),
            LifecycleEvent("codex", "cx-error", "e1", "session_started", "SessionStart",
                           project_name="p"),
            LifecycleEvent("claude-code", "cc-wait", "q1", "session_started", "SessionStart",
                           project_name="p"),
        ]
        for event in events:
            manager.ingest(event)
        manager.ingest(LifecycleEvent("claude-code", "cc-work", "w2", "tool_started",
                                      "PreToolUse", tool_name="Bash", tool_use_id="w"))
        manager.ingest(LifecycleEvent("codex", "cx-error", "e2", "turn_failed", "StopFailure"))
        manager.ingest(LifecycleEvent("claude-code", "cc-wait", "q2", "permission_waiting",
                                      "PermissionRequest"))
        focus = manager.status()["session_focus"]
        self.assertEqual(focus["selected_session"], {"source": "claude-code", "session_id": "cc-wait"})
        manager.ingest(LifecycleEvent("codex", "cx-error", "e3", "session_ended", "SessionEnd"))
        manager.ingest(LifecycleEvent("claude-code", "cc-wait", "q3", "session_ended", "SessionEnd"))
        self.assertEqual(manager.status()["session_focus"]["selected_session"],
                         {"source": "claude-code", "session_id": "cc-work"})

    def test_auto_focus_priority_groups_done_and_success(self):
        order = ("WAITING_USER", "ERROR", "NOTIFICATION", "WORKING", "THINKING", "DONE", "IDLE")
        self.assertEqual([FOCUS_PRIORITY[state] for state in order], sorted(FOCUS_PRIORITY[state] for state in order))
        self.assertEqual(FOCUS_PRIORITY["DONE"], FOCUS_PRIORITY["SUCCESS"])

    def test_auto_focus_dwell_prevents_flicker_and_lock_overrides_ordinary_events(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=10000)
        for source, session, event in (("claude-code", "cc-one", "one"),
                                       ("codex", "cx-two", "two")):
            manager.ingest(LifecycleEvent(source, session, event, "session_started", "SessionStart",
                                          project_name="p"))
        manager.configure_focus(dwell_ms=0)
        manager.ingest(LifecycleEvent("claude-code", "cc-one", "one-work", "tool_started",
                                      "PreToolUse", tool_name="Bash", tool_use_id="tool"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-one"})
        manager.ingest(LifecycleEvent("codex", "cx-two", "two-wait", "permission_waiting",
                                      "PermissionRequest"))
        status = manager.status()
        self.assertEqual(status["session_focus"]["mode"], "SESSION_LOCK")
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "claude-code", "session_id": "cc-one"})
        self.assertEqual(status["desired_state"], "WORKING")

    def test_locked_session_discards_other_sessions_queued_lifecycle_states(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        manager.ingest(LifecycleEvent("claude-code", "cc-lock", "lock-start", "session_started",
                                      "SessionStart", project_name="p"))
        manager.ingest(LifecycleEvent("codex", "cx-other", "other-start", "session_started",
                                      "SessionStart", project_name="p"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-lock"})
        manager._urgent.append({"state": "WAITING_USER", "session": ("codex", "cx-other"),
                                "event_id": "other-wait", "created": time.monotonic(),
                                "expires": None, "agent": "CODEX"})
        with manager._condition:
            manager._purge_urgent(time.monotonic())
        self.assertEqual(manager._urgent, [])

    def test_permission_temporarily_overrides_lock_then_restores_it(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        pending = {}
        manager._permission_active = lambda: dict(pending)
        manager.ingest(LifecycleEvent("claude-code", "cc-lock", "l1", "session_started",
                                      "SessionStart", project_name="one"))
        manager.ingest(LifecycleEvent("codex", "cx-permission", "p1", "session_started",
                                      "SessionStart", project_name="two"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-lock"})
        pending.update(active=True, source="codex", lifecycle_session_id="cx-permission")
        status = manager.status()
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "codex", "session_id": "cx-permission"})
        self.assertTrue(next(card for card in status["sessions"] if card["session_id"] == "cx-permission")
                        ["pending_permission"])
        pending.clear()
        self.assertEqual(manager.status()["session_focus"]["selected_session"],
                         {"source": "claude-code", "session_id": "cc-lock"})

    def test_permission_display_snapshot_restores_latest_locked_session_metadata(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        manager.ingest(LifecycleEvent("claude-code", "cc-lock", "l1", "session_started",
                                      "SessionStart", project_name="locked-project"))
        manager.ingest(LifecycleEvent("codex", "cx-request", "r1", "session_started",
                                      "SessionStart", project_name="permission-project"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-lock"})
        pending = {"active": True, "source": "codex", "lifecycle_session_id": "cx-request"}
        manager._permission_active = lambda: dict(pending)
        temporary = manager._display_snapshot(manager._selected_session(time.monotonic()))
        self.assertEqual((temporary["project"], temporary["session_id"], temporary["focus_mode"]),
                         ("permission-project", "cx-request", "SESSION_LOCK"))
        pending.clear()
        restored = manager._display_snapshot(manager._selected_session(time.monotonic()))
        self.assertEqual((restored["project"], restored["session_id"], restored["focus_mode"]),
                         ("locked-project", "cc-lock", "SESSION_LOCK"))

    def test_permission_override_falls_back_to_auto_when_locked_session_ends(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        pending = {}
        manager._permission_active = lambda: dict(pending)
        manager.ingest(LifecycleEvent("claude-code", "cc-lock", "l1", "session_started",
                                      "SessionStart", project_name="locked"))
        manager.ingest(LifecycleEvent("codex", "cx-request", "r1", "session_started",
                                      "SessionStart", project_name="request"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-lock"})
        pending.update(active=True, source="codex", lifecycle_session_id="cx-request")
        self.assertEqual(manager.status()["session_focus"]["selected_session"]["source"], "codex")
        manager.ingest(LifecycleEvent("claude-code", "cc-lock", "l-end", "session_ended", "SessionEnd"))
        pending.clear()
        status = manager.status()
        self.assertEqual(status["session_focus"]["mode"], "AUTO_FOCUS")
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "codex", "session_id": "cx-request"})

    def test_lifecycle_dispatch_waits_for_active_permission_screen(self):
        sent = []
        permission = {}
        manager = AgentLifecycleManager(lambda state, timeout: sent.append((state, None)) or
            {"ok": True, "state": state}, lambda: True, lambda: 1,
            send_agent_state=lambda state, agent, timeout: sent.append((state, agent)) or
                {"ok": True, "state": state, "agent": agent},
            permission_active=lambda: dict(permission))
        self.addCleanup(manager.close)
        manager.configure("AUTO")
        deadline = time.monotonic() + 1
        while manager.status()["pending_state"] is not None and time.monotonic() < deadline:
            time.sleep(.005)
        manager.ingest(LifecycleEvent("claude-code", "cc-approval", "start", "session_started",
                                      "SessionStart", project_name="p"))
        deadline = time.monotonic() + 1
        while manager.status()["confirmed_state"] != "IDLE" and time.monotonic() < deadline:
            time.sleep(.005)
        sent.clear()
        permission.update(active=True, source="claude-code", lifecycle_session_id="cc-approval")
        manager.ingest(LifecycleEvent("claude-code", "cc-approval", "work", "tool_started",
                                      "PreToolUse", tool_name="Bash", tool_use_id="t"))
        time.sleep(.2)
        self.assertEqual(sent, [])
        permission.clear()
        deadline = time.monotonic() + 1
        while not sent and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertTrue(sent)
        self.assertEqual(sent[-1][0], "WORKING")

    def test_reconnect_keeps_recent_sessions_and_focus_preference(self):
        manager, _ = self.manager(connected=lambda: False)
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        manager.ingest(LifecycleEvent("codex", "cx-reconnect", "start", "session_started",
                                      "SessionStart", project_name="reconnect"))
        manager.configure_focus(session={"source": "codex", "session_id": "cx-reconnect"})
        manager.on_bridge_disconnected()
        self.assertEqual(manager.status()["active_sessions"], 1)
        manager.on_bridge_ready()
        status = manager.status()
        self.assertEqual(status["session_focus"]["mode"], "SESSION_LOCK")
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "codex", "session_id": "cx-reconnect"})

    def test_terminated_or_stale_locked_session_returns_to_auto_focus(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.configure_focus(dwell_ms=0)
        for session in ("cc-one", "cc-two"):
            manager.ingest(LifecycleEvent("claude-code", session, session + "-start", "session_started",
                                          "SessionStart", project_name="p"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-one"})
        manager.ingest(LifecycleEvent("claude-code", "cc-one", "cc-one-end", "session_ended", "SessionEnd"))
        status = manager.status()
        self.assertEqual(status["session_focus"]["mode"], "AUTO_FOCUS")
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "claude-code", "session_id": "cc-two"})
        with manager._condition:
            manager._sessions[("claude-code", "cc-two")].last_seen -= SESSION_STALE_SECONDS + 1
        card = next(row for row in manager.status()["sessions"] if row["session_id"] == "cc-two")
        self.assertTrue(card["stale"])
        self.assertFalse(card["eligible"])

    def test_focus_lock_is_not_restored_after_restart_and_mode_is_derived(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "host.json"
            manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                            lambda: False, lambda: 1, mode_config_path=path)
            manager.configure("AUTO")
            manager.configure_focus(dwell_ms=5000)
            manager.ingest(LifecycleEvent("claude-code", "cc-private", "start", "session_started",
                                          "SessionStart", project_name="p"))
            manager.configure_focus(session={"source": "claude-code", "session_id": "cc-private"})
            manager.close()
            restored = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                             lambda: False, lambda: 1, mode_config_path=path)
            try:
                focus = restored.status()["session_focus"]
                self.assertEqual(focus["mode"], "AUTO_FOCUS")
                self.assertEqual(focus["dwell_ms"], 5000)
                self.assertIsNone(focus["selected_session"])
                self.assertIsNone(restored._locked_session)
                preferences = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("session_focus_mode", preferences)
            finally:
                restored.close()

    def test_session_lock_activation_transfer_release_and_termination(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        manager.ingest(LifecycleEvent("claude-code", "cc-one", "one-start", "session_started",
                                      "SessionStart", project_name="one"))
        manager.ingest(LifecycleEvent("codex", "cx-two", "two-start", "session_started",
                                      "SessionStart", project_name="two"))
        manager.configure_focus(session={"source": "claude-code", "session_id": "cc-one"})
        self.assertEqual(manager.status()["session_focus"]["mode"], "SESSION_LOCK")
        manager.configure_focus(session={"source": "codex", "session_id": "cx-two"})
        status = manager.status()
        self.assertEqual(status["session_focus"]["selected_session"],
                         {"source": "codex", "session_id": "cx-two"})
        self.assertEqual(sum(card["locked"] for card in status["sessions"]), 1)
        manager.configure_focus(session=None)
        self.assertEqual(manager.status()["session_focus"]["mode"], "AUTO_FOCUS")
        manager.configure_focus(session={"source": "codex", "session_id": "cx-two"})
        manager.ingest(LifecycleEvent("codex", "cx-two", "two-end", "session_ended", "SessionEnd"))
        self.assertEqual(manager.status()["session_focus"]["mode"], "AUTO_FOCUS")

    def test_done_state_remains_active_until_session_end(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", "done", "done-start"))
        manager.ingest(ev("Stop", "turn_finished", "done", "done-stop"))
        status = manager.status()
        self.assertEqual(len(status["sessions"]), 1)
        self.assertEqual(status["sessions"][0]["state"], "DONE")
        self.assertEqual(status["ended_sessions"], [])
        manager.ingest(ev("SessionEnd", "session_ended", "done", "done-end"))
        self.assertEqual(manager.status()["sessions"], [])
        self.assertEqual(len(manager.status()["ended_sessions"]), 1)

    def test_removing_ended_sessions_tombstones_delayed_events(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", "ended", "start-ended"))
        manager.ingest(ev("SessionEnd", "session_ended", "ended", "end-ended"))
        manager.ingest(ev("SessionStart", "session_started", "keep", "start-keep"))
        result = manager.remove_ended_session("claude-code", "ended")
        self.assertEqual(result["removed"], 1)
        delayed = manager.ingest(ev("PreToolUse", "tool_started", "ended", "late-event",
                                    tool="Bash", tool_id="late"))
        self.assertIn("removed", delayed["ignored_reason"])
        self.assertNotIn("ended", [card["session_id"] for card in manager.status()["ended_sessions"]])
        self.assertIn("keep", [card["session_id"] for card in manager.status()["sessions"]])
        with self.assertRaisesRegex(ValueError, "Only an ended"):
            manager.remove_ended_session("claude-code", "keep")

    def test_clear_ended_skips_permission_correlated_session(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        pending = {"active": True, "source": "codex", "lifecycle_session_id": "cx-pending"}
        manager._permission_active = lambda: dict(pending)
        manager.ingest(LifecycleEvent("codex", "cx-pending", "p-start", "session_started",
                                      "SessionStart", project_name="pending"))
        manager.ingest(LifecycleEvent("codex", "cx-pending", "p-end", "session_ended", "SessionEnd"))
        result = manager.clear_ended_sessions()
        self.assertEqual(result["removed"], 0)
        self.assertEqual(result["protected"], 1)
        with self.assertRaisesRegex(ValueError, "active permission request"):
            manager.remove_ended_session("codex", "cx-pending")
        self.assertEqual(len(manager.status()["ended_sessions"]), 1)
        self.assertTrue(manager.status()["ended_sessions"][0]["pending_permission"])

    def test_clear_ended_respects_current_agent_filter(self):
        manager, _ = self.manager()
        manager.configure("AUTO")
        for source, session_id in (("claude-code", "cc-end"), ("codex", "cx-end")):
            manager.ingest(LifecycleEvent(source, session_id, session_id + "-start", "session_started",
                                          "SessionStart", project_name="p"))
            manager.ingest(LifecycleEvent(source, session_id, session_id + "-end", "session_ended",
                                          "SessionEnd"))
        manager.configure("CLAUDE_CODE")
        result = manager.clear_ended_sessions()
        self.assertEqual(result["removed"], 1)
        self.assertEqual(manager.status()["ended_sessions"], [])
        manager.configure("AUTO")
        self.assertEqual([s["session_id"] for s in manager.status()["ended_sessions"]], ["cx-end"])

    def test_retention_cleanup_removes_old_ended_record_and_tombstones_late_event(self):
        manager, _ = self.manager()
        manager.ingest(ev("SessionStart", "session_started", "retained", "retained-start"))
        manager.ingest(ev("SessionEnd", "session_ended", "retained", "retained-end"))
        with manager._condition:
            manager._sessions[("claude-code", "retained")].last_seen -= SESSION_RETENTION_SECONDS + 1
        self.assertEqual(manager.status()["ended_sessions"], [])
        result = manager.ingest(ev("UserPromptSubmit", "turn_started", "retained", "retained-late"))
        self.assertIn("removed", result["ignored_reason"])
        self.assertEqual(manager.status()["sessions"], [])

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
