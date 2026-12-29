import unittest
from contextlib import nullcontext
from unittest.mock import patch

from backend import scheduler


class _OneTickEvent:
    def __init__(self):
        self.wait_calls = 0

    def clear(self):
        self.wait_calls = 0

    def set(self):
        pass

    def wait(self, _timeout):
        self.wait_calls += 1
        return self.wait_calls > 1


class SchedulerTests(unittest.TestCase):
    def tearDown(self):
        scheduler.stop_scheduler()

    def test_scheduler_is_disabled_by_default(self):
        with patch.object(scheduler.settings, "ENABLE_SCHEDULER", False):
            scheduler.start_scheduler()
        self.assertFalse(scheduler._thread and scheduler._thread.is_alive())

    def test_opt_in_scheduler_starts_and_stops(self):
        with patch.object(scheduler.settings, "ENABLE_SCHEDULER", True):
            scheduler.start_scheduler()
            self.assertTrue(scheduler._thread and scheduler._thread.is_alive())
            scheduler.stop_scheduler()
        self.assertFalse(scheduler._thread and scheduler._thread.is_alive())

    def test_scheduler_runs_a_sync_without_an_api_request(self):
        stop_event = _OneTickEvent()
        db = object()
        with patch.object(scheduler.settings, "ENABLE_SCHEDULER", True), patch.object(
            scheduler, "_stop_event", stop_event
        ), patch.object(scheduler, "SessionLocal", return_value=nullcontext(db)), patch.object(
            scheduler, "sync_sources"
        ) as sync_sources:
            scheduler.start_scheduler()
            scheduler._thread.join(timeout=1)

        sync_sources.assert_called_once_with(db)
        self.assertFalse(scheduler._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
