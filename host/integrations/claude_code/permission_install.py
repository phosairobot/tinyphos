#!/usr/bin/env python3
"""Project-only installer for the opt-in tinyPhos PermissionRequest hook."""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "host"))

try:
    from .compat import parse_version, supported_hook_events
    from .install_hooks import _atomic_write, _backup_path, _read_settings
except ImportError:
    from compat import parse_version, supported_hook_events
    from install_hooks import _atomic_write, _backup_path, _read_settings
from lifecycle import default_mode_config_path
from preferences import load_preferences, update_preferences

ADAPTER = Path(__file__).with_name("permission_adapter.py").resolve()
HOOK_TIMEOUTS = {"PermissionRequest": 80, "Interrupt": 2, "SessionEnd": 1}
# PermissionRequest must observe every tool so unsupported requests can be
# surfaced as review-only notices. The adapter still classifies locally.
MATCHERS = {"PermissionRequest": "", "Interrupt": "", "SessionEnd": ""}


def configured_events(version):
    events = supported_hook_events(parse_version(version))
    configured = ["PermissionRequest", "SessionEnd"]
    if "Interrupt" in events:
        configured.append("Interrupt")
    return tuple(configured)


def claude_version(executable="claude"):
    result = subprocess.run([executable, "--version"], capture_output=True, text=True,
                            timeout=3.0, check=False)
    if result.returncode != 0:
        raise RuntimeError("Claude Code is not available on PATH")
    version = result.stdout.strip() or result.stderr.strip()
    if "PermissionRequest" not in supported_hook_events(parse_version(version)):
        raise RuntimeError("Installed Claude Code does not support PermissionRequest hooks")
    return version


def project_settings(project):
    root = Path(project).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Project path must be an existing absolute directory")
    return root.resolve() / ".claude" / "settings.local.json"


def hook_command(project, python_executable=None, adapter_path=None):
    python_executable = str(Path(python_executable or sys.executable).resolve())
    adapter_path = str(Path(adapter_path or ADAPTER).resolve())
    project = str(Path(project).resolve())
    args = [python_executable, adapter_path, "--project-root", project]
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def _is_owned(entry, adapter_path=None):
    adapter_path = str(Path(adapter_path or ADAPTER).resolve())
    return (isinstance(entry, dict) and entry.get("type") == "command"
            and isinstance(entry.get("command"), str) and adapter_path in entry["command"])


def _find(settings, event, adapter_path=None):
    hooks = settings.get("hooks", {})
    groups = hooks.get(event, []) if isinstance(hooks, dict) else []
    if not isinstance(groups, list):
        return []
    return [(group, entry) for group in groups if isinstance(group, dict)
            and group.get("matcher", "") == MATCHERS[event] and isinstance(group.get("hooks"), list)
            for entry in group["hooks"] if _is_owned(entry, adapter_path)]


def _owned_entries(settings, event, adapter_path=None):
    hooks = settings.get("hooks", {})
    groups = hooks.get(event, []) if isinstance(hooks, dict) else []
    if not isinstance(groups, list):
        return []
    return [(group, entry) for group in groups if isinstance(group, dict)
            and isinstance(group.get("hooks"), list)
            for entry in group["hooks"] if _is_owned(entry, adapter_path)]


def _without_owned(groups, adapter_path):
    result = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            result.append(group)
            continue
        kept = [entry for entry in group["hooks"] if not _is_owned(entry, adapter_path)]
        if len(kept) == len(group["hooks"]):
            result.append(group)
        elif kept or set(group) - {"matcher", "hooks"}:
            clone = dict(group)
            clone["hooks"] = kept
            result.append(clone)
    return result


def install_project(project, python_executable=None, adapter_path=None, events=None):
    target = project_settings(project)
    settings = _read_settings(target)
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError("Existing hooks setting is not an object; left unchanged")
    events = tuple(events or HOOK_TIMEOUTS)
    if "PermissionRequest" not in events or any(event not in HOOK_TIMEOUTS for event in events):
        raise ValueError("unsupported tinyPhos permission hook event set")

    adapter_path = Path(adapter_path or ADAPTER).resolve()
    python_executable = Path(python_executable or sys.executable).resolve()
    command = hook_command(target.parent.parent, python_executable, adapter_path)
    updated = 0
    for event in events:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise RuntimeError(f"Existing {event} hook setting is not a list; left unchanged")
        owned = _owned_entries(settings, event, adapter_path)
        desired = _find(settings, event, adapter_path)
        if len(owned) == 1 and len(desired) == 1:
            continue
        if owned:
            entry = desired[0][1] if desired else owned[0][1]
            groups = _without_owned(groups, adapter_path)
        else:
            entry = {"type": "command", "command": command, "timeout": HOOK_TIMEOUTS[event]}
        group = next((item for item in groups if isinstance(item, dict)
                      and item.get("matcher", "") == MATCHERS[event]
                      and isinstance(item.get("hooks"), list)), None)
        if group is None:
            group = {"hooks": [entry]}
            if MATCHERS[event]:
                group["matcher"] = MATCHERS[event]
            groups.append(group)
        else:
            group["hooks"].append(entry)
        hooks[event] = groups
        updated += 1
    if not updated:
        return {"path": str(target), "added": False,
                "verified": verify_project(project, python_executable, adapter_path, events)}
    settings["hooks"] = hooks
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = _backup_path(target)
    backup.write_text(target.read_text(encoding="utf-8") if target.exists() else "{}\n",
                      encoding="utf-8")
    _atomic_write(target, settings)
    verified = verify_project(project, python_executable, adapter_path, events)
    if not verified:
        raise RuntimeError(f"Permission hook installation could not be verified at {target}")
    return {"path": str(target), "backup": str(backup), "added": True, "verified": True}


def uninstall_project(project, adapter_path=None, events=None):
    target = project_settings(project)
    if not target.exists():
        return {"path": str(target), "removed": 0}
    settings = _read_settings(target)
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError("Existing hooks setting is not an object; left unchanged")
    removed = 0
    events = tuple(events or HOOK_TIMEOUTS)
    for event in events:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                kept_groups.append(group)
                continue
            entries = group["hooks"]
            kept_entries = [entry for entry in entries if not _is_owned(entry, adapter_path)]
            removed += len(entries) - len(kept_entries)
            if kept_entries:
                clone = dict(group)
                clone["hooks"] = kept_entries
                kept_groups.append(clone)
            elif not entries or set(group) - {"matcher", "hooks"}:
                clone = dict(group)
                clone["hooks"] = []
                kept_groups.append(clone)
        if kept_groups:
            hooks[event] = kept_groups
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
    return {"path": str(target), "removed": removed}


def verify_project(project, python_executable=None, adapter_path=None, events=None):
    try:
        target = project_settings(project)
        settings = _read_settings(target)
    except (OSError, ValueError, RuntimeError):
        return False
    adapter = Path(adapter_path or ADAPTER).resolve()
    interpreter = Path(python_executable or sys.executable).resolve()
    root = Path(project).resolve()
    events = tuple(events or HOOK_TIMEOUTS)
    if not adapter.is_file() or not interpreter.is_file():
        return False
    for event in events:
        matches = _find(settings, event, adapter_path)
        if not matches:
            return False
        command = matches[0][1]["command"]
        if str(adapter) not in command or str(interpreter) not in command or str(root) not in command:
            return False
    return True


def _register_project(project, version):
    root = str(Path(project).resolve())
    path = default_mode_config_path()
    preferences = load_preferences(path)
    projects = preferences.get("claude_permission_projects", [])
    if not isinstance(projects, list):
        projects = []
    if root not in projects:
        projects.append(root)
    update_preferences(path, claude_permission_projects=sorted(set(projects)),
                       claude_permission_hook_version=version)


def _unregister_project(project):
    root = str(Path(project).resolve())
    path = default_mode_config_path()
    preferences = load_preferences(path)
    projects = preferences.get("claude_permission_projects", [])
    if not isinstance(projects, list):
        projects = []
    remaining = [entry for entry in projects if entry != root]
    update_preferences(path, claude_permission_projects=remaining,
                       claude_permission_hook_version=(preferences.get("claude_permission_hook_version")
                                                       if remaining else None))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("install", "uninstall", "verify"))
    parser.add_argument("--project", required=True)
    parser.add_argument("--claude", default="claude")
    args = parser.parse_args(argv)
    try:
        if args.action == "install":
            version = claude_version(args.claude)
            events = configured_events(version)
            result = install_project(args.project, events=events)
            if not result.get("verified"):
                raise RuntimeError("An existing tinyPhos permission hook has incompatible paths")
            _register_project(args.project, version)
            result["claude_version"] = version
            result["events"] = list(events)
            result["scope"] = "PROJECT"
            print(json.dumps(result, indent=2))
            print("Claude Code workspace trust and hook approval remain under Claude Code control.")
        elif args.action == "uninstall":
            result = uninstall_project(args.project, events=tuple(HOOK_TIMEOUTS))
            _unregister_project(args.project)
            print(json.dumps(result, indent=2))
        else:
            events = configured_events(claude_version(args.claude))
            verified = verify_project(args.project, events=events)
            print(json.dumps({"scope": "PROJECT", "verified": verified}, indent=2))
            return 0 if verified else 1
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Claude interactive permission setup failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
