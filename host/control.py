#!/usr/bin/env python3
"""Shared standalone and VS Code host/firmware task entry point."""
import os
import json
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from pathlib import Path
try:
    from .process_lock import exclusive_file_lock
    from .host_version import DIAGNOSTIC_SCHEMA, HOST_VERSION
except ImportError:  # control.py is also invoked directly by the CLI and VS Code
    from process_lock import exclusive_file_lock
    from host_version import DIAGNOSTIC_SCHEMA, HOST_VERSION

HOST_DIR = Path(__file__).resolve().parent
ROOT = HOST_DIR.parent
PID_FILE = HOST_DIR / ".bridge.pid"
CONTROL_LOCK = HOST_DIR / ".control.lock"
LOG_FILE = HOST_DIR / "bridge.log"
VENV = HOST_DIR / ".venv"
CORE = ROOT / ".pio-core"


def python_in_venv():
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_venv(update=False):
    if sys.version_info < (3, 9):
        raise RuntimeError("Python 3.9 or newer is required to prepare the tinyPhos host.")
    py = python_in_venv()
    if not py.exists():
        print("Creating project-local Python environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV)
    compatible = subprocess.run([str(py), "-c", "import sys; raise SystemExit(sys.version_info < (3, 9))"],
                                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if compatible.returncode:
        raise RuntimeError("The host virtual environment needs Python 3.9 or newer; recreate host/.venv with a compatible Python.")
    check = subprocess.run([str(py), "-c", "import serial"], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if update or check.returncode:
        print("Installing host requirements into host/.venv…", flush=True)
        command = [str(py), "-m", "pip", "install"]
        if update:
            command.append("--upgrade")
        command.extend(["-r", str(HOST_DIR / "requirements.txt")])
        subprocess.check_call(command, cwd=ROOT)
    check = subprocess.run([str(py), "-c", "import serial"], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode:
        raise RuntimeError("Host dependencies are still unavailable in host/.venv")
    return py


def pio_env():
    env = os.environ.copy()
    env["PLATFORMIO_CORE_DIR"] = str(CORE)
    # Reuse the already-installed PlatformIO toolchains without writing to the
    # user's global core. Its lock/state files live in this project-local core.
    for name in (() if os.name == "nt" else ("platforms", "packages")):
        link = CORE / name
        source = Path.home() / ".platformio" / name
        if not link.exists() and source.exists():
            CORE.mkdir(parents=True, exist_ok=True)
            try: link.symlink_to(source, target_is_directory=True)
            except OSError: pass
    return env


def bridge_health(timeout=0.25):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=timeout) as response:
            if response.status != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
            return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def health_identifies_bridge(payload, pid):
    return (isinstance(payload, dict) and payload.get("ok") is True
            and payload.get("service") == "tinyPhos" and payload.get("pid") == pid)


def health_matches_current_bridge(payload):
    if (not isinstance(payload, dict) or payload.get("ok") is not True
            or payload.get("service") != "tinyPhos" or not isinstance(payload.get("pid"), int)):
        return False
    try:
        reported_path = Path(payload.get("bridge_path", "")).resolve()
    except (OSError, TypeError, ValueError):
        return False
    return (payload.get("host_version") == HOST_VERSION
            and reported_path == (HOST_DIR / "bridge.py").resolve()
            and payload.get("diagnostic_schema") == DIAGNOSTIC_SCHEMA)


def recorded_pid():
    if not PID_FILE.exists():
        return None
    try:
        return int(PID_FILE.read_text().strip())
    except (ValueError, OSError):
        return None


def process_exists(pid):
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel.GetExitCodeProcess.restype = ctypes.c_int
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)
        if not handle:
            return False if ctypes.get_last_error() == 87 else None
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return None


def _stop_bridge_locked():
    pid = recorded_pid()
    if pid is None:
        if PID_FILE.exists():
            PID_FILE.unlink(missing_ok=True)
        print("tinyPhos Control Center is not running."); return True
    try:
        if not health_identifies_bridge(bridge_health(), pid):
            if process_exists(pid) is False:
                PID_FILE.unlink(missing_ok=True)
                print("Saved tinyPhos bridge PID is no longer running.")
                return True
            print("Bridge identity could not be verified through localhost health; process left untouched.")
            return False
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            os.kill(pid, signal.SIGTERM)
            for _ in range(30):
                if not process_exists(pid): break
                time.sleep(.1)
            else: os.kill(pid, signal.SIGKILL)
    except ProcessLookupError: pass
    except OSError as exc:
        print(f"Could not stop the verified tinyPhos bridge: {exc}")
        return False
    PID_FILE.unlink(missing_ok=True)
    print("tinyPhos Control Center stopped."); return True


def stop_bridge():
    with exclusive_file_lock(CONTROL_LOCK):
        return _stop_bridge_locked()


def owned_bridge_pid():
    pid=recorded_pid()
    return pid if pid is not None and health_identifies_bridge(bridge_health(),pid) else None


def http_ready(timeout=0.25):
    payload=bridge_health(timeout)
    return health_matches_current_bridge(payload)


def wait_for_http(timeout_seconds=6.0):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if health_matches_current_bridge(bridge_health()):
            return True
        time.sleep(0.1)
    return False


def open_dashboard():
    if not http_ready():
        print("tinyPhos Control Center is not responding at http://127.0.0.1:8765")
        return 1
    webbrowser.open("http://127.0.0.1:8765")
    print("Opened http://127.0.0.1:8765")
    return 0


def _start_bridge_locked(open_browser=True):
    py = ensure_venv()
    if PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text().strip())
            alive = process_exists(pid)
            if alive is False:
                raise ProcessLookupError
            if alive is None:
                print("Saved bridge PID cannot be checked safely; process left untouched.")
                return 1
            if owned_bridge_pid() == pid:
                health = bridge_health()
                if health_matches_current_bridge(health):
                    if not wait_for_http(1.0):
                        print(f"tinyPhos bridge process {pid} exists but HTTP health is unavailable.")
                        return 1
                    print(f"Control Center ready (PID {pid}).")
                    if open_browser:
                        webbrowser.open("http://127.0.0.1:8765")
                    return 0
                print(f"Restarting outdated tinyPhos bridge process {pid} (runtime or diagnostics schema mismatch).")
                if not _stop_bridge_locked():
                    return 1
            PID_FILE.unlink(missing_ok=True)
        except (ValueError, ProcessLookupError, OSError): PID_FILE.unlink(missing_ok=True)
    env = os.environ.copy(); env["TINYPHOS_OPEN_BROWSER"] = "0"
    with LOG_FILE.open("ab") as log:
        process_options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP |
                            getattr(subprocess, "DETACHED_PROCESS", 0)} if os.name == "nt" else
                           {"start_new_session": True})
        proc = subprocess.Popen([str(py), str(HOST_DIR / "bridge.py")], cwd=ROOT, env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                **process_options)
    PID_FILE.write_text(str(proc.pid))
    if not wait_for_http():
        print("tinyPhos bridge did not pass its localhost HTTP health check; refusing to open the dashboard.")
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1)
        PID_FILE.unlink(missing_ok=True)
        return 1
    print(f"Started tinyPhos Control Center (PID {proc.pid}). Log: {LOG_FILE}")
    if open_browser:
        webbrowser.open("http://127.0.0.1:8765")
    return 0


def start_bridge(open_browser=True):
    with exclusive_file_lock(CONTROL_LOCK):
        return _start_bridge_locked(open_browser)


def run_pio(args):
    pio = os.environ.get("PLATFORMIO_EXECUTABLE")
    if not pio:
        candidates = [Path.home() / ".platformio/penv/bin/pio", Path.home() / ".platformio/penv/Scripts/pio.exe"]
        pio = str(next((p for p in candidates if p.exists()), Path("pio")))
    return subprocess.call([pio, *args], cwd=ROOT, env=pio_env())


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "start": return start_bridge(True)
    if action == "stop": return 0 if stop_bridge() else 1
    if action == "install-env":
        py = ensure_venv(update=True)
        print(f"Host environment ready: {py}")
        return 0
    if action == "open": return open_dashboard()
    if action == "build": return run_pio(["run", "-e", "seeed_wio_terminal"])
    if action == "upload":
        if not stop_bridge(): return 1
        result = run_pio(["run", "-e", "seeed_wio_terminal", "-t", "upload"])
        if result == 0: start_bridge(False)
        return result
    if action == "test":
        was_running = owned_bridge_pid() is not None
        if was_running and not stop_bridge(): return 1
        py = ensure_venv()
        # The direct probe owns the port for its full run. The bridge is stopped
        # above so no competing reader or serial owner can hide CDC behavior.
        result = subprocess.call([str(py), str(HOST_DIR / "usb_probe.py")], cwd=ROOT)
        if was_running: start_bridge(False)
        return result
    if action in ("install-claude-project", "uninstall-claude-project", "install-claude-global",
                  "uninstall-claude-global", "uninstall-claude"):
        operation_args = sys.argv[2:]
        confirmed = "--yes" in operation_args
        project = next((arg for arg in operation_args if arg != "--yes"), "")
        if action in ("install-claude-project", "uninstall-claude-project"):
            if not project.strip():
                print("No project selected; operation canceled.")
                return 0
            project_path = Path(project).expanduser()
            if not project_path.is_absolute() or not project_path.is_dir():
                print("Project path must be an existing absolute directory.", file=sys.stderr)
                return 2
            target = project_path.resolve() / ".claude" / "settings.local.json"
            print(f"Project hook destination: {target}")
            if not confirmed:
                verb = "Install" if action == "install-claude-project" else "Remove"
                try:
                    confirmed = input(f"{verb} tinyPhos hooks in this project? [y/N]: ").strip().lower() in ("y", "yes", "s", "si", "sì")
                except (EOFError, KeyboardInterrupt):
                    confirmed = False
                if not confirmed:
                    print("Canceled; no settings changed.")
                    return 0
            verb = "install" if action == "install-claude-project" else "uninstall"
            args = [verb, "--scope", "project", "--project", str(project_path.resolve())]
        elif action == "install-claude-global": args = ["install", "--scope", "global"]
        elif action == "uninstall-claude-global": args = ["uninstall", "--scope", "global"]
        else: args = ["uninstall", "--scope", "both"]
        py = ensure_venv()
        installer = HOST_DIR / "integrations" / "claude_code" / "install_hooks.py"
        return subprocess.call([str(py), str(installer), *args], cwd=ROOT)
    if action in ("install-claude-permission-project", "uninstall-claude-permission-project",
                  "verify-claude-permission-project"):
        operation_args = sys.argv[2:]
        confirmed = "--yes" in operation_args
        project = next((arg for arg in operation_args if arg != "--yes"), "")
        if not project or not Path(project).expanduser().is_dir():
            print("Project path must be an existing directory.", file=sys.stderr)
            return 2
        project = str(Path(project).expanduser().resolve())
        if not confirmed:
            verb = "Install" if action.startswith("install") else "Remove" if action.startswith("uninstall") else "Verify"
            try:
                confirmed = input(f"{verb} tinyPhos interactive permission hook in {project}? [y/N]: ").strip().lower() in ("y", "yes", "s", "si", "sì")
            except (EOFError, KeyboardInterrupt):
                confirmed = False
        if not confirmed:
            print("Canceled; no settings changed.")
            return 0
        py = ensure_venv()
        installer = HOST_DIR / "integrations" / "claude_code" / "permission_install.py"
        operation = ("install" if action.startswith("install") else
                     "uninstall" if action.startswith("uninstall") else "verify")
        return subprocess.call([str(py), str(installer), operation, "--project", project], cwd=ROOT)
    if action in ("install-codex-project", "uninstall-codex-project", "verify-codex-project",
                  "install-codex-global", "uninstall-codex-global", "verify-codex-global"):
        op, scope = action.split("-", 2)[0], action.rsplit("-", 1)[1]
        op = {"install": "install", "uninstall": "uninstall", "verify": "verify"}[op]
        args = [op, "--scope", scope]
        confirmed = "--yes" in sys.argv[2:]
        if scope == "project":
            project = next((arg for arg in sys.argv[2:] if arg != "--yes"), "")
            if not project or not Path(project).expanduser().is_dir():
                print("Project path must be an existing directory.", file=sys.stderr); return 2
            args += ["--project", str(Path(project).expanduser().resolve())]
        if confirmed: args.append("--yes")
        py = ensure_venv()
        installer = HOST_DIR / "integrations" / "codex" / "install_hooks.py"
        return subprocess.call([str(py), str(installer), *args], cwd=ROOT)
    if action in ("install-codex-permission-project", "uninstall-codex-permission-project",
                  "verify-codex-permission-project"):
        project = next((arg for arg in sys.argv[2:] if arg != "--yes"), "")
        if not project or not Path(project).expanduser().is_dir():
            print("Project path must be an existing directory.", file=sys.stderr)
            return 2
        project = str(Path(project).expanduser().resolve())
        operation = ("install" if action.startswith("install") else
                     "uninstall" if action.startswith("uninstall") else "verify")
        py = ensure_venv()
        installer = HOST_DIR / "integrations" / "codex" / "permission_install.py"
        return subprocess.call([str(py), str(installer), operation, "--project", project], cwd=ROOT)
    if action == "test-claude":
        py = ensure_venv()
        return subprocess.call([str(py), "-m", "unittest", "discover", "-s", str(HOST_DIR),
                                "-p", "test_claude*.py", "-v"], cwd=ROOT)
    raise SystemExit("Usage: control.py {install-env|start|stop|open|build|upload|test|install-claude-project PATH|uninstall-claude-project PATH|install-claude-global|uninstall-claude-global|test-claude}")


if __name__ == "__main__": raise SystemExit(main())
