"""No live credentials, media, renderer or paid requests."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import album_backgrounds as art
import artist_roster
from bridge import Bridge


class RecoveryTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.old = self.root / 'old'
        self.old.mkdir()
        self.edition = 'qobuz:demo1234'
        self.config = dict(album_backgrounds_enabled=True, album_background_generation_enabled=True,
                           album_background_generation_editions=[self.edition],
                           album_background_use_key_file=True)
        patch = mock.patch('album_backgrounds._project_key', return_value='synthetic')
        self.key = patch.start()
        self.addCleanup(patch.stop)
        block = mock.patch('album_backgrounds.fetch', side_effect=AssertionError('Unexpected network'))
        block.start()
        self.addCleanup(block.stop)

    def test_composer_pair_requires_opt_in_and_confirmed_play(self):
        artist_roster.seed(self.root, ['Alex Example'], [('composer', 'Example', 'Alex Example')])
        config = dict(self.config, album_background_generation_editions=[],
                      album_background_use_artist_roster=True, playback_stats_enabled=True)
        app = Bridge(config, self.root)
        self.addCleanup(app.session.close)
        self.addCleanup(app.backgrounds.worker.shutdown)
        app.television = lambda: None
        app.listening = mock.Mock()
        meta = dict(album_id='demo1234', genre='Classical', artist='Ensemble',
                    album='Example: Works', title='Example: Sonata', object_id='qobuz/track/12')
        app.playback = lambda: ('PLAYING', meta)
        app.details = lambda m: dict(display_album=m['album'], work=m['title'])
        with mock.patch.object(app.backgrounds.worker, 'submit') as submit:
            app.step()
            submit.assert_not_called()
            app.config['album_background_composer_headings'] = True
            meta.pop('object_id')
            app.step()
            submit.assert_not_called()
            meta['object_id'] = 'qobuz/track/12'
            app.step()
            submit.assert_called_once()
            self.assertNotIn('_composer_heads', app.listening.classify.call_args.args[0])
            self.assertNotIn('_composer_heads', str(app.state))

    def restore(self):
        return art.Backgrounds(self.root, dict(self.config, album_background_archive=str(self.old),
                                              album_background_archive_sha256=art.archive_digest(self.old)))

    def test_archived_image_without_marker_and_alias_receipts_block_charges(self):
        b = self.restore()
        legacy = self.old / b.path_for('local:old').name
        legacy.write_bytes(b'old')
        b = self.restore()
        self.assertEqual(b.lookup(self.edition, 'Example', 'Band', aliases=('local:old',)), legacy)
        for ext in ('.attempt', '.usage.json'):
            legacy.unlink(missing_ok=True)
            marker = legacy.with_suffix(ext)
            marker.touch()
            b = self.restore()
            self.assertIsNone(b.lookup(self.edition, 'Example', 'Band', aliases=('local:old',)))
            marker.unlink()
        self.key.assert_not_called()

    def test_incomplete_or_disconnected_archive_blocks_payments_but_keeps_current_cache(self):
        (self.old / ('a'*64 + '.jpg')).touch()
        b = self.restore()
        (self.old / ('a'*64 + '.jpg')).unlink()
        b.lookup(self.edition, 'Example', 'Band')
        self.old.rmdir()
        b.lookup(self.edition, 'Example', 'Band')
        path = b.path_for(self.edition)
        path.write_bytes(b'cached')
        self.assertEqual(b.lookup(self.edition, 'Example', 'Band'), path)
        path.unlink()
        path.symlink_to(self.root / 'absent')
        self.assertIsNone(b.lookup(self.edition, 'Example', 'Band'))
        self.key.assert_not_called()

    def test_timeout_cannot_trigger_a_retry_after_restart(self):
        b = self.restore()
        with mock.patch('album_backgrounds.fetch', side_effect=TimeoutError) as fetch, \
                self.assertLogs('album_backgrounds'):
            b.lookup(self.edition, 'Example', 'Band')
            b.worker.shutdown(wait=True)
            self.assertTrue(b.path_for(self.edition).with_suffix('.attempt').exists())
            resumed = self.restore()
            resumed.lookup(self.edition, 'Example', 'Band')
            resumed.worker.shutdown(wait=True)
            fetch.assert_called_once()

    def test_favorite_rechecked_and_new_evidence_respected_at_dispatch(self):
        for removed in (False, True):
            b = self.restore()
            other = 'qobuz:other'
            with mock.patch.object(b.favorites, 'matches', return_value=True) as favorite, \
                    mock.patch.object(b.worker, 'submit') as submit, mock.patch('album_backgrounds.fetch') as fetch:
                b.lookup(other, 'Example', 'Band')
                submit.assert_called_once()
                fn, *args = submit.call_args.args
                marker = b.path_for(other).with_suffix('.usage.json')
                if removed:
                    favorite.return_value = False
                else:
                    marker.touch()
                fn(*args)
                fetch.assert_not_called()
                self.assertFalse(b.path_for(other).with_suffix('.attempt').exists())
                marker.unlink(missing_ok=True)

    def test_api_payload_excludes_playback_data(self):
        b = self.restore()
        b.lookup(self.edition, 'https://private.example/album', 'Band')
        self.key.assert_not_called()
        prompt = art.build_prompt('Example', 'Band', context=dict(
            composition_year='1910', recording_year='1972', genre='https://private.example/x',
            title='private track', resource='private path', note='private note'))
        self.assertNotIn('private', prompt)
        self.assertIn('1910', prompt)
        self.assertIn('1972', prompt)

    def test_unsupported_identity_and_cover_alone_cannot_authorize_generation(self):
        app = Bridge(self.config, self.root)
        self.addCleanup(app.session.close)
        app.television = lambda: None
        app.observe_playback = mock.Mock()
        meta = dict(artist='Example', album='Album', title='Song', duration_seconds=180,
                    resource='http://player.example/audirvana/123',
                    albumArtURI='https://static.qobuz.com/images/covers/ab/cd/demo1234_600.jpg')
        app.playback = lambda: ('PLAYING', meta)
        row = dict(_catalog_album_id='demo1234')
        app.auto_catalog.lookup = mock.Mock(return_value=((row, None), 'matched_track'))
        with mock.patch.object(app.backgrounds.worker, 'submit') as submit:
            app.step()
            submit.assert_not_called()
            row['_edition_verified'] = 'demo1234'
            app.detail_cache.clear()
            app.step()
            submit.assert_called_once()
            self.assertNotIn('audirvana', str(submit.call_args))
            app.backgrounds.pending = None
            app.step()
            self.assertEqual(submit.call_count, 2)
            meta['albumArtURI'] = meta['albumArtURI'].replace('demo1234', 'demo5678')
            app.backgrounds.pending = None
            app.step()
            self.assertEqual(submit.call_count, 2)
            self.assertIsNone(app._verified_release)

    def test_matched_local_proxy_restores_legacy_art_without_recording_a_path(self):
        app = Bridge(dict(self.config, library_root=str(self.root)), self.root)
        self.addCleanup(app.session.close)
        app.television = lambda: None
        app.observe_playback = mock.Mock()
        uri = 'http://local.invalid/minimserver/*/AudirvanaLibrary/Group%20A/CD1/song.flac'
        meta = dict(artist='Example', album='Collection', title='Song', duration_seconds=180,
                    resource='http://player.example/audirvana/123', albumArtURI='http://player.example/art')
        app.playback = lambda: ('PLAYING', meta)
        app.music_catalog.adopted = mock.Mock(return_value=True)
        app.music_catalog.cache_revision = mock.Mock(return_value=1)
        app.music_catalog.match_local = mock.Mock(return_value=((uri, {}), 'local_matched'))
        app.music_catalog.local = mock.Mock(return_value=({}, None))
        key = 'local:/minimserver/*/AudirvanaLibrary/Group%20A:Collection'
        image = app.backgrounds.path_for(key)
        image.write_bytes(b'cached')
        with mock.patch('bridge.time.monotonic', return_value=100):
            for _ in range(2):
                app.step()
                self.assertEqual(app._playing_background, image)
                self.assertNotIn('local.invalid', str(app.state))
                self.assertNotIn('local.invalid', str(app.details(meta)))
        app.music_catalog.match_local.assert_called_once()
        self.key.assert_not_called()


class PrivateKeyTests(TestCase):
    def test_private_file_is_opt_in_with_no_environment_fallback(self):
        with TemporaryDirectory() as tmp, mock.patch('album_backgrounds.Path.home', return_value=Path(tmp).resolve()), \
                mock.patch.dict('os.environ', {'OPENAI_API_KEY': 'synthetic'}):
            b = art.Backgrounds(tmp, dict(album_background_generation_enabled=True,
                                        album_background_generation_editions=['qobuz:x'],
                                        album_background_use_key_file=True))
            with mock.patch.object(b.worker, 'submit') as submit:
                b.lookup('qobuz:x', 'Example', 'Band')
                submit.assert_not_called()
                path = Path.home() / '.config/frame-images/openai-api-key'
                path.parent.mkdir(parents=True)
                path.write_text('sk-' + 'x'*30)
                path.chmod(0o644)
                b.lookup('qobuz:x', 'Example', 'Band')
                submit.assert_not_called()
                path.chmod(0o600)
                b.lookup('qobuz:x', 'Example', 'Band')
                submit.assert_called_once()
