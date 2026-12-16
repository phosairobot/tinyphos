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
            "hook_event_name": "PermissionRequest",
            "tool_name": "Bash",
            "tool_input": {"command": "printf tinyPhos-approval-test",
                           "description": "ignored user-provided description"},
            "permission_suggestions": [{"type": "addRules", "rules": []}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_native_fixture_is_reduced_to_correlated_minimum(self):
        request = normalize_request(self.fixture, self.project)
        self.assertEqual(request["source"], "claude-code")
        self.assertEqual(request["agent"], "CLAUDE_CODE")
        self.assertEqual(request["description"], "Bash: printf tinyPhos-approval-test")
        self.assertEqual(request["session_id"], "cc-" + lifecycle_session_alias("claude-session-fixture")[3:23])
        self.assertEqual(len(request["session_id"]), 23)
        self.assertEqual(len(request["lifecycle_session_id"]), 27)
        self.assertEqual(len(request["request_id"]), 17)
        self.assertNotIn("tool_input", request)
        self.assertNotIn("permission_suggestions", request)
        self.assertNotIn("transcript_path", request)
        self.assertEqual(request["expires_in_s"], 40)

    def test_unsupported_ambiguous_sensitive_or_expanded_requests_abstain(self):
        for change in (
            {"tool_name": "Read"},
            {"tool_input": {"command": "printf $SECRET"}},
            {"tool_input": {"command": "printf tinyPhos-approval-test; touch x"}},
            {"tool_input": {"command": "printf tinyPhos-approval-test", "cwd": "/tmp"}},
        ):
            fixture = dict(self.fixture)
            fixture.update(change)
            self.assertIsNone(normalize_request(fixture, self.project))
        self.assertIsNone(normalize_request([], self.project))
        self.assertIsNone(normalize_request(self.fixture, self.project / "missing"))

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
