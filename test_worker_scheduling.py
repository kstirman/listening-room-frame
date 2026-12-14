"""Exercise real worker dispatch without changing the test runner's priority."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import current_thread
from unittest import TestCase
from unittest.mock import patch

import album_backgrounds
import artist_roster
import music_catalog
from listening_stats import Ledger


class WorkerSchedulingTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.calls = []

        def observe(nice):
            self.calls.append((nice, current_thread()))

        priority = patch('background_priority.lower_current_worker', observe)
        priority.start()
        self.addCleanup(priority.stop)

    def test_roster_priority_runs_on_the_scheduled_thread(self):
        Ledger(self.root / 'listening-stats.sqlite3')
        artist_roster.seed(self.root, ['Example'])
        schedule = artist_roster.Schedule(
            self.root, {'artist_roster_refresh_days': 7, 'background_nice': 9})
        schedule.tick()
        schedule.worker.join(timeout=5)
        self.assertFalse(schedule.worker.is_alive())
        self.assertIsNotNone(artist_roster.status(self.root)['last_success'])
        self.assertEqual(self.calls, [(9, schedule.worker)])

    def test_catalog_refresh_only_lowers_the_due_worker(self):
        store = music_catalog.Store(self.root / 'catalog.sqlite3')
        (self.root / 'work-dates.json').write_text('[]')
        config = {'background_nice': 8}
        with patch.object(Path, 'home', return_value=self.root):
            store.last_sync -= 901
            store.refresh(config, self.root)
            self.assertTrue(store.sync_lock.acquire(timeout=5))
            store.sync_lock.release()
            store.refresh(config, self.root)
        self.assertEqual(store.document('work_dates'), [])
        self.assertEqual(len(self.calls), 1)
        nice, thread = self.calls[0]
        self.assertEqual(nice, 8)
        self.assertIsNot(thread, current_thread())

    def test_background_pool_sets_priority_once_on_first_use(self):
        backgrounds = album_backgrounds.Backgrounds(self.root, {'background_nice': 11})
        with backgrounds.worker as pool:
            self.assertEqual(self.calls, [])
            worker = pool.submit(current_thread).result(timeout=5)
            self.assertIs(pool.submit(current_thread).result(timeout=5), worker)
        self.assertEqual(self.calls, [(11, worker)])
