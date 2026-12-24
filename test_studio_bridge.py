"""Synthetic Audirvāna playback. Never contact a real renderer, provider or display."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import listening_stats
from test_dspbridge_source import CONFIG, HOST, PREFIX, SOURCE, WAV, fixture, sample


STUDIO = f'http://{HOST}:2005/audirvana/'
TRACK = WAV.replace('jul-', 'aux-')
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
