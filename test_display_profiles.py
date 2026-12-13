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
