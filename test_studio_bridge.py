"""Synthetic Audirvāna playback. Never contact a real renderer, provider or display."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import listening_stats
from test_dspbridge_source import CONFIG, HOST, PREFIX, SOURCE, WAV, fixture, sample


STUDIO = f'http://{HOST}:2005/audirvana/'
TRACK = WAV.replace('jul-', 'aux-')
STUDIO_ART = STUDIO + 'artwork_123_456.jpg'
STUDIO_ITEM = 'id="123" parentID="456"'
QOBUZ_ART = 'https://static.qobuz.com/images/covers/ab/cd/demo_600.jpg'
TAGS = dict(title='Theme', artist='Example Quartet', album='Test Album', duration_seconds=180)


def recording(player, *, duplicate=False):
    def tags(path):
        return TAGS if duplicate or path.name == 'one.flac' else dict(TAGS, title='Another')

    with patch('music_catalog.local_composition.probe', side_effect=tags):
        player.music_catalog.sync_library(player.config['library_root'])


def observe(player, uri=TRACK, source=STUDIO, art=None, **kwargs):
    position = sample(player, uri, source=source, **kwargs)
    position['TrackMetaData'] = position['TrackMetaData'].replace(
        'http://example.invalid/art.jpg', art or STUDIO + 'cover_1.jpg')
    return position


class StudioTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.player = fixture(Path(temp.name), CONFIG)
        self.player.config['signal_card']['audirvana'] = [HOST + ':2005', HOST + ':2006']

    def test_all_profiles_and_labels_keep_actual_route(self):
        for mode, port, code in (('unity', 2001, 'u'), ('fir', 2002, 'f'), ('flat', 2003, 'n')):
            for label, expected in (('x', ''), ('q', 'Qobuz'), ('l', 'Local Server')):
                uri = TRACK.replace('2001', str(port)).replace('aux-', 'a' + code + label + '-')
                observe(self.player, uri, depth=mode != 'unity')
                self.player.playback()
                strip = self.player._strip
                self.assertEqual((strip['player'], strip['source'], strip['mode']),
                                 ('Audirvāna', expected, mode))

    def index_pair(self, credit, other=None):
        def tags(path):
            if path.name == 'one.flac':
                return dict(TAGS, artist=credit)
            return other or dict(TAGS, title='Another')
        with patch('music_catalog.local_composition.probe', side_effect=tags):
            self.player.music_catalog.sync_library(self.player.config['library_root'])

    def test_verified_lead_credit_preserves_names_and_paid_block(self):
        b = self.player
        self.index_pair('Example, Quartet ; Second Group')
        for _ in range(2):
            pos = observe(b, item=STUDIO_ITEM, art=STUDIO_ART)
            pos['TrackMetaData'] = pos['TrackMetaData'].replace('Example Quartet', 'EXAMPLE,  Quartet')
            b.step()
            self.assertEqual(b._strip['source'], 'Local Server')
            self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
            self.assertEqual(b.listening.track_key,
                             b.listening.ledger.key('track', 'local', 'Test Album/Disc 1/one.flac'))
        for other in ('Example', 'Quartet', 'Second Group', 'Example, Quart'):
            pos = observe(b, item=STUDIO_ITEM, art=STUDIO_ART)
            pos['TrackMetaData'] = pos['TrackMetaData'].replace('Example Quartet', other)
            self.assertNotIn('resource', b.playback()[1])

    def test_lead_credit_requires_unambiguous_title_album_duration_before_artist(self):
        b = self.player
        self.index_pair('Example Quartet; Other', dict(TAGS, artist='Unrelated', duration_seconds=181))
        observe(b, item=STUDIO_ITEM, art=STUDIO_ART)
        self.assertNotIn('resource', b.playback()[1])
        self.assertEqual(b._strip['source'], '')

    def test_lead_credit_requires_verified_studio_metadata_and_current_file(self):
        b = self.player
        self.index_pair('Example Quartet; Second Group')
        for item, art in (('id="123"', STUDIO_ART), ('id="x" parentID="456"', STUDIO_ART),
                          ('id="123" parentID="x"', STUDIO_ART), (STUDIO_ITEM, STUDIO + 'cover.jpg'),
                          (STUDIO_ITEM, STUDIO + 'artwork_123_x.jpg'), (STUDIO_ITEM, STUDIO_ART + '?x'),
                          (STUDIO_ITEM, STUDIO_ART.replace('2005', '2006'))):
            observe(b, item=item, art=art)
            self.assertNotIn('resource', b.playback()[1])
        observe(b, item=STUDIO_ITEM, art=STUDIO_ART)['TrackDuration'] = '00:03:05'
        self.assertNotIn('resource', b.playback()[1])
        observe(b, item=STUDIO_ITEM, art=STUDIO_ART)
        self.assertIn('resource', b.playback()[1])
        current = Path(b.config['library_root']) / 'Test Album' / 'Disc 1' / 'one.flac'
        current.write_bytes(b'changed')
        observe(b, item=STUDIO_ITEM, art=STUDIO_ART)
        self.assertNotIn('resource', b.playback()[1])

    def test_comma_is_not_a_credit_separator(self):
        self.index_pair('Example Quartet, Second Group')
        observe(self.player, item=STUDIO_ITEM, art=STUDIO_ART)
        self.assertNotIn('resource', self.player.playback()[1])

    def test_qobuz_cover_is_a_display_hint_only_and_does_not_stick(self):
        b = self.player
        for _ in range(2):
            observe(b, item='id="123" parentID="456"', art=QOBUZ_ART)
            b.step()
            self.assertEqual((b._strip['source'], b._strip['player'], b._strip['mode']),
                             ('Qobuz', 'Audirvāna', 'unity'))
            self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
            self.assertIsNone(b.listening.track_key)
            self.assertEqual(b.soap.call_count, 2)
        b.session.get.assert_not_called()
        observe(b, item='id="123"', cover=False)
        b.playback()
        self.assertEqual(b._strip['source'], '')

    def test_strict_track_ids_and_conflicting_covers(self):
        b = self.player
        ids = 'id="qobuz/track/1" parentID="qobuz/album/demo"'
        for art, item, expected in ((None, ids, 'Qobuz'), (QOBUZ_ART, ids, 'Qobuz'),
                                    (QOBUZ_ART.replace('demo', 'other'), ids, ''),
                                    (QOBUZ_ART, 'id="tidal/track/1"', ''),
                                    (QOBUZ_ART + '?query', 'id="123"', ''),
                                    (QOBUZ_ART + '#fragment', 'id="123"', ''),
                                    (QOBUZ_ART + ';suffix', 'id="123"', ''),
                                    (QOBUZ_ART.replace('static.', 'other.'), 'id="123"', ''),
                                    (QOBUZ_ART.replace('https:', 'http:'), 'id="123"', '')):
            with self.subTest(art=art, item=item):
                observe(b, item=item, art=art, cover=bool(art))
                b.playback()
                self.assertEqual(b._strip['source'], expected)

    def test_stale_or_mixed_metadata_cannot_label_current_stream(self):
        b = self.player
        pos = observe(b, item='id="123"', art=QOBUZ_ART)
        pos['TrackURI'] = TRACK.replace('abcd', 'aaaa')
        b.playback()
        self.assertEqual(b._strip['source'], '')
        pos = observe(b, item='id="123"', art=QOBUZ_ART)
        pos['TrackMetaData'] = '<root><item><res>old</res></item>' + pos['TrackMetaData'] + '</root>'
        b.playback()
        self.assertEqual(b._strip['source'], '')

    def test_confirmed_recording_uses_shared_keys_and_threshold_without_purchase(self):
        b = self.player
        recording(b)
        direct = listening_stats.identity(dict(resource=SOURCE, album='Test Album'), b.config)
        expected = b.listening.ledger.key('track', 'local', direct[1])
        for elapsed in (0, 5, 10, 15):
            observe(b, pos=elapsed)
            with patch('listening_stats.time.monotonic', return_value=100 + elapsed), \
                    patch('listening_stats.time.time', return_value=1000 + elapsed):
                b.step()
            self.assertEqual(b.listening.track_key, expected)
            self.assertEqual(b._strip['source'], 'Local Server')
            self.assertEqual(b.listening.ledger.summary(1, now=1020)['plays'], int(elapsed >= 10))
            self.assertEqual(b.soap.call_count, 2)
        b.session.get.assert_called_once()
        self.assertEqual(b.session.get.call_args.args, (TRACK.replace('/audio/', '/local-source/'),))
        call = b.backgrounds.lookup.call_args
        self.assertFalse(call.kwargs['allow_paid'])
        with b.listening.ledger.connect() as db:
            events = db.execute('SELECT source,track_key,album_key FROM play_events').fetchall()
        self.assertEqual(events, [('audirvana', expected, b.listening.ledger.key('album', 'local', direct[2]))])
        self.assertEqual(call.args[0], f'local:{PREFIX}Test*20Album:Test Album')
        self.assertEqual(call.kwargs['groups']['artist'], ['Example Quartet'])
        self.assertNotIn('/audirvana/', str(call))
        b.lookup_local.assert_not_called()

    def test_unknown_marker_blocks_purchase_even_with_provider_ids(self):
        b = self.player
        for enabled in (True, False):
            if not enabled:
                b.listening = None
            observe(b, item='id="qobuz/track/1" parentID="qobuz/album/ABC"')
            b.step()
            self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
        b.session.get.assert_not_called()

    def test_no_catalog_duplicate_stale_file_and_late_metadata(self):
        b = self.player
        observe(b)
        b.step()
        self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
        self.assertIsNone(b.listening.track_key)
        recording(b, duplicate=True)
        observe(b)
        b.step()
        self.assertEqual(b._strip['source'], '')
        self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
        self.assertIsNone(b.listening.track_key)
        folder = Path(b.config['library_root']) / 'Test Album' / 'Disc 1'
        (folder / 'two.flac').unlink()
        observe(b)
        self.assertIn('resource', b.playback()[1])
        (folder / 'one.flac').write_bytes(b'changed')
        observe(b)
        self.assertNotIn('resource', b.playback()[1])

    def test_absent_foreign_or_conflicting_art_and_duration(self):
        b = self.player
        recording(b)
        for kwargs in (dict(cover=False), dict(art=STUDIO + 'cover?x'),
                       dict(art=STUDIO + 'audio_f_1.wav'), dict(art=STUDIO + 'image/../other'),
                       dict(art='https://static.qobuz.com/images/covers/ab/cd/demo_600.jpg'),
                       dict(art='https://example.invalid/art.jpg'), dict(item='id="qobuz/track/1"')):
            observe(b, **kwargs)
            self.assertNotIn('resource', b.playback()[1])
            self.assertEqual(b._strip['player'], 'Audirvāna')
        for duration in ('00:03:02', 'NOT_IMPLEMENTED'):
            observe(b)['TrackDuration'] = duration
            self.assertNotIn('resource', b.playback()[1])
        observe(b, source=STUDIO)
        self.assertIn('resource', b.playback()[1])
        b.session.get.assert_called()

    def test_configured_origin_only_and_no_private_path(self):
        b = self.player
        recording(b)
        for source in (STUDIO.replace(HOST, '192.0.2.11'), STUDIO.replace('2005', '2345'),
                       STUDIO + 'audio_f_1.wav', STUDIO + '?query', STUDIO.replace('http:', 'https:'),
                       SOURCE, STUDIO.replace(HOST, 'user@' + HOST)):
            observe(b, source=source)
            self.assertNotIn('resource', b.playback()[1])
            b.soap = Mock(return_value={'CurrentTransportState': 'STOPPED'})
            b.playback()
        other = STUDIO.replace('2005', '2006')
        observe(b, source=other, art=other + 'cover.jpg')
        self.assertIn('resource', b.playback()[1])

    def test_untrusted_marker_does_not_resolve(self):
        b = self.player
        for uri in (TRACK.replace('aux', 'afx'), TRACK.replace('aux', 'jux'),
                    TRACK.replace('aux', 'auq'), TRACK + '?private',
                    TRACK.replace('abcd', 'xxx'), TRACK.replace('2001', '4000')):
            observe(b, uri)
            self.assertNotIn('resource', b.playback()[1])
        observe(b)['TrackURI'] = TRACK.replace('abcd', 'aaaa')
        self.assertNotIn('resource', b.playback()[1])
        del b.config['signal_card']['audirvana']
        observe(b)
        self.assertNotIn('resource', b.playback()[1])
        b.session.get.assert_not_called()

    def test_internal_host_is_never_a_general_trusted_origin(self):
        b = self.player
        recording(b)
        observe(b)
        confirmed = b.playback()[1]
        self.assertTrue(confirmed['resource'].startswith('http://local.invalid/'))
        self.assertIsNone(listening_stats.identity(confirmed, b.config))
        sample(b, confirmed['resource'])
        b.step()
        self.assertIsNone(b.listening.track_key)
        self.assertFalse(b.backgrounds.lookup.call_args.kwargs['allow_paid'])
