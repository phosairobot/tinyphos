import json
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from integrations.codex.event_mapper import normalize_codex_event
from integrations.codex.hook_adapter import sanitized_event, forward
from integrations.codex.install_hooks import ADAPTER, EVENTS, config_path, main as installer_main, update_file, verify_file
from lifecycle import AgentLifecycleManager


class CodexAdapterTests(unittest.TestCase):
    def test_native_payload_allowlists_and_drops_sensitive_values(self):
        event = sanitized_event({"hook_event_name": "PreToolUse", "session_id": "session-1",
            "tool_name": "Bash", "tool_use_id": "tool-2", "tool_input": {"command": "secret"},
            "prompt": "secret", "transcript_path": "/private/transcript"})
        self.assertEqual(set(event), {"source", "session_id", "hook_event_name", "event_id", "tool_name", "tool_use_id"})
        self.assertTrue(event["session_id"].startswith("cx-"))
        self.assertEqual(normalize_codex_event(event).kind, "tool_started")
        with self.assertRaises(ValueError):
            normalize_codex_event({**event, "prompt": "never accept"})

    def test_project_label_is_basename_only_and_supports_windows_paths(self):
        event = sanitized_event({"hook_event_name": "SessionStart", "session_id": "native-secret",
                                 "cwd": "C:\\Users\\private\\my project"})
        self.assertEqual(event["project_name"], "my project")
        self.assertNotIn("C:\\Users", json.dumps(event))
        self.assertNotIn("native-secret", json.dumps(event))
        self.assertEqual(normalize_codex_event(event).project_name, "my project")

    def test_unsupported_and_malformed_events_rejected(self):
        self.assertIsNone(sanitized_event({"hook_event_name": "MadeUp", "session_id": "x"}))
        with self.assertRaises(ValueError):
            normalize_codex_event({"hook_event_name": "Stop", "session_id": "bad id"})

    def test_loopback_failure_fails_open(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertFalse(forward({"source": "codex"}))

    def test_turn_scoped_native_event_ids_distinguish_consecutive_prompts(self):
        events = [sanitized_event({"hook_event_name": "UserPromptSubmit", "session_id": "same-session",
                                   "turn_id": turn, "prompt": "private prompt"})
                  for turn in ("turn-1", "turn-2", "turn-3")]
        self.assertEqual(len({event["event_id"] for event in events}), 3)
        self.assertTrue(all("prompt" not in event for event in events))


class CodexInstallerTests(unittest.TestCase):
    def test_project_install_creates_and_verifies_config_in_empty_selected_folder(self):
        with tempfile.TemporaryDirectory(prefix="Codex project café ") as tmp:
            project = Path(tmp).resolve()
            self.assertEqual(list(project.iterdir()), [])
            global_home = project.parent / (project.name + " global")
            output = io.StringIO()
            with patch.dict("os.environ", {"CODEX_HOME": str(global_home)}):
                with redirect_stdout(output):
                    result = installer_main(["install", "--scope", "project", "--project", str(project)])

            config = project / ".codex" / "hooks.json"
            self.assertEqual(result, 0)
            self.assertTrue(config.is_file())
            self.assertEqual(verify_file(config), (True, len(EVENTS)))
            payload = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(set(payload["hooks"]), set(EVENTS))
            for event_name in EVENTS:
                handler = payload["hooks"][event_name][0]["hooks"][0]
                self.assertEqual(handler["type"], "command")
                self.assertIn(str(Path(__import__("sys").executable).absolute()), handler["command"])
                self.assertIn(str(ADAPTER), handler["command"])
            self.assertFalse((global_home / "hooks.json").exists())
            report = output.getvalue()
            self.assertIn("Installation scope: PROJECT", report)
            self.assertIn(f"Project folder: {project}", report)
            self.assertIn(f"Configuration file: {config}", report)
            self.assertIn("Hooks installed: 8", report)
            self.assertIn("Installation verified: YES", report)

    def test_project_install_returns_failure_if_post_write_verification_fails(self):
        with tempfile.TemporaryDirectory(prefix="Codex failed verification ") as tmp:
            output = io.StringIO()
            with patch("integrations.codex.install_hooks.verify_file", return_value=(False, 7)):
                with redirect_stdout(output):
                    result = installer_main(["install", "--scope", "project", "--project", tmp])
            self.assertEqual(result, 2)
            self.assertIn("Hooks installed: 7", output.getvalue())
            self.assertIn("Installation verified: NO", output.getvalue())

    def test_install_idempotence_preservation_and_own_only_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".codex" / "hooks.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"other": 1, "hooks": {"Stop": [{"hooks": [
                {"type": "command", "command": "keep-me"}]}]}}), encoding="utf-8")
            update_file(path, True)
            first = json.loads(path.read_text(encoding="utf-8"))
            update_file(path, True)
            second = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(first, second)
            self.assertTrue(path.with_suffix(".json.tinyphos-backup").exists())
            update_file(path, False)
            final = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(final["other"], 1)
            self.assertEqual(final["hooks"], {"Stop": [{"hooks": [{"type": "command", "command": "keep-me"}]}]})

    def test_codex_home_and_project_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(config_path("global", home=tmp), Path(tmp).resolve() / ".codex" / "hooks.json")
            self.assertEqual(config_path("global", home=tmp, environ={"CODEX_HOME": str(Path(tmp)/"my home")}),
                             Path(tmp).resolve() / "my home" / "hooks.json")
            self.assertEqual(config_path("project", project=tmp), Path(tmp).resolve() / ".codex" / "hooks.json")


class MultiModeTests(unittest.TestCase):
    @staticmethod
    def native_event(name, turn_id="turn-1", tool_id=None, session_id="same-session"):
        payload = {"hook_event_name": name, "session_id": session_id}
        if turn_id is not None:
            payload["turn_id"] = turn_id
        if tool_id:
            payload.update(tool_name="Bash", tool_use_id=tool_id,
                           tool_input={"command": "private command"})
        return normalize_codex_event(sanitized_event(payload))

    def test_three_consecutive_codex_turns_clear_stale_tool_work_on_stop(self):
        logs = []
        manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                        lambda: False, lambda: 1,
                                        log_event=lambda category, message: logs.append((category, message)))
        try:
            manager.configure("CODEX")
            for index in range(1, 4):
                turn = f"turn-{index}"
                manager.ingest(self.native_event("UserPromptSubmit", turn))
                self.assertEqual(manager.status()["desired_state"], "THINKING")
                manager.ingest(self.native_event("PreToolUse", turn, f"tool-{index}-a"))
                manager.ingest(self.native_event("PreToolUse", turn, f"tool-{index}-b"))
                self.assertEqual(manager.status()["desired_state"], "WORKING")
                manager.ingest(normalize_codex_event(sanitized_event({
                    "hook_event_name": "PostToolUse", "session_id": "same-session",
                    "turn_id": turn, "tool_name": "Bash", "tool_use_id": f"tool-{index}-a",
                    "tool_output": "private output"})))
                self.assertEqual(manager.status()["desired_state"], "WORKING")
                manager.ingest(normalize_codex_event(sanitized_event({
                    "hook_event_name": "PostToolUse", "session_id": "same-session",
                    "turn_id": turn, "tool_name": "Bash", "tool_use_id": f"tool-{index}-b",
                    "tool_output": "private output"})))
                self.assertEqual(manager.status()["desired_state"], "THINKING")
                # This started call has no matching PostToolUse. Stop must
                # discard it because Codex tool lifecycle is turn scoped.
                manager.ingest(self.native_event("PreToolUse", turn, f"tool-{index}-unmatched"))
                # Stop can be the last event even if a tool did not produce
                # a matching PostToolUse hook (for example after failure).
                manager.ingest(self.native_event("Stop", turn))
                self.assertEqual(manager.status()["desired_state"], "DONE")
                self.assertFalse(next(session.tools for key, session in manager._sessions.items()
                                      if key[0] == "codex"))
            self.assertTrue(any("source=codex event=UserPromptSubmit" in msg and
                                "previous=IDLE new=THINKING" in msg for _, msg in logs))
        finally:
            manager.close()

    def test_prompt_immediately_after_stop_or_after_idle_starts_thinking(self):
        manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                        lambda: False, lambda: 1)
        try:
            manager.configure("CODEX")
            manager.ingest(self.native_event("UserPromptSubmit", "turn-1"))
            manager.ingest(self.native_event("Stop", "turn-1"))
            manager.ingest(self.native_event("UserPromptSubmit", "turn-2"))
            self.assertEqual(manager.status()["desired_state"], "THINKING")
            manager.ingest(self.native_event("Stop", "turn-2"))
            manager._overlay["expires"] = 0
            manager.ingest(self.native_event("UserPromptSubmit", "turn-3"))
            self.assertEqual(manager.status()["desired_state"], "THINKING")
        finally:
            manager.close()

    def test_interrupt_and_waiting_user_clear_on_next_turn(self):
        manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                        lambda: False, lambda: 1)
        try:
            manager.configure("CODEX")
            manager.ingest(self.native_event("UserPromptSubmit", "turn-1"))
            manager.ingest(self.native_event("PreToolUse", "turn-1", "tool-1"))
            manager.ingest(self.native_event("Interrupt", "turn-1"))
            self.assertEqual(manager.status()["desired_state"], "IDLE")
            manager.ingest(self.native_event("UserPromptSubmit", "turn-2"))
            manager.ingest(self.native_event("PermissionRequest", "turn-2", "approval"))
            self.assertEqual(manager.status()["desired_state"], "WAITING_USER")
            manager.ingest(self.native_event("UserPromptSubmit", "turn-3"))
            self.assertEqual(manager.status()["desired_state"], "THINKING")
        finally:
            manager.close()

    def test_codex_session_end_is_separate_and_does_not_end_claude_session(self):
        from integrations.claude_code.event_mapper import normalize_claude_event
        manager = AgentLifecycleManager(lambda state, timeout: {"ok": True, "state": state},
                                        lambda: False, lambda: 1)
        try:
            manager.configure("AUTO")
            manager.ingest(self.native_event("SessionStart", None))
            manager.ingest(normalize_claude_event({"source": "claude-code", "session_id": "claude-session",
                "event": "SessionStart", "event_id": "claude-start"}))
            manager.ingest(normalize_claude_event({"source": "claude-code", "session_id": "claude-session",
                "event": "PreToolUse", "event_id": "claude-tool", "tool_name": "Bash",
                "tool_use_id": "claude-tool-1"}))
            manager.ingest(self.native_event("Stop", "turn-1"))
            manager._overlay["expires"] = 0
            self.assertEqual(manager.status()["desired_state"], "WORKING")
            manager.ingest(self.native_event("SessionEnd", None))
            self.assertEqual(manager.status()["active_sessions"], 1)
            self.assertEqual(manager.status()["desired_state"], "WORKING")
        finally:
            manager.close()

    def test_four_modes_and_old_preference_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pref = Path(tmp) / "host.json"
            pref.write_text('{"mode":"CLAUDE_CODE"}', encoding="utf-8")
            manager = AgentLifecycleManager(lambda state: None, lambda: False, lambda: 1, pref)
            try:
                self.assertEqual(manager.status()["mode"], "CLAUDE_CODE")
                for mode in ("MANUAL", "CLAUDE_CODE", "CODEX", "AUTO"):
                    result = manager.configure(mode)
                    self.assertEqual(result["mode"], mode)
                self.assertEqual(json.loads(pref.read_text(encoding="utf-8"))["mode"], "AUTO")
            finally:
                manager.close()

    def test_auto_tracks_codex_and_claude_sessions_independently(self):
        manager = AgentLifecycleManager(lambda state: None, lambda: False, lambda: 1)
        try:
            manager.configure("AUTO")
            manager.ingest(normalize_codex_event({"source": "codex", "hook_event_name": "SessionStart", "session_id": "cx-one"}))
            from integrations.claude_code.event_mapper import normalize_claude_event
            manager.ingest(normalize_claude_event({"source": "claude-code", "session_id": "cc-one",
                "event": "SessionStart", "event_id": "claude-start"}))
            self.assertEqual(manager.status()["active_sessions"], 2)
            manager.ingest(normalize_codex_event({"source": "codex", "hook_event_name": "PermissionRequest",
                "session_id": "cx-one", "event_id": "codex-wait"}))
            self.assertEqual(manager.status()["desired_state"], "WAITING_USER")
            manager.ingest(normalize_codex_event({"source": "codex", "hook_event_name": "UserPromptSubmit",
                "session_id": "cx-one", "event_id": "codex-resume"}))
            self.assertNotEqual(manager.status()["desired_state"], "WAITING_USER")
            manager.ingest(normalize_codex_event({"source": "codex", "hook_event_name": "SessionEnd",
                "session_id": "cx-one", "event_id": "codex-end"}))
            self.assertEqual(manager.status()["active_sessions"], 1)
            self.assertEqual(manager.status()["desired_state"], "IDLE")
        finally:
            manager.close()

if __name__ == "__main__": unittest.main()
