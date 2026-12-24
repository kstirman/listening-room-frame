"""Synthetic playback only. No renderer, real library, display or generation calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from xml.sax.saxutils import escape

import requests

import background_identity
from bridge import Bridge
import listening_stats


HOST = '192.0.2.10'
TOKEN = '12345678-abcd-4000-8000-123456789abc.wav'
MARKERS = {'unity': 'jul-', 'fir': 'jfl-', 'flat': 'jnl-'}
PREFIX = '/minimserver/*/Library/'
CONFIG = dict(local_art_hosts=[HOST], library_resource_prefix=PREFIX,
              signal_card=dict(direct=[HOST + ':9791', HOST + ':9790'],
                               bridges={HOST + ':2001': 'unity', HOST + ':2002': 'fir',
                                        HOST + ':2003': 'flat', HOST + ':2004': 'convoproxy'}))
WAV = f'http://{HOST}:2001/audio/jul-{TOKEN}'
SOURCE = f'http://{HOST}:9790{PREFIX}Test*20Album/Disc*201/one.flac'


def fixture(path, config):
    # Copy only the origin and prefix settings. Never pass through TV, UDP,
    # artwork, storage, worker or credential options from an installation.
    card = config['signal_card']
    local = dict(local_art_hosts=config['local_art_hosts'], library_root=str(path / 'library'),
                 library_resource_prefix=config.get('library_resource_prefix', '/minimserver/*/AudirvanaLibrary/'),
                 signal_card=dict(bridges=card['bridges'], direct=card['direct']),
                 playback_stats_enabled=True, album_background_use_artist_roster=True)
    album = path / 'library' / 'Test Album' / 'Disc 1'
    album.mkdir(parents=True)
    (album / 'one.flac').touch()
    (album / 'two.flac').touch()
    player = Bridge(local, path)
    player.session = Mock()
    player.details = Mock(return_value={})
    player.television = Mock(return_value=None)
    player.backgrounds = Mock(paid=True, use_roster=True)
    player.backgrounds.lookup.return_value = None
    player.lookup_local = Mock(return_value={})
    return player


def sample(player, uri, *, source=SOURCE, pos=0, item='id="local"', cover=True, depth=False):
    art = '<albumArtURI>http://example.invalid/art.jpg</albumArtURI>' if cover else ''
    bits = 'bitsPerSample="24"' if depth else ''
    xml = (f'<item {item}><artist>Example Quartet</artist><album>Test Album</album>'
           f'<title>Theme</title>{art}<res {bits} sampleFrequency="44100">{escape(uri)}</res></item>')
    position = dict(TrackURI=uri, TrackMetaData=xml, TrackDuration='00:03:00', RelTime=f'00:00:{pos:02}')
    player.soap = Mock(side_effect=[dict(CurrentTransportState='PLAYING'), position])
    player.session.get.return_value = Mock(status_code=200, content=source.encode())
    return position


def check_configuration(config, source_port=9790):
    """Offline installation smoke test with synthetic tracks and mocked network."""
    checked = []
    with TemporaryDirectory() as tmp:
        player = fixture(Path(tmp), config)
        for origin, mode in config['signal_card']['bridges'].items():
            if mode not in MARKERS:
                continue
            prefix = player.config['library_resource_prefix']
            source = f"http://{origin.split(':')[0]}:{source_port}{prefix}Test*20Album/Disc*201/one.flac"
            uri = f'http://{origin}/audio/{MARKERS[mode]}{TOKEN}'
            sample(player, uri, source=source, depth=mode != 'unity')
            player.step()
            call = player.backgrounds.lookup.call_args
            if not (call and call.kwargs['allow_paid'] and call.kwargs['resource'] == source
                    and call.args[0] == f'local:{prefix}Test*20Album:Test Album'
                    and call.kwargs['groups']['artist'] == ['Example Quartet']
                    and player.listening.track_key and player._strip['mode'] == mode):
                raise AssertionError('Local identity or eligibility missing for ' + mode)
            checked.append(mode)
    if not checked:
        raise AssertionError('No configured DSPBridge origins')
    return checked


class LocalBridgeTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.player = fixture(Path(temp.name), CONFIG)

    def test_album_authorization_and_roster_groups_with_native_unity_depth(self):
        self.assertEqual(check_configuration(CONFIG), ['unity', 'fir', 'flat'])

    def test_direct_and_processed_tracks_share_identity_and_one_play(self):
        b = self.player
        sample(b, SOURCE)
        status, direct = b.playback()
        identity = listening_stats.identity(direct, b.config)
        self.assertEqual(identity, ('local', 'Test Album/Disc 1/one.flac', 'Test Album\0Test Album'))
        self.assertEqual(b._strip['mode'], 'direct')
        b.session.get.assert_not_called()
        for pos in (0, 5, 10, 15):
            sample(b, WAV, pos=pos)
            status, data = b.playback()
            found = listening_stats.identity(data, b.config)
            self.assertEqual(found, identity)
            self.assertEqual(b.album_key(data), b.album_key(direct))
            self.assertEqual(background_identity.resolve(data, {}, b.canonical_album_key),
                             background_identity.resolve(direct, {}, b.canonical_album_key))
            self.assertEqual((b._strip['mode'], b._strip['player'], b._strip['bits']),
                             ('unity', 'JPLAY', None))
            self.assertEqual(b.soap.call_count, 2)
            b.listening.observe(status, found, b._listening_position, data['duration_seconds'],
                                mono=100+pos, wall=1000+pos)
            self.assertEqual(b.listening.ledger.summary(1, now=1020)['plays'], int(pos >= 10))
        b.session.get.assert_called_once()
        call = b.session.get.call_args
        self.assertEqual(call.args, (WAV.replace('/audio/', '/local-source/'),))
        self.assertEqual(call.kwargs['trusted_origins'], ('http://' + HOST + ':2001',))
        self.assertFalse(call.kwargs['allow_redirects'])
        self.assertLessEqual(call.kwargs['timeout'], 0.5)

    def test_opaque_routes_change_stop_and_missing_art(self):
        b = self.player
        for port in (2001, 2002, 2003):
            uri = f'http://{HOST}:{port}/audio/{TOKEN}'
            sample(b, uri, cover=False, depth=True)
            self.assertEqual(b.playback()[1]['resource'], SOURCE)
            b.lookup_local.assert_called_with(SOURCE)
        b.soap = Mock(return_value={'CurrentTransportState': 'STOPPED'})
        b.playback()
        other = SOURCE.replace('one.', 'two.')
        sample(b, uri, source=other)
        self.assertEqual(b.playback()[1]['resource'], other)
        self.assertEqual(b.session.get.call_count, 4)

    def test_qobuz_and_other_routes_never_lookup(self):
        b = self.player
        for uri in (WAV.replace('jul-', 'juq-'), WAV.replace('jul-', ''),
                    'https://streaming.qobuz.com/demo'):
            sample(b, uri, item='id="qobuz/track/1" parentID="qobuz/album/ABC"')
            result = b.playback()[1]
            self.assertEqual(listening_stats.identity(result, b.config), ('qobuz', 'ABC:1', 'ABC'))
            self.assertEqual(b.album_key(result), 'qobuz:ABC')
        proxy = WAV.replace('2001', '2004')
        sample(b, proxy)
        self.assertEqual(b.playback()[1]['resource'], proxy)
        b.session.get.assert_not_called()

    def test_absent_or_disabled_signal_card(self):
        for options in ({}, {'signal_card': None}):
            with TemporaryDirectory() as temp:
                b = Bridge(dict(local_art_hosts=[HOST], **options), temp)
                b.session = Mock()
                sample(b, WAV)
                self.assertNotIn('resource', b.playback()[1])
                sample(b, SOURCE)
                self.assertEqual(b.playback()[1]['resource'], SOURCE)
                b.session.get.assert_not_called()

    def test_untrusted_malformed_or_conflicting_tokens_never_lookup(self):
        b = self.player
        for uri in (WAV.replace(HOST, '192.0.2.11'), WAV.replace('2001', '2222'),
                    WAV.replace('http:', 'https:'), WAV.replace('jul-', 'juq-'),
                    WAV.replace('jul-', 'jfl-'), WAV.replace('jul-', 'xx-'),
                    WAV.replace('abcd', 'xxx'), WAV.replace('abcd', '../abcd'),
                    WAV.replace(HOST, 'user@' + HOST), WAV + '?x', WAV + '#', WAV + ';extra'):
            sample(b, uri)
            self.assertIsNone(listening_stats.identity(b.playback()[1], b.config))
        position = sample(b, WAV)
        position['TrackURI'] = WAV.replace('abcd', 'accd')
        self.assertNotIn('resource', b.playback()[1])
        b.session.get.assert_not_called()

    def test_unavailable_or_invalid_source_cannot_identify_a_shared_proxy_folder(self):
        b = self.player
        for bad in (SOURCE.replace(HOST, '192.0.2.11'), SOURCE.replace('9790', '9899'),
                    SOURCE.replace('one.', 'missing.'), SOURCE.replace('http:', 'https:'),
                    SOURCE.replace('one.', '*2E*2E/Disc*201/one.'), SOURCE + '?x', SOURCE + '#',
                    SOURCE.replace(HOST, 'user@' + HOST), SOURCE + ';other.flac',
                    SOURCE + '\n', b'\xff', b'x'*8193,
                    requests.Timeout(), 302, 404):
            sample(b, WAV)
            reply = b.session.get.return_value
            if isinstance(bad, Exception):
                b.session.get.side_effect = bad
            elif isinstance(bad, int):
                reply.status_code = bad
                reply.raise_for_status.side_effect = requests.HTTPError() if bad == 404 else None
            else:
                reply.content = bad.encode() if isinstance(bad, str) else bad
            result = b.playback()[1]
            self.assertNotIn('resource', result)
            self.assertFalse(b.album_key(result).startswith('local:'))
            self.assertIsNone(listening_stats.identity(result, b.config))
            b.session.get.assert_called_once()
            b.session.get.reset_mock(side_effect=True)
            b.soap = Mock(return_value={'CurrentTransportState': 'STOPPED'})
            b.playback()
