"""Shared, verified service for Claude Code and Codex hook configuration."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from integrations.claude_code import compat as claude_compat
from integrations.claude_code import install_hooks as claude_hooks
from integrations.claude_code import permission_install as claude_permission
from integrations.codex import install_hooks as codex_hooks
from integrations.codex import permission_install as codex_permission
from lifecycle import default_mode_config_path
from preferences import load_preferences, update_preferences
from permission_registry import project_is_registered, set_project_registered

_LOCK = threading.RLock()
_PROJECTS_KEY = "agent_configuration_projects"
_HOOK_EVENTS_KEY = "agent_configuration_events"
_PROVIDERS = {"claude_code", "codex"}
_FEATURES = {"lifecycle", "approval"}


def canonical_project_path(value):
    """Require a user-selected, existing directory and return its canonical path."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Select a project folder or enter its absolute path.")
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise ValueError("Project path must be absolute.")
    try:
        path = raw.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("Project folder does not exist or cannot be accessed.") from exc
    if not path.is_dir():
        raise ValueError("Project path must point to an existing folder.")
    return path


def choose_project_directory(platform=None, environ=None):
    """Open a local directory chooser. No path or command is supplied by the browser."""
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    if platform == "darwin":
        try:
            result = subprocess.run(
                ["osascript", "-e", 'POSIX path of (choose folder with prompt "Select a tinyPhos project folder")'],
                capture_output=True, text=True, timeout=180, check=False)
            if result.returncode == 0 and result.stdout.strip():
                return str(canonical_project_path(result.stdout.strip()))
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        return None
    if platform.startswith("linux"):
        for picker in ("zenity", "kdialog"):
            executable = shutil.which(picker)
            if not executable:
                continue
            arguments = (["--file-selection", "--directory", "--title=Select a tinyPhos project folder"]
                         if picker == "zenity" else ["--getexistingdirectory", str(Path.home())])
            try:
                result = subprocess.run([executable, *arguments], capture_output=True,
                                        text=True, timeout=180, check=False)
                if result.returncode == 0 and result.stdout.strip():
                    return str(canonical_project_path(result.stdout.strip()))
                return None
            except (OSError, subprocess.SubprocessError, ValueError):
                return None
        if not (environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY")):
            return None
    elif platform not in ("win32", "darwin"):
        return None
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
            selected = filedialog.askdirectory(
                title="Select a tinyPhos project folder", mustexist=True)
        finally:
            root.destroy()
        return str(canonical_project_path(selected)) if selected else None
    except Exception:
        return None


def _interpreter_path(value=None):
    # Keep virtualenv executable symlinks intact; Codex embeds this path in hooks.
    return Path(value or sys.executable).expanduser().absolute()


def _state(preference_path=None):
    return load_preferences(preference_path or default_mode_config_path())


def _save_projects(projects, preference_path=None):
    update_preferences(preference_path or default_mode_config_path(), **{_PROJECTS_KEY: projects})


def _record(project, provider, feature, installed, preference_path=None):
    if project is None:
        return
    key = str(project)
    with _LOCK:
        state = _state(preference_path)
        records = state.get(_PROJECTS_KEY, {})
        if not isinstance(records, dict):
            records = {}
        item = records.get(key, {})
        if not isinstance(item, dict):
            item = {}
        features = item.get(provider, [])
        if not isinstance(features, list):
            features = []
        features = set(x for x in features if isinstance(x, str))
        if installed:
            features.add(feature)
        else:
            features.discard(feature)
        if features:
            item[provider] = sorted(features)
            records[key] = item
        else:
            item.pop(provider, None)
            if item:
                records[key] = item
            else:
                records.pop(key, None)
        _save_projects(records, preference_path)


def _claude_lifecycle_target(scope, project):
    target = claude_hooks.target_for_scope("PROJECT" if scope == "project" else "GLOBAL", project=project)
    return _safe_project_target(project, target) if scope == "project" else target


def _codex_lifecycle_target(scope, project):
    target = codex_hooks.config_path(scope, project=project)
    return _safe_project_target(project, target) if scope == "project" else target


def _safe_project_target(project, target):
    """Keep a project install from following a config-directory symlink outside its root."""
    project = Path(project).resolve()
    target = Path(target)
    try:
        target.resolve(strict=False).relative_to(project)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("Project settings path resolves outside the selected folder; choose a different project or repair the settings directory.") from exc
    return target


def _claude_events_for_install(executable="claude"):
    version_text = claude_hooks.claude_version(executable)
    version = claude_compat.parse_version(version_text)
    events = tuple(claude_compat.supported_hook_events(version))
    if not events:
        raise RuntimeError("This Claude Code version has no supported lifecycle hooks.")
    return version_text, events


def _claude_lifecycle_verified(target, events, interpreter):
    if not events:
        return False
    try:
        settings = claude_hooks._read_settings(target)
    except (OSError, RuntimeError, ValueError):
        return False
    adapter = str(claude_hooks.ADAPTER.resolve())
    python = str(interpreter.resolve())
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        return False
    for event in events:
        groups = hooks.get(event)
        if not isinstance(groups, list):
            return False
        matches = [entry for group in groups if isinstance(group, dict)
                   for entry in group.get("hooks", [])
                   if isinstance(group.get("hooks", []), list)
                   and claude_hooks._our_hook(entry, adapter)]
        if len(matches) != 1 or adapter not in matches[0].get("command", "") \
                or python not in matches[0].get("command", ""):
            return False
    return True


def _feature_status(provider, feature, scope, project=None, interpreter=None, events=None,
                    preference_path=None):
    interpreter = _interpreter_path(interpreter)
    if provider == "claude_code" and feature == "approval" and not events:
        version = _state(preference_path).get("claude_permission_hook_version")
        if isinstance(version, str):
            try:
                events = claude_permission.configured_events(version)
            except ValueError:
                events = ()
    if provider == "claude_code" and feature == "lifecycle":
        target = _claude_lifecycle_target(scope, project)
        configured = _claude_lifecycle_verified(target, events or (), interpreter)
    elif provider == "codex" and feature == "lifecycle":
        target = _codex_lifecycle_target(scope, project)
        configured, _ = codex_hooks.verify_file(target, interpreter=interpreter)
    elif provider == "claude_code":
        if scope != "project":
            raise ValueError("Interactive approval hooks are available for projects only.")
        target = claude_permission.project_settings(project)
        target = _safe_project_target(project, target)
        configured = claude_permission.verify_project(
            project, interpreter, events=tuple(events or claude_permission.HOOK_TIMEOUTS))
    else:
        if scope != "project":
            raise ValueError("Interactive approval hooks are available for projects only.")
        target = Path(project) / ".codex" / "hooks.json"
        target = _safe_project_target(project, target)
        configured, _ = codex_permission.verify_file(target, project, interpreter=interpreter)
    if configured:
        status = "Trust Review Required"
    elif _contains_tinyphos_entry(provider, feature, target):
        status = "Update Required"
    else:
        status = "Not Installed"
    return {"status": status, "verified": bool(configured), "trust": "Not verified",
            "scope": scope, "feature": feature, "path": str(target)}


def _contains_tinyphos_entry(provider, feature, target):
    try:
        if provider == "claude_code":
            settings = claude_hooks._read_settings(target)
            hooks = settings.get("hooks", {})
            predicate = (claude_hooks._our_hook if feature == "lifecycle"
                         else claude_permission._is_owned)
        else:
            settings = codex_hooks._read_file(target)
            hooks = settings.get("hooks", {})
            predicate = (codex_hooks._owned if feature == "lifecycle"
                         else codex_permission._owned)
        return any(predicate(entry)
            for groups in (hooks.values() if isinstance(hooks, dict) else []) if isinstance(groups, list)
            for group in groups if isinstance(group, dict)
            for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list))
    except (OSError, RuntimeError, ValueError, TypeError):
        return False


def _configure_agent(provider, feature, scope, operation, project=None, confirmed=False,
                     interpreter=None, claude_executable="claude", preference_path=None):
    """Install/update/repair/verify/uninstall one integration through its native installer."""
    if not all(isinstance(value, str) for value in (provider, feature, scope, operation)):
        raise ValueError("Agent, feature, scope, and action must be text values.")
    if provider not in _PROVIDERS or feature not in _FEATURES:
        raise ValueError("Choose Claude Code or Codex and a supported integration.")
    if scope not in ("project", "global"):
        raise ValueError("Choose project or global scope.")
    if operation not in ("install", "update", "repair", "uninstall", "verify"):
        raise ValueError("Unsupported configuration action.")
    if feature == "approval" and scope != "project":
        raise ValueError("Interactive approval hooks can only be installed for a project.")
    if scope == "project":
        project = canonical_project_path(str(project) if project is not None else "")
    elif project is not None:
        raise ValueError("A project folder cannot be used with global configuration.")
    if operation == "uninstall" and confirmed is not True:
        raise ValueError("Confirm removal before uninstalling tinyPhos hooks.")
    if scope == "global" and operation in ("install", "update", "repair") and confirmed is not True:
        raise ValueError("Confirm global installation before changing user-wide settings.")
    interpreter = _interpreter_path(interpreter)
    preference_path = preference_path or default_mode_config_path()
    if operation == "verify":
        state = _state(preference_path)
        event_map = state.get(_HOOK_EVENTS_KEY, {})
        events = (event_map.get(f"{provider}:{scope}:{project or 'global'}", [])
                  if isinstance(event_map, dict) else [])
        result = _feature_status(provider, feature, scope, project, interpreter, events,
                                 preference_path)
        if result["verified"] and scope == "project":
            if feature == "approval":
                source = "claude-code" if provider == "claude_code" else "codex"
                if not project_is_registered(project, source, preference_path):
                    return {**result, "verified": False, "status": "Update Required",
                            "project": str(project),
                            "message": "Approval hooks are present, but this project is not explicitly registered for runtime permission requests. Use Install / repair to authorize this project."}
            _record(project, provider, feature, True, preference_path)
        if result["verified"]:
            message = "Settings verified. Review hook trust in the agent; trust and runtime readiness are not verified."
        elif result["status"] == "Update Required":
            message = "tinyPhos hooks are present but do not match this installation. Use Install / repair."
        else:
            message = "No tinyPhos hooks were found at this scope."
        return {**result, "project": str(project) if project else None,
                "message": message}
    if provider == "claude_code" and feature == "lifecycle":
        target = _claude_lifecycle_target(scope, project)
        if operation == "uninstall":
            result = claude_hooks.uninstall_from(target)
            events = []
            try:
                settings = claude_hooks._read_settings(target)
                hooks = settings.get("hooks", {})
                verified = not any(claude_hooks._our_hook(entry)
                    for groups in (hooks.values() if isinstance(hooks, dict) else []) if isinstance(groups, list)
                    for group in groups if isinstance(group, dict)
                    for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list))
            except (OSError, RuntimeError, ValueError):
                verified = False
            ok = verified
        else:
            version, events = _claude_events_for_install(claude_executable)
            result = claude_hooks.install_into(target, events, interpreter)
            ok = _claude_lifecycle_verified(target, events, interpreter)
            result["claude_version"] = version
            if not ok:
                raise RuntimeError("Claude Code hooks were written but verification failed. Repair the selected integration.")
    elif provider == "codex" and feature == "lifecycle":
        target = _codex_lifecycle_target(scope, project)
        if operation == "uninstall":
            events = []
            if _contains_tinyphos_entry(provider, feature, target):
                result_path = codex_hooks.update_file(target, False, interpreter)
                result = {"path": str(result_path)}
                ok = codex_hooks._owned_count(codex_hooks._read_file(target)) == 0
            else:
                result = {"path": str(target), "removed_events": 0}
                ok = True
        else:
            result_path = codex_hooks.update_file(target, True, interpreter=interpreter)
            verified, count = codex_hooks.verify_file(target, interpreter=interpreter)
            result = {"path": str(result_path), "hooks_installed": count}
            events = list(codex_hooks.EVENTS)
            ok = verified
            if not ok:
                raise RuntimeError("Codex hooks were written but verification failed. Repair the selected integration.")
    elif provider == "claude_code":
        target = claude_permission.project_settings(project)
        target = _safe_project_target(project, target)
        if operation == "uninstall":
            result = claude_permission.uninstall_project(project)
            try:
                settings = claude_permission._read_settings(target)
                hooks = settings.get("hooks", {})
                remaining = any(claude_permission._is_owned(entry)
                    for groups in (hooks.values() if isinstance(hooks, dict) else []) if isinstance(groups, list)
                    for group in groups if isinstance(group, dict)
                    for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list))
                ok = not remaining
            except (OSError, RuntimeError, ValueError):
                ok = False
            events = []
        else:
            version = claude_permission.claude_version(claude_executable)
            events = list(claude_permission.configured_events(version))
            result = claude_permission.install_project(project, interpreter, events=events)
            ok = result.get("verified") is True
            if not ok:
                raise RuntimeError("Claude approval hooks were written but verification failed.")
    else:
        target = Path(project) / ".codex" / "hooks.json"
        target = _safe_project_target(project, target)
        if operation == "uninstall":
            if _contains_tinyphos_entry(provider, feature, target):
                result_path = codex_permission.update_file(target, False, project,
                                                           interpreter=interpreter)
                verified, count = codex_permission.verify_file(target, project, interpreter=interpreter)
                result = {"path": str(result_path), "hooks_installed": count}
                try:
                    data = codex_permission.json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
                    hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
                    remaining = any(codex_permission._owned(entry)
                        for groups in (hooks.values() if isinstance(hooks, dict) else []) if isinstance(groups, list)
                        for group in groups if isinstance(group, dict)
                        for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list))
                    ok = not remaining
                except (OSError, ValueError, TypeError):
                    ok = False
            else:
                result = {"path": str(target), "hooks_installed": 0}
                ok = True
        else:
            result_path = codex_permission.update_file(target, True, project,
                                                       interpreter=interpreter)
            verified, count = codex_permission.verify_file(target, project, interpreter=interpreter)
            result = {"path": str(result_path), "hooks_installed": count}
            ok = verified
        events = list(codex_permission.EVENTS) if operation != "uninstall" else []
        if operation != "uninstall" and not ok:
            raise RuntimeError("Codex approval hooks were written but verification failed.")
    if not ok:
        raise RuntimeError("The requested hook change could not be verified.")
    if feature == "approval" and scope == "project":
        source = "claude-code" if provider == "claude_code" else "codex"
        if operation == "uninstall":
            set_project_registered(project, source, preference_path, False)
        else:
            hook_version = version if provider == "claude_code" else "native PermissionRequest hooks"
            set_project_registered(project, source, preference_path, True, hook_version)
        registered = project_is_registered(project, source, preference_path)
        if registered != (operation != "uninstall"):
            raise RuntimeError("Approval hooks were changed, but runtime project registration could not be verified.")
    record_key = f"{provider}:{scope}:{project or 'global'}"
    state = _state(preference_path)
    event_map = state.get(_HOOK_EVENTS_KEY, {})
    if not isinstance(event_map, dict):
        event_map = {}
    if provider == "claude_code":
        if events:
            event_map[record_key] = list(events)
        else:
            event_map.pop(record_key, None)
        update_preferences(preference_path, **{_HOOK_EVENTS_KEY: event_map})
    if scope == "project":
        _record(project, provider, feature, operation != "uninstall", preference_path)
    status = _feature_status(provider, feature, scope, project, interpreter, events,
                             preference_path)
    return {**status, "project": str(project) if project else None,
            "message": ("tinyPhos hooks removed and verified." if operation == "uninstall"
                                   else "Hooks installed and verified. Review hook trust in the agent before relying on events."),
            "backup": result.get("backup"), "installer_result": result}


def configuration_status(interpreter=None, preference_path=None):
    """Return only registered project configurations and the two global lifecycle scopes."""
    preference_path = preference_path or default_mode_config_path()
    state = _state(preference_path)
    interpreter = _interpreter_path(interpreter)
    events = state.get(_HOOK_EVENTS_KEY, {})
    if not isinstance(events, dict):
        events = {}
    projects = state.get(_PROJECTS_KEY, {})
    if not isinstance(projects, dict):
        projects = {}
    for provider, legacy_key in (("claude_code", "claude_permission_projects"),
                                 ("codex", "codex_permission_projects")):
        legacy = state.get(legacy_key, [])
        if not isinstance(legacy, list):
            continue
        for value in legacy:
            try:
                path = str(canonical_project_path(value))
            except (TypeError, ValueError):
                continue
            features = projects.setdefault(path, {}).setdefault(provider, [])
            if "approval" not in features:
                features.append("approval")
    rows = []
    for value, agents in sorted(projects.items()):
        try:
            project = canonical_project_path(value)
        except ValueError:
            continue
        integrations = {}
        for provider, features in agents.items() if isinstance(agents, dict) else ():
            if provider not in _PROVIDERS or not isinstance(features, list):
                continue
            integrations[provider] = {}
            for feature in features:
                if feature in _FEATURES:
                    key = f"{provider}:project:{project}"
                    try:
                        feature_status = _feature_status(
                            provider, feature, "project", project, interpreter, events.get(key, ()),
                            preference_path)
                        if feature == "approval":
                            source = "claude-code" if provider == "claude_code" else "codex"
                            feature_status["runtime_registered"] = project_is_registered(
                                project, source, preference_path)
                        integrations[provider][feature] = feature_status
                    except (OSError, ValueError):
                        integrations[provider][feature] = {
                            "status": "Update Required", "verified": False,
                            "trust": "Not verified", "scope": "project",
                            "feature": feature,
                            "path": str(project / (".claude/settings.local.json" if provider == "claude_code"
                                                   else ".codex/hooks.json")),
                            "message": "Project settings folder points outside this project. Repair it before installing."}
        if integrations:
            rows.append({"path": str(project), "integrations": integrations})
    globals_ = {}
    for provider in _PROVIDERS:
        key = f"{provider}:global:global"
        globals_[provider] = _feature_status(provider, "lifecycle", "global", None,
                                               interpreter, events.get(key, ()), preference_path)
    return {"projects": rows, "global": globals_, "trust_policy": "Hook trust is managed in Claude Code or Codex and is never changed by tinyPhos."}


def configure_agent(provider, feature, scope, operation, project=None, confirmed=False,
                    interpreter=None, claude_executable="claude", preference_path=None):
    """Serialize setting updates so overlapping local requests cannot race."""
    with _LOCK:
        return _configure_agent(provider, feature, scope, operation, project,
                                confirmed, interpreter, claude_executable, preference_path)
