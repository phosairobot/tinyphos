import contextlib
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from host.control import (
    DIAGNOSTIC_SCHEMA, HOST_DIR, HOST_VERSION, bridge_health, ensure_venv, health_identifies_bridge,
    health_matches_current_bridge, start_bridge, stop_bridge,
)
from host.integrations.claude_code import install_hooks
from host.serial_ports import choose_port
from host.lifecycle import default_mode_config_path
from host import control

SETUP_PATH = HOST_DIR.parent / "setup.py"
SPEC = importlib.util.spec_from_file_location("tinyphos_setup", SETUP_PATH)
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class StandaloneSetupTests(unittest.TestCase):
    def test_real_bridge_health_endpoint_matches_controller_version_and_schema(self):
        import sys

        host_path = str(HOST_DIR)
        added_path = host_path not in sys.path
        if added_path:
            sys.path.insert(0, host_path)
        try:
            import bridge
            server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        finally:
            if added_path:
                sys.path.remove(host_path)
        server.daemon_threads = True
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/health", timeout=2) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["pid"], os.getpid())
            self.assertTrue(health_matches_current_bridge(payload), payload)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)

    def test_mode_preference_uses_native_config_directory_per_platform(self):
        self.assertEqual(default_mode_config_path("darwin", {}, "/Users/test"),
                         Path("/Users/test/Library/Application Support/tinyPhos/host.json"))
        self.assertEqual(default_mode_config_path("windows", {"APPDATA": "C:/Users/test/AppData/Roaming"}, "C:/Users/test"),
                         Path("C:/Users/test/AppData/Roaming/tinyPhos/host.json"))
        self.assertEqual(default_mode_config_path("linux", {"XDG_CONFIG_HOME": "/home/test/.config"}, "/home/test"),
                         Path("/home/test/.config/tinyphos/host.json"))

    def test_setup_paths_are_anchored_to_script_not_current_directory(self):
        self.assertEqual(setup.ROOT, SETUP_PATH.parent.resolve())
        self.assertEqual(setup.CONTROL, setup.ROOT / "host" / "control.py")

    def test_setup_runs_normal_host_actions_with_the_venv_interpreter(self):
        with patch.object(setup.Path, "is_file", return_value=True):
            with patch.object(setup.subprocess, "call", return_value=0) as call:
                self.assertEqual(setup.run_control("start"), 0)
        self.assertEqual(call.call_args.args[0][0], str(setup.VENV_PYTHON))

    def test_setup_bootstraps_venv_before_starting_when_missing(self):
        with patch.object(setup.Path, "is_file", side_effect=[False, True]):
            with patch.object(setup.subprocess, "call", side_effect=[0, 0]) as call:
                self.assertEqual(setup.run_control("start"), 0)
        self.assertEqual(call.call_args_list[0].args[0][2], "install-env")
        self.assertEqual(call.call_args_list[1].args[0][0], str(setup.VENV_PYTHON))

    def test_native_picker_fallback_accepts_paths_with_spaces_and_empty_cancels(self):
        with tempfile.TemporaryDirectory(prefix="folder with spaces ") as temp:
            with patch.object(setup.sys, "platform", "linux"), patch("builtins.input", return_value=temp):
                self.assertEqual(setup.choose_project_directory(), Path(temp).resolve())
            with patch.object(setup.sys, "platform", "linux"), patch("builtins.input", return_value=""):
                self.assertIsNone(setup.choose_project_directory())

    def test_windows_folder_picker_uses_optional_tkinter_and_handles_spaces(self):
        import types
        selected = {"value": ""}
        class FakeRoot:
            def withdraw(self): pass
            def attributes(self, *_): pass
            def destroy(self): pass
        tkinter = types.ModuleType("tkinter")
        tkinter.Tk = FakeRoot
        filedialog = types.ModuleType("tkinter.filedialog")
        filedialog.askdirectory = lambda **_: selected["value"]
        with tempfile.TemporaryDirectory(prefix="Windows Claude project ") as temp:
            selected["value"] = temp
            with patch.object(setup.sys, "platform", "win32"), patch.dict("sys.modules", {
                "tkinter": tkinter, "tkinter.filedialog": filedialog
            }):
                self.assertEqual(setup.choose_project_directory(), Path(temp).resolve())

    def test_port_selection_is_platform_independent_and_ambiguous_is_explicit(self):
        ports = [
            {"device": "COM7", "description": "USB Serial", "hwid": "USB VID:PID=1234:5678",
             "vid": 0x1234, "pid": 0x5678},
            {"device": "COM8", "description": "Bluetooth", "hwid": "BTHENUM", "vid": None, "pid": None},
        ]
        self.assertEqual(choose_port(ports), "COM7")
        with self.assertRaisesRegex(RuntimeError, "select the Wio"):
            choose_port(ports + [{"device": "COM9", "description": "USB Serial", "hwid": "",
                                  "vid": 3, "pid": 4}])
        self.assertEqual(choose_port(ports, "COM8"), "COM8")

    def test_windows_hook_command_is_parsed_without_losing_quoted_spaces(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / "settings.json"
            settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{
                "type": "command",
                "command": '"C:\\Program Files\\tinyPhos\\python.exe" '
                           '"C:\\Users\\test\\Claude Project\\hook_adapter.py"'
            }]}]}}), encoding="utf-8")
            with patch.object(setup.os, "name", "nt"):
                found, paths = setup.inspect_hook_config(settings)
            self.assertTrue(found)
            self.assertEqual(paths, [(r"C:\Program Files\tinyPhos\python.exe",
                                      r"C:\Users\test\Claude Project\hook_adapter.py")])

    def test_project_install_accepts_spaces_and_passes_path_as_single_argument(self):
        with tempfile.TemporaryDirectory(prefix="Claude project with spaces ") as temp:
            path = Path(temp)
            with patch.object(setup, "choose_project_directory", return_value=path) as choose:
                with patch.object(setup, "confirm", return_value=True):
                    with patch.object(setup, "run_control", return_value=0) as run:
                        self.assertEqual(setup.install_project(), 0)
            run.assert_called_once_with("install-claude-project", path.resolve(), "--yes")

    def test_codex_project_menu_passes_selected_resolved_path_to_installer(self):
        with tempfile.TemporaryDirectory(prefix="Codex project with spaces ") as temp:
            path = Path(temp)
            with patch("builtins.input", return_value="1"):
                with patch.object(setup, "choose_project_directory", return_value=path):
                    with patch.object(setup, "confirm", return_value=True):
                        with patch.object(setup, "run_control", return_value=0) as run:
                            self.assertEqual(setup.codex_menu(), 0)
                run.assert_called_once_with("install-codex-project", path.resolve(), "--yes")

    def test_project_install_cancel_does_not_call_installer(self):
        with tempfile.TemporaryDirectory(prefix="Claude project ") as temp:
            with patch.object(setup, "choose_project_directory", return_value=Path(temp)):
                with patch.object(setup, "confirm", return_value=False):
                    with patch.object(setup, "run_control") as run:
                        self.assertEqual(setup.install_project(), 0)
            run.assert_not_called()

    def test_cli_project_path_with_spaces_remains_one_argument(self):
        with tempfile.TemporaryDirectory(prefix="Claude CLI path with spaces ") as temp:
            with patch.object(setup, "confirm", side_effect=AssertionError("non-interactive --yes should bypass prompt")):
                with patch.object(setup, "run_control", return_value=0) as run:
                    result = setup.main(["--action", "install-project-hooks", "--project", temp, "--yes"])
            self.assertEqual(result, 0)
            run.assert_called_once_with("install-claude-project", Path(temp).resolve(), "--yes")

    def test_project_hook_scan_does_not_read_non_hook_settings_as_install(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / ".claude" / "settings.local.json"
            settings.parent.mkdir()
            settings.write_text(json.dumps({"permissions": {"allow": ["Read"]}}), encoding="utf-8")
            self.assertFalse(setup._settings_have_tinyphos(settings))
            settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
                {"type": "command", "command": "'/python with spaces' '/tinyPhos/host/integrations/claude_code/hook_adapter.py'"}]}]}}),
                encoding="utf-8")
            self.assertTrue(setup._settings_have_tinyphos(settings))

    def test_uninstall_cli_does_not_require_claude_executable(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / ".claude" / "settings.json"
            target.parent.mkdir()
            install_hooks.install_into(target, ("Stop",))
            output = io.StringIO()
            with patch.object(install_hooks.Path, "home", return_value=Path(temp)):
                with patch.object(install_hooks, "claude_version", side_effect=AssertionError("must not query Claude")):
                    with patch("builtins.input", return_value="REMOVE GLOBAL"):
                        with contextlib.redirect_stdout(output):
                            result = install_hooks.main(["uninstall", "--scope", "global"])
            self.assertEqual(result, 0)
            self.assertNotIn("Stop", json.loads(target.read_text(encoding="utf-8")).get("hooks", {}))


class BridgeProcessOwnershipTests(unittest.TestCase):
    def test_windows_process_liveness_uses_query_api_not_os_kill_signal_zero(self):
        import ctypes
        class ApiCall:
            def __init__(self, callback): self.callback = callback
            def __call__(self, *args): return self.callback(*args)
        class Kernel:
            OpenProcess = ApiCall(lambda *_: 77)
            GetExitCodeProcess = ApiCall(lambda _handle, out: (setattr(out._obj, "value", 259) or 1))
            CloseHandle = ApiCall(lambda *_: 1)
        with patch.object(control.os, "name", "nt"):
            with patch.object(ctypes, "WinDLL", return_value=Kernel(), create=True):
                self.assertTrue(control.process_exists(77))

    def test_bridge_ownership_requires_matching_local_health_identity(self):
        self.assertTrue(health_identifies_bridge({"ok": True, "service": "tinyPhos", "pid": 42}, 42))
        self.assertFalse(health_identifies_bridge({"ok": True, "service": "other", "pid": 42}, 42))
        self.assertFalse(health_identifies_bridge({"ok": True, "service": "tinyPhos", "pid": 43}, 42))

    def test_runtime_health_rejects_stale_bridge_and_requires_path_and_schema(self):
        current = {"ok": True, "service": "tinyPhos", "pid": 42,
                   "host_version": HOST_VERSION, "bridge_path": str(HOST_DIR / "bridge.py"),
                   "diagnostic_schema": DIAGNOSTIC_SCHEMA}
        self.assertTrue(health_matches_current_bridge(current))
        stale = dict(current, host_version="0.10.0-multi-agent", diagnostic_schema=None)
        self.assertFalse(health_matches_current_bridge(stale))
        self.assertFalse(health_matches_current_bridge(dict(current, diagnostic_schema=1)))

    def test_start_replaces_owned_outdated_bridge_before_dashboard(self):
        with tempfile.TemporaryDirectory() as temp:
            pid_file = Path(temp) / ".bridge.pid"
            pid_file.write_text("4210", encoding="utf-8")
            stale = {"ok": True, "service": "tinyPhos", "pid": 4210,
                     "host_version": HOST_VERSION, "bridge_path": str(HOST_DIR / "bridge.py"),
                     "diagnostic_schema": 1}
            new_proc = SimpleNamespace(pid=4213)
            with patch("host.control.PID_FILE", pid_file):
                with patch("host.control.CONTROL_LOCK", Path(temp) / "control.lock"):
                    with patch("host.control.ensure_venv", return_value=Path("/venv/bin/python")):
                        with patch("host.control.bridge_health", return_value=stale):
                            with patch("host.control.owned_bridge_pid", return_value=4210):
                                with patch("host.control.process_exists", side_effect=[True, False]):
                                    with patch("host.control.os.kill") as kill:
                                      with patch("host.control.subprocess.run") as run:
                                        with patch("host.control.subprocess.Popen", return_value=new_proc) as popen:
                                          with patch("host.control.wait_for_http", return_value=True):
                                            with patch("host.control.webbrowser.open"):
                                              self.assertEqual(start_bridge(open_browser=False), 0)
            if os.name == "nt":
                run.assert_called_once()
                kill.assert_not_called()
            else:
                kill.assert_called_once()
            popen.assert_called_once()

    def test_start_reuses_owned_instance_and_does_not_spawn_duplicate(self):
        with tempfile.TemporaryDirectory() as temp:
            pid_file = Path(temp) / ".bridge.pid"
            pid_file.write_text("4210", encoding="utf-8")
            with patch("host.control.PID_FILE", pid_file):
                with patch("host.control.CONTROL_LOCK", Path(temp) / "control.lock"):
                    with patch("host.control.ensure_venv", return_value=Path("/venv/bin/python")):
                        with patch("host.control.process_exists", return_value=True):
                          with patch("host.control.os.kill"):
                            with patch("host.control.owned_bridge_pid", return_value=4210):
                                with patch("host.control.bridge_health", return_value={
                                    "ok": True, "service": "tinyPhos", "pid": 4210,
                                    "host_version": HOST_VERSION,
                                    "bridge_path": str(HOST_DIR / "bridge.py"),
                                    "diagnostic_schema": DIAGNOSTIC_SCHEMA,
                                }):
                                    with patch("host.control.wait_for_http", return_value=True):
                                        with patch("host.control.subprocess.Popen") as popen:
                                            with patch("host.control.webbrowser.open") as browser:
                                                self.assertEqual(start_bridge(open_browser=True), 0)
            popen.assert_not_called()
            browser.assert_called_once_with("http://127.0.0.1:8765")

    def test_stop_never_signals_an_unrelated_python_process(self):
        with tempfile.TemporaryDirectory() as temp:
            pid_file = Path(temp) / ".bridge.pid"
            pid_file.write_text("4211", encoding="utf-8")
            unrelated = {"ok": True, "service": "another-local-service", "pid": 4211}
            with patch("host.control.PID_FILE", pid_file):
                with patch("host.control.CONTROL_LOCK", Path(temp) / "control.lock"):
                    with patch("host.control.bridge_health", return_value=unrelated):
                        with patch("host.control.process_exists", return_value=True):
                            with patch("host.control.os.kill") as kill:
                                self.assertFalse(stop_bridge())
            kill.assert_not_called()

    def test_start_waits_for_local_health_before_opening_browser(self):
        with tempfile.TemporaryDirectory() as temp:
            pid_file = Path(temp) / ".bridge.pid"
            log_file = Path(temp) / "bridge.log"
            fake_proc = SimpleNamespace(pid=4212)
            with patch("host.control.PID_FILE", pid_file):
                with patch("host.control.CONTROL_LOCK", Path(temp) / "control.lock"):
                    with patch("host.control.LOG_FILE", log_file):
                        with patch("host.control.ensure_venv", return_value=Path("/venv/bin/python")):
                            with patch("host.control.subprocess.Popen", return_value=fake_proc) as popen:
                                with patch("host.control.wait_for_http", return_value=True) as ready:
                                    with patch("host.control.webbrowser.open") as browser:
                                        self.assertEqual(start_bridge(open_browser=True), 0)
            ready.assert_called_once()
            browser.assert_called_once_with("http://127.0.0.1:8765")
            self.assertEqual(pid_file.read_text(encoding="utf-8"), "4212")
            arguments = popen.call_args.args[0]
            self.assertEqual(arguments[1], str(HOST_DIR / "bridge.py"))

    def test_environment_update_uses_only_the_project_venv_and_pinned_requirements(self):
        with tempfile.TemporaryDirectory() as temp:
            python = Path(temp) / "python"
            python.touch()
            completed = SimpleNamespace(returncode=0)
            with patch("host.control.python_in_venv", return_value=python):
                with patch("host.control.subprocess.run", return_value=completed):
                    with patch("host.control.subprocess.check_call") as install:
                        self.assertEqual(ensure_venv(update=True), python)
            command = install.call_args.args[0]
            self.assertEqual(command[:4], [str(python), "-m", "pip", "install"])
            self.assertEqual(command[4], "--upgrade")
            self.assertEqual(Path(command[-1]), HOST_DIR / "requirements.txt")

    def test_http_health_response_is_parsed_for_service_identity(self):
        response = SimpleNamespace(status=200, read=lambda: b'{"ok":true,"service":"tinyPhos","pid":88}')
        with patch("host.control.urllib.request.urlopen", return_value=contextlib.nullcontext(response)):
            self.assertEqual(bridge_health(), {"ok": True, "service": "tinyPhos", "pid": 88})

    def test_vscode_tasks_use_standalone_control_entrypoints(self):
        task_file = HOST_DIR.parent / ".vscode" / "tasks.json"
        tasks = json.loads(task_file.read_text(encoding="utf-8"))["tasks"]
        by_label = {task["label"]: task for task in tasks}
        self.assertIn("tinyPhos — Uninstall Claude Hooks (Global)", by_label)
        self.assertEqual(by_label["tinyPhos — Start Control Center"]["args"], ["${workspaceFolder}/start.py"])
        self.assertEqual(by_label["tinyPhos — Stop Control Center"]["args"], ["${workspaceFolder}/stop.py"])
        self.assertEqual(by_label["tinyPhos — Open Dashboard"]["args"][-1], "open")
        for task in tasks:
            self.assertEqual(task["windows"]["command"], "py")
            self.assertEqual(task["windows"]["args"][:1], ["-3"])


if __name__ == "__main__":
    unittest.main()
