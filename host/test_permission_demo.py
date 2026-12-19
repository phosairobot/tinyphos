import time
import unittest

from permission_demo import PermissionDemo


class PermissionDemoTests(unittest.TestCase):
    def test_choice_requires_explicit_confirmation_and_is_correlated(self):
        demo = PermissionDemo()
        request = demo.create()
        self.assertEqual(request["status"], "PENDING")
        self.assertTrue(request["request_id"])
        self.assertTrue(request["session_id"])
        with self.assertRaisesRegex(ValueError, "select an option"):
            demo.confirm(request["request_id"])
        selected = demo.select(request["request_id"], "ALLOW_ONCE")
        self.assertEqual(selected["status"], "PENDING")
        self.assertIsNone(selected["result"])
        confirmed = demo.confirm(request["request_id"])
        self.assertEqual(confirmed["status"], "COMPLETED")
        self.assertEqual(confirmed["result"], "ALLOW_ONCE")

    def test_deny_and_review_are_distinct_display_only_choices(self):
        demo = PermissionDemo()
        for choice in ("DENY", "REVIEW_ON_COMPUTER"):
            request = demo.create()
            demo.select(request["request_id"], choice)
            self.assertEqual(demo.confirm(request["request_id"])["result"], choice)

    def test_request_ids_are_required_and_untrusted_choice_is_rejected(self):
        demo = PermissionDemo()
        request = demo.create()
        with self.assertRaisesRegex(ValueError, "unknown permission request"):
            demo.select("wrong-id", "DENY")
        with self.assertRaisesRegex(ValueError, "unsupported permission choice"):
            demo.select(request["request_id"], "ALLOW_ALWAYS")

    def test_cancel_timeout_and_new_request(self):
        demo = PermissionDemo(timeout_seconds=0.01)
        request = demo.create()
        with self.assertRaisesRegex(RuntimeError, "already pending"):
            demo.create()
        time.sleep(0.02)
        self.assertEqual(demo.status()["status"], "TIMED_OUT")
        request = demo.create()
        self.assertEqual(demo.cancel(request["request_id"])["status"], "CANCELLED")

    def test_device_response_must_match_pending_request_and_session(self):
        demo = PermissionDemo()
        request = demo.create("CLAUDE_CODE")
        demo.mark_device_sent(request["request_id"])
        wrong = {"type": "permission_response", "request_id": request["request_id"],
                 "session_id": "another-session", "choice": "allow_once"}
        with self.assertRaisesRegex(ValueError, "stale or mismatched"):
            demo.handle_device_message(wrong)
        correct = {**wrong, "session_id": request["session_id"]}
        self.assertEqual(demo.handle_device_message(correct)["result"], "ALLOW_ONCE")
        with self.assertRaisesRegex(ValueError, "stale or mismatched"):
            demo.handle_device_message(correct)

    def test_disconnect_cancels_only_device_pending_request(self):
        demo = PermissionDemo()
        request = demo.create()
        demo.mark_device_sent(request["request_id"])
        self.assertEqual(demo.cancel_on_disconnect()["status"], "CANCELLED")


if __name__ == "__main__":
    unittest.main()
