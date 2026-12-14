import json
import tempfile
import unittest
from urllib.parse import quote
from pathlib import Path
from unittest.mock import patch

from bridge import Bridge


class LocalDisplayRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'library'
        self.folder = self.root / 'Set A'
        self.folder.mkdir(parents=True)
        self.app = Bridge({'library_root': str(self.root), 'local_art_hosts': ['server.test'],
                           'library_resource_prefix': '/music/', 'qobuz_metadata_enabled': False},
                          Path(temp.name) / 'state')
        self.store = self.app.music_catalog
        self.meta = dict(artist='Conductor, Ensemble', album='Stage', title='Opening',
                         genre='Opera', duration_seconds=120,
                         resource='http://server.test/music/Set*20A/transport.wav')
        self.first = self.add('first.flac', 1, 'Opening', 121)
        self.second = self.add('second.flac', 2, 'Curtain', 230)

    def add(self, filename, disc, title, duration):
        path = self.folder / filename
        path.touch()
        fields = dict(title=title, album='Stage', artist='Conductor;Ensemble', disc=disc, track=1,
                      duration_seconds=duration, work='An Opera', composer='Author',
                      movementName=title, conductor='Conductor', recordingDate='1957')
        with self.store.connect() as db:
            db.execute('INSERT INTO local_tracks VALUES(?,?,?,?,?)',
                       (str(path), str(self.root), 0, path.stat().st_mtime_ns,
                        json.dumps({'fields': fields})))
            db.execute('INSERT INTO aliases VALUES(?,?,?,?,?)',
                       (title.lower(), 'stage', 'conductor;ensemble', duration, str(path)))
        return path

    def test_recovers_all_parts_and_credits_without_changing_art_identity(self):
        with patch('bridge.classical.file_tags', side_effect=AssertionError('probe')) as probe:
            info = self.app.details(self.meta)
            probe.assert_not_called()
        self.assertEqual(info['catalog_status'], 'local_matched')
        self.assertEqual(info['composition'], dict(index=0, label='Part', durations=[121, 230]))
        self.assertEqual(info['composer'], 'Author')
        self.assertEqual(info['conductor'], 'Conductor')
        self.assertEqual(info['recording_year'], '1957')
        self.assertIsNone(self.app._matched_resource)
        self.assertIsNone(self.app._verified_release)
        self.assertNotIn('first.flac', json.dumps(info))

    def test_direct_match_wins_and_resource_change_invalidates_details(self):
        direct = dict(self.meta, resource='http://server.test/music/Set*20A/first.flac',
                      object_id='same')
        with patch.object(self.store, 'local_sibling') as fallback:
            self.assertEqual(self.app.details(direct)['catalog_status'], 'local_matched')
            self.assertEqual(self.app.details(direct)['catalog_status'], 'local_matched')
            fallback.assert_not_called()
        other = dict(direct, resource='http://server.test/music/Other/unknown.wav')
        self.assertNotIn('composer', self.app.details(other))

    def test_rejects_untrusted_or_streaming_sources(self):
        for patch_fields in [
                {'resource': 'http://other.test/music/Set*20A/transport.wav'},
                {'resource': 'http://server.test/other/Set*20A/transport.wav'},
                {'object_id': 'qobuz/track/1'},
                {'albumArtURI': 'https://static.qobuz.com/images/covers/ab/cd/abc_600.jpg'}]:
            with self.subTest(patch_fields):
                self.app.detail_cache.clear()
                with patch.object(self.store, 'local_sibling', return_value=None) as fallback:
                    self.assertNotIn('composer', self.app.details(dict(self.meta, **patch_fields)))
                    fallback.assert_not_called()

    def test_requires_complete_unique_matching_identity_and_unchanged_file(self):
        def lookup(**extra):
            return self.store.local_sibling(dict(self.meta, **extra), self.root, '/music/')
        for changes in [dict(artist='Ensemble, Conductor'), dict(artist='Ensemble'),
                        dict(duration_seconds=119), dict(duration_seconds=None),
                        dict(album='Stage Two'), dict(title='Prelude'),
                        dict(resource='http://server.test/music/Other/unknown.wav'),
                        dict(resource='http://server.test/music/Other/*2e*2e/Set*20A/unknown.wav')]:
            self.assertIsNone(lookup(**changes))
        self.assertIsNotNone(lookup(artist='Conductor;Ensemble'))
        self.first.write_bytes(b'changed')
        self.assertIsNone(lookup())
        self.add('duplicate.flac', 1, 'Opening', 121)
        self.assertIsNone(lookup())

    def test_missing_track_must_not_inherit_another_copy(self):
        path = self.add('transport.wav', 1, 'Other', 121)
        path.unlink()
        self.assertIsNone(self.store.local_sibling(self.meta, self.root, '/music/'))

    def test_known_filename_allows_typography_and_work_heading_variants(self):
        path = self.add('E\u0301tude.flac', 3, 'L’été : Un rêve', 131)
        with self.store.connect() as db:
            db.execute("UPDATE local_tracks SET payload=json_set(payload, '$.fields.album', ?, "
                       "'$.fields.artist', ?) WHERE path=?",
                       ('Concert — Volume 2', 'Renée;Ensemble', str(path)))
        resource = 'http://server.test/music/Set*20A/' + quote('Étude.flac.extra.wav')
        meta = dict(self.meta, title="An Opera: L'e\u0301té: Un rêve", album='Concert - Volume 2',
                    artist='RENÉE, Ensemble', duration_seconds=130, resource=resource)
        details = self.app.details(meta)
        self.assertEqual(details['movement'], 'L’été : Un rêve')
        self.assertEqual(details['display_album'], 'Concert — Volume 2')
        self.assertIsNone(self.app._matched_resource)
        for change in [dict(title="L'ete:Un rêve"), dict(title='Other: L’été : Un rêve'),
                       dict(artist='Renee, Ensemble'), dict(artist='Renée'), dict(work='Other opera'),
                       dict(album='Concert - Volume 3'), dict(duration_seconds=129),
                       dict(resource='http://server.test/music/Set*20A/unknown.wav')]:
            with self.subTest(change):
                self.assertIsNone(self.store.local_sibling(dict(meta, **change), self.root, '/music/'))

    def test_decorated_path_disambiguates_but_cannot_override_conflicting_track(self):
        self.add('duplicate.flac', 3, 'Opening', 121)
        def lookup(filename, **changes):
            meta = dict(self.meta, resource='http://server.test/music/Set*20A/' + filename, **changes)
            return self.store.local_sibling(meta, self.root, '/music/')
        self.assertEqual(lookup('first.flac.extra.flac')[0]['disc'], 1)
        self.assertIsNone(lookup('first.flac.extra.flac', title='Curtain', duration_seconds=230))
        self.assertIsNone(lookup('unknown.wav'))
        self.add('first.flac.extra.flac', 4, 'Opening', 121)
        self.assertIsNone(lookup('first.flac.extra.flac.extra.wav'))
        self.first.write_bytes(b'replaced')
        self.assertIsNone(lookup('first.flac.extra.wav'))
