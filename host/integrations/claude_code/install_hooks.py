#!/usr/bin/env python3
"""Safely add/remove only the tinyPhos command hooks from Claude settings."""
import argparse
import datetime
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .compat import BASE_SUPPORTED_EVENTS, parse_version, supported_hook_events
except ImportError:  # direct script execution by the VS Code tasks
    from compat import BASE_SUPPORTED_EVENTS, parse_version, supported_hook_events

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ADAPTER = Path(__file__).resolve().with_name("hook_adapter.py")
HOOK_TIMEOUT_SECONDS = 2
NO_MATCHER_EVENTS = {"TaskCompleted"}


def claude_version(executable="claude"):
    result = subprocess.run([executable, "--version"], capture_output=True, text=True,
                            timeout=3.0, check=False)
    if result.returncode != 0:
        raise RuntimeError("Claude Code is not available on PATH")
    return result.stdout.strip() or result.stderr.strip()


def hook_command(python_executable=None, adapter_path=None):
    python_executable = str(Path(python_executable or sys.executable).resolve())
    adapter_path = str(Path(adapter_path or ADAPTER).resolve())
    if os.name == "nt":
        return subprocess.list2cmdline([python_executable, adapter_path])
    return shlex.join([python_executable, adapter_path])


def target_for_scope(scope, project=PROJECT_ROOT, home=None):
    if scope == "PROJECT":
        project_path = Path(project).expanduser()
        if not project_path.is_absolute():
            raise ValueError("Project path must be absolute")
        if not project_path.exists() or not project_path.is_dir():
            raise ValueError("Project path must be an existing directory")
        return project_path.resolve() / ".claude" / "settings.local.json"
    if scope == "GLOBAL":
        return Path(home or Path.home()).expanduser() / ".claude" / "settings.json"
    raise ValueError("scope must be PROJECT or GLOBAL")


def _backup_path(target):
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S.%f")
    return target.with_name(target.name + f".tinyphos-backup-{stamp}")


def _read_settings(target):
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read valid Claude settings at {target}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Claude settings must be a JSON object: {target}")
    return data


def _atomic_write(target, settings):
    target.parent.mkdir(parents=True, exist_ok=True)
    old_mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
    fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(settings, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if old_mode is not None:
            os.chmod(temp_name, old_mode)
        os.replace(temp_name, target)
    except Exception:
        try: os.unlink(temp_name)
        except OSError: pass
        raise


def _our_hook(command, adapter_path=None):
    path = str(Path(adapter_path or ADAPTER).resolve())
    return (isinstance(command, dict) and command.get("type") == "command"
            and isinstance(command.get("command"), str)
            and path in command["command"])


def install_into(target, events, python_executable=None, adapter_path=None):
    target = Path(target)
    settings = _read_settings(target)
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError("The existing hooks setting is not an object; left it unchanged")
    command = hook_command(python_executable, adapter_path)
    addition = {"type": "command", "command": command, "timeout": HOOK_TIMEOUT_SECONDS}
    updated = 0
    for event in events:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise RuntimeError(f"Existing hook entry for {event} is not a list; left settings unchanged")
        duplicate = any(isinstance(group, dict) and isinstance(group.get("hooks"), list)
                        and any(_our_hook(item, adapter_path) for item in group["hooks"])
                        for group in groups)
        if duplicate:
            continue
        target_group = next((group for group in groups if isinstance(group, dict)
                             and (("matcher" not in group) if event in NO_MATCHER_EVENTS
                                  else group.get("matcher", "") == "")
                             and isinstance(group.get("hooks"), list)), None)
        if target_group is None:
            group = {"hooks": [addition.copy()]}
            if event not in NO_MATCHER_EVENTS:
                group["matcher"] = ""
            groups.append(group)
        else:
            target_group["hooks"].append(addition.copy())
        hooks[event] = groups
        updated += 1
    if updated:
        settings["hooks"] = hooks
        backup = _backup_path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(target.read_text(encoding="utf-8") if target.exists()
                          else "{}\n", encoding="utf-8")
        _atomic_write(target, settings)
        return {"path": str(target), "backup": str(backup), "added_events": updated}
    return {"path": str(target), "backup": None, "added_events": 0}


def uninstall_from(target, adapter_path=None):
    target = Path(target)
    if not target.exists():
        return {"path": str(target), "backup": None, "removed_events": 0}
    settings = _read_settings(target)
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError("The existing hooks setting is not an object; left it unchanged")
    removed = 0
    for event in list(hooks):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        new_groups = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                new_groups.append(group)
                continue
            original = group["hooks"]
            filtered = [entry for entry in original if not _our_hook(entry, adapter_path)]
            removed += len(original) - len(filtered)
            if filtered:
                changed_group = dict(group)
                changed_group["hooks"] = filtered
                new_groups.append(changed_group)
            elif not original or set(group) - {"matcher", "hooks"}:
                # Preserve extension fields even if tinyPhos owned the last
                # hook entry in this matcher group.
                changed_group = dict(group)
                changed_group["hooks"] = []
                new_groups.append(changed_group)
        if new_groups:
            hooks[event] = new_groups
        else:
            hooks.pop(event, None)
    if removed:
        if hooks:
            settings["hooks"] = hooks
        else:
            settings.pop("hooks", None)
        backup = _backup_path(target)
        backup.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        _atomic_write(target, settings)
        return {"path": str(target), "backup": str(backup), "removed_events": removed}
    return {"path": str(target), "backup": None, "removed_events": 0}


def _confirm_global(action):
    prompt = f"Type {action} GLOBAL to modify ~/.claude/settings.json: "
    try:
        return input(prompt).strip() == f"{action} GLOBAL"
    except (EOFError, KeyboardInterrupt):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("install", "uninstall"))
    parser.add_argument("--scope", choices=("project", "global", "both"), default="project")
    parser.add_argument("--project", default=str(PROJECT_ROOT))
    parser.add_argument("--claude", default="claude", help="Claude Code executable used for version detection")
    args = parser.parse_args(argv)

    version_text = None
    events = ()
    if args.action == "install":
        version_text = claude_version(args.claude)
        version = parse_version(version_text)
        events = supported_hook_events(version)
    scopes = ("PROJECT", "GLOBAL") if args.scope == "both" else (args.scope.upper(),)
    results = []
    for scope in scopes:
        if scope == "GLOBAL" and not _confirm_global("INSTALL" if args.action == "install" else "REMOVE"):
            results.append({"scope": scope, "skipped": True})
            continue
        try:
            target = target_for_scope(scope, project=args.project)
        except ValueError as exc:
            print(f"Cannot configure project hooks: {exc}", file=sys.stderr)
            return 2
        if args.action == "install":
            result = install_into(target, events)
        else:
            result = uninstall_from(target)
        results.append({"scope": scope, **result})
    summary = {"configured_events": list(events), "results": results}
    if version_text is not None:
        summary["claude_version"] = version_text
    print(json.dumps(summary, indent=2))
    for result in results:
        path = result.get("path")
        if path:
            if args.action == "install":
                print(f"Project Claude settings configured at: {path}")
            elif result.get("removed_events"):
                print(f"Removed tinyPhos hooks from: {path}")
            else:
                print(f"No tinyPhos hooks found at: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
