"""Synthetic snapshots only. No user accounts or network access."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from background_favorites import Favorites, local_resource_key


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class FavoriteTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.inbox = base / 'inbox'
        self.inbox.mkdir(mode=0o700)
        self.local = base / 'local.json'
        self.config = dict(album_background_qobuz_inbox=str(self.inbox),
                           album_background_qobuz_account='example',
                           album_background_local_favorites=str(self.local))
        self.favorites = Favorites(self.config)

    def snapshot(self, ids, day=1, **changes):
        packet = dict(format='listening-room/qobuz-favorites-v1', account='example',
                      coverage='complete-account-album-favorites', source='qobuz:favorite/getUserFavorites',
                      captured_at=f'2025-01-{day:02}T10:00:00Z', album_ids=ids, count=len(ids),
                      id_set_sha256=digest('\n'.join(ids)))
        raw = json.dumps(dict(packet, **changes))
        path = self.inbox / (digest(raw) + '.json')
        path.write_text(raw)
        path.chmod(0o600)
        return path

    def test_exact_latest_complete_membership_and_opt_in(self):
        self.snapshot(['oldA', 'sameB'])
        self.snapshot(['other'], 2, account='another')
        self.snapshot(['research'], 2, editions=[], favorite_source={})
        self.assertFalse(Favorites({}).matches('qobuz:oldA'))
        self.assertFalse(Favorites(dict(self.config, album_background_qobuz_account='')).matches('qobuz:oldA'))
        self.assertTrue(self.favorites.matches('qobuz:oldA'))
        self.snapshot(['newA', 'sameB'], 3, source='Signed-in Qobuz Library / Releases / Favorites only')
        for wrong in ('oldA', 'newa', 'other', 'research', 'newA?track=1'):
            self.assertFalse(self.favorites.matches('qobuz:' + wrong))
        self.assertTrue(self.favorites.matches('qobuz:newA'))
        self.assertTrue(self.favorites.matches('qobuz:sameB'))

    def test_empty_update_and_rollback_preserve_removals(self):
        self.snapshot(['oldA'])
        latest = self.snapshot([], 2)
        self.assertFalse(self.favorites.matches('qobuz:oldA'))
        latest.unlink()
        self.assertFalse(self.favorites.matches('qobuz:oldA'))

    def test_conflicting_snapshots_fail_closed(self):
        self.snapshot(['first'])
        self.snapshot(['second'])
        self.assertFalse(self.favorites.matches('qobuz:first'))
        self.assertFalse(self.favorites.matches('qobuz:second'))

    def test_invalid_captures_fail_closed(self):
        for changes in (dict(count=True), dict(coverage='partial'), dict(source='recent'),
                        dict(id_set_sha256='bad'), dict(captured_at='2020-01-01'),
                        dict(captured_at='2099-01-01T00:00:00Z')):
            with self.subTest(changes=changes):
                path = self.snapshot(['bad'], **changes)
                self.assertFalse(self.favorites.matches('qobuz:bad'))
                path.unlink()

    def test_permissions_cache_and_digest(self):
        path = self.snapshot(['abc'])
        self.assertTrue(self.favorites.matches('qobuz:abc'))
        with mock.patch('background_favorites.json.loads', side_effect=AssertionError('uncached')):
            self.assertTrue(self.favorites.matches('qobuz:abc'))
        path.chmod(0o666)
        self.assertFalse(self.favorites.matches('qobuz:abc'))
        path.chmod(0o600)
        self.inbox.chmod(0o777)
        self.assertFalse(self.favorites.matches('qobuz:abc'))
        self.inbox.chmod(0o700)
        path.write_text(path.read_text() + ' ')
        self.assertFalse(self.favorites.matches('qobuz:abc'))

    def test_local_track_hash_binds_edition_host_port_and_path(self):
        album = 'local:/minimserver/example:Études'
        uri = 'http://music.example:9790/minimserver/example/two.flac'
        key = digest('["local:/minimserver/example:Études","http","music.example","9790",'
                     '"/minimserver/example/two.flac"]')
        self.assertEqual(local_resource_key(album, uri), key)
        doc = dict(format='listening-room/jplay-local-favorite-tracks-v1',
                   source='jplay:favorite-album-tracks',
                   resource_sha256=[key], set_sha256=digest(key))
        self.local.write_text(json.dumps(doc))
        self.local.chmod(0o600)
        self.assertTrue(self.favorites.matches(album, uri))
        self.assertFalse(Favorites({}).matches(album, uri))
        self.assertFalse(self.favorites.matches(album + ' remaster', uri))
        for bad in (None, uri.replace('music.', 'other.'), uri.replace('9790', '9791'),
                    uri.replace('two.', 'three.'), uri + '?query', uri + '#part',
                    uri.replace('music.', 'user@music.'), 'http://relay.example/audirvana/1'):
            self.assertFalse(self.favorites.matches(album, bad))
        self.local.write_text(json.dumps(dict(doc, set_sha256='bad')))
        self.assertFalse(self.favorites.matches(album, uri))
        target = self.local.rename(self.local.with_suffix('.saved'))
        self.local.symlink_to(target)
        self.assertFalse(self.favorites.matches(album, uri))
