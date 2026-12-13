"""Offline renderer traffic counts and interruptible service waits."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import bridge
from upnp_observer import Cadence


class PollTests(unittest.TestCase):
    def test_unreliable_times_and_boundaries(self):
        for value in (True, 1, 11, '6', 3.5):
            with self.assertRaises(ValueError):
                Cadence(value)
        poll = Cadence(6)
        poll.sample(0, False, 10, 100)
        self.assertEqual(poll.delay(2, 0, 30, 120), 2)
        poll.sample(2, True, 12, 100)
        self.assertEqual(poll.delay(2, 2, 30, 120), 6)
        self.assertEqual(poll.delay(2, 2, 5, 120), 3)
        self.assertEqual(poll.delay(2, 2, 30, 6), 4)
        for pos, duration in [(12, 100), (74, 100), (1, 100), (None, 100),
                              (14, None), (14, 14), (14, 19)]:
            poll.sample(2, False, 12, 100)
            poll.sample(4, True, pos, duration)
            self.assertEqual(poll.delay(2, 4, 30, 120), 2)
        poll.sample(6, False, 16, 100)
        self.assertEqual(poll.delay(2, 6, 30, 120), 2)

    def replay(self, steady):
        clock = [0]
        calls, waits, checks = [], [], []
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(poll_seconds=2, local_art_hosts=[], collage_interval_seconds=600)
            if steady:
                cfg['upnp_steady_seconds'] = steady
            path = Path(tmp)/'config.json'
            path.write_text(json.dumps(cfg))
            b = bridge.Bridge(cfg, tmp)
            self.addCleanup(b.session.close)
            b.state.update(album='qobuz:demo', owned='demo', display_key='qobuz:demo:null')
            b.next_collage = 600
            b.details = Mock(return_value=None)
            b.observe_playback = Mock()
            tv = Mock()
            tv.get_artmode.return_value = 'on'
            tv.get_current.return_value = {'content_id': 'demo'}
            b.television = lambda: checks.append(clock[0]) or tv
            b.owned_ids = lambda: {'demo'}
            b.rotate = Mock()

            def soap(action):
                calls.append(action)
                if action == 'GetTransportInfo':
                    return {'CurrentTransportState': 'PLAYING'}
                minutes, seconds = divmod(int(clock[0]), 60)
                return dict(TrackMetaData='<item id="qobuz/track/1" parentID="qobuz/album/demo"/>',
                            TrackDuration='0:05:00', RelTime=f'0:{minutes:02}:{seconds:02}')

            def wait(read, write, exc, seconds):
                self.assertGreater(seconds, 0)
                waits.append(seconds)
                clock[0] += seconds
                if clock[0] >= 300:
                    b.running = False

            with patch('sys.argv', ['bridge', '--config', str(path), '--state-dir', tmp]), \
                 patch('bridge.Bridge', return_value=b), patch.object(b, 'soap', soap), \
                 patch.object(b, 'restore'), patch('bridge.signal.signal'), patch('bridge.os.umask'), \
                 patch('bridge.time.monotonic', side_effect=lambda: clock[0]), \
                 patch('bridge.select.select', side_effect=wait):
                bridge.main()
            self.assertEqual(clock[0], 300)
            self.assertEqual(waits[-2:], [2, 2])
            self.assertEqual(calls, ['GetTransportInfo', 'GetPositionInfo'] * len(waits))
            self.assertEqual(checks, list(range(30, 300, 30)))
            tv.upload.assert_not_called()
            return len(calls), len(waits)

    def test_five_minute_track(self):
        self.assertEqual(self.replay(None), (300, 150))
        self.assertEqual(self.replay(6), (106, 53))

    def test_sigterm_interrupts_long_wait_and_restores_once(self):
        code = """
import bridge, os, signal, sys, threading
from unittest.mock import Mock
b = Mock(config={'poll_seconds': 60}, running=True, collage_until=None, _steady=None)
b.step.side_effect = lambda: threading.Timer(.1, os.kill, (os.getpid(), signal.SIGTERM)).start()
bridge.Bridge = lambda *args: b
bridge.main()
b.restore.assert_called_once()
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'config.json'
            path.write_text('{}')
            subprocess.run([sys.executable, '-c', code, '--config', str(path), '--state-dir', tmp],
                           cwd=Path(__file__).parent, check=True, timeout=10)
