"""Install or remove only tinyPhos entries in Codex native hooks.json files."""
import argparse
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path

ADAPTER = Path(__file__).with_name("hook_adapter.py").resolve()
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
          "PermissionRequest", "Stop", "SessionEnd", "Interrupt")


def config_path(scope, project=None, home=None, environ=None):
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    if scope == "project":
        if project is None:
            raise ValueError("project path required")
        return Path(project).expanduser().resolve() / ".codex" / "hooks.json"
    if scope != "global":
        raise ValueError("scope must be project or global")
    codex_home = Path(environ.get("CODEX_HOME", home / ".codex")).expanduser()
    return codex_home.resolve() / "hooks.json"


def _interpreter_path(interpreter=None):
    # Keep a venv's executable symlink path so the hook uses that same environment.
    return Path(interpreter or sys.executable).expanduser().absolute()


def _command(interpreter=None, adapter=None, windows=False):
    interpreter = _interpreter_path(interpreter)
    adapter = Path(adapter or ADAPTER).resolve()
    if windows:
        return f'"{interpreter}" "{adapter}"'
    return shlex.quote(str(interpreter)) + " " + shlex.quote(str(adapter))


def _owned(entry, adapter=None):
    """Recognize only entries that target this exact tinyPhos adapter file."""
    if not isinstance(entry, dict) or entry.get("type") != "command":
        return False
    target = str(Path(adapter or ADAPTER).resolve())
    return target in str(entry.get("command", "")) or target in str(entry.get("commandWindows", ""))


def _owned_count(data, adapter=None):
    hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
    if not isinstance(hooks, dict):
        return 0
    return sum(1 for groups in hooks.values() if isinstance(groups, list)
               for group in groups if isinstance(group, dict)
               for entry in (group.get("hooks", []) if isinstance(group.get("hooks", []), list) else [])
               if _owned(entry, adapter))


def verify_file(path, interpreter=None, adapter=None):
    """Read back hooks.json and verify one correctly quoted registration per event."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, 0
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return False, _owned_count(data, adapter)
    count = _owned_count(data, adapter)
    expected = _command(interpreter, adapter, windows=(os.name == "nt"))
    for event_name in EVENTS:
        groups = hooks.get(event_name)
        if not isinstance(groups, list):
            return False, count
        matches = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            entries = group.get("hooks", [])
            if not isinstance(entries, list):
                continue
            matches.extend(entry for entry in entries if _owned(entry, adapter))
        if len(matches) != 1:
            return False, count
        command_field = "commandWindows" if os.name == "nt" else "command"
        if matches[0].get(command_field) != expected:
            return False, count
    return count == len(EVENTS), count


def _read_file(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Invalid Codex hooks file: {path}") from exc
    if not isinstance(data, dict):
        raise ValueError("hooks.json must contain a JSON object")
    return data


def update_file(path, install, interpreter=None, adapter=None):
    path = Path(path).expanduser().resolve()
    adapter = Path(adapter or ADAPTER).resolve()
    data = _read_file(path)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be a JSON object")
    if install:
        for name in EVENTS:
            groups = hooks.setdefault(name, [])
            if not isinstance(groups, list):
                raise ValueError(f"{name} must be an array")
            owned_entries = [entry for group in groups if isinstance(group, dict)
                             for entry in (group.get("hooks", [])
                                           if isinstance(group.get("hooks", []), list) else [])
                             if _owned(entry, adapter)]
            if owned_entries:
                # Refresh this installation's absolute interpreter and adapter command.
                for entry in owned_entries:
                    entry["command"] = _command(interpreter, adapter)
                    entry["timeout"] = 2
                    if os.name == "nt":
                        entry["commandWindows"] = _command(interpreter, adapter, windows=True)
                    else:
                        entry.pop("commandWindows", None)
                continue
            handler = {"type": "command", "command": _command(interpreter, adapter), "timeout": 2}
            if os.name == "nt":
                handler["commandWindows"] = _command(interpreter, adapter, windows=True)
            groups.append({"hooks": [handler]})
    else:
        for name in list(hooks):
            groups = hooks.get(name)
            if not isinstance(groups, list):
                continue
            new_groups = []
            for group in groups:
                if not isinstance(group, dict):
                    new_groups.append(group)
                    continue
                entries = group.get("hooks", [])
                if isinstance(entries, list):
                    group["hooks"] = [entry for entry in entries if not _owned(entry, adapter)]
                if group.get("hooks"):
                    new_groups.append(group)
            if new_groups:
                hooks[name] = new_groups
            else:
                hooks.pop(name, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".tinyphos-backup"))
    old_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        if old_mode is not None:
            os.chmod(temporary_name, old_mode)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise
    return path


def _print_install_report(scope, project, path, count, verified):
    print(f"Installation scope: {scope.upper()}")
    if scope == "project":
        print(f"Project folder: {Path(project).expanduser().resolve() if project else ''}")
    print(f"Configuration file: {Path(path).resolve()}")
    print(f"Hooks installed: {count}")
    print(f"Installation verified: {'YES' if verified else 'NO'}")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("install", "uninstall", "verify"))
    parser.add_argument("--scope", choices=("project", "global"), required=True)
    parser.add_argument("--project")
    parser.add_argument("--yes", action="store_true", help="confirm a global configuration change")
    args = parser.parse_args(argv)
    project = Path(args.project).expanduser().resolve() if args.project else None
    path = None
    try:
        if args.scope == "project" and (project is None or not project.is_absolute() or not project.is_dir()):
            raise ValueError("--project must be an existing absolute directory")
        path = config_path(args.scope, project)
        if args.scope == "global" and args.operation in ("install", "uninstall") and not args.yes:
            try:
                answer = input(f"{args.operation.title()} tinyPhos Codex hooks globally at {path}? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                answer = ""
            if answer not in ("y", "yes"):
                print("Canceled; no settings changed.")
                return 0
        if args.operation == "verify":
            verified, count = verify_file(path)
            print(f"{'Configured' if verified else 'Not configured'}: {path}")
            return 0 if verified else 1
        if args.operation == "uninstall":
            update_file(path, False)
            print(f"Updated: {path}")
            return 0
        interpreter = _interpreter_path()
        update_file(path, True, interpreter=interpreter)
        verified, count = verify_file(path, interpreter=interpreter)
        _print_install_report(args.scope, project, path, count, verified)
        return 0 if verified else 2
    except (OSError, ValueError, TypeError) as exc:
        if args.operation == "install":
            _print_install_report(args.scope, project, path or "(unresolved)", 0, False)
        print(f"Codex hook installation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
