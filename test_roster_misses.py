"""Foreground lookup reuse cannot grant permission to request artwork."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import album_backgrounds
import artist_roster as roster


class RosterMissTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / 'artist-roster.sqlite3'
        roster.seed(self.root, ['Listed'], [('composer', 'Alias', 'Listed')])
        self.config = dict(album_background_use_artist_roster=True, album_background_generation_enabled=True,
                           album_background_use_key_file=True, reuse_artist_misses=True)
        self.art = album_backgrounds.Backgrounds(self.root, self.config)
        self.addCleanup(self.art.worker.shutdown)
        key = mock.patch.object(album_backgrounds, '_project_key', return_value='')
        self.key = key.start()
        self.addCleanup(key.stop)

    def lookup(self, name='Other', role='artist'):
        return self.art.lookup('qobuz:test', 'Album', 'Band', groups={role: [name]})

    def test_one_exact_miss_only_and_new_credits_checked(self):
        with mock.patch.object(roster, '_open', wraps=roster._open) as opened:
            for name in ('Other', 'Other', 'Another', 'Other', 'Alias', 'Alias'):
                self.lookup(name)
            self.assertEqual(opened.call_count, 4)
            self.lookup('Alias', 'composer')
            self.key.assert_called_once()
            self.assertEqual(opened.call_count, 5)

    def test_disabled_unless_boolean_true(self):
        for value in (None, 1, 'true', False):
            self.art = album_backgrounds.Backgrounds(self.root, dict(self.config, reuse_artist_misses=value))
            with self.art.worker, mock.patch.object(roster, '_open', wraps=roster._open) as opened:
                self.lookup()
                self.lookup()
                self.assertEqual(opened.call_count, 2)

    def test_additions_and_exclusions_observed_on_next_lookup(self):
        self.lookup()
        roster.seed(self.root, ['Other'])
        self.lookup()
        self.lookup()
        roster.exclude(self.root, 'Other')
        self.lookup()
        self.assertEqual(self.key.call_count, 2)

    def test_lock_and_failed_read_do_not_store_a_miss(self):
        with closing(sqlite3.connect(self.db)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            self.lookup('Listed')
            writer.rollback()
        with mock.patch.object(roster, '_open', side_effect=sqlite3.OperationalError):
            self.lookup('Listed')
        self.key.assert_not_called()
        self.lookup('Listed')
        self.key.assert_called_once()

    def test_sidecars_symlinks_or_changing_snapshot_bypass_reuse(self):
        groups = {'artist': ['Other']}
        self.lookup()
        for suffix in ('-journal', '-wal', '-shm'):
            sidecar = Path(str(self.db) + suffix)
            sidecar.touch()
            self.assertIsNone(roster.LastMiss.snapshot(self.db, groups))
            sidecar.unlink()
        link = self.root / 'link.sqlite3'
        link.symlink_to(self.db)
        self.assertIsNone(roster.LastMiss.snapshot(link, groups))
        with mock.patch.object(roster.LastMiss, 'snapshot', side_effect=['before', 'after']):
            self.lookup()
        self.assertIsNone(self.art.roster_miss.signature)

    def test_favorites_late_art_and_worker_recheck_survive_miss(self):
        self.lookup()
        self.key.return_value = 'synthetic'
        with mock.patch.object(self.art.favorites, 'matches', return_value=True), \
                mock.patch.object(self.art.worker, 'submit') as submit:
            self.lookup()
            submit.assert_called_once()
        # The favorite vanished before dispatch. Recheck the roster directly.
        with mock.patch.object(roster, '_open', wraps=roster._open) as opened, \
                mock.patch.object(album_backgrounds, 'fetch') as fetch:
            fn, *args = submit.call_args.args
            fn(*args)
            opened.assert_called_once()
            fetch.assert_not_called()
        image = self.art.path_for('qobuz:test')
        self.assertFalse(image.with_suffix('.attempt').exists())
        image.write_bytes(b'synthetic')
        self.assertEqual(self.lookup(), image)
