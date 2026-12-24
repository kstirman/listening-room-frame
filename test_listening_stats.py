from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from listening_stats import Ledger, Observer


class ListeningStatsTests(TestCase):
    def test_position_confirmation_and_restart_deduplication(self):
        with TemporaryDirectory() as root:
            ledger = Ledger(Path(root) / 'private.sqlite3')
            ident = ('qobuz', 'synthetic:1', 'synthetic')
            observer = Observer(ledger, min_seconds=10)
            observer.observe('PLAYING', ident, 0, 100, mono=100, wall=1000)
            observer.observe('PLAYING', ident, 0, 100, mono=105, wall=1005)
            self.assertEqual(ledger.summary(1, now=1020)['plays'], 0)
            observer.observe('PLAYING', ident, 5, 100, mono=110, wall=1010)
            observer.observe('PLAYING', ident, 10, 100, mono=115, wall=1015)
            observer.classify({'genre': ['Classical']})
            # A new track without a valid position must not relabel the previous event.
            observer.observe('PLAYING', ('local', 'another', 'album'), None, 100, mono=116, wall=1016)
            observer.classify({'genre': ['Jazz']})
            self.assertEqual(ledger.summary(1, now=1020)['plays'], 1)
            fresh = Observer(ledger, min_seconds=10)
            fresh.observe('PLAYING', ident, 10, 100, mono=116, wall=1016)
            fresh.observe('PLAYING', ident, 22, 100, mono=128, wall=1028)
            self.assertEqual(ledger.summary(1, now=1030)['plays'], 1)
            self.assertEqual(ledger.summary(1, now=1030)['leaders']['genre'], [('Classical', 1)])
