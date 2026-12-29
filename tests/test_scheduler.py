import unittest
from unittest.mock import patch

from backend import scheduler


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


if __name__ == "__main__":
    unittest.main()
