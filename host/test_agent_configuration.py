import io
import json
import os
import sys
import tempfile
import types
import contextlib
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_configuration as config
import bridge
import control


class AgentConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project with spaces"
        self.project.mkdir()
        self.preferences = self.root / "host.json"
        self.pref_patch = patch.object(config, "default_mode_config_path", return_value=self.preferences)
        self.pref_patch.start()

    def tearDown(self):
        self.pref_patch.stop()
        self.temp.cleanup()

    def test_project_paths_are_canonical_existing_absolute_directories(self):
        alias = self.root / "alias"
        try:
            alias.symlink_to(self.project, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks are unavailable on this system")
        self.assertEqual(config.canonical_project_path(str(alias)), self.project.resolve())
        with self.assertRaisesRegex(ValueError, "absolute"):
            config.canonical_project_path("relative/path")
        with self.assertRaisesRegex(ValueError, "folder"):
            config.canonical_project_path(str(self.root / "missing"))
        with self.assertRaisesRegex(ValueError, "folder"):
            config.canonical_project_path(str(self.preferences))

    def test_project_settings_symlinks_cannot_redirect_writes_outside_selected_folder(self):
        outside = self.root / "outside"
        outside.mkdir()
        try:
            (self.project / ".codex").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks are unavailable on this system")
        with self.assertRaisesRegex(ValueError, "outside the selected folder"):
            config.configure_agent("codex", "lifecycle", "project", "install",
                                   str(self.project), interpreter=sys.executable)
        self.assertEqual(list(outside.iterdir()), [])

    def test_codex_project_install_verifies_backs_up_preserves_and_selectively_uninstalls(self):
        target = self.project / ".codex" / "hooks.json"
        target.parent.mkdir()
        existing = {"featureFlags": {"hooks": True}, "hooks": {
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "user-hook"}]}]}}
        target.write_text(json.dumps(existing), encoding="utf-8")
        interpreter = self.root / "virtualenv" / "bin" / "python"
        interpreter.parent.mkdir(parents=True)
        interpreter.symlink_to(sys.executable)
        result = config.configure_agent("codex", "lifecycle", "project", "install",
                                        str(self.project), interpreter=interpreter)
        self.assertEqual(result["status"], "Trust Review Required")
        self.assertTrue(result["verified"])
        self.assertIn("backup", result)
        backup = target.with_suffix(target.suffix + ".tinyphos-backup")
        self.assertEqual(json.loads(backup.read_text()), existing)
        installed = json.loads(target.read_text())
        self.assertEqual(installed["featureFlags"], existing["featureFlags"])
        self.assertEqual(installed["hooks"]["UserPromptSubmit"][0], existing["hooks"]["UserPromptSubmit"][0])
        status = config.configuration_status(interpreter=interpreter)
        self.assertEqual(status["projects"][0]["path"], str(self.project.resolve()))
        with self.assertRaisesRegex(ValueError, "Confirm removal"):
            config.configure_agent("codex", "lifecycle", "project", "uninstall",
                                   str(self.project), interpreter=sys.executable)
        removed = config.configure_agent("codex", "lifecycle", "project", "uninstall",
                                         str(self.project), confirmed=True, interpreter=sys.executable)
        self.assertEqual(removed["status"], "Not Installed")
        final = json.loads(target.read_text())
        self.assertEqual(final["featureFlags"], existing["featureFlags"])
        self.assertEqual(final["hooks"], existing["hooks"])

    def test_claude_lifecycle_uses_native_installer_backup_verification_and_selective_removal(self):
        target = self.project / ".claude" / "settings.local.json"
        target.parent.mkdir()
        original = {"permissions": {"allow": ["Read"]}, "hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": "user-hook"}]}]}}
        target.write_text(json.dumps(original), encoding="utf-8")
        with patch.object(config, "_claude_events_for_install",
                          return_value=("2.1.400", ("SessionStart", "Stop"))):
            result = config.configure_agent("claude_code", "lifecycle", "project", "install",
                                            str(self.project), interpreter=sys.executable)
        self.assertEqual(result["status"], "Trust Review Required")
        self.assertTrue(result["verified"])
        self.assertTrue(Path(result["backup"]).is_file())
        current = json.loads(target.read_text())
        self.assertEqual(current["permissions"], original["permissions"])
        self.assertTrue(any("user-hook" in item.get("command", "")
                            for item in current["hooks"]["Stop"][0]["hooks"]))
        removed = config.configure_agent("claude_code", "lifecycle", "project", "uninstall",
                                         str(self.project), confirmed=True,
                                         interpreter=sys.executable)
        self.assertEqual(removed["status"], "Not Installed")
        final = json.loads(target.read_text())
        self.assertEqual(final["permissions"], original["permissions"])
        self.assertEqual(final["hooks"]["Stop"][0]["hooks"][0]["command"], "user-hook")

    def test_claude_approval_install_uses_supported_events_and_is_still_separate(self):
        manager = bridge.permission_approval
        with patch.object(config.claude_permission, "claude_version", return_value="2.1.400"), \
             patch.object(manager, "set_enabled", wraps=manager.set_enabled) as set_enabled:
            result = config.configure_agent("claude_code", "approval", "project", "install",
                                            str(self.project), interpreter=sys.executable)
        self.assertTrue(result["verified"])
        self.assertEqual(result["status"], "Trust Review Required")
        configured = config.configuration_status(preference_path=self.preferences)
        row = next(item for item in configured["projects"] if item["path"] == str(self.project.resolve()))
        self.assertTrue(row["integrations"]["claude_code"]["approval"]["runtime_registered"])
        settings = json.loads((self.project / ".claude" / "settings.local.json").read_text())
        self.assertIn("PermissionRequest", settings["hooks"])
        set_enabled.assert_not_called()

    def test_approval_install_is_project_only_and_does_not_enable_runtime_approval(self):
        with self.assertRaisesRegex(ValueError, "project"):
            config.configure_agent("codex", "approval", "global", "install", confirmed=True)
        with self.assertRaisesRegex(ValueError, "project"):
            config.configure_agent("claude_code", "approval", "global", "install", confirmed=True)
        manager = bridge.permission_approval
        with patch.object(manager, "set_enabled", wraps=manager.set_enabled) as set_enabled:
            result = config.configure_agent("codex", "approval", "project", "install",
                                            str(self.project), interpreter=sys.executable)
        self.assertEqual(result["status"], "Trust Review Required")
        self.assertTrue(result["verified"])
        configured = config.configuration_status(preference_path=self.preferences)
        row = next(item for item in configured["projects"] if item["path"] == str(self.project.resolve()))
        self.assertTrue(row["integrations"]["codex"]["approval"]["runtime_registered"])
        set_enabled.assert_not_called()

    def test_global_changes_and_all_uninstalls_require_explicit_confirmation(self):
        for operation, scope in (("install", "global"), ("uninstall", "global"),
                                 ("uninstall", "project")):
            project = str(self.project) if scope == "project" else None
            with self.subTest(operation=operation, scope=scope):
                with self.assertRaisesRegex(ValueError, "Confirm"):
                    config.configure_agent("codex", "lifecycle", scope, operation, project)

    def test_verify_reports_uninstalled_without_claiming_readiness(self):
        result = config.configure_agent("codex", "lifecycle", "project", "verify",
                                        str(self.project), interpreter=sys.executable)
        self.assertEqual(result["status"], "Not Installed")
        self.assertFalse(result["verified"])
        self.assertIn("No tinyPhos hooks", result["message"])

    def test_setup_control_actions_use_the_same_configuration_service(self):
        expected = {"status": "Trust Review Required", "verified": True}
        with patch.object(control, "ensure_venv", return_value=Path(sys.executable)), \
             patch.object(config, "configure_agent", return_value=expected) as configure, \
             patch.object(sys, "argv", ["control.py", "install-codex-project", str(self.project), "--yes"]), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(control.main(), 0)
        configure.assert_called_once_with("codex", "lifecycle", "project", "install",
                                          str(self.project), confirmed=True,
                                          interpreter=Path(sys.executable))

    def test_codex_global_install_requires_confirmation_and_verifies_user_scope(self):
        codex_home = self.root / "codex home"
        codex_home.mkdir()
        target = codex_home / "hooks.json"
        original = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "user-stop"}]}]}}
        target.write_text(json.dumps(original), encoding="utf-8")
        with patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
            result = config.configure_agent("codex", "lifecycle", "global", "install",
                                            confirmed=True, interpreter=sys.executable)
            self.assertTrue(result["verified"])
            self.assertEqual(result["status"], "Trust Review Required")
            self.assertEqual(json.loads(target.with_suffix(".json.tinyphos-backup").read_text()), original)
            with self.assertRaisesRegex(ValueError, "Confirm removal"):
                config.configure_agent("codex", "lifecycle", "global", "uninstall",
                                       interpreter=sys.executable)
            config.configure_agent("codex", "lifecycle", "global", "uninstall",
                                   confirmed=True, interpreter=sys.executable)
        final = json.loads(target.read_text())
        self.assertEqual(final["hooks"], original["hooks"])

    def test_native_folder_picker_uses_mac_dialog_and_windows_tk_without_shell(self):
        with patch.object(config.subprocess, "run", return_value=types.SimpleNamespace(
                returncode=0, stdout=str(self.project) + "\n", stderr="")) as run:
            self.assertEqual(config.choose_project_directory(platform="darwin"), str(self.project.resolve()))
            self.assertEqual(run.call_args.args[0][0], "osascript")
            self.assertNotIn("shell", run.call_args.kwargs)
        class FakeRoot:
            def withdraw(self): pass
            def attributes(self, *_): pass
            def destroy(self): pass
        tkinter = types.ModuleType("tkinter")
        tkinter.Tk = FakeRoot
        tkinter.filedialog = types.SimpleNamespace(askdirectory=lambda **_: str(self.project))
        with patch.dict(sys.modules, {"tkinter": tkinter, "tkinter.filedialog": tkinter.filedialog}), \
             patch.dict(config.os.environ, {}, clear=True):
            self.assertEqual(config.choose_project_directory(platform="win32"), str(self.project.resolve()))
        def find_picker(name):
            return "/usr/bin/zenity" if name == "zenity" else None
        with patch.object(config.shutil, "which", side_effect=find_picker), \
             patch.object(config.subprocess, "run", return_value=types.SimpleNamespace(
                 returncode=0, stdout=str(self.project) + "\n", stderr="")) as run:
            self.assertEqual(config.choose_project_directory(platform="linux", environ={"DISPLAY": ":0"}),
                             str(self.project.resolve()))
            self.assertEqual(run.call_args.args[0][:2], ["/usr/bin/zenity", "--file-selection"])

    def test_local_picker_does_not_accept_browser_paths_or_run_shell_commands(self):
        with patch.object(config.shutil, "which", return_value=None), \
             patch.dict(config.os.environ, {}, clear=True):
            self.assertIsNone(config.choose_project_directory(platform="linux", environ={}))


class AgentConfigurationRestSecurityTests(unittest.TestCase):
    def _handler(self, method, path, body=None, token=None, origin=None):
        handler = bridge.Handler.__new__(bridge.Handler)
        handler.path = path
        handler.command = method
        handler.headers = {"Host": "127.0.0.1:8765", "Content-Type": "application/json",
                           "Content-Length": str(len(json.dumps(body or {})))}
        if token is not None:
            handler.headers["X-TinyPhos-Token"] = token
        if origin is not None:
            handler.headers["Origin"] = origin
        handler.rfile = io.BytesIO(json.dumps(body or {}).encode())
        handler.wfile = io.BytesIO()
        handler._json = lambda code, payload: setattr(handler, "result", (code, payload))
        return handler

    def test_configuration_read_requires_token_and_rejects_foreign_origin(self):
        handler = self._handler("GET", "/api/v1/agent-configuration")
        handler.do_GET()
        self.assertEqual(handler.result[0], 403)
        handler = self._handler("GET", "/api/v1/agent-configuration", token=bridge.bridge.token,
                                origin="http://attacker.example")
        handler.do_GET()
        self.assertEqual(handler.result[0], 403)

    def test_mutations_require_token_csrf_guard_confirmation_and_canonical_path(self):
        body = {"provider": "codex", "feature": "lifecycle", "scope": "global", "operation": "install"}
        handler = self._handler("POST", "/api/v1/agent-configuration", body=body)
        handler.do_POST()
        self.assertEqual(handler.result[0], 403)
        handler = self._handler("POST", "/api/v1/agent-configuration", body=body,
                                token=bridge.bridge.token, origin="http://attacker.example")
        handler.do_POST()
        self.assertEqual(handler.result[0], 403)
        handler = self._handler("POST", "/api/v1/agent-configuration", body=body,
                                token=bridge.bridge.token, origin="http://127.0.0.1:8765")
        handler.do_POST()
        self.assertEqual(handler.result[0], 409)
        path_body = {"provider": "codex", "feature": "lifecycle", "scope": "project",
                     "operation": "install", "project": "relative/project"}
        handler = self._handler("POST", "/api/v1/agent-configuration", body=path_body,
                                token=bridge.bridge.token)
        handler.do_POST()
        self.assertEqual(handler.result[0], 400)

    def test_picker_has_no_browser_supplied_path_and_unknown_routes_stay_closed(self):
        handler = self._handler("POST", "/api/v1/agent-configuration/project-picker",
                                body={"path": "/"}, token=bridge.bridge.token)
        handler.do_POST()
        self.assertEqual(handler.result[0], 400)
        with patch.object(bridge, "choose_project_directory", return_value="/tmp/selected-project"):
            handler = self._handler("POST", "/api/v1/agent-configuration/project-picker",
                                    token=bridge.bridge.token)
            handler.do_POST()
        self.assertEqual(handler.result, (200, {"selected": True, "project": "/tmp/selected-project"}))


if __name__ == "__main__":
    unittest.main()
