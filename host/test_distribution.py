import importlib.util
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_distribution.py"
SPEC = importlib.util.spec_from_file_location("tinyphos_distribution", SCRIPT)
distribution = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(distribution)


class DistributionTests(unittest.TestCase):
    def test_release_manifest_contains_all_platform_launchers_and_previews(self):
        names = {path.as_posix() for path in distribution.collect_files()}
        expected = {
            "launchers/macos/Setup.command", "launchers/macos/Start.command", "launchers/macos/Stop.command",
            "launchers/windows/Setup.bat", "launchers/windows/Start.bat", "launchers/windows/Stop.bat",
            "launchers/linux/setup.sh", "launchers/linux/start.sh", "launchers/linux/stop.sh",
            "host/integrations/claude_code/hook_adapter.py", "host/dashboard/index.html",
            "host/host_version.py",
            "include/AgentIdentity.h", "src/graphics/AgentDisplay.cpp",
            "docs/previews/emotional-eyes-0.8.1.png", "docs/previews/agent-display-0.10.0.png",
            "docs/previews/multi-session-display-0.10.0.png",
            "docs/previews/control-center-m5.3-desktop.svg",
            "docs/previews/control-center-m5.3-mobile.svg",
            "test/test_agent_display.cpp", "test/test_eye_expressions.cpp",
            "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "assets/tinyphos-banner.svg",
            "assets/eyes/offline.svg", "assets/eyes/idle.svg", "assets/eyes/thinking.svg",
            "assets/eyes/working.svg", "assets/eyes/waiting-user.svg", "assets/eyes/done.svg",
            "assets/eyes/success.svg", "assets/eyes/error.svg", "assets/eyes/notification.svg",
        }
        self.assertTrue(expected.issubset(names))

    def test_readme_relative_links_resolve(self):
        root = SCRIPT.parents[1]
        readme = (root / "README.md").read_text(encoding="utf-8")
        links = re.findall(r"\[[^]]*\]\(([^)]+)\)", readme)
        for target in links:
            if target.startswith(("https://", "http://", "#")):
                continue
            path = target.split("#", 1)[0]
            self.assertTrue((root / path).exists(), f"Broken README link: {target}")

    def test_eye_assets_are_standalone_svg(self):
        root = SCRIPT.parents[1]
        paths = [root / "assets" / "tinyphos-banner.svg", *sorted((root / "assets" / "eyes").glob("*.svg"))]
        self.assertEqual(len(paths), 10)
        for path in paths:
            with self.subTest(path=path.name):
                tree = ET.parse(path)
                svg = tree.getroot()
                self.assertTrue(svg.tag.endswith("svg"))
                self.assertEqual(svg.attrib.get("viewBox"), "0 0 1200 360" if "banner" in path.name else "0 0 320 240")
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("<script", text.lower())
                self.assertNotRegex(text, r"(?:href|src)=['\"](?:https?:)?//")

    def test_windows_batch_launchers_resolve_root_and_call_existing_python_entries(self):
        launchers = {
            "Setup.bat": "setup.py",
            "Start.bat": "start.py",
            "Stop.bat": "stop.py",
        }
        for launcher, entry in launchers.items():
            with self.subTest(launcher=launcher):
                text = (SCRIPT.parents[1] / "launchers" / "windows" / launcher).read_text(encoding="utf-8")
                self.assertIn("%~dp0", text)
                self.assertIn(entry, text)
                self.assertIn("py -3", text)
                self.assertIn("Python 3.9 or newer was not found", text)

    def make_tree(self, root):
        files = {
            "README.md": "portable quick start\n",
            "setup.py": "import argparse\nargparse.ArgumentParser().parse_args()\n",
            "start.py": "# start wrapper\n",
            "stop.py": "# stop wrapper\n",
            "platformio.ini": "[env]\n",
            "include/AppConfig.h": "// source\n",
            "src/main.cpp": "// firmware\n",
            "host/bridge.py": "# host\n",
            "host/requirements.txt": "pyserial==3.5\n",
            "host/.venv/bin/python": "private environment\n",
            "host/bridge.log": "private log\n",
            "host/secrets.h": "private credential\n",
            "host/.env.local": "private token\n",
            "docs/previews/eyes.png": "png placeholder\n",
            "backups/tinyphos-0.7.1.tar.gz": "old archive\n",
            ".vscode/tasks.json": "{}\n",
            ".vscode/c_cpp_properties.json": "/Users/developer/private/path\n",
            "host/generated.pyc": "cache\n",
        }
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def test_collection_excludes_user_state_build_cache_and_old_archives(self):
        with tempfile.TemporaryDirectory(prefix="tinyPhos source ") as temp:
            root = Path(temp)
            self.make_tree(root)
            files = {path.as_posix() for path in distribution.collect_files(root)}
            self.assertIn("docs/previews/eyes.png", files)
            self.assertIn("host/bridge.py", files)
            self.assertNotIn("host/.venv/bin/python", files)
            self.assertNotIn("host/bridge.log", files)
            self.assertNotIn("host/secrets.h", files)
            self.assertNotIn("host/.env.local", files)
            self.assertNotIn("backups/tinyphos-0.7.1.tar.gz", files)
            self.assertNotIn(".vscode/c_cpp_properties.json", files)
            self.assertNotIn("host/generated.pyc", files)

    def test_archive_extracts_under_a_space_containing_path_and_setup_runs(self):
        with tempfile.TemporaryDirectory(prefix="tinyPhos build ") as temp:
            root = Path(temp) / "project with spaces"
            root.mkdir()
            self.make_tree(root)
            output = root / "dist" / "sample.zip"
            archive = distribution.build_archive(output, root)
            count = distribution.verify_archive(archive, root)
            self.assertGreater(count, 5)
            with ZipFile(archive) as zipped:
                names = zipped.namelist()
            self.assertTrue(all(name.startswith(distribution.ARCHIVE_ROOT + "/") for name in names))
            self.assertFalse(any("private" in name or "backups/" in name for name in names))
            self.assertFalse(any(name.lower().endswith((".bin", ".elf", ".uf2")) for name in names))

    def test_validator_rejects_development_absolute_path_leak(self):
        with tempfile.TemporaryDirectory(prefix="developer workspace ") as temp:
            root = Path(temp).resolve()
            self.make_tree(root)
            (root / "README.md").write_text(f"local={root}\n", encoding="utf-8")
            archive = distribution.build_archive(root / "dist" / "sample.zip", root)
            with self.assertRaisesRegex(RuntimeError, "Development-machine path"):
                distribution.verify_archive(archive, root)


if __name__ == "__main__":
    unittest.main()
