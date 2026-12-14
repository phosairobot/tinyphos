"""Install or remove only tinyPhos entries in Codex native hooks.json files."""
import argparse
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ADAPTER = Path(__file__).with_name("hook_adapter.py")
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
          "PermissionRequest", "Stop", "SessionEnd", "Interrupt")


def config_path(scope, project=None, home=None, environ=None):
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else Path(home)
    if scope == "project":
        if project is None: raise ValueError("project path required")
        return Path(project).resolve() / ".codex" / "hooks.json"
    codex_home = Path(environ.get("CODEX_HOME", home / ".codex")).expanduser()
    return codex_home / "hooks.json"


def _owned(entry):
    return isinstance(entry, dict) and "hook_adapter.py" in str(entry.get("command", ""))


def update_file(path, install):
    path = Path(path)
    if path.exists():
        try: data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc: raise ValueError(f"Invalid Codex hooks file: {path}") from exc
        if not isinstance(data, dict): raise ValueError("hooks.json must contain a JSON object")
    else: data = {}
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict): raise ValueError("hooks must be a JSON object")
    if install:
        if not any(_owned(entry) for groups in hooks.values() if isinstance(groups, list)
                   for group in groups if isinstance(group, dict)
                   for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list)):
            py = sys.executable
            command = shlex.quote(py) + " " + shlex.quote(str(ADAPTER))
            for name in EVENTS:
                groups = hooks.setdefault(name, [])
                if not isinstance(groups, list): raise ValueError(f"{name} must be an array")
                groups.append({"hooks": [{"type": "command", "command": command,
                                          "commandWindows": f'"{py}" "{ADAPTER}"', "timeout": 2}]})
    else:
        for name in list(hooks):
            groups = hooks.get(name)
            if not isinstance(groups, list): continue
            new_groups = []
            for group in groups:
                if not isinstance(group, dict): new_groups.append(group); continue
                entries = group.get("hooks", [])
                if isinstance(entries, list):
                    group["hooks"] = [entry for entry in entries if not _owned(entry)]
                if group.get("hooks"): new_groups.append(group)
            if new_groups: hooks[name] = new_groups
            else: hooks.pop(name, None)
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".tinyphos-backup"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("install", "uninstall", "verify"))
    parser.add_argument("--scope", choices=("project", "global"), required=True)
    parser.add_argument("--project")
    parser.add_argument("--yes", action="store_true", help="confirm a global configuration change")
    parser.add_argument("--yes", action="store_true", help="confirm a global configuration change")
    parser.add_argument("--yes", action="store_true", help="confirm a global configuration change")
    args = parser.parse_args(argv)
    path = config_path(args.scope, args.project)
    if args.scope == "project" and (not args.project or not Path(args.project).is_dir()):
        parser.error("--project must be an existing directory")
    if args.scope == "global" and args.operation in ("install", "uninstall") and not args.yes:
        try:
            answer = input(f"{args.operation.title()} tinyPhos Codex hooks globally at {path}? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt): answer = ""
        if answer not in ("y", "yes"):
            print("Canceled; no settings changed.")
            return 0
    if args.scope == "global" and args.operation in ("install", "uninstall") and not args.yes:
        try:
            answer = input(f"{args.operation.title()} tinyPhos Codex hooks globally at {path}? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt): answer = ""
        if answer not in ("y", "yes"):
            print("Canceled; no settings changed.")
            return 0
    if args.scope == "global" and args.operation in ("install", "uninstall") and not args.yes:
        try:
            answer = input(f"{args.operation.title()} tinyPhos Codex hooks globally at {path}? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt): answer = ""
        if answer not in ("y", "yes"):
            print("Canceled; no settings changed.")
            return 0
    try:
        if args.operation == "verify":
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            found = any(_owned(entry) for groups in data.get("hooks", {}).values() if isinstance(groups, list)
                        for group in groups if isinstance(group, dict)
                        for entry in group.get("hooks", []) if isinstance(group.get("hooks", []), list))
            print(f"{'Configured' if found else 'Not configured'}: {path}")
            return 0 if found else 1
        update_file(path, args.operation == "install")
        print(f"Updated: {path}")
        return 0
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr); return 2


if __name__ == "__main__": raise SystemExit(main())
