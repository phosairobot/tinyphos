"""Conservative classifier for operations fully reviewable on the small Wio display."""
from __future__ import annotations

import re
import shlex
from pathlib import Path

MAX_OPERATION_CHARS = 39
MAX_PROJECT_CHARS = 19
SOURCE_SUFFIXES = {
    ".c", ".cc", ".cpp", ".css", ".go", ".h", ".hpp", ".html", ".java",
    ".js", ".jsx", ".md", ".py", ".rs", ".sh", ".sql", ".svg", ".toml",
    ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml",
}
SENSITIVE_SEGMENT = re.compile(
    r"(^|[._-])(secret|secrets|credential|credentials|token|password|passwd|private|apikey|api_key|auth)([._-]|$)",
    re.IGNORECASE,
)
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".crt", ".cer", ".db", ".sqlite", ".sqlite3"}

# The value is a stable classification ID, and the label is exactly what is
# shown on the Wio. These commands are read-only and accept no shell operators.
SAFE_BASH = {
    ("git", "status"): ("git_status", "git status"),
    ("git", "status", "--short"): ("git_status_short", "git status --short"),
    ("git", "status", "--porcelain"): ("git_status_porcelain", "git status --porcelain"),
    ("git", "diff", "--stat"): ("git_diff_stat", "git diff --stat"),
    ("git", "diff", "--name-only"): ("git_diff_names", "git diff --name-only"),
    ("pwd",): ("pwd", "pwd"),
}
SUPPORTED_CLASSIFICATIONS = {value[0] for value in SAFE_BASH.values()} | {"read_source_file"}


def _displayable(value, maximum):
    return (isinstance(value, str) and 1 <= len(value) <= maximum
            and value.isascii() and all(32 <= ord(char) < 127 for char in value))


def _project_label(root):
    name = root.name
    if not _displayable(name, MAX_PROJECT_CHARS) or name.startswith("."):
        return None
    return name


def _resolve_project(project_root):
    try:
        root = Path(project_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    return root if root.is_dir() else None


def _read_classification(tool_input, root):
    if set(tool_input) - {"file_path", "offset", "limit"}:
        return None
    raw_path = tool_input.get("file_path")
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        return None
    try:
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            return None
        resolved = candidate.resolve(strict=True)
        if not resolved.is_file():
            return None
        relative = resolved.relative_to(root).as_posix()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    parts = relative.split("/")
    basename = parts[-1]
    if (any(part.startswith(".") or SENSITIVE_SEGMENT.search(part) for part in parts)
            or Path(basename).suffix.lower() in SENSITIVE_SUFFIXES
            or Path(basename).suffix.lower() not in SOURCE_SUFFIXES
            or not _displayable(relative, MAX_OPERATION_CHARS - len("Read: "))
            or any(char.isspace() for char in relative)):
        return None

    operation = f"Read: {relative}"
    offset, limit = tool_input.get("offset"), tool_input.get("limit")
    if offset is not None or limit is not None:
        if (type(offset) is not int or type(limit) is not int
                or offset < 1 or limit < 1 or limit > 100):
            return None
        operation = f"Read: {relative} L{offset}-{offset + limit - 1}"
    if not _displayable(operation, MAX_OPERATION_CHARS):
        return None
    return {"classification": "read_source_file", "operation": operation}


def classify_permission(payload, project_root):
    """Return display-safe metadata, or None so Claude keeps its own approval flow."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PermissionRequest":
        return None
    root = _resolve_project(project_root)
    if root is None:
        return None
    project = _project_label(root)
    if project is None:
        return None

    tool_name, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if tool_name == "Bash":
        if set(tool_input) - {"command", "description"}:
            return None
        cwd = payload.get("cwd")
        try:
            actual_cwd = Path(cwd).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, TypeError, ValueError):
            return None
        if actual_cwd != root:
            return None
        command = tool_input.get("command")
        if not isinstance(command, str) or len(command) > 160:
            return None
        try:
            tokens = tuple(shlex.split(command, posix=True))
        except ValueError:
            return None
        found = SAFE_BASH.get(tokens)
        if found is None:
            return None
        return {"classification": found[0], "operation": found[1], "project": project}
    if tool_name == "Read":
        found = _read_classification(tool_input, root)
        if found is None:
            return None
        return {**found, "project": project}
    return None


def classification_is_supported(classification):
    return isinstance(classification, str) and classification in SUPPORTED_CLASSIFICATIONS


def operation_matches_classification(classification, operation):
    if not isinstance(operation, str) or not _displayable(operation, MAX_OPERATION_CHARS):
        return False
    labels = {kind: label for kind, label in SAFE_BASH.values()}
    if classification in labels:
        return operation == labels[classification]
    if classification != "read_source_file" or not operation.startswith("Read: "):
        return False
    match = re.fullmatch(r"Read: ([A-Za-z0-9_./-]+?)(?: L([1-9][0-9]*)-([1-9][0-9]*))?", operation)
    if not match:
        return False
    relative = match.group(1)
    parts = relative.split("/")
    if (relative.startswith("/") or any(part in ("", ".", "..") or part.startswith(".")
                                           or SENSITIVE_SEGMENT.search(part) for part in parts)
            or Path(parts[-1]).suffix.lower() not in SOURCE_SUFFIXES
            or Path(parts[-1]).suffix.lower() in SENSITIVE_SUFFIXES):
        return False
    if match.group(2) is not None:
        return int(match.group(3)) >= int(match.group(2)) and int(match.group(3)) - int(match.group(2)) <= 99
    return True
