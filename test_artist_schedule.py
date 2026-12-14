"""Synthetic checks of the in-app clock, credit path and paid opt-ins."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import album_backgrounds
import artist_roster as ar
import bridge


class ArtistScheduleTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = dict(artist_roster_refresh_days=7, playback_stats_enabled=True, poll_seconds=2)
        ar.seed(self.root, ['Example Writer'])

    def app(self, **options):
        app = bridge.Bridge(dict(self.config, **options), self.root)
        self.addCleanup(app.session.close)
        return app

    def test_main_loop_runs_offline_and_resumes_from_checkpoint(self):
        app = self.app()
        path = self.root / 'settings.json'
        path.write_text(json.dumps(self.config))
        app.step = mock.Mock(side_effect=ConnectionError)
        app.restore = mock.Mock()
        with mock.patch('sys.argv', ['bridge', '--config', str(path), '--state-dir', str(self.root)]), \
                mock.patch('bridge.Bridge', return_value=app), mock.patch('bridge.signal.signal'), \
                mock.patch('bridge.os.umask'), mock.patch('bridge.LOG'), \
                mock.patch('bridge.select.select', side_effect=lambda *args: setattr(app, 'running', False)), \
                mock.patch('artist_roster.time.time', return_value=100):
            bridge.main()
            app.artist_schedule.worker.join(3)
        self.assertEqual(ar.status(self.root)['last_success'], 100)
        due = 100 + 7 * ar.DAY
        self.assertEqual(app.artist_schedule.due, due)
        resumed = self.app().artist_schedule
        with mock.patch('artist_roster.time.time', return_value=due-1), \
                mock.patch('artist_roster._qualifying') as query:
            resumed.tick()
            resumed.worker.join(3)
            with mock.patch('artist_roster._open') as opened:
                resumed.tick()
                opened.assert_not_called()
            query.assert_not_called()
        with mock.patch('artist_roster.time.time', return_value=due):
            resumed.tick()
            resumed.worker.join(3)
        self.assertEqual(ar.status(self.root)['last_success'], due)
        self.assertIsNone(self.app(artist_roster_refresh_days=0).artist_schedule)
        self.assertIsNone(self.app(playback_stats_enabled=False).artist_schedule)

    def test_missing_roster_preserves_exclusions_by_refusing_recreation(self):
        schedule = self.app().artist_schedule
        path = self.root / 'artist-roster.sqlite3'
        path.rename(self.root / 'saved.sqlite3')
        with mock.patch('artist_roster.time.time', return_value=500), self.assertLogs('frame-art'):
            schedule.tick()
            schedule.worker.join(3)
        self.assertFalse(path.exists())
        self.assertEqual(schedule.due, 4100)
        for invalid in (True, -1, 3.5, '7'):
            with self.assertRaises(ValueError):
                ar.refresh(self.root, days=invalid)

    def test_credit_path_and_withholding(self):
        app = self.app(album_backgrounds_enabled=True, album_background_use_artist_roster=True)
        app.observe_playback = mock.Mock()
        app.television = mock.Mock(return_value=None)
        app.backgrounds.lookup = mock.Mock(return_value=None)
        data = dict(object_id='qobuz/track/1', album_id='a', album='Title',
                    artist='Example Band', title='Example Title')
        app.playback = lambda: ('PLAYING', data)
        details = dict(conductor='Example Director', liner_notes={'songwriters': 'Example Writer'})
        app.details = lambda _: details
        app.listening.observe = mock.Mock()
        app.listening.classify = mock.Mock()
        app.step()
        groups = app.backgrounds.lookup.call_args.kwargs['groups']
        self.assertEqual(groups, dict(artist=['Example Band'], performer=['Example Director'],
                                      songwriter=['Example Writer']))
        app.listening.classify.assert_called_once_with(groups)
        details['_withheld'] = ['composer']
        app.step()
        self.assertIsNone(app.backgrounds.lookup.call_args.kwargs['groups'])
        details.clear()
        data.pop('object_id')
        app.step()
        self.assertIsNone(app.backgrounds.lookup.call_args.kwargs['groups'])

    def test_roster_needs_separate_permission_and_rechecks_before_dispatch(self):
        groups = {'songwriter': ['Example Writer']}
        for paid, enabled in ((False, True), (True, False), (True, True)):
            b = album_backgrounds.Backgrounds(self.root, dict(
                album_background_generation_enabled=paid, album_background_use_artist_roster=enabled))
            with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic'}), \
                    mock.patch.object(b.worker, 'submit') as submit:
                b.lookup('qobuz:x', 'Example Writer', 'Someone', groups={'genre': ['Example Writer']})
                submit.assert_not_called()
                b.lookup('qobuz:x', 'Title', 'Someone', groups=groups)
                if not (enabled and paid):
                    submit.assert_not_called()
                    continue
                submit.assert_called_once()
                ar.exclude(self.root, 'Example Writer')
                generate, *args = submit.call_args.args
                with mock.patch('album_backgrounds.fetch') as fetch:
                    generate(*args)
                    fetch.assert_not_called()
                self.assertFalse(b.path_for('qobuz:x').with_suffix('.attempt').exists())
                self.assertIsNone(b.pending)

    def test_explicit_edition_is_independent_of_roster(self):
        b = album_backgrounds.Backgrounds(self.root, dict(
            album_background_generation_enabled=True, album_background_generation_editions=['qobuz:x']))
        with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'synthetic'}), \
                mock.patch.object(b.worker, 'submit') as submit:
            b.lookup('qobuz:x', 'Title', 'Someone')
            submit.assert_called_once()
            self.assertIsNone(submit.call_args.args[-1])
