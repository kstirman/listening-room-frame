import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import Bridge


class PlaybackPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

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
