import json
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from integrations.claude_code.compat import BASE_SUPPORTED_EVENTS, parse_version, supported_hook_events
from integrations.claude_code.event_mapper import normalize_claude_event
from integrations.claude_code import hook_adapter
from integrations.claude_code import install_hooks


class CompatibilityTests(unittest.TestCase):
    def test_installed_version_event_support_excludes_newer_interrupt(self):
        version = parse_version("2.1.241 (Claude Code)")
        self.assertIn("TaskCompleted", supported_hook_events(version))
        self.assertIn("StopFailure", supported_hook_events(version))
        self.assertNotIn("Interrupt", supported_hook_events(version))
        self.assertIn("Interrupt", supported_hook_events((2, 1, 335)))
        self.assertEqual(len(BASE_SUPPORTED_EVENTS), 16)
        with self.assertRaisesRegex(ValueError, "older than the minimum"):
            supported_hook_events((2, 1, 240))

    def test_all_supported_events_normalize_and_sensitive_fields_reject(self):
        for index, event_name in enumerate(BASE_SUPPORTED_EVENTS):
            with self.subTest(event=event_name):
                normalized = normalize_claude_event({"source": "claude-code", "session_id": "opaque-1",
                                                     "event": event_name, "event_id": str(index)})
                self.assertEqual(normalized.original_event, event_name)
        with self.assertRaises(ValueError):
            normalize_claude_event({"source": "claude-code", "session_id": "s", "event": "Stop",
                                    "prompt": "private"})
        with self.assertRaises(ValueError):
            normalize_claude_event({"source": "claude-code", "session_id": "s", "event": "NotARealHook"})

    def test_event_semantics(self):
        def map_event(name, **extras):
            return normalize_claude_event({"source": "claude-code", "session_id": "s", "event": name,
                                           "event_id": name + "-" + str(len(extras)), **extras}).kind
        self.assertEqual(map_event("Notification", notification_type="permission_prompt"), "notification_waiting")
        self.assertEqual(map_event("Notification", notification_type="idle_prompt"), "notification_idle")
        self.assertEqual(map_event("Notification", notification_type="message"), "notification")
        self.assertEqual(map_event("PreToolUse", tool_name="AskUserQuestion"), "interaction_waiting")
        self.assertEqual(map_event("PostToolUseFailure", tool_name="Bash"), "tool_failed")
        self.assertEqual(map_event("Elicitation"), "interaction_waiting")
        self.assertEqual(map_event("ElicitationResult"), "turn_started")
        self.assertEqual(map_event("Stop"), "turn_finished")
        self.assertEqual(map_event("TaskCompleted"), "task_completed")
        self.assertEqual(map_event("Interrupt"), "interrupted")

    def test_adapter_allowlist_hashes_session_and_omits_payloads(self):
        sanitized = hook_adapter.sanitized_event({
            "hook_event_name": "PreToolUse", "session_id": "session-secret-id",
            "tool_name": "Bash", "tool_use_id": "tool-1", "tool_input": {"command": "secret"},
            "prompt": "secret prompt", "transcript_path": "/secret/path", "message": "private",
            "notification_type": "permission_prompt",
        })
        self.assertEqual(sanitized["source"], "claude-code")
        self.assertNotIn("session-secret-id", json.dumps(sanitized))
        for key in ("tool_input", "prompt", "transcript_path", "message"):
            self.assertNotIn(key, sanitized)
        self.assertEqual(sanitized["tool_name"], "Bash")
        self.assertIsNone(hook_adapter.sanitized_event({"hook_event_name":"UnsupportedHook", "session_id":"s"}))
        with patch.object(hook_adapter.urllib.request, "urlopen", side_effect=OSError("offline")):
            self.assertFalse(hook_adapter.forward_event(sanitized))

    def test_adapter_sends_only_project_basename_for_session_cards(self):
        native = {"hook_event_name": "SessionStart", "session_id": "raw-claude-session-id",
                  "cwd": "/Users/private/work/my project", "transcript_path": "/Users/private/t.json"}
        sanitized = hook_adapter.sanitized_event(native)
        self.assertEqual(sanitized["project_name"], "my project")
        self.assertNotIn("/Users/private", json.dumps(sanitized))
        self.assertNotIn("raw-claude-session-id", json.dumps(sanitized))
        event = normalize_claude_event(sanitized)
        self.assertEqual(event.project_name, "my project")

    def test_adapter_fails_open_without_output_when_host_is_offline(self):
        payload = json.dumps({"hook_event_name":"Stop", "session_id":"s", "prompt":"secret"}).encode()
        stdout = io.StringIO()
        with patch.object(hook_adapter.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload))), \
             patch.object(hook_adapter.urllib.request, "urlopen", side_effect=OSError("offline")), \
             redirect_stdout(stdout):
            self.assertEqual(hook_adapter.main(), 0)
        self.assertEqual(stdout.getvalue(), "")


class InstallerTests(unittest.TestCase):
    def test_project_path_must_be_absolute_existing_directory_and_supports_spaces(self):
        with tempfile.TemporaryDirectory(prefix="project with spaces ") as temp:
            project = Path(temp)
            target = install_hooks.target_for_scope("PROJECT", project=project)
            self.assertEqual(target, project.resolve() / ".claude" / "settings.local.json")
            with self.assertRaisesRegex(ValueError, "absolute"):
                install_hooks.target_for_scope("PROJECT", project="relative/project")
            with self.assertRaisesRegex(ValueError, "existing directory"):
                install_hooks.target_for_scope("PROJECT", project=project / "missing")

    def test_install_backup_preserve_settings_and_uninstall_only_ours(self):
        with tempfile.TemporaryDirectory(prefix="tiny phos claude ") as temp:
            root = Path(temp)
            target = root / ".claude" / "settings.local.json"
            target.parent.mkdir()
            original = {"theme": "dark", "permissions": {"allow": ["Read"]},
                        "hooks": {"Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "user-hook"}]}]}}
            target.write_text(json.dumps(original), encoding="utf-8")
            result = install_hooks.install_into(target, ("SessionStart", "Stop", "TaskCompleted"),
                                                python_executable=str(root / "venv with spaces" / "python"),
                                                adapter_path=str(root / "adapter with spaces.py"))
            self.assertEqual(result["added_events"], 3)
            self.assertTrue(Path(result["backup"]).exists())
            installed = json.loads(target.read_text())
            self.assertEqual(installed["permissions"], original["permissions"])
            self.assertEqual(installed["hooks"]["Stop"][0]["hooks"][0]["command"], "user-hook")
            self.assertNotIn("matcher", installed["hooks"]["TaskCompleted"][0])
            repeated = install_hooks.install_into(target, ("SessionStart", "Stop", "TaskCompleted"),
                                                   python_executable=str(root / "venv with spaces" / "python"),
                                                   adapter_path=str(root / "adapter with spaces.py"))
            self.assertEqual(repeated["added_events"], 0)
            removed = install_hooks.uninstall_from(target, adapter_path=str(root / "adapter with spaces.py"))
            self.assertEqual(removed["removed_events"], 3)
            final = json.loads(target.read_text())
            self.assertEqual(final["theme"], "dark")
            self.assertEqual(final["permissions"], original["permissions"])
            self.assertEqual(final["hooks"]["Stop"][0]["hooks"][0]["command"], "user-hook")
            self.assertNotIn("SessionStart", final["hooks"])

    def test_uninstaller_does_not_remove_other_hook_or_alter_unrelated_data(self):
        with tempfile.TemporaryDirectory(prefix="tinyphos ") as temp:
            target = Path(temp) / "settings.json"
            target.write_text("{}\n")
            install_hooks.install_into(target, ("Stop",), adapter_path=str(Path(temp) / "adapter.py"))
            data = json.loads(target.read_text())
            data["hooks"]["Stop"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": "custom"}]})
            data["other"] = 1
            target.write_text(json.dumps(data))
            install_hooks.uninstall_from(target, adapter_path=str(Path(temp) / "adapter.py"))
            final = json.loads(target.read_text())
            self.assertEqual(final["other"], 1)
            self.assertEqual(final["hooks"]["Stop"][0]["hooks"][0]["command"], "custom")


if __name__ == "__main__":
    unittest.main()
