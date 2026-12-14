"""Synthetic, offline checks for one reusable album surface."""
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from PIL import Image

import album_backgrounds as art
import layouts


class PreparedBackgroundTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.background = Path(folder.name) / 'landscape.jpg'
        self.cover = Path(folder.name) / 'sleeve.jpg'
        Image.new('RGB', (180, 120), 'navy').save(self.background)
        self.sleeve(1)
        self.cache = art.PreparedBackground()
        self.addCleanup(self.cache.clear)

    def sleeve(self, orientation):
        exif = Image.Exif()
        exif[274] = orientation
        Image.new('RGB', (120, 80), 'gold').save(self.cover, exif=exif)

    def render(self, track=0, identity=('display', 'edition'), cached=True):
        stream = io.BytesIO()
        stream.name = 'card.jpg'
        details = dict(movement=['I. Largo', 'II. Allegro'][track],
                       composition=dict(index=track, durations=[227, 145]),
                       duration_seconds=[227, 145][track],
                       liner_notes={'note': 'Opening theme'} if track == 0 else {})
        art.render(self.background, self.cover, 'Suite', 'Quartet', details, stream, layouts,
                   cache=self.cache if cached else None, identity=identity)
        return stream.getvalue()

    def test_redraws_track_text_notes_and_timing_without_rebuilding_base(self):
        expected = [self.render(track, cached=False) for track in (0, 1)]
        self.assertNotEqual(*expected)
        with mock.patch.object(art, '_prepare', wraps=art._prepare) as prepare:
            for track in (0, 1, 0):
                self.assertEqual(self.render(track), expected[track])
            self.assertEqual(prepare.call_count, 1)

    def test_orientation_change_at_same_size_and_timestamp_and_replaced_landscape(self):
        before = self.render()
        stat = self.cover.stat()
        self.sleeve(6)
        os.utime(self.cover, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.cover.stat().st_size, stat.st_size)
        rotated = self.render()
        self.assertNotEqual(before, rotated)
        self.assertEqual(rotated, self.render(cached=False))
        Image.new('RGB', (180, 120), 'green').save(self.background)
        replaced = self.render()
        self.assertNotEqual(replaced, rotated)
        self.assertEqual(replaced, self.render(cached=False))

    def test_display_edition_geometry_and_explicit_eviction(self):
        with mock.patch.object(art, '_prepare', wraps=art._prepare) as prepare:
            for identity in [('a', 'one'), ('b', 'one'), ('b', 'two'), ('a', 'one')]:
                self.render(identity=identity)
            self.assertEqual(prepare.call_count, 4)
            with mock.patch.object(art, 'SLEEVE_SIZE', (900, 900)):
                self.render(identity=identity)
                self.cache.clear()
                self.render(identity=identity)
            self.assertEqual(prepare.call_count, 6)

    def test_deleted_cover_drops_surface_and_propagates_normal_error(self):
        self.render()
        self.cover.unlink()
        with self.assertRaises(OSError):
            self.render()
        self.assertIsNone(self.cache._surface)

    def test_unavailable_memory_or_oversized_input_falls_back_to_normal_render(self):
        expected = self.render()
        with mock.patch.object(self.cache._surface, 'copy', side_effect=MemoryError):
            self.assertEqual(self.render(), expected)
        self.assertIsNone(self.cache._surface)
        with mock.patch.object(art, '_snapshot', side_effect=MemoryError):
            self.assertEqual(self.render(), expected)
        with mock.patch.object(art, 'MAX_CACHE_INPUT', 1):
            self.assertEqual(self.render(), expected)
        self.assertIsNone(self.cache._surface)
