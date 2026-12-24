import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageChops

import album_backgrounds
import layouts
import signal_card
import signal_sender


class Card(unittest.TestCase):
    def setUp(self):
        self.observer = signal_card.Signal({'bridges': {'bridge': 'fir', 'other': 'flat'},
                                            'direct': ['music']})
        self.uri = 'http://bridge/audio/jfq-' + 'a'*36 + '.wav'
        self.state = signal_sender.Renderer()

    def metadata(self, uri):
        return {'TrackMetaData': f'<item><res sampleFrequency="44100" bitsPerSample="24">{uri}</res></item>'}

    def test_profile(self):
        for uri, profile in [(self.uri, 'fir'),
                             (self.uri.replace('bridge/audio/jfq', 'other/audio/jnl'), 'flat')]:
            s = self.observer.read(self.metadata(uri), uri)
            self.assertEqual((s['player'], s['mode']), ('JPLAY', profile))
            self.assertFalse(s['diretta'])
            canvas = Image.new('RGB', (3840, 2160))
            signal_card.draw(canvas, s, layouts.font)
            left, top, right, bottom = canvas.getbbox()
            self.assertGreater(left, 2140)
            self.assertEqual((left, top, right), (2250, 1964, 3741))
            self.assertLess(bottom, 2120)
        for uri in (self.uri.replace('bridge', 'untrusted'), self.uri.replace('jfq', 'jnq')):
            self.assertIsNone(self.observer.read(self.metadata(uri), uri))

    def test_dedicated_unity_endpoint(self):
        observer = signal_card.Signal({'bridges': {'bridge:1234': 'unity', 'other': 'fir'}})
        uri = 'http://bridge:1234/audio/12345678-abcd-4000-8000-123456789abc.wav'
        info = observer.read(self.metadata(uri), uri)
        self.assertEqual(info, dict(source='DSPBridge', player='', mode='unity', bits=24,
                                    rate=44100, diretta=False, dds=False))
        canvas = Image.new('RGB', (3840, 2160))
        signal_card.draw(canvas, info, layouts.font)
        self.assertIsNotNone(canvas.crop((3300, 1980, 3740, 2060)).getbbox())
        for bad in (uri.replace(':1234', ':4321'), uri.replace('bridge:1234', 'other'),
                    uri.replace('/audio/', '/audio/jfq-'), uri.replace('abcd', 'abcd0'),
                    uri + '?extra=1', uri + '#extra', uri.replace('http:', 'ftp:')):
            self.assertIsNone(observer.read(self.metadata(bad), bad))
        self.assertIsNone(observer.read(self.metadata(uri + 'x'), uri))
        self.assertIsNone(signal_card.Signal({}).read(self.metadata(uri), uri))

    def test_unity_hints(self):
        observer = signal_card.Signal({'bridges': {'bridge': 'unity', 'other': 'fir'}})
        for marker, source in [('juq-', 'Qobuz'), ('jul-', 'Local Server')]:
            uri = 'http://bridge/audio/' + marker + '12345678-abcd-4000-8000-123456789abc.wav'
            info = observer.read(self.metadata(uri), uri)
            self.assertEqual(info, dict(source=source, player='JPLAY', mode='unity', bits=24,
                                        rate=44100, diretta=False, dds=False))
            for bad in (uri.replace('bridge', 'other'), uri.replace('abcd', 'xyz'),
                        uri + '?q', uri.replace('http:', 'ftp:'), uri.replace(marker, 'jfl-')):
                self.assertIsNone(observer.read(self.metadata(bad), bad))

    def test_signal_footer_clearance(self):
        info = dict(player='JPLAY', source='Qobuz', rate=192000, bits=24,
                    mode='fir', diretta=True, dds=True, dpdk=True)
        title = 'A lengthy name ' * 12
        details = dict(_signal=info, work=title, movement=title, composer=title,
                       performer=title, duration_seconds=135, release_year='1999',
                       composition=dict(index=3, durations=[135]*16),
                       liner_notes=dict(note=title, label=title))
        blank = Image.new('RGB', (3840, 2160))
        footer = (1700, 1950, 3840, 2160)
        for kind in ('current', 'classical', 'liner', 'landscape', 'short'):
            card = blank.copy()
            expected = blank.copy()
            left = 1750 if kind == 'landscape' else 2250
            signal_card.draw(expected, info, layouts.font, left=left)
            self.assertEqual(expected.getbbox()[0], left)
            with self.subTest(kind=kind), patch('layouts.sleeve', return_value=card), patch.object(card, 'save'):
                if kind == 'current':
                    layouts.current(None, title, title, None, date_line=title,
                                    duration_seconds=135, signal=info)
                elif kind == 'short':
                    layouts.classical(None, dict(work='Song', display_artist='Artist',
                                                 duration_seconds=135, release_year='1999',
                                                 _signal=info), None)
                    self.assertIsNotNone(card.crop((2250, 630, 3740, 900)).getbbox())
                    self.assertIsNotNone(card.crop((3500, 1840, 3740, 1930)).getbbox())
                elif kind == 'classical':
                    layouts.classical(None, details, None)
                elif kind == 'liner':
                    layouts.liner(None, title, title, None, details)
                else:
                    album_backgrounds._overlay(card, title, title, details, None, layouts)
                self.assertIsNone(ImageChops.difference(card.crop(footer), expected.crop(footer)).getbbox())
                self.assertIsNotNone(card.crop((2250, 1600, 3740, 1950)).getbbox())

    def test_footer_hides_unknown_audio_path(self):
        canvas = Image.new('RGB', (3840, 2160))
        signal_card.draw(canvas, None, layouts.font)
        self.assertIsNone(canvas.getbbox())
        info = dict(source='Local', player='', mode='', rate=768000, bits=32)
        signal_card.draw(canvas, info, layouts.font)
        self.assertIsNone(canvas.crop((3300, 1980, 3740, 2160)).getbbox())
        signal_card.draw(canvas, dict(info, mode='bypass', diretta=True), layouts.font)
        self.assertIsNotNone(canvas.crop((3300, 1980, 3740, 2160)).getbbox())

    def test_media_route_badges(self):
        observer = signal_card.Signal({'bridges': {'proxy:1234': 'convoproxy'},
                                       'direct': ['library:5678']})
        for uri, mode, source, rgb in [
                ('https://streaming-qobuz-sec.akamaized.net/a', 'direct', 'Qobuz', (214, 175, 255)),
                ('http://library:5678/album.flac', 'direct', 'Local Server', (214, 175, 255)),
                ('http://proxy:1234/minimserver/music/a', 'convoproxy', 'DSPBridge', (255, 174, 99))]:
            info = observer.read(self.metadata(uri), uri)
            self.assertEqual((info['mode'], info['source'], info['player']), (mode, source, ''))
            self.assertFalse(info['diretta'] or info['dds'])
            self.assertEqual((info['rate'], info['bits']), (44100, 24))
            canvas = Image.new('RGB', (3840, 2160))
            signal_card.draw(canvas, info, layouts.font)
            self.assertIn(rgb, list(canvas.crop((3100, 2000, 3740, 2060)).getdata()))

    def test_route_without_format_and_unknown_endpoints(self):
        observer = signal_card.Signal({'bridges': {'proxy:1234': 'convoproxy'}})
        for uri in ['http://proxy:1234/a', 'https://streaming.example.qobuz.com/track']:
            info = observer.read({}, uri)
            self.assertEqual((info['rate'], info['bits']), (None, None))
            canvas = Image.new('RGB', (3840, 2160))
            signal_card.draw(canvas, info, layouts.font)
            self.assertIsNotNone(canvas.getbbox())
            self.assertIsNone(canvas.crop((2250, 2060, 3740, 2160)).getbbox())
        for uri in ['http://proxy:1235/a', 'http://proxy:1234/', 'ftp://proxy:1234/a',
                    'https://streaming.qobuz.com.example.org/a', 'http://other/music.flac']:
            self.assertIsNone(observer.read(self.metadata(uri), uri))

    def test_gapless(self):
        e = self.state.event
        e('[DirettaSync] SDK profile after connectWait: msMode=4')
        e('[AudioDecoder] Opening: ' + self.uri + '...')
        e('[AudioEngine] Track opened: 44100Hz/24bit/2ch')
        fmt = '[AudioDecoder] PCM BYPASS enabled - bit-perfect path (s32/44100Hz/24bit)'
        self.assertIsNone(e(fmt))
        first = e('[DirettaSync] OPEN COMPLETE')
        self.assertNotIn('audio', first)
        other = 'http://music/two'
        self.assertIsNone(e('[AudioDecoder] Opening: ' + other + '...'))
        e('Transitioning to next track (gapless)')
        second = e(fmt)
        self.assertNotEqual(first, second)
        for packet, uri, mode in [(first, self.uri, 'fir'), (second, other, 'bypass')]:
            self.observer.sock = Mock()
            self.observer.sock.recv.side_effect = [b'bad', f'{time.time():.6f} {packet}'.encode(), BlockingIOError()]
            info = self.observer.read({}, uri)
            self.assertTrue(info['dds'] and info['diretta'])
            self.assertEqual(info['mode'], mode)
        self.assertEqual(info['player'], '')
        self.observer.sock = None
        self.observer.reset()
        self.assertEqual(self.observer.read(self.metadata(other), other)['mode'], 'direct')
        e('[DirettaSync] Release()')
        self.assertIsNone(e(fmt))

    def test_expired(self):
        self.observer.sock = Mock()
        self.observer.sock.recv.side_effect = [b'1000000000.1 ' + b'a'*24 + b' 44100 24 1', BlockingIOError()]
        self.assertIsNone(self.observer.read({}, self.uri))
        self.assertIsNone(self.observer.last)
