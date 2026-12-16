import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integrations.claude_code import permission_install


class PermissionInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project café with spaces"
        self.project.mkdir()
        self.target = self.project / ".claude" / "settings.local.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_project_install_creates_verified_config_and_preserves_settings(self):
        self.target.parent.mkdir()
        original = {"permissions": {"defaultMode": "default"}, "custom": {"keep": True},
                    "hooks": {"UserPromptSubmit": [{"matcher": "", "hooks": [
                        {"type": "command", "command": "user-hook", "timeout": 2}]}]}}
        self.target.write_text(json.dumps(original), encoding="utf-8")
        result = permission_install.install_project(self.project)
        self.assertTrue(result["verified"])
        self.assertTrue(self.target.is_file())
        installed = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(installed["permissions"], original["permissions"])
        self.assertEqual(installed["custom"], original["custom"])
        self.assertEqual(installed["hooks"]["UserPromptSubmit"], original["hooks"]["UserPromptSubmit"])
        group = installed["hooks"]["PermissionRequest"][0]
        self.assertEqual(group["matcher"], "Bash")
        command = group["hooks"][0]["command"]
        self.assertIn(str(Path(__import__("sys").executable).resolve()), command)
        self.assertIn(str(permission_install.ADAPTER.resolve()), command)
        self.assertIn(str(self.project.resolve()), command)
        self.assertFalse((Path.home() / ".claude" / "settings.json").resolve() == self.target.resolve())

    def test_install_is_idempotent_and_uninstall_removes_only_owned_entries(self):
        first = permission_install.install_project(self.project)
        second = permission_install.install_project(self.project)
        self.assertTrue(first["verified"])
        self.assertFalse(second["added"])
        settings = json.loads(self.target.read_text(encoding="utf-8"))
        settings["hooks"]["PermissionRequest"].append({"matcher": "Bash", "hooks": [
            {"type": "command", "command": "other-hook", "timeout": 5}]})
        self.target.write_text(json.dumps(settings), encoding="utf-8")
        removed = permission_install.uninstall_project(self.project)
        self.assertEqual(removed["removed"], 3)
        saved = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(saved["hooks"]["PermissionRequest"][0]["hooks"][0]["command"], "other-hook")
        self.assertNotIn("SessionEnd", saved["hooks"])
        self.assertNotIn("Interrupt", saved["hooks"])

    def test_installed_claude_version_gate_and_event_support(self):
        with patch.object(permission_install.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "2.1.346 (Claude Code)"
            run.return_value.stderr = ""
            self.assertEqual(permission_install.claude_version("claude"), "2.1.346 (Claude Code)")
        self.assertEqual(permission_install.configured_events("2.1.346"),
                         ("PermissionRequest", "SessionEnd", "Interrupt"))
        self.assertEqual(permission_install.configured_events("2.1.241"),
                         ("PermissionRequest", "SessionEnd"))


if __name__ == "__main__":
    unittest.main()
