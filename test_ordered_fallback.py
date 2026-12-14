"""Permanent album order, independent of JSON key order and playback queues."""
import copy
import tempfile
import unittest
from unittest.mock import Mock

from bridge import Bridge
from persistent_metadata import cached_composition
from test_auto_catalog import identified_page
from test_catalog_pages import response


class OrderedFallbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Bridge({'qobuz_cache_first': True}, tmp.name)
        self.app.session.get = Mock(side_effect=AssertionError('offline'))
        self.cache = self.app.independent_catalog.cache
        self.meta = dict(album='Example Cycle', artist='Player', album_id='example123',
                         title='Cycle: II. Slow', object_id='qobuz/track/2', duration_seconds=180)
        self.album = dict(album='Example Cycle', artist='Player', album_id='example123',
                          volumes=1, expected_tracks=2, tracks={
            '9': dict(title='I. Fast', duration_seconds=120, track_number=1,
                      composer='Composer', work='Cycle'),
            '2': dict(title='II. Slow', duration_seconds=180, track_number=2,
                      composer='Composer', work='Cycle')})

    def test_import_uses_track_numbers_and_recognizes_work_prefix(self):
        self.cache.write([('jplay', 'example123', self.album)])
        self.app.music_catalog.put_source_outcome('example123', {'category': 'denied'})
        for title in ('Cycle: II. Slow', 'II. Slow'):
            card = self.app.details(dict(self.meta, title=title))
            self.assertEqual(card['composer'], 'Composer')
            self.assertEqual(card['movement'], 'II. Slow')
            self.assertEqual(card['composition'], {'index': 1, 'durations': [120, 180]})
        self.assertNotIn('composer', self.app.details(dict(self.meta, title='Other: II. Slow')))
        self.assertNotIn('composer', self.app.details(dict(self.meta, duration_seconds=178)))
        self.app.session.get.assert_not_called()

    def test_existing_edition_retains_authority_even_if_timing_was_withheld(self):
        self.cache.write([('jplay', 'example123', self.album)])
        row = dict(self.album['tracks']['2'], _work_complete=False, work='Reviewed work')
        self.app.music_catalog.edition = Mock(return_value={'2': row})
        card = self.app.details(self.meta)
        self.assertEqual(card['work'], 'Reviewed work')
        self.assertNotIn('composition', card)

    def test_provider_typography_variants_keep_ids_numbers_and_accents(self):
        self.album['tracks']['2']['title'] = 'II. L’été'
        self.album['album'] = 'Example — Cycle'
        self.cache.write([('jplay', 'example123', self.album)])
        meta = dict(self.meta, title="Cycle : II. L'e\u0301té", album='Example - Cycle')
        self.assertEqual(self.app.details(meta)['composition']['index'], 1)
        for change in [dict(title='Cycle : III. L’été'), dict(title="Cycle: II. L'ete"),
                       dict(duration_seconds=179), dict(object_id='qobuz/track/9')]:
            self.assertNotIn('composition', self.app.details(dict(meta, **change)))

    def test_no_inference_from_disc_resets_partial_sets_or_mismatched_identity(self):
        fields = dict(self.meta, composer='Composer', work='Cycle')
        for changes in ({'volumes': 2}, {'volumes': None}, {'expected_tracks': 3},
                        {'album_id': 'other'}, {'album': 'Different edition'}):
            source = dict(self.album, **changes)
            self.assertIsNone(cached_composition(self.meta, fields, {'jplay': source}))
        for changes in ({'track_number': 1}, {'track_number': None}, {'duration_seconds': 177},
                        {'composer': 'Other'}, {'title': 'II. Other'}):
            source = copy.deepcopy(self.album)
            source['tracks']['2'].update(changes)
            self.assertIsNone(cached_composition(self.meta, fields, {'jplay': source}))
        self.assertIsNone(cached_composition(self.meta, dict(fields, movementNumber=1), {'jplay': self.album}))

    def test_interrupted_work_is_not_a_complete_pair(self):
        album = copy.deepcopy(self.album)
        album['expected_tracks'] = 4
        album['tracks']['7'] = dict(album['tracks']['2'], track_number=3, work='Another')
        album['tracks']['8'] = dict(album['tracks']['2'], track_number=4, title='III. Quick')
        self.cache.write([('jplay', 'example123', album)])
        self.assertNotIn('composition', self.app.details(self.meta))

    def test_product_order_survives_restart_and_requires_complete_evidence(self):
        page = identified_page().replace('id="playerTracks"', 'id="playerTracks" data-nbtracks="2"')
        self.app.session.get = Mock(return_value=response(page.replace('data-track="1"', 'data-track="9"')))
        meta = dict(self.meta, title='Cycle: No. 2, Part')
        self.app.fill_qobuz_gaps(meta, meta, research=True)
        app = Bridge(self.app.config, self.app.root)
        app.session.get = Mock(side_effect=AssertionError('offline'))
        self.assertEqual(app.details(meta)['composition']['durations'], [120, 180])
        record = self.cache.get('qobuz-fallback', 'example123')
        self.assertEqual(record['track_order'], ['9', '2'])
        fields = dict(meta, work='Cycle', composer='Example Composer')
        self.assertIsNotNone(cached_composition(meta, fields, {'qobuz-fallback': record}))
        for order in (None, ['9'], ['2', '2'], ['2', '9'], ['9', '8']):
            source = dict(record, track_order=order)
            self.assertIsNone(cached_composition(meta, fields, {'qobuz-fallback': source}))
        record['tracks']['9'].pop('_catalog_expected_tracks')
        self.assertIsNone(cached_composition(meta, fields, {'qobuz-fallback': record}))
