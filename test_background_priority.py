"""Worker scheduling must never demote the foreground or promote a worker."""
from concurrent.futures import ThreadPoolExecutor
import os
import sys
import threading
import unittest
from unittest.mock import patch

import background_priority as priority


class BackgroundPriorityTests(unittest.TestCase):
    def setUp(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(self.pool.shutdown)

    def worker(self, nice):
        return self.pool.submit(priority.lower_current_worker, nice).result(timeout=5)

    def test_disabled_invalid_foreground_and_unsupported(self):
        with patch.object(priority, 'os') as kernel, patch.object(priority, 'sys') as runtime:
            runtime.platform = 'linux'
            self.assertIsNone(priority.lower_current_worker(10))
            for value in (None, 0, True, False, -1, 20, 1.5, '10'):
                self.assertIsNone(self.worker(value))
            runtime.platform = 'darwin'
            self.assertIsNone(self.worker(10))
            self.assertEqual(kernel.mock_calls, [])

    def test_native_thread_only_and_never_raise_priority(self):
        tid = self.pool.submit(threading.get_native_id).result(timeout=5)
        with patch.object(priority, 'os') as kernel, patch.object(priority, 'sys') as runtime:
            runtime.platform = 'linux'
            kernel.getpriority.side_effect = [0, 10, 10, 19]
            self.assertEqual(self.worker(10), 10)
            self.assertEqual(self.worker(10), 10)
            self.assertEqual(self.worker(1), 19)
            kernel.setpriority.assert_called_once_with(kernel.PRIO_PROCESS, tid, 10)

    def test_denied_or_unavailable_priority_keeps_job_running(self):
        with patch.object(priority, 'os') as kernel, patch.object(priority, 'sys') as runtime:
            runtime.platform = 'linux'
            kernel.getpriority.side_effect = [AttributeError(), 0]
            kernel.setpriority.side_effect = PermissionError()
            self.assertIsNone(self.worker(10))
            self.assertIsNone(self.worker(19))
            self.assertEqual(self.pool.submit(lambda: 42).result(timeout=5), 42)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux per-thread scheduling')
    def test_real_worker_leaves_parent_at_original_nice(self):
        def read_nice():
            return os.getpriority(os.PRIO_PROCESS, threading.get_native_id())

        main = read_nice()
        before = self.pool.submit(read_nice).result(timeout=5)
        effective = self.worker(10)
        if effective is None:
            self.skipTest('Scheduling unavailable')
        self.assertEqual(effective, max(10, before))
        self.assertEqual(self.pool.submit(read_nice).result(timeout=5), effective)
        self.assertEqual(read_nice(), main)
