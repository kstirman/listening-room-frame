"""Offline rendering through the standalone bridge and file-based preview."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import album_backgrounds
import bridge
import layouts
from setup_preview import PreviewBridge


class UploadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meta = dict(album_id='sample', album='Suite', artist='Ensemble')
        self.info = dict(work='Suite', movement='I. Largo', duration_seconds=120)
        self.tv = Mock()
        self.current = 'original'
        self.tv.get_artmode.return_value = 'on'
        self.tv.get_current.side_effect = lambda: {'content_id': self.current}
        self.tv.select_image.side_effect = lambda value: setattr(self, 'current', value)
        self.tv.upload.side_effect = ['first', 'second', 'third']

    def app(self, cls=bridge.Bridge, **options):
        config = dict(qobuz_cache_first=True, memory_uploads=True,
                      cache_album_background=True, album_backgrounds_enabled=True)
        app = cls(dict(config, **options), self.root / 'state')
        self.addCleanup(app.session.close)
        self.addCleanup(app.backgrounds.worker.shutdown)
        self.addCleanup(app._drop_background)
        app.playback = lambda: ('PLAYING', self.meta)
        app.details = lambda _: self.info
        app.observe_playback = Mock()
        app.television = lambda: self.tv
        app.state['history'] = [dict(key='qobuz:sample', title='Suite', artist='Ensemble',
                                     cover='covers/sample.jpg')]
        Image.new('RGB', (135, 90), 'teal').save(app.root / 'covers/sample.jpg')
        return app

    def uploaded(self, index):
        call = self.tv.upload.call_args_list[index]
        self.assertEqual(call.kwargs, dict(file_type='jpg', matte='none'))
        data, = call.args
        self.assertIsInstance(data, bytes)
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size, (3840, 2160))
            self.assertEqual(im.format, 'JPEG')
            im.verify()
        return data

    def test_late_landscape_track_change_and_restore(self):
        app = self.app()
        with patch('bridge.layouts.current', wraps=layouts.current) as generic, \
                patch('bridge.layouts.classical', wraps=layouts.classical) as classical:
            app.step()
            generic.assert_not_called()
            classical.assert_called_once()
        path = app.backgrounds.path_for('qobuz:sample')
        Image.new('RGB', (180, 120), 'maroon').save(path)
        with patch('album_backgrounds._prepare', wraps=album_backgrounds._prepare) as base:
            app.step()
            app.step()  # The unchanged card must not be uploaded again.
            self.info = dict(self.info, movement='II. Rondo')
            app.step()
            base.assert_called_once()
        self.assertEqual(self.tv.upload.call_count, 3)
        self.assertEqual(len({self.uploaded(i) for i in range(3)}), 3)
        self.assertFalse((app.root / 'current-cover.jpg').exists())
        self.assertEqual(json.loads(app.state_file.read_text())['owned'], 'third')
        app.restore()
        self.assertEqual(self.current, 'original')
        self.assertFalse(app.owned_ids())
        self.assertIsNone(app._prepared._surface)
        self.assertTrue(path.exists())

    def test_new_sleeve_persists_and_standalone_cover_still_renders(self):
        app = self.app()
        app.state['history'].clear()
        app.reviewed_edition_album = lambda _: {}
        meta = dict(self.meta, albumArtURI='https://static.qobuz.com/images/covers/sample.jpg')
        with patch('bridge.fetch', return_value=Mock(content=(app.root / 'covers/sample.jpg').read_bytes())), \
                patch('bridge.layouts.current', wraps=layouts.current) as generic:
            result, title = app.card(meta, None)
            generic.assert_called_once()
        self.assertEqual(title, 'Suite')
        self.assertTrue((app.root / app.state['history'][0]['cover']).is_file())
        self.assertFalse((app.root / 'current-cover.jpg').exists())
        backup, _ = app.cover(meta)
        self.assertEqual(result.getvalue(), backup.read_bytes())

    def test_partial_background_failure_starts_clean_fallback(self):
        app = self.app()
        reference, _ = app.card(self.meta, self.info)
        app._playing_background = self.root / 'damaged.jpg'

        def fail(*args, **kwargs):
            args[5].write(b'partial')
            raise OSError('interrupted render')

        with patch('album_backgrounds.render', side_effect=fail), self.assertLogs('frame-art'):
            result, _ = app.card(self.meta, self.info)
        self.assertEqual(result.getvalue(), reference.getvalue())

    def test_grid_and_idle_photo_match_file_bytes(self):
        app = self.app(tv_size_inches=55)
        app.next_collage = 0
        app.rotate(self.tv, 1)
        path = self.root / 'expected.jpg'
        layouts.collage(app.state['history'], app.root, path, inches=55)
        self.assertEqual(self.uploaded(0), path.read_bytes())
        self.assertFalse((app.root / 'collage.jpg').exists())
        photo = dict(key='one', path=app.root / 'covers/sample.jpg', caption='Water', date='')
        with patch('idle_photos.load', return_value=[photo]):
            app.show_idle_photo()
        layouts.photo(photo['path'], photo['caption'], path)
        self.assertEqual(self.uploaded(1), path.read_bytes())
        self.assertFalse((app.root / 'idle-photo.jpg').exists())

    def test_lost_upload_response_does_not_retry_as_file(self):
        app = self.app()
        self.tv.upload.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            app.step()
        self.tv.upload.assert_called_once()
        self.tv.select_image.assert_not_called()
        self.assertEqual(json.loads(app.state_file.read_text())['original'], 'original')

    def test_preview_keeps_files_even_when_memory_uploads_enabled(self):
        app = self.app(PreviewBridge)
        app.step()
        card = app.root / 'current-cover.jpg'
        self.tv.upload.assert_called_once_with(str(card), matte='none')
        self.assertEqual(card.read_bytes(), (self.root / 'preview.jpg').read_bytes())
        self.assertEqual(json.loads((self.root / 'presentation.json').read_text())['status'],
                         'confirmed')
