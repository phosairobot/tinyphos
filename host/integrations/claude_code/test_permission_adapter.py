import json
import tempfile
import unittest
from pathlib import Path

from integrations.claude_code.permission_adapter import (
    decision_output, lifecycle_session_alias, normalize_cancel, normalize_request,
)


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
