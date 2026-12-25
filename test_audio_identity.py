"""Synthetic audio only. Never touch an actual library."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import wave

from mutagen.flac import FLAC

import audio_identity
import music_catalog
import recording_ids


class AudioIdentityTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home/'music'
        self.root.mkdir()
        self.config = dict(library_root=str(self.root),library_resource_prefix='/files/')
        self.store = music_catalog.Store(self.home/'test.db')
        recording_ids.install(self.store)

    def scan(self):
        tags = dict(title='Example',artist='Example Artist',album='Pair',duration_seconds=2)
        with patch('music_catalog.local_composition.probe',return_value=tags):
            self.store.sync_library(self.root)

    def resolve(self, path):
        return recording_ids.resolve(self.store,self.config,{},None,None,
                                     'http://local.invalid/files/'+path.name)

    def test_duplicate_copy_rename_and_retag(self):
        with patch('audio_identity.checksum',return_value='same'):
            a = self.root/'one.flac'
            a.write_bytes(b'a')
            self.scan()
            first = self.resolve(a)
            self.assertIsNotNone(first)
            b = self.root/'two.flac'
            shutil.copyfile(a,b)
            self.scan()
            second = self.resolve(b)
            self.assertTrue(second and first != second)
            a = a.rename(self.root/'renamed.flac')
            self.scan()
            self.assertEqual(self.resolve(a),first)
            with self.store.connect() as db:
                name,size,mtime = db.execute("SELECT path,size,mtime FROM local_tracks WHERE path=?",
                                             (str(self.root/'one.flac'),)).fetchone()
                self.assertTrue(audio_identity.relocated(db,str(self.root),name,size,mtime))
            b.write_bytes(b'retagged')
            self.scan()
            self.assertEqual(self.resolve(b),second)
            self.assertIsNotNone(recording_ids.lookup(self.store,self.config,first))
            with patch('audio_identity.checksum',side_effect=AssertionError('unexpected decode')):
                self.assertEqual(audio_identity.scan(self.store,self.root),{'cached':2,'missing':1})

    def test_copy_then_remove_after_scan_and_conflict(self):
        with patch('audio_identity.checksum',return_value='same'):
            a = self.root/'one.flac'
            a.write_bytes(b'a')
            self.scan()
            first = self.resolve(a)
            b = self.root/'copy.flac'
            b.write_bytes(b'b')
            a.unlink()
            self.scan()
            self.assertEqual(first,self.resolve(b))
            b.unlink()
            a.write_bytes(b'c')
            c = self.root/'more.flac'
            c.write_bytes(b'd')
            self.scan()
            self.assertNotEqual(self.resolve(a),self.resolve(c))

    def test_replacement_preserving_size_and_mtime(self):
        import os
        path = self.root/'one.flac'
        path.write_bytes(b'1')
        with patch('audio_identity.checksum',side_effect=['first','second']):
            self.scan()
            original = self.resolve(path)
            before = path.stat()
            path.write_bytes(b'2')
            os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
            self.scan()
            self.assertTrue(original and self.resolve(path) != original)
            self.assertIsNone(recording_ids.lookup(self.store,self.config,original))

    def test_concurrent_change_does_not_bind(self):
        path = self.root/'one.flac'
        path.touch()
        def changed(p):
            p.write_bytes(b'new bytes')
            return 'unusable'
        with patch('audio_identity.checksum',side_effect=changed):
            self.scan()
        self.assertIsNone(self.resolve(path))

    @skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'requires FFmpeg')
    def test_audio_only_and_replacement(self):
        wav = self.home/'sample.wav'
        def write(value):
            with wave.open(str(wav),'wb') as f:
                f.setparams((1,2,8000,0,'NONE',''))
                f.writeframes(value*16000)
        write(b'\x00\x01')
        original = audio_identity.checksum(wav)
        flac = self.root/'sample.flac'
        def encode():
            subprocess.run(['ffmpeg','-v','error','-y','-i',str(wav),str(flac)],check=True)
        encode()
        self.scan()
        rid = self.resolve(flac)
        self.assertIsNotNone(rid)
        digest = audio_identity.checksum(flac)
        self.assertTrue(digest.startswith('flac-pcm-v1:'))
        tags = FLAC(flac)
        tags['title'] = 'Revised title'
        tags.save(padding=lambda _: 40000)
        self.assertEqual(audio_identity.checksum(flac),digest)
        self.scan()
        self.assertEqual(rid,self.resolve(flac))
        flac = flac.rename(self.root/'changed.flac')
        self.scan()
        self.assertEqual(rid,self.resolve(flac))
        write(b'\x00\x02')
        self.assertNotEqual(original,audio_identity.checksum(wav))
        encode()
        self.scan()
        self.assertNotEqual(rid,self.resolve(flac))
        self.assertIsNone(recording_ids.lookup(self.store,self.config,rid))
