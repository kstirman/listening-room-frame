from unittest import TestCase

from background_identity import resolve
from bridge import Bridge


ART = 'https://static.qobuz.com/images/covers/ab/cd/demo1234_600.jpg'
PROXY = 'http://player.example/audirvana/123'
DIRECT = 'http://music.example/minimserver/*/Library/Two*20Words/CD1/one.flac'
MATCH = 'http://local.invalid/minimserver/*/Library/Two%20Words/Disc%202/two.flac'


class BackgroundIdentityTests(TestCase):
    def key(self, metadata, details=None, **kwargs):
        return resolve(metadata, details or {}, Bridge.canonical_album_key, **kwargs)

    def test_qobuz_id_and_strict_cover_share_a_cache_key(self):
        expected = ('qobuz:demo1234', (), None)
        self.assertEqual(self.key(dict(album_id='demo1234')), expected)
        self.assertEqual(self.key(dict(resource=PROXY, albumArtURI=ART)), expected)
        self.assertEqual(self.key(dict(albumArtURI=ART.replace('static.', 'other.'))), ('', (), None))
        self.assertEqual(self.key(dict(album_id='other', albumArtURI=ART)), ('', (), None))
        self.assertEqual(self.key(dict(album_id='demo/123')), ('', (), None))
        self.assertEqual(self.key(dict(albumArtURI=ART), local_resource=MATCH), ('', (), None))

    def test_matched_proxy_and_direct_share_keys_across_discs_and_escapes(self):
        info = dict(display_album='Reviewed')
        direct = self.key(dict(resource=DIRECT, album='Original'), info)
        proxy = self.key(dict(resource=PROXY, album='Original'), info, local_resource=MATCH)
        self.assertEqual(direct[:2], proxy[:2])
        self.assertEqual((direct[2], proxy[2]), (DIRECT, MATCH))
        base = 'local:/minimserver/*/Library/Two*20Words:'
        self.assertEqual(direct[0], base + 'Reviewed')
        self.assertEqual(set(direct[1]), {base + 'Original', base.replace('*20', '%20') + 'Original',
                                         base.replace('*20', '%20') + 'Reviewed'})
        other = self.key(dict(resource=DIRECT.replace('Two', 'Three'), album='Reviewed'))
        self.assertNotEqual(direct[0], other[0])

    def test_no_proxy_guessing_or_unsafe_favorites_resource(self):
        for uri in (None, PROXY, DIRECT + '?private=1', DIRECT + '#fragment', DIRECT + '/',
                    DIRECT.replace('music.example', '[broken'), DIRECT.replace('CD1', '%2E%2E'),
                    DIRECT.replace('music.example', 'user@music.example')):
            self.assertEqual(self.key(dict(resource=uri, album='Demo')), ('', (), None))
        self.assertEqual(self.key(dict(resource=DIRECT)), ('', (), None))
        for source in ('roon', 'sonos', 'spotify'):
            self.assertEqual(self.key(dict(source=source, album_id='demo1234')), ('', (), None))
