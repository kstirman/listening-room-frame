import base64
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from PIL import Image

import album_backgrounds as a
import layouts


class BackgroundTests(TestCase):
    def test_prompt_reserves_cover_subject_and_text_zones(self):
        text = a.build_prompt('Synthetic album', 'Synthetic artist', True)
        for phrase in ('left 43%', 'upper right', 'only focal point',
                       'upper 40%', 'entire face', 'No words'):
            self.assertIn(phrase, text)
        self.assertIn('Omit human figures', a.build_prompt('Synthetic album', '', False))

    def test_cache_is_available_without_paid_access(self):
        with TemporaryDirectory() as root:
            b = a.Backgrounds(root, {})
            e = 'qobuz:example'
            with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic'}):
                with mock.patch.object(b.worker, 'submit') as submit:
                    self.assertIsNone(b.lookup(e, 'Example', 'Artist'))
                    submit.assert_not_called()
                    b.path_for(e).write_bytes(b'cached example')
                    self.assertEqual(b.lookup(e, 'Example', 'Artist'), b.path_for(e))

    def test_generation_is_deduplicated_and_has_no_redirect_or_live_network(self):
        with TemporaryDirectory() as root:
            b = a.Backgrounds(root, {})
            p = b.path_for('qobuz:example')
            im = Image.new('RGB', a.SIZE)
            data = io.BytesIO()
            im.save(data, 'PNG')
            body = {'data': [{'b64_json': base64.b64encode(data.getvalue()).decode()}]}
            with mock.patch.object(a, 'fetch', return_value=mock.Mock(content=json.dumps(body).encode())) as fetch:
                b.generate(p, 'Example', 'Artist', 'synthetic')
                b.generate(p, 'Example', 'Artist', 'synthetic')
                self.assertTrue(p.with_suffix('.attempt').is_file())
                self.assertEqual(fetch.call_count, 1)
                self.assertEqual(fetch.call_args.args[1], a.API + 'generations')
                self.assertTrue(p.is_file())
                self.assertEqual(fetch.call_args.kwargs['json']['n'], 1)
                self.assertEqual(fetch.call_args.kwargs.get('same_origin_redirects', 0), 0)
            cover = Path(root) / 'cover.jpg'
            Image.new('RGB', (200, 200), 'red').save(cover)
            rendered = Path(root) / 'rendered.jpg'
            a.render(p, cover, 'Album', 'Artist', {}, rendered, layouts)
            with Image.open(rendered) as output:
                self.assertEqual(output.size, (3840, 2160))
                r, g, b = output.getpixel((400, 1000))
                self.assertGreater(r, g + 100)
