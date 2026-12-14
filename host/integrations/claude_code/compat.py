"""Claude Code hook availability checked against local CLI version."""
import re


BASE_SUPPORTED_EVENTS = (
    "SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
    "PostToolUseFailure", "PermissionRequest", "PermissionDenied",
    "Notification", "SubagentStart", "SubagentStop", "TaskCompleted",
    "Stop", "StopFailure", "SessionEnd", "Elicitation", "ElicitationResult",
)
INTERRUPT_MIN_VERSION = (2, 1, 335)
MIN_VERIFIED_VERSION = (2, 1, 241)


def parse_version(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not match:
        raise ValueError("Could not parse Claude Code version")
    return tuple(int(part) for part in match.groups())


def supported_hook_events(version):
    version_tuple = parse_version(version) if isinstance(version, str) else tuple(version)
    if version_tuple < MIN_VERIFIED_VERSION:
        raise ValueError("Claude Code is older than the minimum hook set verified by tinyPhos (2.1.241)")
    events = list(BASE_SUPPORTED_EVENTS)
    if version_tuple >= INTERRUPT_MIN_VERSION:
        events.append("Interrupt")
    return tuple(events)
