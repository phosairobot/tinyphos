"""Conservative classifier for operations fully reviewable on the small Wio display."""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from pathlib import PurePosixPath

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
SUPPORTED_CLASSIFICATIONS = {value[0] for value in SAFE_BASH.values()} | {
    "read_source_file", "mkdir_directory", "review_only",
}
REVIEW_OPERATION = "Review required"

# These presentation labels are intentionally fixed and contain no request data.
# They describe broad categories only and never grant joystick authorization.
PRESENTATION_LABELS = {
    "file_reading": "File reading",
    "file_creation": "File creation",
    "file_modification": "File modification",
    "directory_creation": "Directory creation",
    "running_tests": "Running tests",
    "building_projects": "Building projects",
    "installing_dependencies": "Installing dependencies",
    "git_commit": "Git commit",
    "git_push": "Git push",
    "git_pull": "Git pull",
    "network_requests": "Network requests",
    "shell_commands": "Shell commands",
    "other_operations": "Other operations",
}


def classify_presentation(payload, project_root=None):
    """Classify only the broad presentation category; never authorizes an action."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PermissionRequest":
        return "other_operations"
    tool, args = payload.get("tool_name"), payload.get("tool_input")
    if not isinstance(args, dict):
        return "other_operations"
    if tool == "Read":
        return "file_reading"
    if tool == "Edit":
        return "file_modification"
    if tool == "Write":
        # A write can create or overwrite. Distinguish only with a verified,
        # project-local path; otherwise use the intentionally broad category.
        raw = args.get("file_path")
        try:
            root = _resolve_project(project_root)
            path = Path(raw).expanduser().resolve(strict=False)
            if root is not None and path.is_relative_to(root):
                return "file_modification" if path.exists() else "file_creation"
        except (OSError, RuntimeError, TypeError, ValueError):
            pass
        return "other_operations"
    if tool != "Bash" or set(args) - {"command", "description"}:
        return "other_operations"
    command = args.get("command")
    if not isinstance(command, str) or not command or len(command) > 160:
        return "other_operations"
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return "other_operations"
    # Shell syntax makes the operation summary ambiguous. Never infer one half
    # of a compound command from its first token.
    if not tokens or any(re.search(r"[;&|<>`$]", token) for token in tokens):
        return "other_operations"
    executable = Path(tokens[0]).name.lower()
    args_lower = [token.lower() for token in tokens[1:]]
    if executable in {"mkdir"}:
        return "directory_creation"
    if executable == "git" and args_lower:
        return {"commit": "git_commit", "push": "git_push", "pull": "git_pull"}.get(
            args_lower[0], "shell_commands")
    if executable in {"curl", "wget"}:
        return "network_requests"
    if ((executable in {"pytest", "tox", "nox"})
            or (executable in {"python", "python3", "py"} and args_lower[:2] in
                (["-m", "pytest"], ["-m", "unittest"]))
            or (executable in {"npm", "pnpm", "yarn"} and "test" in args_lower)
            or (executable == "cargo" and args_lower[:1] == ["test"])):
        return "running_tests"
    if ((executable == "cargo" and args_lower[:1] == ["build"])
            or (executable in {"make", "cmake", "gradle", "mvn"})
            or (executable in {"npm", "pnpm", "yarn"} and "build" in args_lower)):
        return "building_projects"
    if ((executable in {"pip", "pip3"} and args_lower[:1] == ["install"])
            or (executable in {"python", "python3", "py"} and args_lower[:2] in
                (["-m", "pip"], ["-m", "pip3"]) and "install" in args_lower)
            or (executable in {"npm", "pnpm", "yarn", "brew"}
                and any(token in {"install", "add"} for token in args_lower))):
        return "installing_dependencies"
    if executable in {"cat", "head", "tail", "less", "more"}:
        return "file_reading"
    # A recognized shell tool is still only a summary, never an authorization.
    return "shell_commands"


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


def _mkdir_classification(command, cwd, root):
    if cwd != root:
        return None
    try:
        tokens = tuple(shlex.split(command, posix=True))
    except ValueError:
        return None
    if len(tokens) == 2 and tokens[0] == "mkdir":
        parents, raw_path = False, tokens[1]
        option = ""
    elif len(tokens) == 3 and tokens[:2] == ("mkdir", "-p"):
        parents, raw_path = True, tokens[2]
        option = " -p"
    else:
        return None
    if (not raw_path or "\\" in raw_path or raw_path.startswith(("/", "-"))
            or any(not re.fullmatch(r"[A-Za-z0-9._-]+", part)
                   or part in (".", "..") or part.startswith(".")
                   for part in raw_path.split("/"))):
        return None
    relative = PurePosixPath(raw_path)
    if not relative.parts or len(raw_path) > 30:
        return None
    try:
        target = cwd.joinpath(*relative.parts)
        # Refuse symlink traversal so the displayed project-relative target
        # always names the directory that the exact command would create.
        cursor = root
        for part in relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                return None
        resolved_target = target.resolve(strict=False)
        resolved_target.relative_to(root)
        if resolved_target.exists() or resolved_target.is_symlink():
            return None
        if not parents and not target.parent.is_dir():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    operation = f"mkdir{option} {relative.as_posix()}"
    if not _displayable(operation, MAX_OPERATION_CHARS):
        return None
    return {"classification": "mkdir_directory", "operation": operation}


def _classify_authorization(payload, project_root):
    """Return the pre-existing narrow authorization classification."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PermissionRequest":
        return None
    root = _resolve_project(project_root)
    if root is None:
        return None
    tool_name, tool_input = payload.get("tool_name"), payload.get("tool_input")
    cwd = payload.get("cwd")
    try:
        actual_cwd = Path(cwd).expanduser().resolve(strict=True)
        actual_cwd.relative_to(root)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    project = _project_label(root) or "Project"
    fallback = {"classification": "review_only", "operation": REVIEW_OPERATION,
                "project": project, "review_only": True}
    if not isinstance(tool_input, dict) or not isinstance(tool_name, str):
        return fallback
    if tool_name == "Bash":
        if set(tool_input) - {"command", "description"}:
            return fallback
        command = tool_input.get("command")
        if isinstance(command, str) and len(command) <= 160:
            if actual_cwd == root:
                try:
                    found = SAFE_BASH.get(tuple(shlex.split(command, posix=True)))
                except ValueError:
                    found = None
                if found is not None and _project_label(root) is not None:
                    return {"classification": found[0], "operation": found[1],
                            "project": project, "review_only": False}
            found = _mkdir_classification(command, actual_cwd, root)
            if found is not None and _project_label(root) is not None:
                return {**found, "project": project, "review_only": False}
    if tool_name == "Read":
        found = _read_classification(tool_input, root)
        if found is not None and _project_label(root) is not None:
            return {**found, "project": project, "review_only": False}
    return fallback


def classify_permission(payload, project_root):
    """Combine independent presentation metadata with unchanged authorization."""
    authorization = _classify_authorization(payload, project_root)
    if authorization is None:
        return None
    result = dict(authorization)
    if result["review_only"]:
        result["presentation_category"] = classify_presentation(payload, project_root)
    else:
        # Exact allowlisted scope continues to be displayed as-is.
        result["presentation_category"] = None
    return result


def classification_is_supported(classification):
    return isinstance(classification, str) and classification in SUPPORTED_CLASSIFICATIONS


def operation_matches_classification(classification, operation):
    if not isinstance(operation, str) or not _displayable(operation, MAX_OPERATION_CHARS):
        return False
    labels = {kind: label for kind, label in SAFE_BASH.values()}
    if classification in labels:
        return operation == labels[classification]
    if classification == "mkdir_directory":
        return (re.fullmatch(r"mkdir(?: -p)? [A-Za-z0-9_./-]+", operation) is not None
                and len(operation) <= MAX_OPERATION_CHARS
                and all(part not in ("", ".", "..") and not part.startswith(".")
                        for part in operation.split(" ")[-1].split("/")))
    if classification == "review_only":
        return operation == REVIEW_OPERATION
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
