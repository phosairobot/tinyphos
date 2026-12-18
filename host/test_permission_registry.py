import tempfile
import unittest
from pathlib import Path

from permission_approval import PermissionApprovalManager
from permission_registry import project_is_registered, set_project_registered
from preferences import load_preferences, update_preferences


class PermissionRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.project = self.root / "test-ui"
        self.other = self.root / "another" / "test-ui"
        self.project.mkdir()
        self.other.mkdir(parents=True)
        self.preferences = self.root / "host.json"
        self.manager = PermissionApprovalManager(
            lambda request: None, lambda *args: None, lambda: True, lambda: True,
            self.preferences)

    def tearDown(self):
        self.temporary.cleanup()

    def test_runtime_lookup_refreshes_by_canonical_absolute_project_identity(self):
        self.assertFalse(self.manager.project_installed(str(self.project)))
        set_project_registered(self.project, "claude-code", self.preferences, True, "2.1.400")
        self.assertTrue(self.manager.project_installed(str(self.project)))
        self.assertFalse(self.manager.project_installed(str(self.other)))
        self.assertFalse(project_is_registered(self.project.name, "claude-code", self.preferences))
        restarted = PermissionApprovalManager(
            lambda request: None, lambda *args: None, lambda: True, lambda: True,
            self.preferences)
        self.assertTrue(restarted.project_installed(str(self.project)))

    def test_uninstall_removes_only_selected_canonical_project_and_source(self):
        set_project_registered(self.project, "claude-code", self.preferences, True, "2.1.400")
        set_project_registered(self.other, "claude-code", self.preferences, True, "2.1.400")
        set_project_registered(self.project, "codex", self.preferences, True)
        set_project_registered(self.project, "claude-code", self.preferences, False)
        self.assertFalse(project_is_registered(self.project, "claude-code", self.preferences))
        self.assertTrue(project_is_registered(self.other, "claude-code", self.preferences))
        self.assertTrue(project_is_registered(self.project, "codex", self.preferences))
        preferences = load_preferences(self.preferences)
        self.assertEqual(preferences["claude_permission_hook_version"], "2.1.400")

    def test_symlink_alias_resolves_to_registered_project_without_basename_matching(self):
        alias = self.root / "project-alias"
        try:
            alias.symlink_to(self.project, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks are unavailable")
        set_project_registered(self.project, "claude-code", self.preferences, True, "2.1.400")
        self.assertTrue(project_is_registered(alias, "claude-code", self.preferences))
        self.assertFalse(project_is_registered(self.other, "claude-code", self.preferences))

    def test_relative_registry_entry_never_authorizes_a_project(self):
        update_preferences(self.preferences, claude_permission_projects=["test-ui"])
        self.assertFalse(self.manager.project_installed(str(self.project)))


if __name__ == "__main__":
    unittest.main()
