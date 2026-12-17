import threading
import time
import unittest

from lifecycle import LifecycleEvent
from permission_notifications import PermissionNotificationQueue


class PermissionNotificationTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.cleared = []
        self.queue = PermissionNotificationQueue(
            lambda request: self.sent.append(request),
            lambda request_id, session_id: self.cleared.append((request_id, session_id)),
            lambda: True, display_seconds=3)

    def request(self, **changes):
        request = {
            "source": "codex", "request_id": "p-notice123456789",
            "session_id": "cx-01234567890123456789",
            "lifecycle_session_id": "cx-012345678901234567890123",
            "agent": "CODEX", "tool_name": "Bash",
            "operation": "Review required", "description": "Review required",
            "project": "sample", "project_root": "/tmp/sample",
            "review_only": True, "presentation_category": "running_tests",
            "expires_in_s": 40,
        }
        request.update(changes)
        return request

    def wait_for(self, predicate, timeout=1.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(.002)
        return predicate()

    def test_notice_dispatch_is_asynchronous_and_has_no_decision_channel(self):
        entered = threading.Event()
        release = threading.Event()
        def delayed_send(request):
            entered.set()
            release.wait(1)
            self.sent.append(request)
        queue = PermissionNotificationQueue(delayed_send, lambda *_: None, lambda: True)
        started = time.monotonic()
        self.assertTrue(queue.enqueue(self.request()))
        self.assertLess(time.monotonic() - started, .02)
        self.assertTrue(entered.wait(.5))
        self.assertEqual(queue.status()["queued"], 0)
        self.assertFalse(queue.status()["displaying"])
        release.set()
        self.assertTrue(self.wait_for(lambda: queue.status()["displaying"]))

    def test_correlated_resolution_clears_display_and_unrelated_events_do_not(self):
        self.assertTrue(self.queue.enqueue(self.request()))
        self.assertTrue(self.wait_for(lambda: self.queue.status()["displaying"]))
        unrelated = LifecycleEvent("claude-code", "cc-other", "evt1",
                                   "turn_finished", "Stop")
        self.assertEqual(self.queue.on_lifecycle_event(unrelated), 0)
        matching = LifecycleEvent("codex", "cx-012345678901234567890123",
                                  "evt2", "turn_finished", "Stop")
        self.assertEqual(self.queue.on_lifecycle_event(matching), 1)
        self.assertTrue(self.wait_for(lambda: bool(self.cleared)))
        self.assertEqual(self.cleared[0], ("p-notice123456789", "cx-01234567890123456789"))

    def test_post_tool_use_clears_only_matching_tool_and_session(self):
        self.queue.enqueue(self.request(tool_name="Bash"))
        self.assertTrue(self.wait_for(lambda: self.queue.status()["displaying"]))
        wrong_tool = LifecycleEvent("codex", "cx-012345678901234567890123",
                                    "evt3", "tool_finished", "PostToolUse", tool_name="Read")
        self.assertEqual(self.queue.on_lifecycle_event(wrong_tool), 0)
        matching_tool = LifecycleEvent("codex", "cx-012345678901234567890123",
                                       "evt4", "tool_finished", "PostToolUse", tool_name="Bash")
        self.assertEqual(self.queue.on_lifecycle_event(matching_tool), 1)
        self.assertTrue(self.wait_for(lambda: bool(self.cleared)))

    def test_device_disconnect_discards_queued_notices_without_usb_cancel(self):
        started = threading.Event()
        release = threading.Event()
        def slow_send(_request):
            started.set()
            release.wait(1)
        queue = PermissionNotificationQueue(slow_send, lambda *_: self.cleared.append(True),
                                            lambda: False, display_seconds=2)
        queue.enqueue(self.request())
        self.assertTrue(started.wait(.5))
        queue.cancel_on_disconnect()
        release.set()
        self.assertTrue(self.wait_for(lambda: not queue.status()["displaying"]))
        self.assertEqual(self.cleared, [])


if __name__ == "__main__":
    unittest.main()
