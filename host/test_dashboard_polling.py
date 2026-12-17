import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardPollingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for host-only installations")
    def test_permission_and_concurrency_regressions(self):
        result = subprocess.run(
            [shutil.which("node"), "--test", str(ROOT / "host" / "dashboard" / "test_polling.js")],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_backend_serves_dashboard_poller_and_m42_routes(self):
        bridge = (ROOT / "host" / "bridge.py").read_text(encoding="utf-8")
        dashboard = (ROOT / "host" / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn('self.path == "/dashboard/polling.js"', bridge)
        self.assertIn('self.path == "/api/v1/status"', bridge)
        self.assertIn('self.path == "/api/v1/permission-demo"', bridge)
        self.assertIn('<script src="/dashboard/polling.js"></script>', dashboard)

    def test_dashboard_has_persistent_accessible_theme_switch(self):
        dashboard = (ROOT / "host" / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="themeToggle"', dashboard)
        self.assertIn('aria-label="Switch to light theme"', dashboard)
        self.assertIn(':root[data-theme="light"]', dashboard)
        self.assertIn("localStorage.setItem('tinyPhosTheme'", dashboard)
        self.assertIn("$('themeToggle').onclick=", dashboard)

    def test_codex_interactive_approval_has_independent_dashboard_and_backend_control(self):
        bridge = (ROOT / "host" / "bridge.py").read_text(encoding="utf-8")
        dashboard = (ROOT / "host" / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn('status["codex_interactive_approval"] = permission_approval.status("codex")', bridge)
        self.assertIn('"/api/v1/codex-interactive-approval"', bridge)
        self.assertIn('"/api/v1/codex-permission"', bridge)
        self.assertIn('id="codexApprovalToggle"', dashboard)
        self.assertIn("renderCodexApproval(status.codex_interactive_approval||{})", dashboard)


if __name__ == "__main__":
    unittest.main()
