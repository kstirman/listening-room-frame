"""Exercise stop signals in a separate worker without networking or a TV."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CHILD = """
import bridge, os, signal, socket, sys, time
from unittest.mock import Mock
mode = sys.argv.pop()
bridge.STOP_GRACE_SECONDS = 0.45
b = Mock(config={'poll_seconds': 60}, running=True, collage_until=None,
         _steady=None, artist_schedule=None)
reader, writer = socket.socketpair()
def step():
    print('step', flush=True)
    os.kill(os.getpid(), signal.SIGTERM)
    if mode == 'blocked':
        reader.recv(1)
    if mode == 'partial':
        time.sleep(.25)
        os.kill(os.getpid(), signal.SIGTERM)
def restore():
    print('restore', flush=True)
    if mode in ('restore', 'partial'):
        reader.recv(1)
# Fail the partial case if the repeated signal or restore grants a fresh budget.
if mode == 'partial':
    signal.signal(signal.SIGUSR1, lambda *_: os._exit(2))
    import threading
    limit = threading.Timer(.62, os.kill, (os.getpid(), signal.SIGUSR1))
    limit.daemon = True
    limit.start()
b.step = step
b.restore = restore
bridge.Bridge = lambda *args: b
bridge.main()
assert not signal.getitimer(signal.ITIMER_REAL)[0]
print('finished', flush=True)
"""


class ShutdownTests(unittest.TestCase):
    def worker(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'config.json'
            cfg.write_text(json.dumps({}))
            return subprocess.run(
                [sys.executable, '-B', '-c', CHILD, '--config', str(cfg), '--state-dir', tmp, mode],
                cwd=Path(__file__).parent, capture_output=True, text=True, timeout=3, check=True)

    def test_stop_during_step_restores_once(self):
        result = self.worker('normal')
        self.assertEqual(result.stdout.splitlines(), ['step', 'restore', 'finished'])
        self.assertNotIn('deadline', result.stderr)

    def test_blocked_network_read_and_blocked_restore(self):
        for mode in ('blocked', 'restore', 'partial'):
            with self.subTest(mode=mode):
                result = self.worker(mode)
                self.assertEqual(result.stdout.count('restore'), int(mode != 'blocked'))
                self.assertIn('stop deadline', result.stderr)
                self.assertNotIn('restarting', result.stderr)
