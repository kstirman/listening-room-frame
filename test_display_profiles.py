import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bridge import Bridge, display_profile


class DisplayProfiles(unittest.TestCase):
    def test_isolated_state_and_pairing(self):
        profiles = {k: dict(tv=k + '.local', tv_model='Frame') for k in ('one', 'two')}
        with tempfile.TemporaryDirectory() as tmp:
            def select(key):
                return Bridge(dict(active_tv=key, tv_profiles=profiles), tmp)

            a = select('one')
            a.state['original'] = 'first'
            a.save()
            b = select('two')
            self.assertNotIn('original', b.state)
            self.assertEqual(select('one').state['original'], 'first')
            self.assertEqual(a.root, b.root)
            b.session = Mock()
            b.session.get.return_value.content = b'{"device":{"modelName":"Frame"}}'
            with patch('bridge.SamsungTVArt') as art:
                b.television()
                self.assertEqual(art.call_args.args[0], 'two.local')
                self.assertEqual(art.call_args.kwargs['token_file'], str(b.state_file.parent / 'token'))
            self.assertNotEqual(a.state_file.parent, b.state_file.parent)

    def test_legacy_and_invalid_profiles(self):
        root = Path('data')
        config = dict(tv='example.local', tv_model='Frame')
        self.assertEqual(display_profile(config, root), (config, root))
        for entry in (None, {}, dict(tv='http://bad', tv_model='Frame'), dict(tv='one.local')):
            with self.assertRaises(ValueError):
                display_profile(dict(active_tv='one', tv_profiles={'one': entry}), root)
        with self.assertRaises(ValueError):
            display_profile(dict(config, active_tv='missing', tv_profiles={}), root)

    def test_size_override_does_not_change_pairing(self):
        profile = dict(tv='panel.local', tv_model='Frame')
        config = dict(active_tv='panel', tv_profiles={'panel': profile}, tv_size_inches=65)
        shared, location = display_profile(config, Path('data'))
        profile['tv_size_inches'] = 55
        selected, same = display_profile(config, Path('data'))
        self.assertEqual((shared['tv_size_inches'], selected['tv_size_inches']), (65, 55))
        self.assertEqual(location, same)
        for bad in (0, True, None, '55', float('nan'), 301):
            profile['tv_size_inches'] = bad
            with self.assertRaises(ValueError):
                display_profile(config, Path('data'))

    def test_full_grid_with_mixed_covers(self):
        import layouts
        from PIL import Image
        self.assertEqual(layouts.collage_grid(28, 65), (7, 4))
        self.assertEqual(layouts.collage_grid(16, 55), (5, 3))
        self.assertEqual(layouts.collage_grid(28, 43), (4, 2))
        for count in range(1, 29):
            c, r = layouts.collage_grid(count, 55)
            self.assertLessEqual(c*r, count)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = []
            for i in range(16):
                name = f'{i}.png'
                Image.new('RGB', (90 + i*4, 110), (240, 30+i*10, 20)).save(root/name)
                history.append({'cover': name})
            layouts.collage(history, root, root/'grid.jpg', inches=55)
            self.assertEqual(len(history), 16)
            with Image.open(root/'grid.jpg') as grid:
                self.assertEqual(grid.size, (3840, 2160))
                for i in range(15):
                    for dx, dy in ((0, 0), (384, 360), (767, 719)):
                        pixel = grid.getpixel((i%5*768+dx, i//5*720+dy))
                        self.assertGreater(pixel[0], 215)
                        self.assertAlmostEqual(pixel[1], 30+i*10, delta=6)
