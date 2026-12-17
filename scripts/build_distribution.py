#!/usr/bin/env python3
"""Build and validate a source ZIP for non-developer tinyPhos users."""
from __future__ import annotations

import argparse
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


VERSION = "0.12.4-informative-permissions"
ARCHIVE_ROOT = f"tinyPhos-{VERSION}"
ROOT_ITEMS = (
    ".gitignore", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "platformio.ini",
    "setup.py", "start.py", "stop.py", "assets", "include", "src", "lib", "test",
    "host", "docs", "launchers", "scripts/build_distribution.py",
    ".vscode/tasks.json",
)
EXCLUDED_PARTS = {
    ".git", ".pio", ".pio-core", ".venv", "venv", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", "backups", "dist", "build", ".claude",
    ".codex", ".aws", ".agents",
}
EXCLUDED_NAMES = {"secrets.h", "secrets.json", "credentials.json", "settings.local.json",
                  "host.json", "token.json", "tokens.json", "auth.json", ".netrc",
                  ".bridge.pid", ".control.lock", "bridge.log", ".ds_store"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".log", ".zip", ".tar", ".tar.gz", ".tgz", ".tmp",
                     ".bak", ".pem", ".key", ".p12", ".pfx"}


def included(relative: Path) -> bool:
    parts = relative.parts
    name = relative.name.lower()
    if any(part.lower() in EXCLUDED_PARTS for part in parts):
        return False
    if (name in EXCLUDED_NAMES or name.startswith(("secrets.", "credentials."))
            or name.endswith(".tinyphos-backup")):
        return False
    if any(name.endswith(suffix) for suffix in EXCLUDED_SUFFIXES):
        return False
    if name.startswith(".env") or ".tinyphos-backup-" in name:
        return False
    return True


def collect_files(root=Path(__file__).resolve().parents[1]):
    root = Path(root).resolve()
    collected = set()
    for item in ROOT_ITEMS:
        candidate = root / item
        if not candidate.exists():
            continue
        candidates = [candidate] if candidate.is_file() else candidate.rglob("*")
        for path in candidates:
            if path.is_file() and not path.is_symlink():
                relative = path.relative_to(root)
                if included(relative):
                    collected.add(relative)
    return sorted(collected, key=lambda path: path.as_posix().lower())


def build_archive(output, root=Path(__file__).resolve().parents[1]):
    root = Path(root).resolve()
    output = Path(output)
    if not output.is_absolute():
        output = root / output
    output = output.resolve()
    files = collect_files(root)
    if not files:
        raise RuntimeError("No distributable project files were found")
    if output in {root / relative for relative in files}:
        raise ValueError("The output ZIP cannot overwrite a project source file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in files:
            source = root / relative
            archive.write(source, f"{ARCHIVE_ROOT}/{relative.as_posix()}")
    return output


def verify_archive(archive_path, source_root=Path(__file__).resolve().parents[1]):
    archive_path = Path(archive_path).resolve()
    source_root = Path(source_root).resolve()
    with ZipFile(archive_path, "r") as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise RuntimeError(f"ZIP CRC check failed for {bad_member}")
        names = archive.namelist()
        prefix = ARCHIVE_ROOT + "/"
        if not names or any(not name.startswith(prefix) for name in names):
            raise RuntimeError("ZIP entries are not contained beneath the expected distribution folder")
        for name in names:
            relative = PurePosixPath(name[len(prefix):])
            if not included(Path(*relative.parts)):
                raise RuntimeError(f"Excluded local artifact found in archive: {name}")
            if relative.is_absolute() or ".." in relative.parts:
                raise RuntimeError(f"Unsafe archive member path: {name}")
        prohibited_text = {str(source_root), str(Path.home())}
        for name in names:
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
                continue
            try:
                content = archive.read(name).decode("utf-8")
            except UnicodeDecodeError:
                continue
            for personal_path in prohibited_text:
                if personal_path and personal_path in content:
                    raise RuntimeError(f"Development-machine path found in archive member: {name}")

        archived_paths = {name[len(prefix):] for name in names}
        readme = archive.read(prefix + "README.md").decode("utf-8")
        references = re.findall(r"\[[^]]*\]\(([^)]+)\)", readme)
        references.extend(re.findall(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"']", readme, re.IGNORECASE))
        for reference in references:
            if reference.startswith(("https://", "http://", "#")):
                continue
            target = reference.split("#", 1)[0]
            resolved = posixpath.normpath(target)
            if resolved not in archived_paths or resolved.startswith("../"):
                raise RuntimeError(f"README link is missing from source ZIP: {reference}")

    with tempfile.TemporaryDirectory(prefix="tinyPhos extracted with spaces ") as temp_dir:
        extracted = Path(temp_dir) / ARCHIVE_ROOT
        with ZipFile(archive_path, "r") as archive:
            archive.extractall(temp_dir)
        if not (extracted / "setup.py").is_file() or not (extracted / "host" / "bridge.py").is_file():
            raise RuntimeError("Extracted distribution is missing its setup or host entry point")
        result = subprocess.run([sys.executable, str(extracted / "setup.py"), "--help"],
                                cwd=temp_dir, capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError(f"Extracted setup smoke test failed: {result.stderr.strip()}")
        return len(names)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="ZIP path (relative paths are relative to the project root)")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    output = Path(args.output) if args.output else Path("dist") / f"tinyPhos-{VERSION}.zip"
    if not output.is_absolute():
        output = root / output
    archive = build_archive(output, root)
    count = verify_archive(archive, root)
    print(f"Distribution ready: {archive}")
    print(f"Files: {count}; extracted setup smoke test: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
