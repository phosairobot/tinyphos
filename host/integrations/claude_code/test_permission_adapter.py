import json
import tempfile
import unittest
from pathlib import Path

from integrations.claude_code.permission_adapter import (
    decision_output, lifecycle_session_alias, normalize_cancel, normalize_request,
)
from integrations.claude_code.permission_classifier import PRESENTATION_LABELS, classify_presentation


class PermissionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        self.fixture = {
            "session_id": "claude-session-fixture",
            "cwd": str(self.project.resolve()),
            "hook_event_name": "PermissionRequest",
            "tool_name": "Bash",
            "tool_input": {"command": "git status --short",
                           "description": "ignored user-provided description"},
            "permission_suggestions": [{"type": "addRules", "rules": []}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_native_fixture_is_reduced_to_correlated_minimum(self):
        request = normalize_request(self.fixture, self.project)
        self.assertEqual(request["source"], "claude-code")
        self.assertEqual(request["agent"], "CLAUDE_CODE")
        self.assertEqual(request["classification"], "git_status_short")
        self.assertEqual(request["operation"], "git status --short")
        self.assertEqual(request["description"], request["operation"])
        self.assertEqual(request["project"], self.project.name)
        self.assertEqual(request["session_id"], "cc-" + lifecycle_session_alias("claude-session-fixture")[3:23])
        self.assertEqual(len(request["session_id"]), 23)
        self.assertEqual(len(request["lifecycle_session_id"]), 27)
        self.assertEqual(len(request["request_id"]), 17)
        self.assertNotIn("tool_input", request)
        self.assertNotIn("permission_suggestions", request)
        self.assertNotIn("transcript_path", request)
        self.assertEqual(request["expires_in_s"], 40)

    def test_unsupported_ambiguous_sensitive_or_expanded_requests_are_review_only(self):
        for change in (
            {"tool_input": {"command": "git status --short && touch x"}},
            {"tool_input": {"command": "git -C /tmp status --short"}},
            {"tool_input": {"command": "git diff --stat", "timeout": 3000}},
            {"tool_name": "Write", "tool_input": {"file_path": "src/main.py", "content": "..."}},
        ):
            fixture = dict(self.fixture)
            fixture.update(change)
            request = normalize_request(fixture, self.project)
            self.assertTrue(request["review_only"])
            self.assertEqual(request["classification"], "review_only")
            self.assertEqual(request["operation"], "Review required")
            self.assertIn(request["presentation_category"], {
                "other_operations", "shell_commands", "file_creation"})
            self.assertNotIn("tool_input", request)
        self.assertIsNone(normalize_request({**self.fixture, "cwd": "/tmp"}, self.project))
        self.assertIsNone(normalize_request([], self.project))
        self.assertIsNone(normalize_request(self.fixture, self.project / "missing"))

    def test_safe_directory_creation_displays_exact_project_relative_destination(self):
        for command in ("mkdir app", "mkdir -p src/my_app"):
            fixture = {**self.fixture, "tool_input": {"command": command}}
            request = normalize_request(fixture, self.project)
            self.assertFalse(request["review_only"])
            self.assertEqual(request["classification"], "mkdir_directory")
            self.assertEqual(request["operation"], command)
            self.assertEqual(request["project"], self.project.name)
            self.assertIsNone(request["presentation_category"])

    def test_presentation_categories_are_fixed_conservative_and_independent(self):
        cases = {
            "Read": ({"file_path": str(self.project / "private-token.txt")}, "file_reading"),
            "Edit": ({"file_path": str(self.project / "secret.py")}, "file_modification"),
            "Write": ({"file_path": str(self.project / "new.py"), "content": "API_KEY=private"}, "file_creation"),
            "Bash": ({"command": "python -m pytest -q"}, "running_tests"),
        }
        for tool, (tool_input, expected) in cases.items():
            payload = {**self.fixture, "tool_name": tool, "tool_input": tool_input}
            self.assertEqual(classify_presentation(payload, self.project), expected)
            request = normalize_request(payload, self.project)
            self.assertTrue(request["review_only"])
            self.assertEqual(request["operation"], "Review required")
            encoded = json.dumps(request).lower()
            self.assertNotIn("private-token.txt", encoded)
            self.assertNotIn("secret.py", json.dumps(request))
            self.assertNotIn("api_key", encoded)
            self.assertNotIn("content", request)

        commands = {
            "mkdir -p tmp": "directory_creation",
            "npm test": "running_tests",
            "cargo build": "building_projects",
            "python -m pip install requests": "installing_dependencies",
            "git commit -m private-message": "git_commit",
            "git push origin main": "git_push",
            "git pull origin main": "git_pull",
            "curl https://example.invalid/path?token=hidden": "network_requests",
            "python deploy --token hidden": "shell_commands",
            "unknown && git push": "other_operations",
        }
        for command, expected in commands.items():
            category = classify_presentation({**self.fixture, "tool_input": {"command": command}}, self.project)
            self.assertEqual(category, expected, command)
            self.assertIn(category, PRESENTATION_LABELS)

    def test_presentation_categories_do_not_expand_joystick_authorization(self):
        for command, expected_category in (
            ("pytest -q", "running_tests"),
            ("cargo build", "building_projects"),
            ("pip install package", "installing_dependencies"),
            ("git commit -m change", "git_commit"),
            ("git push origin main", "git_push"),
            ("git pull origin main", "git_pull"),
            ("curl https://example.invalid", "network_requests"),
        ):
            request = normalize_request({**self.fixture, "tool_input": {"command": command}}, self.project)
            self.assertTrue(request["review_only"], command)
            self.assertEqual(request["classification"], "review_only")
            self.assertEqual(request["presentation_category"], expected_category)
            self.assertEqual(request["operation"], "Review required")

    def test_directory_creation_classifier_rejects_escape_existing_or_ambiguous_paths(self):
        outside = self.project.parent / (self.project.name + "-outside")
        outside.mkdir()
        (self.project / "link").symlink_to(outside, target_is_directory=True)
        (self.project / "existing").mkdir()
        for command in ("mkdir ../outside", "mkdir /tmp/no", "mkdir -p link/escape",
                        "mkdir existing", "mkdir --help", "mkdir app other",
                        "mkdir -p .hidden"):
            request = normalize_request({**self.fixture, "tool_input": {"command": command}}, self.project)
            self.assertTrue(request["review_only"], command)
        outside.rmdir()

    def test_source_read_classification_requires_full_non_sensitive_in_project_path(self):
        source = self.project / "src" / "app.py"
        source.parent.mkdir()
        source.write_text("print('local source')", encoding="utf-8")
        fixture = {**self.fixture, "tool_name": "Read",
                   "tool_input": {"file_path": str(source)}}
        request = normalize_request(fixture, self.project)
        self.assertEqual(request["classification"], "read_source_file")
        self.assertEqual(request["operation"], "Read: src/app.py")
        self.assertEqual(request["project"], self.project.name)

        secret = self.project / ".env"
        secret.write_text("SECRET=not-forwarded", encoding="utf-8")
        fixture["tool_input"] = {"file_path": str(secret)}
        self.assertTrue(normalize_request(fixture, self.project)["review_only"])
        fixture["tool_input"] = {"file_path": str(self.project.parent / "outside.py")}
        self.assertTrue(normalize_request(fixture, self.project)["review_only"])

        scoped_fixture = {**fixture, "tool_input": {"file_path": str(source), "offset": 4, "limit": 12}}
        scoped = normalize_request(scoped_fixture, self.project)
        self.assertEqual(scoped["operation"], "Read: src/app.py L4-15")

        credentials = self.project / "config" / "credentials.txt"
        credentials.parent.mkdir()
        credentials.write_text("never forward", encoding="utf-8")
        fixture["tool_input"] = {"file_path": str(credentials)}
        self.assertTrue(normalize_request(fixture, self.project)["review_only"])

    def test_bash_allowlist_rejects_shell_operators_arguments_and_other_working_directories(self):
        for command in (
            "git status --short; rm -rf .",
            "git status --short && cat .env",
            "git status --short /tmp",
            "git config --list",
            "python -m pytest",
        ):
            fixture = {**self.fixture, "tool_input": {"command": command}}
            self.assertTrue(normalize_request(fixture, self.project)["review_only"])
        nested = self.project / "nested"
        nested.mkdir()
        fixture = {**self.fixture, "cwd": str(nested)}
        self.assertTrue(normalize_request(fixture, self.project)["review_only"])

    def test_long_operation_or_unrepresentable_project_abstains_instead_of_truncating(self):
        deep = self.project / "src" / ("a" * 32 + ".py")
        deep.parent.mkdir(exist_ok=True)
        deep.write_text("pass", encoding="utf-8")
        fixture = {**self.fixture, "tool_name": "Read",
                   "tool_input": {"file_path": str(deep)}}
        self.assertTrue(normalize_request(fixture, self.project)["review_only"])
        long_project = self.project / "this-project-name-will-not-fit"
        long_project.mkdir()
        long_label = normalize_request({**self.fixture, "cwd": str(long_project)}, long_project)
        self.assertTrue(long_label["review_only"])
        self.assertEqual(long_label["project"], "Project")

    def test_only_explicit_physical_allow_or_deny_produce_native_decisions(self):
        allow = json.loads(decision_output({"decision": "ALLOW_ONCE"}))
        deny = json.loads(decision_output({"decision": "DENY"}))
        self.assertEqual(allow["hookSpecificOutput"]["decision"], {"behavior": "allow"})
        self.assertEqual(deny["hookSpecificOutput"]["decision"]["behavior"], "deny")
        self.assertEqual(decision_output({"decision": "REVIEW_ON_COMPUTER"}), "")
        self.assertEqual(decision_output({"decision": "TIMED_OUT"}), "")
        self.assertEqual(decision_output(None), "")

    def test_documented_interrupt_and_session_end_cancel_by_pseudonymous_session(self):
        for name in ("Interrupt", "SessionEnd"):
            cancel = normalize_cancel({"hook_event_name": name,
                                       "session_id": "claude-session-fixture",
                                       "tool_input": {"must-not-forward": "x"}}, self.project)
            self.assertEqual(cancel["event"], name)
            self.assertEqual(cancel["session_id"], lifecycle_session_alias("claude-session-fixture"))
            self.assertEqual(set(cancel), {"event", "session_id", "project_root"})


if __name__ == "__main__":
    unittest.main()
