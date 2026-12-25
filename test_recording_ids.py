import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bridge import Bridge
import music_catalog
import recording_ids


class RecordingTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / 'music'
        self.root.mkdir()
        self.config = dict(library_root=str(self.root), library_resource_prefix='/files/',
                           local_art_hosts=['localhost'], auto_catalog=False,
                           qobuz_cache_first=True, qobuz_metadata_enabled=False)
        self.app = Bridge(self.config, self.home)
        self.store = self.app.music_catalog
        self.tags = dict(title='II. Slow', album='Pair', artist='Duo', duration_seconds=80)
        self.rows = {str(i+400): dict(self.tags, title=title, work='Suite', movementName=title,
                    composer='Writer', _edition_verified='set', _catalog_album_id='set',
                    _catalog_track_id=str(i+400), _catalog_complete=True, _catalog_expected_tracks=2,
                    _identity_album='pair') for i,title in enumerate(('I. Fast','II. Slow'),1)}
        self.track = dict(self.tags,album_id='set',object_id='qobuz/track/402')

    def put(self, rows):
        with self.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO editions VALUES('set',0,?)",(json.dumps(rows),))

    def test_edition_across_players_restart_and_refresh(self):
        self.put(self.rows)
        first = self.app.details(self.track)
        rid = self.app.recording_id
        self.assertRegex(rid, '^[a-f0-9]{32}$')
        self.assertNotIn('recording_id',first)
        self.put(self.rows)
        app = Bridge(self.config,self.home)
        for metadata in (dict(self.tags,object_id='qobuz/track/402',title='Different'),
                         dict(self.tags,object_id='72',title='Suite: II. Slow',
                              albumArtURI='https://static.qobuz.com/images/covers/ab/cd/set_600.jpg')):
            context = app.details(metadata)
            self.assertEqual(rid,app.recording_id)
            self.assertEqual(context['composition'],first['composition'])
            self.assertEqual(context['composition']['index'],1)
            app.details(metadata)
            self.assertEqual(rid,app.recording_id)
        app.details(dict(self.tags,object_id='402'))
        self.assertIsNone(app.recording_id)

    def test_ambiguous_and_conflicting_input(self):
        self.rows['401']['title'] = self.tags['title']
        self.put(self.rows)
        self.assertIsNone(recording_ids.display_match(self.store,self.tags,'set'))
        no_parent = dict(self.tags,object_id=self.track['object_id'])
        self.assertIsNone(recording_ids.display_match(self.store,no_parent,'other'))
        self.assertIsNone(recording_ids.display_match(self.store,dict(no_parent,duration_seconds=81),None))

    def test_new_local_shared_and_ambiguous(self):
        path = self.root/'one.flac'
        path.touch()
        with patch('music_catalog.local_composition.probe',return_value=self.tags):
            self.store.sync_library(self.root)
            direct = dict(self.tags,resource='http://localhost/files/one.flac')
            proxy = dict(self.tags,resource='http://localhost/audirvana/123')
            self.app.details(direct)
            rid = self.app.recording_id
            self.assertIsNotNone(rid)
            self.app.details(proxy)
            self.assertEqual(self.app.recording_id,rid)
            (self.root/'copy.flac').touch()
            self.store.sync_library(self.root)
            self.app.details(proxy)
            self.assertIsNone(self.app.recording_id)
            self.app.details(direct)
            self.assertEqual(self.app.recording_id,rid)
            path.write_bytes(b'other')
            self.store.sync_library(self.root)
            self.app.details(direct)
            self.assertNotEqual(self.app.recording_id,rid)

    def test_existing_catalog_and_new_provider_import(self):
        store = music_catalog.Store(self.home/'other.db')
        with store.connect() as db:
            db.execute("INSERT INTO editions VALUES('set',0,?)",(json.dumps(self.rows),))
        recording_ids.install(store)
        with store.connect() as db:
            first = recording_ids._get(db,'edition','set','402')
            self.assertIsNotNone(first)
            for album in ('set','second'):
                data = dict(album_id=album,tracks={'402':self.tags})
                db.execute("INSERT OR REPLACE INTO metadata_records VALUES('jplay',?,0,?)",
                           (album,json.dumps(data)))
            self.assertEqual(first,recording_ids._get(db,'edition','set','402'))
            other = recording_ids._get(db,'edition','second','402')
            self.assertTrue(other and first != other)
        recording_ids.install(store)
        self.assertIsNone(recording_ids.display_match(store,dict(self.tags,object_id='qobuz/track/402'),None))

    def test_corroborated_ordinal_alias(self):
        rows = {}
        for i,row in enumerate(self.rows.values(),1):
            del row['_catalog_track_id']
            rows[str(i)] = dict(row,_source_ordinal=i)
        self.put(rows)
        data = dict(album_id='set',volumes=1,expected_tracks=2,
                    provenance={'source':'JPLAY local music database'},
                    tracks={'402':dict(self.tags,track_number=2)})
        with self.store.connect() as db:
            db.execute("INSERT INTO metadata_records VALUES('jplay','set',0,?)",(json.dumps(data),))
        self.app.details(self.track)
        rid = self.app.recording_id
        self.assertIsNotNone(rid)
        app = Bridge(self.config,self.home)
        context = app.details(dict(self.track,title='New renderer spelling'))
        self.assertEqual(context['composition']['index'],1)
        self.assertEqual(app.recording_id,rid)

    def test_provider_first_keeps_original_id_after_review(self):
        data = dict(album_id='set',volumes=1,expected_tracks=2,
                    provenance={'source':'JPLAY local music database'},
                    tracks={'402':dict(self.tags,track_number=2)})
        with self.store.connect() as db:
            db.execute("INSERT INTO metadata_records VALUES('jplay','set',0,?)",(json.dumps(data),))
        self.app.details(self.track)
        before = self.app.recording_id
        self.assertIsNotNone(before)
        rows = {}
        for i,row in enumerate(self.rows.values(),1):
            del row['_catalog_track_id']
            rows[str(i)] = dict(row,_source_ordinal=i)
        self.put(rows)
        self.app.details(dict(self.track,title='Other spelling'))
        self.assertEqual(self.app.recording_id,before)
        self.assertEqual(recording_ids.lookup(self.store,{},before)[1]['index'],1)

    def test_verified_local_move_and_replacement(self):
        path = self.root/'original.flac'
        path.touch()
        payload = dict(fields=self.tags, tags=self.tags, local_edition='example',
                       verified_file_sha256='1'*64, authority_version=1)
        def publish(file):
            with self.store.connect() as db:
                db.execute("INSERT OR REPLACE INTO local_tracks VALUES(?,?,?,?,?)",
                           (str(file),str(self.root),0,file.stat().st_mtime_ns,json.dumps(payload)))
            self.app.details(dict(self.tags,resource='http://localhost/files/'+file.name))
            return self.app.recording_id
        rid = publish(path)
        self.assertIsNotNone(rid)
        moved = path.rename(self.root/'moved.flac')
        self.assertIsNone(recording_ids.lookup(self.store,self.config,rid))
        self.assertEqual(publish(moved),rid)
        self.assertEqual(recording_ids.lookup(self.store,self.config,rid)[0]['title'],'II. Slow')
        payload['verified_file_sha256']='2'*64
        self.assertNotEqual(publish(moved),rid)
        self.assertIsNone(recording_ids.lookup(self.store,self.config,rid))

    def test_missing_source_or_duplicate_position_cannot_create_alias(self):
        row = self.rows['402']
        del row['_catalog_track_id']
        self.put({'2':dict(row,_source_ordinal=2)})
        data = dict(album_id='set',volumes=1,expected_tracks=2,
                    provenance={'source':'JPLAY local music database'},
                    tracks={k:dict(self.tags,track_number=2) for k in ('402','403')})
        with self.store.connect() as db:
            db.execute("INSERT INTO metadata_records VALUES('jplay','set',0,?)",(json.dumps(data),))
            self.assertIsNone(recording_ids._link(db,'set','402'))

    def test_direct_dsp_and_studio_resolve_same_private_recording(self):
        from test_studio_bridge import CONFIG, HOST, SOURCE, WAV, fixture, observe, recording, sample
        player = fixture(self.home/'playback', CONFIG)
        del player.details  # Exercise the real resolver behind the simulated transport.
        player.config['signal_card']['audirvana'] = [HOST + ':2005']
        recording(player)
        sample(player,SOURCE)
        player.step()
        rid = player.recording_id
        self.assertIsNotNone(rid)
        sample(player,WAV)
        player.step()
        self.assertEqual(player.recording_id,rid)
        observe(player)
        player.step()
        self.assertEqual(player.recording_id,rid)
        self.assertFalse(player.backgrounds.lookup.call_args.kwargs['allow_paid'])
