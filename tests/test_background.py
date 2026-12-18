import threading
import unittest
from unittest.mock import Mock

from ui.utils import BackgroundTasks


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.tasks = BackgroundTasks(self.root)
        self.addCleanup(self.tasks.shutdown)

    def test_burst_reuses_workers_and_stops_polling(self):
        worker_ids = set()
        done = Mock()
        futures = [self.tasks.submit(threading.get_ident, done) for _ in range(60)]
        for future in futures:
            worker_ids.add(future.result(timeout=3))
        self.assertNotIn(threading.get_ident(), worker_ids)
        self.assertLessEqual(len(worker_ids), 3)
        done.assert_not_called()
        self.root.after.assert_called_once()
        self.tasks.deliver()
        self.assertEqual(done.call_count, 60)
        self.assertFalse(self.tasks.pending)
        self.assertIsNone(self.tasks.timer)

    def test_failure_does_not_block_other_results(self):
        def fail():
            raise ValueError("Falha de teste")

        failed = Mock(side_effect=RuntimeError("Falha no ecrã"))
        success = Mock()
        first = self.tasks.submit(fail, failed)
        second = self.tasks.submit(lambda: 42, success)
        error = first.exception(timeout=3)
        second.result(timeout=3)
        self.tasks.deliver()
        failed.assert_called_once_with(None, error)
        self.root.report_callback_exception.assert_called_once()
        success.assert_called_once_with(42, None)

    def test_no_delivery_after_destroy(self):
        done = Mock()
        future = self.tasks.submit(lambda: 42, done)
        self.tasks.shutdown()
        self.root.after_cancel.assert_called_once()
        self.assertEqual(future.result(timeout=3), 42)
        self.tasks.deliver()
        done.assert_not_called()
        self.assertFalse(self.tasks.pending)
