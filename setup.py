#!/usr/bin/env python3
"""Standalone tinyPhos host and coding assistant setup menu."""
import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
CONTROL = ROOT / "host" / "control.py"
VENV_PYTHON = ROOT / "host" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run_control(action, *args):
    needs_environment = action in {
        "start", "test", "test-claude", "install-claude-project", "uninstall-claude-project",
        "install-claude-permission-project", "uninstall-claude-permission-project",
        "verify-claude-permission-project",
        "install-claude-global", "uninstall-claude-global", "uninstall-claude",
        "install-codex-project", "uninstall-codex-project", "verify-codex-project",
        "install-codex-global", "uninstall-codex-global", "verify-codex-global",
        "install-codex-permission-project", "uninstall-codex-permission-project",
        "verify-codex-permission-project",
    }
    if needs_environment and not VENV_PYTHON.is_file():
        result = subprocess.call([sys.executable, str(CONTROL), "install-env"], cwd=ROOT)
        if result:
            return result
    interpreter = (VENV_PYTHON if VENV_PYTHON.is_file() and action not in
                   ("install-env", "build", "upload") else Path(sys.executable))
    return subprocess.call([str(interpreter), str(CONTROL), action, *map(str, args)], cwd=ROOT)


def choose_project_directory():
    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["osascript", "-e", 'POSIX path of (choose folder with prompt "Select the Claude Code project folder")'],
                capture_output=True, text=True, check=False)
            if result.returncode == 0 and result.stdout.strip():
                return Path(result.stdout.strip()).expanduser()
            if result.returncode == 1 and ("-128" in result.stderr or "User canceled" in result.stderr):
                print("Folder selection canceled.")
                return None
        except OSError:
            pass
    # Tkinter is part of many Python distributions and does not add a package
    # dependency. On headless Linux hosts it may be absent or lack a display.
    if sys.platform == "win32" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
                selected = filedialog.askdirectory(
                    title="Select the Claude Code project folder", mustexist=True)
            finally:
                root.destroy()
            if selected:
                return Path(selected).expanduser().resolve()
            print("Folder selection canceled.")
            return None
        except Exception:
            pass
    print("Graphical folder selection is unavailable; enter the path manually.")
    try:
        entered = input("Absolute project folder (empty to cancel): ").strip()
    except (EOFError, KeyboardInterrupt):
        print("Canceled.")
        return None
    if not entered:
        print("Canceled.")
        return None
    if len(entered) >= 2 and entered[0] == entered[-1] and entered[0] in "\"'":
        entered = entered[1:-1]
    path = Path(entered).expanduser()
    if not path.is_absolute() or not path.is_dir():
        print("The selected path must be an existing absolute directory.")
        return None
    return path.resolve()


def confirm(message):
    try:
        return input(message + " [y/N]: ").strip().lower() in ("y", "yes", "s", "si", "sì")
    except (EOFError, KeyboardInterrupt):
        print("Canceled.")
        return False


def _settings_have_tinyphos(path):
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
    if not isinstance(hooks, dict):
        return False
    for groups in hooks.values():
        if not isinstance(groups, list):
            continue
        for group in groups:
            entries = group.get("hooks", []) if isinstance(group, dict) else []
            for entry in entries if isinstance(entries, list) else []:
                command = entry.get("command", "") if isinstance(entry, dict) else ""
                if isinstance(command, str) and ("hook_adapter.py" in command or "tinyphos" in command.lower()):
                    return True
    return False


def _project_has_tinyphos(project):
    claude = project / ".claude"
    return any(_settings_have_tinyphos(claude / name)
               for name in ("settings.local.json", "settings.json"))


def install_project():
    project = choose_project_directory()
    if project is None:
        return 0
    if not project.is_absolute() or not project.is_dir():
        print("The selected path must be an existing absolute directory.")
        return 2
    target = project.resolve() / ".claude" / "settings.local.json"
    print(f"Project hook destination: {target}")
    if not confirm("Install tinyPhos hooks in this project only?"):
        print("Canceled; no settings changed.")
        return 0
    return run_control("install-claude-project", project.resolve(), "--yes")


def uninstall_project():
    project = choose_project_directory()
    if project is None:
        return 0
    if not project.is_absolute() or not project.is_dir():
        print("The selected path must be an existing absolute directory.")
        return 2
    target = project.resolve() / ".claude" / "settings.local.json"
    print(f"Project hook destination: {target}")
    if not confirm("Remove only tinyPhos hooks from this project?"):
        print("Canceled; no settings changed.")
        return 0
    return run_control("uninstall-claude-project", project.resolve(), "--yes")


def claude_permission_project(action):
    project = choose_project_directory()
    if project is None:
        return 0
    project = project.expanduser().resolve()
    if not project.is_absolute() or not project.is_dir():
        print("The selected path must be an existing absolute directory.")
        return 2
    print(f"Project permission hook destination: {project / '.claude' / 'settings.local.json'}")
    if action == "verify-claude-permission-project":
        return run_control(action, project)
    verb = "Install" if action.startswith("install") else "Remove"
    if not confirm(f"{verb} the optional Claude interactive permission hook in this project only?"):
        print("Canceled; no settings changed.")
        return 0
    return run_control(action, project, "--yes")


def _known_project_hooks():
    candidates = {ROOT.resolve()}
    home = Path.home()
    for base in (home / "Documents", home / "dev", home / "Projects", home / "Code", home / "Desktop"):
        if not base.is_dir():
            continue
        for directory, names, _ in os.walk(base):
            names[:] = [name for name in names if name not in
                        {".git", ".venv", "node_modules", "Library", "build", ".pio"}
                        and not name.startswith(".")]
            claude = Path(directory) / ".claude"
            if any((claude / name).is_file() for name in ("settings.local.json", "settings.json")):
                candidates.add(Path(directory).resolve())
    return sorted(path for path in candidates
                  if _project_has_tinyphos(path))


def install_global():
    target = Path.home() / ".claude" / "settings.json"
    found = _known_project_hooks()
    if found:
        print("Project-scoped tinyPhos hooks were found:")
        for path in found:
            print(f"  {path}")
        print("If the same lifecycle event reaches both scopes, Claude Code may invoke tinyPhos twice.")
    else:
        print("No tinyPhos project hooks found in this repository or scanned common workspace folders.")
        print("Projects outside those folders are not scanned and could still have project hooks.")
    print(f"Global destination: {target}")
    print("This applies to all Claude Code projects using this user account.")
    if not confirm("Continue with global hook installation?"):
        print("Canceled; no settings changed.")
        return 0
    return run_control("install-claude-global", "--yes")


def uninstall_global():
    target = Path.home() / ".claude" / "settings.json"
    print(f"Global hook destination: {target}")
    if not confirm("Remove only tinyPhos hooks from global Claude Code settings?"):
        print("Canceled; no settings changed.")
        return 0
    return run_control("uninstall-claude-global", "--yes")


def health_available():
    try:
        with urlopen("http://127.0.0.1:8765/health", timeout=0.5) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
            return isinstance(payload, dict) and payload.get("ok") is True and payload.get("service") == "tinyPhos"
    except OSError:
        return False


def inspect_hook_config(path):
    if not path.is_file():
        return False, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, []
    hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
    if not isinstance(hooks, dict):
        return False, []
    paths = []
    for groups in hooks.values():
        if not isinstance(groups, list):
            continue
        for group in groups:
            entries = group.get("hooks", []) if isinstance(group, dict) else []
            for entry in entries if isinstance(entries, list) else []:
                command = entry.get("command", "") if isinstance(entry, dict) else ""
                if not isinstance(command, str) or "hook_adapter.py" not in command:
                    continue
                try:
                    parts = shlex.split(command, posix=os.name != "nt")
                    paths.append(tuple(part.strip("\"'") for part in parts[:2]))
                except (ValueError, IndexError):
                    paths.append(("<unparsed>", "<unparsed>"))
    return bool(paths), paths


def diagnostics():
    print("tinyPhos setup diagnostics")
    print(f"Project root: {ROOT}")
    compatible = sys.version_info >= (3, 9)
    print(f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}: "
          f"{'OK' if compatible else 'NEED 3.9+'}")
    python = ROOT / "host" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    print(f"Virtual environment: {'present' if python.is_file() else 'missing'} ({python})")
    if python.is_file():
        version = subprocess.run([str(python), "-c",
                                  "import sys; print('.'.join(map(str, sys.version_info[:3])))"],
                                 cwd=ROOT, capture_output=True, text=True, check=False)
        print("Virtual environment Python: " +
              (version.stdout.strip() if version.returncode == 0 else "unavailable"))
        dep = subprocess.run([str(python), "-c", "import serial; print(serial.__version__)"],
                             cwd=ROOT, capture_output=True, text=True, check=False)
        print("pyserial: " + (f"OK ({dep.stdout.strip()})" if dep.returncode == 0 else "MISSING/ERROR"))
        pip_check = subprocess.run([str(python), "-m", "pip", "check"],
                                   cwd=ROOT, capture_output=True, text=True, check=False)
        print("Dependency check: " + ("OK" if pip_check.returncode == 0 else "ERROR"))
        ports = subprocess.run([str(python), "-c",
                                "from serial.tools import list_ports; [print(p.device, p.description) for p in list_ports.comports()]"],
                               cwd=ROOT, capture_output=True, text=True, check=False)
        print("USB ports:")
        print(ports.stdout.rstrip() if ports.stdout.strip() else "  none detected")
    print(f"Bridge HTTP: {'available' if health_available() else 'unavailable'} "
          "(http://127.0.0.1:8765/health)")
    config_paths = [("Repository project hooks", ROOT / ".claude" / "settings.local.json"),
                    ("Repository project hooks", ROOT / ".claude" / "settings.json"),
                    ("Global hooks", Path.home() / ".claude" / "settings.json")]
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    config_paths.extend([("Codex project hooks", ROOT / ".codex" / "hooks.json"),
                         ("Codex global hooks", codex_home / "hooks.json")])
    for label, path in config_paths:
        found, paths = inspect_hook_config(path)
        if label == "Global hooks" or path.is_file():
            print(f"{label}: {'tinyPhos hook(s) found' if found else 'not configured'} ({path})")
        for interpreter, adapter in paths:
            print(f"  interpreter: {'OK' if Path(interpreter).exists() else 'missing'} — {interpreter}")
            print(f"  adapter: {'OK' if Path(adapter).is_file() else 'missing'} — {adapter}")
    installs = _known_project_hooks()
    print("Project-scoped installs detected in this repository and known workspace locations:")
    print("  " + ("\n  ".join(str(item) for item in installs) if installs else "none"))
    for project in installs:
        for name in ("settings.local.json", "settings.json"):
            found, paths = inspect_hook_config(project / ".claude" / name)
            for interpreter, adapter in paths:
                print(f"  {project}: interpreter {'OK' if Path(interpreter).exists() else 'missing'} — {interpreter}")
                print(f"  {project}: adapter {'OK' if Path(adapter).is_file() else 'missing'} — {adapter}")


MENU = (
    ("1", "Install / Update Host Environment", lambda: run_control("install-env")),
    ("2", "Configure Claude Code", lambda: claude_menu()),
    ("3", "Configure Codex", lambda: codex_menu()),
    ("4", "Manage Installed Integrations", lambda: integration_menu()),
    ("5", "Start Control Center", lambda: run_control("start")),
    ("6", "Stop Control Center", lambda: run_control("stop")),
    ("7", "Open Dashboard", lambda: run_control("open")),
    ("8", "Run Diagnostics", diagnostics),
)


def claude_menu():
    try:
        choice = input("Claude Code: 1 Install lifecycle project  2 Install global  3 Uninstall project  4 Uninstall global  5 Verify  6 Install interactive approval (project)  7 Uninstall interactive approval  8 Verify interactive approval  0 Return: ").strip()
    except (EOFError, KeyboardInterrupt): return 0
    actions = {"1": install_project, "2": install_global, "3": uninstall_project,
               "4": uninstall_global, "5": diagnostics,
               "6": lambda: claude_permission_project("install-claude-permission-project"),
               "7": lambda: claude_permission_project("uninstall-claude-permission-project"),
               "8": lambda: claude_permission_project("verify-claude-permission-project")}
    return actions.get(choice, lambda: 0)()


def codex_menu():
    try:
        choice = input("Codex: 1 Install project  2 Install global  3 Uninstall project  4 Uninstall global  5 Verify global  6 Verify project  7 Install optional project interactive approval  8 Uninstall project interactive approval  9 Verify project interactive approval  0 Return: ").strip()
    except (EOFError, KeyboardInterrupt): return 0
    actions = {"1": ("install-codex-project", True), "2": ("install-codex-global", False),
               "3": ("uninstall-codex-project", True), "4": ("uninstall-codex-global", False),
               "5": ("verify-codex-global", False), "6": ("verify-codex-project", True),
               "7": ("install-codex-permission-project", True),
               "8": ("uninstall-codex-permission-project", True),
               "9": ("verify-codex-permission-project", True)}
    if choice not in actions: return 0
    action, project_required = actions[choice]
    if project_required:
        project = choose_project_directory()
        if project is None: return 0
        project = project.expanduser().resolve()
        print(f"Selected Codex project folder: {project}")
        if not action.startswith("verify"):
            prompt = ("Install optional Codex interactive approval? You must review and trust the hook in Codex /hooks."
                      if "permission" in action else "Continue with this Codex project configuration?")
            if not confirm(prompt): return 0
        return (run_control(action, project) if action.startswith("verify")
                else run_control(action, project, "--yes"))
    if action.endswith("global") and action.startswith(("install", "uninstall")):
        verb = "Install" if action.startswith("install") else "Remove"
        if not confirm(f"{verb} the Codex hook globally for this user?"): return 0
        return run_control(action, "--yes")
    return run_control(action)


def integration_menu():
    try:
        choice = input("Manage integrations: 1 Claude Code  2 Codex  0 Return: ").strip()
    except (EOFError, KeyboardInterrupt): return 0
    return {"1": claude_menu, "2": codex_menu}.get(choice, lambda: 0)()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("install-env", "install-project-hooks", "install-global-hooks",
                        "uninstall-project-hooks", "uninstall-global-hooks", "start", "stop",
                        "open-dashboard", "diagnostics"))
    parser.add_argument("--project", help="absolute project path for project hook actions")
    parser.add_argument("--yes", action="store_true",
                        help="confirm a project-scoped hook install/uninstall; never bypasses global confirmation")
    args = parser.parse_args(argv)
    if args.action:
        if args.action == "diagnostics":
            diagnostics()
            return 0
        if args.action == "open-dashboard":
            return run_control("open")
        if args.action in ("install-project-hooks", "uninstall-project-hooks"):
            project = Path(args.project).expanduser() if args.project else None
            if project is None or not project.is_absolute() or not project.is_dir():
                print("Project hook action requires --project with an existing absolute directory.",
                      file=sys.stderr)
                return 2
            print(f"Project hook destination: {project.resolve() / '.claude' / 'settings.local.json'}")
            verb = "Install" if args.action == "install-project-hooks" else "Remove"
            if not args.yes and not confirm(f"{verb} tinyPhos project hooks at this path?"):
                print("Canceled; no settings changed.")
                return 0
            action = "install-claude-project" if args.action == "install-project-hooks" else "uninstall-claude-project"
            return run_control(action, project.resolve(), "--yes")
        if args.action == "install-global-hooks":
            return install_global()
        if args.action == "uninstall-global-hooks":
            return uninstall_global()
        if args.action == "start":
            return run_control("start")
        if args.action == "stop":
            return run_control("stop")
        if args.action == "install-env":
            return run_control("install-env")
    try:
        while True:
            print("\ntinyPhos — Standalone Setup")
            for key, label, _ in MENU:
                print(f"{key}. {label}")
            print("0. Exit")
            try:
                choice = input("Select an option: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye.")
                return 0
            if choice == "0":
                return 0
            selected = next((item for item in MENU if item[0] == choice), None)
            if not selected:
                print("Unknown option.")
                continue
            try:
                result = selected[2]()
                if isinstance(result, int) and result:
                    print(f"Operation failed with exit code {result}.")
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                print(f"Operation failed: {exc}")
    except KeyboardInterrupt:
        print("\nCanceled.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
