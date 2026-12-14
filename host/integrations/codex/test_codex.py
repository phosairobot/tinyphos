import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integrations.codex.event_mapper import normalize_codex_event
from integrations.codex.hook_adapter import sanitized_event, forward
from integrations.codex.install_hooks import update_file, config_path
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

    def test_unsupported_and_malformed_events_rejected(self):
        self.assertIsNone(sanitized_event({"hook_event_name": "MadeUp", "session_id": "x"}))
        with self.assertRaises(ValueError):
            normalize_codex_event({"hook_event_name": "Stop", "session_id": "bad id"})

    def test_loopback_failure_fails_open(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertFalse(forward({"source": "codex"}))


class CodexInstallerTests(unittest.TestCase):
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
            self.assertEqual(config_path("global", home=tmp), Path(tmp) / ".codex" / "hooks.json")
            self.assertEqual(config_path("global", home=tmp, environ={"CODEX_HOME": str(Path(tmp)/"my home")}),
                             Path(tmp) / "my home" / "hooks.json")
            self.assertEqual(config_path("project", project=tmp), Path(tmp).resolve() / ".codex" / "hooks.json")


class MultiModeTests(unittest.TestCase):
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
