import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integrations.codex import permission_adapter as adapter
from integrations.codex import permission_install as installer
from integrations.claude_code.permission_classifier import PRESENTATION_LABELS


class CodexPermissionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="codex approval café ")
        self.root = Path(self.temp.name).resolve()

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, **overrides):
        project = self.root / "sample"
        project.mkdir(exist_ok=True)
        payload = {"hook_event_name": "PermissionRequest", "session_id": "codex-session-1",
                   "turn_id": "turn-1", "cwd": str(project), "tool_name": "Bash",
                   "tool_input": {"command": "mkdir -p tests"}, "permission_mode": "on-request",
                   "prompt": "private", "transcript_path": "/private/transcript"}
        payload.update(overrides)
        return payload

    def test_native_payload_normalizes_exact_safe_request_without_private_content(self):
        request = adapter.normalize_request(self.fixture(), self.root / "sample")
        self.assertEqual(request["source"], "codex")
        self.assertEqual(request["agent"], "CODEX")
        self.assertEqual(request["operation"], "mkdir -p tests")
        self.assertFalse(request["review_only"])
        self.assertNotIn("prompt", request)
        self.assertNotIn("tool_input", request)
        self.assertNotIn("transcript_path", request)
        self.assertRegex(request["session_id"], r"^cx-[0-9a-f]{20}$")
        self.assertRegex(request["lifecycle_session_id"], r"^cx-[0-9a-f]{24}$")

    def test_unsupported_ambiguous_sensitive_and_truncated_requests_are_review_only(self):
        for tool_input in ({"command": "mkdir -p tests && cat secret"},
                           {"command": "mkdir -p tests", "extra": "secret"},
                           {"command": "mkdir -p " + "a" * 100}):
            request = adapter.normalize_request(self.fixture(tool_input=tool_input), self.root / "sample")
            self.assertTrue(request["review_only"])
            self.assertIn(request["presentation_category"], PRESENTATION_LABELS)
            self.assertEqual(request["operation"], "Review required")
        self.assertIsNone(adapter.normalize_request(self.fixture(hook_event_name="Unknown"), self.root))
        self.assertIsNone(adapter.normalize_request(self.fixture(session_id=""), self.root))

    def test_codex_native_response_is_allow_deny_or_abstain(self):
        self.assertEqual(json.loads(adapter.decision_output({"decision": "ALLOW_ONCE"}))[
            "hookSpecificOutput"]["decision"]["behavior"], "allow")
        self.assertEqual(json.loads(adapter.decision_output({"decision": "DENY"}))[
            "hookSpecificOutput"]["decision"]["behavior"], "deny")
        self.assertEqual(adapter.decision_output({"decision": None}), "")
        self.assertEqual(adapter.decision_output({"outcome": "TIMED_OUT"}), "")

    def test_cancel_only_accepts_native_interrupt_and_session_end(self):
        for name in ("Interrupt", "SessionEnd"):
            cancel = adapter.normalize_cancel({"hook_event_name": name, "session_id": "s"}, self.root)
            self.assertEqual(cancel["event"], name)
            self.assertTrue(cancel["session_id"].startswith("cx-"))
        self.assertIsNone(adapter.normalize_cancel({"hook_event_name": "Stop", "session_id": "s"}, self.root))

    def test_installation_preserves_codex_settings_and_requires_manual_hook_trust(self):
        from preferences import update_preferences
        pref = self.root / "host.json"
        update_preferences(pref, claude_permission_projects=["/claude/project"],
                           claude_interactive_approval_enabled=True)
        target = self.root / ".codex" / "hooks.json"
        target.parent.mkdir()
        target.write_text(json.dumps({"other": "preserve", "hooks": {"Stop": [
            {"hooks": [{"type": "command", "command": "user-hook"}]}]}}), encoding="utf-8")
        global_home = self.root / "global-codex-home"
        with patch("lifecycle.default_mode_config_path", return_value=pref), \
             patch.dict("os.environ", {"CODEX_HOME": str(global_home)}):
            self.assertEqual(installer.main(["install", "--project", str(self.root)]), 0)
        self.assertEqual(installer.verify_file(target, self.root), (True, 3))
        config = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(config["other"], "preserve")
        self.assertIn("user-hook", json.dumps(config))
        self.assertFalse((global_home / "hooks.json").exists())
        prefs = json.loads(pref.read_text(encoding="utf-8"))
        self.assertEqual(prefs["claude_permission_projects"], ["/claude/project"])
        self.assertTrue(prefs["claude_interactive_approval_enabled"])
        self.assertEqual(prefs["codex_permission_projects"], [str(self.root)])
        with patch("lifecycle.default_mode_config_path", return_value=pref):
            self.assertEqual(installer.main(["uninstall", "--project", str(self.root)]), 0)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["other"], "preserve")
        self.assertNotIn(str(installer.ADAPTER), target.read_text(encoding="utf-8"))
        self.assertNotIn("trust", json.dumps(config).lower())
