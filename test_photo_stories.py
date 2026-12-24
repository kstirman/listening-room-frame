"""Synthetic photo index, temporary private queue and a simulated display."""
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
import hashlib
import io
import json
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from bridge import Bridge, _JpegBuffer
import idle_photos
import layouts
from photo_stream import Index, Stream
import photo_stories as stories


def picture(i):
    return {'key': f'{10000+i:064x}', 'content_key': f'{i+1:064x}',
            'date': (date(1990, 1, 1) + timedelta(days=i)).isoformat(),
            'width': 160, 'height': 120, 'url': 'unused', 'video': False}


def annotation(i):
    return dict(visual=dict(image=dict(kind='photograph'),
                            people=dict(grouping='solo', main_count=1, prominence='primary',
                                        capture_style='candid' if i % 2 else 'posed'),
                            environment=dict(setting='indoor dining room')),
                local_metrics={'dhash': hashlib.sha256(str(i).encode()).hexdigest()[:16]})


class StoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.index = Index(self.root/'index.sqlite3')
        self.addCleanup(self.index.close)
        self.source = self.root/'analysis.sqlite3'
        self.exclude = self.root/'excluded.json'
        self.block()
        self.config = dict(photo_analysis_file=str(self.source), photo_themes_enabled=True,
                           photo_story_mix_enabled=True, photo_prefetch_count=10,
                           photo_exclusions_file=str(self.exclude), photo_stream_dir=str(self.root),
                           idle_photos_enabled=True, memory_uploads=True)
        image = io.BytesIO()
        Image.new('RGB', (160, 120), 'steelblue').save(image, 'JPEG')
        self.fetch = Mock(return_value=image.getvalue())
        self.now = 1792368000
        self.restart()

    def restart(self):
        self.stream = Stream(self.config, client=Mock(), fetch=self.fetch, clock=lambda: self.now)
        self.planner = self.stream.themes
        self.planner.rng = random.Random(17)

    def block(self, content=(), media=()):
        self.exclude.write_text(json.dumps(dict(schema=1, content_keys=content, media_keys=media)))

    def load(self, rows, facts=None):
        self.rows = rows
        self.index.upsert(rows, 'one')
        with closing(sqlite3.connect(self.source)) as db, db:
            db.executescript('CREATE TABLE photo_analysis(content_key TEXT,analysis_json TEXT);'
                             'CREATE TABLE photo_tags(content_key TEXT,category TEXT,value TEXT);')
            for i, row in enumerate(rows):
                record = annotation(i)
                if facts:
                    record['visual'].update(facts[i])
                db.execute('INSERT INTO photo_analysis VALUES(?,?)', (row['content_key'], json.dumps(record)))
        self.planner.refresh()

    def editor(self, step=0):
        return stories.Editor(self.planner, self.index.rows(), {'photo_story_step':step}, [],
                              self.planner.data(), 10)

    def fill(self, state):
        self.stream.state = state
        self.stream.fill(self.index)
        fresh = [r for r in self.stream.available() if r['file'] not in state.get('photo_recent', [])]
        return self.planner.prepared_story(state, fresh)

    def accept(self, state, card, ident):
        if card['layout'] != 'mosaic':
            for i in range(len(card['photos'])):
                idle_photos.remember(card['photos'], i, state)
        stories.confirmed(state, card)
        self.planner.record(ident, card['photos'], card)
        self.now += 21

    def test_program_and_confirmed_mix_with_warm_history(self):
        target = {'single':9, 'pair':4, 'story':3, 'calendar':2, 'mosaic':2}
        for program in (stories.PROGRAM, stories.LONG_WALK):
            self.assertEqual(dict(Counter(program), mosaic=2), target)
        rows = [dict(picture(i), date=f'{1980+i%36:04}-{1+i//36:02}-10') for i in range(432)]
        self.load(rows, [dict(animals=[dict(kind='dog', action='lying on a couch')])] * len(rows))
        state = {}
        results = []
        for i in range(59):
            card = self.fill(state)
            self.assertIsNotNone(card, i)
            photos = card['photos']
            self.assertLessEqual(len(self.stream.queued()), 10)
            if card['layout'] == 'mosaic':
                self.assertEqual(len(photos), 28)
                self.assertEqual({p['content_key'] for p in photos},
                                 {p['content_key'] for p in self.planner.history()})
            else:
                self.assertFalse({p['key'] for p in photos}.intersection(state.get('photo_recent', [])))
            results.append(card['layout'])
            self.accept(state, card, str(i))
        self.assertEqual(Counter(results[-20:]), target)
        self.assertEqual(Counter(results[-40:-20]), target)
        self.assertEqual(len(self.planner.history()), 28)
        self.assertEqual(len(state['photo_story_recent']), 100)

    def test_handoff_changes_motif_and_survives_small_queue_and_restart(self):
        dog = [dict(kind='dog', action='running')]
        self.load([picture(i) for i in range(3)], [
            dict(animals=dog), dict(animals=dog, environment={'terrain_water':['snow']}),
            dict(environment={'terrain_water':['snow']})])
        self.stream.count = 2
        state = {}
        first = self.fill(state)
        self.assertEqual(first['recipe']['id'], 'handoff')
        self.assertEqual(self.fetch.call_count, 2)
        self.assertEqual(self.planner.history(), [])
        self.accept(state, first, 'first')
        self.restart()
        second = self.fill(state)
        self.assertEqual(second['photos'][0]['content_key'], self.rows[1]['content_key'])
        self.accept(state, second, 'second')
        third = self.fill(state)
        self.assertEqual(third['recipe']['id'], 'handoff')
        self.assertNotEqual(third['photos'][0]['key'], first['photos'][0]['key'])

    def test_contact_sheet_spans_all_months_without_twelve_downloads(self):
        rows = [dict(picture(i), date=f'2000-{1+i:02}-06') for i in range(12)]
        self.load(rows)
        state = {'photo_story_step':31}
        months = []
        for i in range(3):
            card = self.fill(state)
            if not i:
                self.assertEqual(self.fetch.call_count, 8)
            self.assertEqual(card['recipe']['quarter'], i+1)
            months.extend(int(r['date'][5:7]) for r in card['photos'])
            self.accept(state, card, str(i))
            self.restart()
        self.assertEqual(months, list(range(1, 13)))

    def test_same_day_requires_distinct_roles_and_compatible_setting(self):
        rows = [dict(picture(i), date='2017-04-05') for i in range(3)]
        self.load(rows, [dict(display=dict(suggested_roles=['establishing view'])),
                         dict(activities=dict(energy='active')),
                         dict(composition=dict(subject_scale='close portrait'))])
        editor = self.editor()
        self.assertEqual(editor.day_trip(), [r['content_key'] for r in rows])
        self.assertTrue(editor.matched_pair('outtake'))
        editor.poses.clear()
        self.assertIsNone(editor.matched_pair('outtake'))
        editor.features = {r['content_key']: ('photograph', '0'*16) for r in rows}
        self.assertIsNone(editor.day_trip())

    def test_sports_exclude_stationary_only_and_unrelated_sports(self):
        rows = [dict(picture(i), date='2010-03-01') for i in range(3)]
        self.load(rows, [dict(activities=dict(sports=[dict(name=name, participation=part)]))
                         for name, part in [('soccer','active'), ('futsal','stationary_with_equipment'),
                                            ('skiing','stationary_with_equipment')]])
        editor = self.editor()
        pair = editor.matched_pair('sidelines')
        self.assertEqual(pair['members'], [r['content_key'] for r in rows[:2]])
        editor.used.add(rows[0]['content_key'])
        self.assertIsNone(editor.matched_pair('sidelines'))

    def test_repeated_places_require_sourced_names(self):
        self.load([dict(picture(i), date=f'200{i}-03-01') for i in range(2)])
        for i, r in enumerate(self.rows):
            self.index.extra(r['key'], dict(location='Near Sample', location_source='GPS' if i else ''))
        editor = self.editor()
        self.assertEqual(len(editor.places['Near Sample']), 1)
        self.index.extra(self.rows[0]['key'], dict(location='Near Sample', location_source='GPS'))
        self.assertEqual(len(self.editor().places['Near Sample']), 2)

    def test_decade_is_exact_and_day_change_retires_queue(self):
        self.load([dict(picture(i), date=f'{1990+10*i}-02-02') for i in range(3)])
        with patch.object(self.planner.rng, 'choice', return_value='decade'):
            card = self.editor().calendar()[0]
        self.assertEqual(card['id'], 'decade')
        years = [int(d[:4]) for d in card['dates']]
        self.assertTrue(all(b-a == 10 for a, b in zip(years, years[1:])))
        self.fill({})
        self.now += 86400
        self.assertIsNone(self.planner.prepared_story({}, self.stream.available()))

    def test_excluded_removed_or_redated_member_blocks_whole_card(self):
        self.load([dict(picture(i), date='2008-02-13') for i in range(2)])
        state = {'photo_story_step':3}
        card = self.fill(state)
        self.assertEqual(card['layout'], 'pair')
        second = self.rows[1]
        self.block(media=[second['key']])
        self.assertFalse(self.planner.still_current(card['photos']))
        self.assertIsNone(self.planner.prepared_story(state, self.stream.available()))
        self.block(content=[second['content_key']])
        self.assertFalse(self.planner.still_current(card['photos']))
        self.exclude.write_text('broken')
        self.assertFalse(self.planner.still_current(card['photos']))
        self.block()
        self.index.upsert([dict(second, date='2008-02-14')], 'two')
        self.assertFalse(self.planner.still_current(card['photos']))
        self.index.finish('two', self.now)
        self.assertIsNone(self.planner.prepared_story(state, card['photos']))

    def test_failed_second_download_publishes_no_fragment_as_a_pair(self):
        self.load([dict(picture(i), date='2016-06-01') for i in range(2)])
        self.fetch.side_effect = [self.fetch.return_value, OSError(), OSError()]
        card = self.fill({'photo_story_step':3})
        self.assertEqual(card['layout'], 'single')
        self.assertEqual(len(card['photos']), 1)
        self.assertEqual(self.planner.history(), [])

    def test_failed_tv_selection_cannot_advance_or_count(self):
        self.load([dict(picture(i), date='2008-02-12') for i in range(2)])
        bridge = Bridge(self.config, self.root/'bridge')
        bridge.state['photo_story_step'] = 3
        self.fill(bridge.state)
        bridge.photo_stream = self.stream
        tv = Mock()
        tv.get_current.return_value = {'content_id':'original'}
        tv.get_artmode.return_value = 'on'
        tv.upload.side_effect = ['first', 'second']
        bridge.television = Mock(return_value=tv)
        bridge.select = Mock(side_effect=[RuntimeError('unconfirmed'), None])
        with self.assertRaises(RuntimeError):
            bridge.show_idle_photo()
        self.assertEqual(bridge.state['photo_story_step'], 3)
        self.assertEqual(self.planner.history(), [])
        bridge.show_idle_photo()
        self.assertEqual(bridge.state['photo_story_step'], 4)
        self.assertEqual(len(self.planner.history()), 2)
        receipt = bridge.state['photo_receipts'][-1]
        self.planner.record(receipt['id'], receipt['photos'], receipt['presentation'])
        self.assertEqual(sum(n for n, _ in self.planner.data()[3].values()), 2)

    def test_print_bounds_order_and_no_distortion(self):
        for ratios in ([.75, 4/3], [1.78, 1.6], [.6,.8,1.6], [.75,1.33,1.33,.75], [1.7]*4):
            boxes = layouts.print_boxes(ratios)
            for i, (x, y, w, h) in enumerate(boxes):
                self.assertAlmostEqual(w/h, ratios[i], delta=.01)
                self.assertTrue(x >= 79 and y >= 79 and x+w <= 3761 and y+h <= 1897)
                for xx, yy, ww, hh in boxes[:i]:
                    self.assertTrue(x+w <= xx or xx+ww <= x or y+h <= yy or yy+hh <= y)
        self.assertEqual(stories._corner('upper-right sky'), 'tr')
        self.assertEqual(stories._corner('upper left or right'), '')

    def test_render_copy_only_and_supported_layouts(self):
        source = self.root/'original.png'
        Image.new('RGB', (240, 160), 'red').save(source)
        before = source.read_bytes()
        row = dict(path=source, date='2017-01-01', caption='January 1, 2017')
        for size in range(1, 5):
            with _JpegBuffer() as out:
                layouts.photo_story([row]*size, dict(title='Example', mono=True, corner='tr'), out)
                with Image.open(out) as display:
                    self.assertEqual(display.size, (3840,2160))
                    if size == 1:
                        r, g, b = display.getpixel((1920, 1080))
                        self.assertEqual(r, g)
                        self.assertEqual(g, b)
            self.assertEqual(before, source.read_bytes())


    def test_bad_cache_member_is_replaced_without_deleting_good_neighbor(self):
        self.load([dict(picture(i), date='2008-02-13') for i in range(2)])
        state = {'photo_story_step':3}
        card = self.fill(state)
        good, bad = [p['path'] for p in card['photos']]
        good_before = good.stat()
        bad.write_bytes(b'broken jpg')
        self.stream.review_cache(card['photos'])
        self.assertEqual(self.fill(state)['layout'], 'pair')
        with Image.open(bad) as picture_file:
            picture_file.load()
        self.assertEqual(good.stat().st_mtime_ns, good_before.st_mtime_ns)
        self.assertEqual(self.planner.history(), [])

    def test_no_fragment_if_a_member_is_lost_between_upload_and_select(self):
        self.load([dict(picture(i), date='2008-02-12') for i in range(2)])
        bridge = Bridge(self.config, self.root/'bridge')
        bridge.state['photo_story_step'] = 3
        self.fill(bridge.state)
        bridge.photo_stream = self.stream
        tv = Mock()
        tv.get_current.return_value = {'content_id':'original'}
        tv.get_artmode.return_value = 'on'
        def uploaded(*args, **kwargs):
            self.block(media=[self.rows[1]['key']])
            return 'pending'
        tv.upload.side_effect = uploaded
        bridge.television = Mock(return_value=tv)
        bridge.show_idle_photo()
        tv.select_image.assert_not_called()
        self.assertEqual(bridge.state['photo_story_step'], 3)
        self.assertEqual(self.planner.history(), [])

    def test_long_walk_has_seven_distinct_dates_and_changing_connections(self):
        self.load([picture(i) for i in range(7)])
        for i, row in enumerate(self.rows):
            tokens = frozenset(str(j) for j in (i-1, i) if 0 <= j < 6)
            self.planner.story_facts[row['content_key']] = stories.Facts(motifs=tokens)
        editor = self.editor(36)
        start = editor.next_card()
        cards = [start] + start['following']
        self.assertEqual(len(cards), 7)
        members = [c['members'][0] for c in cards]
        self.assertEqual(len(set(members)), 7)
        shared = [editor.links[a] & editor.links[b] for a, b in zip(members, members[1:])]
        self.assertTrue(all(shared))
        self.assertEqual(len(set.union(*shared)), 6)

    def test_worker_startup_does_not_consume_a_cached_story_as_a_single(self):
        self.load([dict(picture(i), date='2008-02-12') for i in range(2)])
        state = {'photo_story_step':3}
        self.fill(state)
        self.restart()
        bridge = Bridge(self.config, self.root/'bridge')
        bridge.state.update(state)
        bridge.photo_stream = self.stream
        bridge.television = Mock()
        bridge.show_idle_photo()
        bridge.television.assert_not_called()
        self.assertEqual(self.fill(state)['layout'], 'pair')

    def test_missing_sidecar_allows_ordinary_queue(self):
        self.index.upsert([picture(i) for i in range(3)], 'one')
        self.stream.fill(self.index)
        self.assertTrue(self.planner.story_fallback)
        self.assertEqual(len(self.stream.available()), 3)

    def test_calendar_and_sparse_fallback_never_claim_unknown_dates(self):
        self.load([dict(picture(i), date='') for i in range(2)])
        card = self.fill({'photo_story_step':5})
        self.assertEqual(card['layout'], 'single')
        self.assertEqual(card['photos'][0]['caption'], '')
        self.assertEqual(card['recipe']['title'], '')
