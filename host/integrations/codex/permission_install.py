"""Project-scoped Codex PermissionRequest hook installation for tinyPhos."""
import argparse
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path

ADAPTER = Path(__file__).with_name("permission_adapter.py").resolve()
EVENTS = {"PermissionRequest": 45, "Interrupt": 2, "SessionEnd": 2}


def command(interpreter=None, adapter=None, project=None, windows=False):
    interpreter = Path(interpreter or sys.executable).expanduser().absolute()
    adapter = Path(adapter or ADAPTER).resolve()
    project = Path(project).resolve()
    parts = [str(interpreter), str(adapter), "--project-root", str(project)]
    if windows:
        return " ".join('"' + part.replace('"', '\\"') + '"' for part in parts)
    return " ".join(shlex.quote(part) for part in parts)


def _owned(entry, adapter=None):
    if not isinstance(entry, dict) or entry.get("type") != "command":
        return False
    target = str(Path(adapter or ADAPTER).resolve())
    return target in str(entry.get("command", "")) or target in str(entry.get("commandWindows", ""))


def _count(data, adapter=None):
    hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
    return sum(1 for groups in hooks.values() if isinstance(groups, list)
               for group in groups if isinstance(group, dict)
               for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list)
               and _owned(entry, adapter)) if isinstance(hooks, dict) else 0


def verify_file(path, project, interpreter=None, adapter=None):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, _count({}, adapter)
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return False, _count(data, adapter)
    expected_count = 0
    for event, timeout in EVENTS.items():
        groups = hooks.get(event)
        if not isinstance(groups, list):
            return False, _count(data, adapter)
        found = [entry for group in groups if isinstance(group, dict)
                 for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list)
                 and _owned(entry, adapter)]
        if len(found) != 1:
            return False, _count(data, adapter)
        field = "commandWindows" if os.name == "nt" else "command"
        if found[0].get(field) != command(interpreter, adapter, project, windows=os.name == "nt"):
            return False, _count(data, adapter)
        if found[0].get("timeout") != timeout:
            return False, _count(data, adapter)
        expected_count += 1
    return _count(data, adapter) == expected_count, expected_count


def update_file(path, install, project, interpreter=None, adapter=None):
    path = Path(path).expanduser().resolve()
    adapter = Path(adapter or ADAPTER).resolve()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Invalid Codex hooks file: {path}") from exc
    else:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("hooks.json must contain a JSON object")
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be a JSON object")
    if install:
        for event, timeout in EVENTS.items():
            groups = hooks.setdefault(event, [])
            if not isinstance(groups, list):
                raise ValueError(f"{event} must be an array")
            existing = [entry for group in groups if isinstance(group, dict)
                        for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list)
                        and _owned(entry, adapter)]
            if existing:
                for entry in existing:
                    entry["command"] = command(interpreter, adapter, project)
                    entry["timeout"] = timeout
                    if os.name == "nt":
                        entry["commandWindows"] = command(interpreter, adapter, project, windows=True)
                    else:
                        entry.pop("commandWindows", None)
                # Deduplicate only tinyPhos registrations for this event.
                remaining = 1
                for group in groups:
                    if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                        continue
                    kept = []
                    for entry in group["hooks"]:
                        if _owned(entry, adapter):
                            if remaining:
                                kept.append(existing[0]); remaining = 0
                        else:
                            kept.append(entry)
                    group["hooks"] = kept
                groups[:] = [group for group in groups if not isinstance(group, dict) or group.get("hooks")]
            else:
                handler = {"type": "command", "command": command(interpreter, adapter, project),
                           "timeout": timeout}
                if os.name == "nt":
                    handler["commandWindows"] = command(interpreter, adapter, project, windows=True)
                groups.append({"hooks": [handler]})
    else:
        for event in list(hooks):
            groups = hooks.get(event)
            if not isinstance(groups, list):
                continue
            retained = []
            for group in groups:
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    group["hooks"] = [entry for entry in group["hooks"] if not _owned(entry, adapter)]
                    if not group["hooks"]:
                        continue
                retained.append(group)
            if retained:
                hooks[event] = retained
            else:
                hooks.pop(event, None)
        if not hooks:
            data.pop("hooks", None)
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


def _register_project(project, install):
    # Preferences are shared storage only; each agent has an independent key.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from lifecycle import default_mode_config_path
    from preferences import load_preferences, update_preferences
    path = default_mode_config_path()
    preferences = load_preferences(path)
    projects = preferences.get("codex_permission_projects", [])
    if not isinstance(projects, list):
        projects = []
    root = str(Path(project).resolve())
    updated = sorted(set(item for item in projects if isinstance(item, str)) | ({root} if install else set()))
    if not install:
        updated = [item for item in updated if item != root]
    update_preferences(path, codex_permission_projects=updated,
                      codex_permission_hook_version=("native PermissionRequest hooks" if updated
                                                     else None))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("install", "uninstall", "verify"))
    parser.add_argument("--project", required=True)
    args = parser.parse_args(argv)
    project = Path(args.project).expanduser().resolve()
    path = project / ".codex" / "hooks.json"
    if not project.is_absolute() or not project.is_dir():
        print("Project path must be an existing directory.", file=sys.stderr)
        return 2
    try:
        if args.operation == "verify":
            verified, count = verify_file(path, project)
            print(f"Configuration file: {path}\nHooks installed: {count}\nInstallation verified: {'YES' if verified else 'NO'}")
            return 0 if verified else 1
        update_file(path, args.operation == "install", project)
        if args.operation == "install":
            verified, count = verify_file(path, project, interpreter=Path(sys.executable).absolute())
            if verified:
                _register_project(project, True)
            print("Installation scope: PROJECT")
            print(f"Project folder: {project}")
            print(f"Configuration file: {path}")
            print(f"Hooks installed: {count}")
            print(f"Installation verified: {'YES' if verified else 'NO'}")
            print("Codex hook trust: review and approve this hook in Codex with /hooks; tinyPhos does not approve it automatically.")
            return 0 if verified else 2
        _register_project(project, False)
        print(f"Removed only tinyPhos Codex permission hooks from {path}")
        return 0
    except (OSError, ValueError, TypeError) as exc:
        print(f"Codex interactive approval installation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
