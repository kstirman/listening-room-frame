"""Synthetic listening events and private artist roster behavior."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

import artist_roster as ar
from listening_stats import Ledger


DAY = 86400
NOW = int(datetime(2025, 1, 8, 12, tzinfo=timezone.utc).timestamp())


class ArtistRosterTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / 'listening-stats.sqlite3'
        self.ledger = Ledger(self.path)
        self.aliases = [('composer', 'Example', 'Alex Example')]
        ar.seed(self.root, ['Alex Example'], self.aliases)

    def play(self, label, times, albums=1, roles=('performer',)):
        for i, stamp in enumerate(times):
            album = self.ledger.key('album', 'qobuz', label, str(i % albums))
            track = self.ledger.key('track', 'qobuz', album, str(i))
            self.ledger.record(stamp, track, album, 'qobuz')
            self.ledger.classify(track, {role: [label] for role in roles})

    def test_album_rule_is_lifetime_and_counts_distinct_albums(self):
        old = [NOW - (200 + i) * DAY for i in range(10)]
        self.play('Many Editions', old, 10, ('composer',))
        self.play('Repeated Edition', old, 9)
        self.play('Example Genre', old, 10, ('genre',))
        self.assertEqual(ar.refresh(self.root, now=NOW), 1)
        self.assertTrue(ar.matches(self.root, {'composer': ['Many Editions']}))
        self.assertEqual(ar.status(self.root)['artists'], 2)

    def test_repeat_rule_counts_each_event_once_and_ignores_stale_plays(self):
        times = [NOW - DAY * (1 + i % 5) - i for i in range(25)]
        self.play('Repeat Ensemble', times)
        self.play('Two Roles', times[:-1], roles=('composer', 'performer'))
        self.play('Old Sessions', times[:-1] + [NOW - 91 * DAY])
        self.play('Few Days', [NOW - DAY * (1 + i % 4) - i for i in range(25)])
        self.assertEqual(ar.refresh(self.root, now=NOW), 1)
        self.assertTrue(ar.matches(self.root, {'performer': ['Repeat Ensemble']}))
        self.assertEqual(ar.refresh(self.root, now=NOW + 180 * DAY), 0)
        self.assertEqual(ar.status(self.root)['artists'], 2)

    def test_local_calendar_days_cross_utc_midnight(self):
        start = NOW - 7 * DAY
        # Five UTC dates cover four local dates, and vice versa.
        early = [start + h * 3600 for h in (4, 28, 52, 76, 86)]
        late = [start + h * 3600 for h in (-10, 4, 28, 52, 76)]
        self.play('Four Local Dates', early * 5)
        self.play('Five Local Dates', late * 5)
        self.assertEqual(ar.refresh(self.root, now=NOW, timezone='America/Los_Angeles'), 1)
        self.assertTrue(ar.matches(self.root, {'performer': ['Five Local Dates']}))

    def test_aliases_are_role_specific_and_exclusions_survive_reseeding(self):
        self.assertTrue(ar.matches(self.root, {'composer': ['Example']}))
        self.assertFalse(ar.matches(self.root, {'performer': ['Example']}))
        self.assertFalse(ar.matches(self.root, {'genre': ['Alex Example']}))
        times = [NOW - (1 + i) * DAY for i in range(10)]
        self.play('Example', times, 10, ('composer',))
        self.play('Example', times, 10, ('songwriter',))
        self.play('Alex Example', times, 10)
        self.assertEqual(ar.refresh(self.root, now=NOW), 0)
        ar.exclude(self.root, 'Alex Example')
        ar.seed(self.root, ['Alex Example'], self.aliases)
        self.assertEqual(ar.refresh(self.root, now=NOW + 8 * DAY), 0)
        self.assertFalse(ar.matches(self.root, {'composer': ['Example']}))
        self.assertEqual(ar.status(self.root)['artists'], 0)

    def test_placeholder_credits_and_malformed_input(self):
        for label in ('Audience', 'na Not Applicable', 'Uncredited', 'Various Artists'):
            self.play(label, [NOW - i for i in range(10)], 10)
        self.assertEqual(ar.refresh(self.root, now=NOW), 0)
        self.assertFalse(ar.matches(self.root, {'composer': 'Example'}))
        self.assertFalse(ar.matches(self.root, None))
        self.assertEqual(ar.status(self.root)['artists'], 1)

    def test_schedule_and_missing_ledger_do_not_reset_roster(self):
        self.assertIsNone(ar.status(self.root)['last_success'])
        self.assertEqual(ar.refresh(self.root, days=3, now=NOW), 0)
        self.play('New Ensemble', [NOW + i for i in range(10)], 10)
        self.assertEqual(ar.refresh(self.root, days=3, now=NOW + 3 * DAY - 1), 0)
        self.assertEqual(ar.status(self.root)['last_success'], NOW)
        due = NOW + 3 * DAY
        self.assertEqual(ar.refresh(self.root, days=3, now=due), 1)
        self.path.unlink()
        with self.assertRaises((OSError, sqlite3.Error, ValueError, RuntimeError)):
            ar.refresh(self.root, now=due + 8 * DAY)
        self.assertFalse(self.path.exists())
        self.assertEqual(ar.status(self.root)['last_success'], due)
        self.assertEqual(ar.status(self.root)['artists'], 2)


class ComposerHeadingTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        ar.seed(self.root, ['Alex Example', 'Other Writer', 'Ensemble'],
                [('composer', 'Example', 'Alex Example'), ('composer', 'Writer', 'Other Writer')])
        self.metadata = dict(album='Alex Example : Collection', title='Work: Example: Work: Prelude',
                             genre='Opera')
        self.groups = dict(artist=['Unlisted'], composer=[])

    def test_pair_resolves_canonical_name_and_alias_without_changing_stats(self):
        miss = ar.LastMiss()
        for name, expected in [('Writer', False), ('Example', True)]:
            data = dict(self.metadata, title=name+': Work')
            match = ar.background_groups(data, {}, self.groups)
            self.assertEqual(ar.matches(self.root, match, miss=miss), expected)
        self.assertTrue(ar.matches(self.root, ar.background_groups(self.metadata, {}, self.groups)))
        self.assertEqual(self.groups, dict(artist=['Unlisted'], composer=[]))
        self.assertNotIn('composer', self.metadata)
        ar.exclude(self.root, 'Alex Example')
        self.assertFalse(ar.matches(self.root, match))

    def test_unknowns_ambiguity_and_existing_credits_fail_closed(self):
        for change in (dict(album='Example'), dict(title='Work: Prelude'), dict(genre='Jazz'),
                       dict(title='Writer: Work'), dict(composer='Other'), dict(title=''),
                       dict(title='Alex Example : Collection'), dict(album='Ensemble: One', title='Ensemble: Two'),
                       dict(title='Example: https://example.org'), dict(title='Work: Example: Different: Song')):
            result = ar.background_groups(dict(self.metadata, **change), {}, self.groups)
            self.assertFalse(ar.matches(self.root, result), change)
        for info in (dict(_withheld=['composer']), dict(catalog_status='track_mismatch'),
                     dict(composer='Other'), dict(display_album='Another album')):
            self.assertIs(ar.background_groups(self.metadata, info, self.groups), self.groups)
