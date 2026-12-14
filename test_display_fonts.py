"""Synthetic typography checks, independent of private artwork and system fonts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest import TestCase, mock

from PIL import Image, ImageDraw

import layouts


class DisplayFontTests(TestCase):
    def setUp(self):
        patch = mock.patch.object(layouts, '_faces', threading.local())
        patch.start()
        self.addCleanup(patch.stop)

    def test_select_by_line_and_cache_only_size_and_script(self):
        with mock.patch.object(layouts, '_load_font', side_effect=lambda *args: object()) as load:
            main = layouts.font(64, 'Mélodie · Straße · Łódź')
            self.assertIs(main, layouts.font(64, 'Español · città'))
            jp = layouts.font(64, 'Étude · 東京')
            for label in ('さくら', 'オーケストラ', 'ﾃｽﾄ', '音楽'):
                self.assertIs(jp, layouts.font(64, label))
            self.assertIsNot(jp, main)
            self.assertIsNot(main, layouts.font(56, 'Été'))
            self.assertEqual(load.call_args_list, [mock.call(64, False), mock.call(64, True),
                                                  mock.call(56, False)])
            for size in range(30, 101):
                layouts.font(size)
            self.assertLessEqual(layouts._faces.get.cache_info().currsize, 24)

    def test_missing_or_broken_font_falls_back(self):
        with TemporaryDirectory() as directory:
            bad = Path(directory) / 'broken.ttf'
            bad.write_bytes(b'not a font')
            with mock.patch.object(layouts, '_WESTERN', (bad,)), \
                    mock.patch.object(layouts, '_JAPANESE', (bad.with_suffix('.ttc'),)), \
                    mock.patch.object(layouts.ImageFont, 'load_default') as default:
                self.assertIs(layouts.font(36, '東京'), default.return_value)
                default.assert_called_once_with(size=36)

    def test_compose_accents_before_measuring_and_drawing(self):
        canvas = Image.new('RGB', (3840, 800))
        original = 'E\u0301tude · a\u0302me · pie\u0300ce'
        draw = ImageDraw.Draw(canvas)
        self.assertEqual(layouts.fit_text(draw, original, 1900, 60)[0], 'Étude · âme · pièce')
        col = layouts.Column(canvas)
        with mock.patch.object(col.draw, 'text', wraps=col.draw.text) as text:
            col.block(original)
        self.assertEqual(text.call_args.args[1], 'Étude · âme · pièce')

    def test_mixed_line_keeps_its_font_while_fitting(self):
        draw = ImageDraw.Draw(Image.new('L', (1600, 200)))
        with mock.patch.object(layouts, 'font', wraps=layouts.font) as face:
            label = '東京 · Concerto'
            text, selected = layouts.fit_text(draw, label, 300, 96)
        self.assertGreater(face.call_count, 1)
        self.assertTrue(all(args[1] == label for args, _ in face.call_args_list))
        self.assertLessEqual(draw.textlength(text, font=selected), 300)
