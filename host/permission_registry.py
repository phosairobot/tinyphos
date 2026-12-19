"""Canonical project authorization registry for native permission adapters."""
from __future__ import annotations

from pathlib import Path

from preferences import load_preferences, update_preferences


_SOURCES = {
    "claude-code": ("claude_permission_projects", "claude_permission_hook_version"),
    "codex": ("codex_permission_projects", "codex_permission_hook_version"),
}


def canonical_project_path(value):
    if not isinstance(value, (str, Path)):
        return None
    try:
        raw = Path(value).expanduser()
        if not raw.is_absolute():
            return None
        path = raw.resolve(strict=True)
        return path if path.is_dir() else None
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def project_is_registered(project, source, preference_path):
    config = _SOURCES.get(source)
    canonical = canonical_project_path(project)
    if not config or canonical is None:
        return False
    projects = load_preferences(preference_path).get(config[0], [])
    if not isinstance(projects, list):
        return False
    return any(canonical_project_path(value) == canonical for value in projects)


def set_project_registered(project, source, preference_path, installed, hook_version=None):
    config = _SOURCES.get(source)
    canonical = canonical_project_path(project)
    if not config or canonical is None:
        raise ValueError("Project authorization requires an existing canonical project folder.")
    projects_key, version_key = config
    preferences = load_preferences(preference_path)
    values = preferences.get(projects_key, [])
    values = values if isinstance(values, list) else []
    kept = []
    for value in values:
        registered = canonical_project_path(value)
        if registered != canonical:
            if isinstance(value, str):
                kept.append(value)
    if installed:
        kept.append(str(canonical))
    updates = {projects_key: sorted(set(kept))}
    if installed:
        if hook_version is not None:
            updates[version_key] = hook_version
        elif source == "codex":
            updates[version_key] = "native PermissionRequest hooks"
    elif not updates[projects_key]:
        updates[version_key] = None
    update_preferences(preference_path, **updates)
