"""Offline checks for the music wall, artwork contrast and work navigation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

import album_backgrounds
from bridge import Bridge
import layouts


class MusicDesignTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_wall_skips_repeated_art_and_preserves_full_sleeve(self):
        history = []
        for i in range(26):
            name = f'{i}.png'
            color = (231, 30+i, 25) if i < 2 else (0, i*10, 25)
            Image.new('RGB', (80, 80), color).save(self.root/name)
            history.append(dict(cover=name))
        out = self.root/'grid.jpg'
        layouts.collage(history, self.root, out, inches=65)
        with Image.open(out) as wall:
            self.assertEqual(wall.size, (3840, 2160))
            for x, y in ((1800, 640), (2620, 1460)):
                self.assertGreater(wall.getpixel((x, y))[0], 220)
            self.assertAlmostEqual(wall.getpixel((3500, 1880))[1], 250, delta=4)
            self.assertAlmostEqual(wall.getpixel((580, 150))[1], 30, delta=4)
            # Outer corners and both sides of every seam contain sleeve pixels.
            for x in range(7):
                for y in range(4):
                    for px in (x*3840//7, (x+1)*3840//7-1):
                        for py in (y*540, (y+1)*540-1):
                            red, green, blue = wall.getpixel((px, py))
                            if x in (3, 4) and y in (1, 2):
                                self.assertGreater(red, 210)
                            else:
                                self.assertLess(red, 12)
                            self.assertAlmostEqual(blue, 25, delta=8)
        # One missing distinct sleeve must not halve the wall.
        layouts.collage(history[:25], self.root, out, inches=65)
        with Image.open(out) as wall:
            self.assertAlmostEqual(wall.getpixel((580, 150))[1], 30, delta=4)
            self.assertGreater(wall.getpixel((1800, 640))[0], 220)
            self.assertEqual(wall.getpixel((3500, 1880)), wall.getpixel((300, 300)))
            self.assertLess(wall.getpixel((3500, 1880))[0], 10)

    def test_wall_repeats_only_as_needed_and_never_repeats_the_feature(self):
        cells = [(i % 7, i // 7, 520) for i in range(25)]
        for count in range(2, 26):
            order = layouts._wall_order(count, cells)
            self.assertEqual(len(order), 25)
            self.assertEqual(order[:count], list(range(count)))
            self.assertEqual(order.count(0), 1)
            counts = [order.count(i) for i in range(1, count)]
            self.assertLessEqual(max(counts)-min(counts), 1)

    def test_replay_features_actual_album_without_mutating_history(self):
        b = Bridge({'tv_size_inches': 65}, self.root)
        history = [dict(key=k, cover=k+'.jpg') for k in ('new', 'replay')]
        b.state.update(album='replay', history=history, view='album')
        b.next_collage = 0
        with patch('bridge.layouts.collage') as render, patch('bridge.upload_art', return_value='id'), \
                patch.object(b, 'select'), patch.object(b, 'save'):
            b.rotate(Mock(), 1)
        self.assertEqual(render.call_args.args[0][0]['key'], 'replay')
        self.assertEqual(history[0]['key'], 'new')

    def test_nested_heading_is_display_only(self):
        work = 'Opera, Act I: Example: Opera, Act I: Aria: Part two'
        self.assertEqual(layouts._split_repeated_work(work), ('Example: Opera, Act I', 'Aria: Part two'))
        other = 'Opera, Act I: Example: Opera, Act II: Finale'
        self.assertEqual(layouts._split_repeated_work(other), (other, ''))
        fields = dict(work=work, display_artist='Singer')
        with patch.object(Image.Image, 'save'), patch.object(layouts.Column, 'block') as block:
            layouts.music_card(Image.new('RGB', (3840, 2160)), 'Album', 'Singer', None, fields)
        self.assertEqual([c.args[0] for c in block.call_args_list],
                         ['NOW PLAYING', 'Example: Opera, Act I', 'Aria: Part two', 'Singer'])
        self.assertEqual(fields, dict(work=work, display_artist='Singer'))

    def test_bright_landscape_keeps_sky_and_sleeve(self):
        bg, art = self.root/'sky.png', self.root/'cover.png'
        Image.new('RGB', (300, 200), 'white').save(bg)
        Image.new('RGB', (120, 120), 'red').save(art)
        canvas = album_backgrounds._prepare(bg, art)
        self.assertGreater(canvas.getpixel((3000, 20))[0], 220)
        self.assertLess(canvas.getpixel((3000, 800))[0], 85)
        self.assertEqual(canvas.getpixel((600, 800)), (255, 0, 0))

    def test_long_opera_has_marker_and_total_with_short_current_part(self):
        draw = Mock()
        group = dict(index=24, durations=[120]*24+[2]+[120]*14, label='Part')
        layouts.track_timing(draw, dict(composition=group, duration_seconds=2), 10, 0, 1490)
        self.assertEqual(draw.rectangle.call_count, 39)
        draw.polygon.assert_called_once()
        self.assertEqual([c.args[1] for c in draw.text.call_args_list],
                         ['Part 25 of 39 · 0:02', 'Whole work · 1:16:02'])

    def test_complete_and_excerpt_totals_are_distinct(self):
        for label, caption in [('Movement', 'Whole work'), ('Excerpt', 'Selected excerpts')]:
            pen = ImageDraw.Draw(Image.new('RGB', (1600, 400)))
            with patch.object(pen, 'text', wraps=pen.text) as text:
                group = dict(index=0, durations=[60, 120, 45], label=label)
                layouts.track_timing(pen, dict(composition=group, duration_seconds=60), 0, 0, 1490)
            self.assertIn(caption+' · 3:45', [call.args[1] for call in text.call_args_list])
