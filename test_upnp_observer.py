"""Exercise both engines with synthetic renderer snapshots, including transitions."""
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from bridge import Bridge
from network_limits import ResponseLimitError
from setup_devices import validate_config
import upnp_observer as obs

try:
    import frame_observer
except ImportError:
    frame_observer = None

DIDL = """<DIDL-Lite xmlns:dc="urn:demo" xmlns:u="urn:upnp">
<item id="qobuz/search/s_1/albums/test42/17">
<dc:title>III. Allegro</dc:title><u:album>Fifth</u:album>
<artist role="Composer">Composer</artist><author role="conductor">Maestro</author>
<artist role="soloist">First</artist><artist role="Soloist">Second</artist>
<artist role="soloist">First</artist><userAnnotation>tag.Work=Symphony</userAnnotation>
<userAnnotation>tag.MovementNumber=3</userAnnotation>
<res duration="0:05:09">https://media.example/track</res>
</item></DIDL-Lite>"""


class ObserverTests(unittest.TestCase):
    def test_config_defaults_fallback_and_validation(self):
        self.assertIs(obs.Observer().observe, obs.python_observe)
        with self.assertRaises(ValueError):
            obs.Observer('unknown')
        for invalid in (None, Mock(API_VERSION=2)):
            with patch.dict(sys.modules, frame_observer=invalid), self.assertLogs('frame-art'):
                self.assertIs(obs.Observer('rust').observe, obs.python_observe)
        data = dict(source='upnp', tv='tv.example', tv_model='DEMO',
                    renderer_control_url='http://player.example/control', upnp_observer='rust')
        with patch('setup_devices.local_host', side_effect=lambda name: name):
            self.assertEqual(validate_config(data)['upnp_observer'], 'rust')
            with self.assertRaises(ValueError):
                validate_config(dict(data, upnp_observer='other'))

    def test_repeat_hits_only_for_identical_fields(self):
        decoder = obs.Observer()
        decoder.observe = Mock(wraps=decoder.observe)
        pos = {'TrackMetaData': DIDL, 'RelTime': '0:00:01'}
        fields, _, first = decoder.decode(pos)
        fields['title'] = 'downstream mutation'
        pos['RelTime'] = '0:00:02'
        self.assertEqual(decoder.decode(pos)[0]['title'], 'III. Allegro')
        decoder.observe.assert_called_once()
        pos['TrackURI'] = 'https://proxy.example/new'
        self.assertNotEqual(decoder.decode(pos)[2], first)
        pos['TrackDuration'] = '0:05:12'
        self.assertEqual(decoder.decode(pos)[0]['duration_seconds'], 312)
        pos['TrackMetaData'] = DIDL.replace('Allegro', 'Presto')
        self.assertEqual(decoder.decode(pos)[0]['title'], 'III. Presto')
        self.assertEqual(decoder.observe.call_count, 4)

    def test_input_limits_before_native_code(self):
        decoder = obs.Observer()
        decoder.observe = Mock(wraps=decoder.observe)
        for xml in ('<x>' * 33 + '</x>' * 33, '<!DOCTYPE item><item/>'):
            with self.assertRaises(ResponseLimitError):
                decoder.decode({'TrackMetaData': xml})
        decoder.observe.assert_not_called()
        for xml in ('x' * 131073, '🎵' * 65537):
            self.assertEqual(decoder.decode({'TrackMetaData': xml})[0], {})

    def replay(self, engine):
        with tempfile.TemporaryDirectory() as root:
            bridge = Bridge({'upnp_observer': engine, 'local_art_hosts': ['local.example']}, root)
            self.addCleanup(bridge.session.close)
            if engine == 'rust':
                self.assertIs(bridge._upnp.observe, frame_observer.observe)
            bridge.lookup_local = Mock(side_effect=[{}, {'albumArtURI': 'cover'}])
            bridge.soap = Mock()
            bridge._upnp.observe = Mock(wraps=bridge._upnp.observe)
            calls, frames = [], []
            for state, second in [('STOPPED', 0), ('PLAYING', 1), ('PLAYING', 2),
                                  ('PAUSED_PLAYBACK', 2), ('PLAYING', 3)]:
                replies = [{'CurrentTransportState': state}]
                calls.append(call('GetTransportInfo'))
                if state == 'PLAYING':
                    replies.append({'TrackMetaData': DIDL, 'RelTime': f'0:00:0{second}',
                                    'TrackURI': 'http://local.example/song' if second < 3 else ''})
                    calls.append(call('GetPositionInfo'))
                bridge.soap.side_effect = replies
                status, fields = bridge.playback()
                frames.append((status, fields, bridge.album_key(fields), bridge._listening_position,
                               bridge._media_fingerprint))
            self.assertEqual(bridge.soap.call_args_list, calls)
            self.assertEqual(bridge._upnp.observe.call_count, 2)
            self.assertEqual([row[3] for row in frames], [None, 1, 2, None, 3])
            self.assertEqual(frames[2][1]['albumArtURI'], 'cover')
            self.assertNotIn('albumArtURI', frames[4][1])
            self.assertEqual(frames[4][2], 'qobuz:test42')
            return frames

    def test_python_replay(self):
        self.replay('python')

    @unittest.skipUnless(frame_observer, 'optional Rust wheel absent')
    def test_native_replay(self):
        self.assertEqual(self.replay('rust'), self.replay('python'))

    @unittest.skipUnless(frame_observer, 'optional Rust wheel absent')
    def test_native_parity(self):
        py, rust = obs.Observer(), obs.Observer('rust')
        self.assertIs(rust.observe, frame_observer.observe)
        samples = [None, '', 'NOT_IMPLEMENTED', DIDL, DIDL.encode(),
                   '<item parentID="qobuz/album/abc"><title>' + '🎵'*1000 + '</title></item>',
                   '<item><res duration="5:00">one</res><res>two</res></item>',
                   '<item><artist>A; B</artist><artist>B</artist><author>C</author></item>']
        for role in ('', 'AlbumArtist', 'composer', 'orchestra', 'Performer', 'other'):
            samples.append(DIDL.replace('Soloist', role))
        for name in ('Work', 'MovementName', 'Group', 'Movement', 'Other'):
            samples.append(DIDL.replace('Work=Symphony', name + '=Étude=3'))
        for xml in samples:
            for uri in ('', 'https://proxy.example/音楽'):
                for duration in (None, '0:01:00.500', 'n/a'):
                    p = dict(TrackMetaData=xml, TrackURI=uri, TrackDuration=duration)
                    self.assertEqual(rust.decode(p), py.decode(p))
