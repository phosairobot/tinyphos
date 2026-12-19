import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardPollingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for host-only installations")
    def test_dashboard_regressions(self):
        version = subprocess.run([shutil.which("node"), "--version"], capture_output=True,
                                 text=True, timeout=5).stdout.lstrip("v").split(".")
        if not version or int(version[0]) < 18:
            self.skipTest("Node.js 18+ is required for the built-in dashboard test runner")
        result = subprocess.run(
            [shutil.which("node"), "--test", str(ROOT / "host" / "dashboard" / "test_dashboard.js")],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_backend_serves_status_and_keeps_permission_demo_internal(self):
        bridge = (ROOT / "host" / "bridge.py").read_text(encoding="utf-8")
        dashboard = (ROOT / "host" / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn('self.path == "/api/v1/status"', bridge)
        self.assertIn('self.path == "/api/v1/permission-demo"', bridge)
        self.assertNotIn('<script src="/dashboard/polling.js"></script>', dashboard)
        for internal in ('testClaudeEvent', 'testCodexEvent', 'permissionCreate', 'usb_queue_depth', 'request_id'):
            self.assertNotIn(internal, dashboard)
        # Session aliases travel only as opaque focus correlation values; the
        # dashboard never renders them as text or writes them to DOM attributes.
        self.assertNotIn('textContent=session.session_id', dashboard)
        self.assertNotIn('data-session-id', dashboard)
        self.assertIn("setInterval(refreshStatus,1500)", dashboard)
        self.assertNotIn("setInterval(pollPermission", dashboard)
        self.assertIn('<dialog id="settingsDialog"', dashboard)
        self.assertNotIn('<h2>Agent activity</h2>', dashboard)
        self.assertIn('id="permissionActivity"', dashboard)
        self.assertIn('id="settingsButton"', dashboard)
        main_dashboard = dashboard.split('<dialog id="settingsDialog"', 1)[0]
        self.assertNotIn('Trust review required', main_dashboard)
        self.assertNotIn('Trust Review Required', main_dashboard)
        self.assertIn("/api/v1/agent-configuration/project-picker", dashboard)
        self.assertIn("window.confirm", dashboard)
        self.assertIn("data-agent-action=", dashboard)
        self.assertNotIn('type="file"', dashboard)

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
        self.assertIn("renderApproval('codex',codexApproval,'Codex')", dashboard)
        self.assertIn("PROJECT_NOT_INSTALLED:'Open Settings, select this project, and install or repair its Approval hook.'", dashboard)


if __name__ == "__main__":
    unittest.main()
