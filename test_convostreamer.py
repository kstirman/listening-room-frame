import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import Bridge
from convostreamer import ready, recovery, trial


class PlaybackPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.app = self.root / "ConvoProxy-3"
        self.path = self.app / "var/settings.txt"
        self.path.parent.mkdir(parents=True)
        (self.root / "rollback24").mkdir()

    def test_trial_does_not_restart_outside_window(self):
        self.assertEqual(trial.remaining(100, 100), 86400)
        self.assertEqual(trial.remaining(100, 86499), 1)
        for now in (99, 86500):
            with self.assertRaises(ValueError):
                trial.remaining(100, now)

    def test_interrupted_filter_reverts_once(self):
        raw = b"ConvoProxy_Convolving = y\nOther = keep=me\n"
        self.path.write_bytes(raw)
        trial.bypass(self.path, {})
        first = self.path.read_bytes()
        self.assertEqual(trial.settings(first), {**trial.BYPASS, "Other": "keep=me"})
        trial.bypass(self.path, {})
        self.assertEqual(first, self.path.read_bytes())
        saved, = (self.root / "rollback24").iterdir()
        self.assertEqual(saved.read_bytes(), raw)

    def test_wrong_renderer_fails_before_edit(self):
        self.path.write_bytes(b"ConvoProxy_ProxyTo_Streamer = other")
        with self.assertRaises(ValueError):
            trial.bypass(self.path, {"ConvoProxy_ProxyTo_Streamer": "demo"})
        self.assertFalse(list((self.root / "rollback24").iterdir()))

    def test_no_settings_symlinks(self):
        target = self.root / "elsewhere"
        target.touch()
        self.path.symlink_to(target)
        with self.assertRaises(ValueError):
            trial.bypass(self.path, {})

    def test_readiness_needs_renderer_and_transport(self):
        desc = (b'<root xmlns="urn:demo"><friendlyName>Studio</friendlyName>'
                b'<serviceType>urn:demo:AVTransport:1</serviceType></root>')
        for name, xml, expected in (("Studio", desc, True), ("Other", desc, False),
                                    ("Studio", desc.replace(b"AVTransport", b"Other"), False)):
            with patch.object(ready, "local", side_effect=[b"Pong", xml]):
                self.assertEqual(ready.ready(name), expected)

    def test_backup_includes_filters_but_skips_runtime_logs(self):
        for folder in ("filters", "loco-filters"):
            (self.path.parent / folder).mkdir()
        for name in ("ConvoProxy-3/convoproxy", "ConvoProxy-3/var/settings.txt",
                     "ConvoProxy-3/var/filters/demo.wav", "ConvoProxy-3/var/debug.log",
                     "rollback24/settings.txt", "trial.py", "ready.py", "trial.env", "unit"):
            (self.root / name).touch()
        originals = self.root / "originals"
        originals.mkdir()
        (originals / "demo.wav").touch()
        args = self.root, originals, self.root, self.root / "unit"
        paths = recovery.inventory(*args)
        self.assertEqual(sum(p.suffix == ".wav" for p in paths), 2)
        self.assertFalse(any(p.suffix == ".log" for p in paths))
        (originals / "extra.wav").symlink_to(self.path)
        with self.assertRaises(ValueError):
            recovery.inventory(*args)

    def test_forwarded_track_preserves_direct_album_identity(self):
        bridge = Bridge({"local_art_hosts": []}, self.root / "display")
        self.addCleanup(bridge.session.close)
        for uri in ("https://media.example/direct", "http://proxy.example/stream"):
            xml = ('<item id="qobuz/track/1" parentID="qobuz/album/demo">'
                   '<title>Rain</title><album>Clouds</album><artist>Duo</artist>'
                   '<albumArtURI>https://art.example/cover</albumArtURI>'
                   f'<res>{uri}</res></item>')
            replies = [{"CurrentTransportState": "PLAYING"},
                       {"TrackMetaData": xml, "TrackURI": uri}]
            with patch.object(bridge, "soap", side_effect=replies):
                state, fields = bridge.playback()
            self.assertEqual(state, "PLAYING")
            self.assertEqual(Bridge.album_key(fields), "qobuz:demo")
            self.assertEqual(fields["title"], "Rain")
            self.assertEqual(fields["albumArtURI"], "https://art.example/cover")


class PersistentServiceTests(unittest.TestCase):
    def test_startup_guards_precede_binary_and_readiness(self):
        template = Path(__file__).parent / 'convostreamer' / 'dspbridge.service.in'
        unit = template.read_text()
        markers = ['@ACCESS_UNIT@', '@VOLUME_UUID@', '@BINARY_SHA256@',
                   '@RENDERER_UDN@', '@SERVER_UDN@', 'ExecStart=', 'ExecStartPost=']
        positions = [unit.index(key) for key in markers]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("ConvoProxy_Resample_To='0'", unit)
        self.assertIn("ConvoProxy_ReplayGain='disabled'", unit)
        self.assertIn("bypass(Path.cwd()", unit)
        self.assertIn("STREAMER_NAME=DSPBridge", unit)
        self.assertNotIn("timeout --", unit)
