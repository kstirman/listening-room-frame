"""Content evidence for local recording IDs, independent of tags and filenames."""
from collections import Counter, defaultdict
import json
import re
import sqlite3
import subprocess
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata_audio_paths(
 root TEXT NOT NULL, path TEXT NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
 ctime INTEGER NOT NULL, dev INTEGER NOT NULL, ino INTEGER NOT NULL, audio TEXT NOT NULL,
 edition TEXT, rid TEXT NOT NULL, PRIMARY KEY(root,path,size,mtime,ctime));
CREATE INDEX IF NOT EXISTS audio_recording ON metadata_audio_paths(rid);
"""
_FORMATS = 'flac,wav,aiff,mov,mp3,dsf,ape,ogg,wv'


def checksum(path):
    # STREAMINFO contains the checksum of the uncompressed interleaved samples.
    with path.open('rb') as stream:
        header = stream.read(42)
    if (len(header) == 42 and header[:4] == b'fLaC' and header[4] & 127 == 0
            and header[5:8] == b'\x00\x00\x22' and any(header[26:])):
        # Sample rate, channels, bit depth and sample count precede the MD5.
        return 'flac-pcm-v1:' + header[18:].hex()
    # Limit decoding to a local audio stream. No pictures, chapters or tags.
    options = ['-v','error','-protocol_whitelist','file','-format_whitelist',_FORMATS]
    def run(args):
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=600, check=True).stdout.strip()
    info = run(['ffprobe', *options, '-select_streams','a:0','-show_entries',
                'stream=sample_rate,channels','-of','csv=p=0',str(path)])
    if not re.fullmatch(rb'[1-9][0-9]*,[1-9][0-9]*',info):
        raise ValueError('Invalid audio layout')
    digest = run(['ffmpeg','-nostdin','-xerror', *options, '-threads','1','-i',str(path),
                  '-map','0:a:0','-map_metadata','-1','-map_chapters','-1',
                  '-c:a','pcm_s32le','-f','hash','-hash','sha256','-'])
    if not re.fullmatch(rb'SHA256=[0-9a-f]{64}',digest) or digest.endswith(
            b'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'):
        raise ValueError('No usable audio checksum')
    return 'pcm32-v1:' + info.decode() + ':' + digest[7:].decode()


def stamp(path):
    s = path.stat()
    return s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_dev,s.st_ino


def install(db):
    db.executescript(_SCHEMA)


def current(db, root, path):
    size,mtime,ctime,_,_ = stamp(path)
    row = db.execute("""SELECT rid FROM metadata_audio_paths
        WHERE root=? AND path=? AND size=? AND mtime=? AND ctime=?""",
        (str(root),str(path),size,mtime,ctime)).fetchone()
    return row[0] if row else None


def paths(db, root, rid):
    return db.execute("""SELECT DISTINCT a.path,a.size,a.mtime FROM metadata_audio_paths a
        JOIN local_tracks l USING(root,path,size,mtime) WHERE a.root=? AND a.rid=?""",
        (root,rid)).fetchall()


def relocated(db, root, name, size, mtime):
    """An old catalog row must not block timing after a verified move."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='metadata_audio_paths'").fetchone():
        return False
    row = db.execute("""SELECT rid FROM metadata_audio_paths
        WHERE root=? AND path=? AND size=? AND mtime=? ORDER BY rowid DESC LIMIT 1""",
        (root,name,size,mtime)).fetchone()
    if not row:
        return False
    for other,_,_ in paths(db,root,row[0]):
        path = Path(other)
        if other != name and path.is_file() and current(db,root,path)==row[0]:
            return True
    return False


def scan(store, root):
    """Assign content aliases outside the playback thread. Never edit music."""
    import recording_ids
    root = Path(root).resolve()
    scope = str(root)
    with store.connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='metadata_audio_paths'").fetchone():
            return {}
        history = db.execute("""SELECT path,size,mtime,ctime,dev,ino,audio,edition,rid
            FROM metadata_audio_paths WHERE root=? ORDER BY rowid""",(scope,)).fetchall()
        rows = db.execute(f"""SELECT path,size,mtime,json_extract(payload,'$.local_edition'),
            {recording_ids._LOCAL} FROM local_tracks WHERE root=?""",(scope,)).fetchall()
    cached = {}
    previous = defaultdict(list)
    contents = {}
    for name,size,mtime,ctime,dev,ino,audio,edition,rid in history:
        cached[name,size,mtime,ctime,dev,ino] = rid
        contents[rid] = audio
        previous[audio].append((name,dev,ino,edition,rid))
    pending = []
    active = set()
    counts = Counter()
    for name,size,mtime,edition,locator in rows:
        path = Path(name)
        try:
            if not path.is_relative_to(root) or not path.is_file() or path.resolve() != path:
                counts['missing'] += 1
                continue
            state = stamp(path)
            if state[:2] != (size,mtime):
                counts['stale'] += 1
                continue
            known = cached.get((name,*state))
            if known:
                active.add(known)
                counts['cached'] += 1
                continue
            audio = checksum(path)
            if stamp(path) != state:
                counts['changed'] += 1
                continue
            pending.append((path,state,edition,locator,audio))
        except (ValueError,OSError,subprocess.SubprocessError):
            counts['unreadable'] += 1
    multiplicity = Counter(item[-1] for item in pending)
    # Reserve same-path retags first so a new copy cannot take their IDs.
    pending.sort(key=lambda item: not any(old[0]==str(item[0]) for old in previous[item[-1]]))
    with store.connect() as db:
        for path,state,edition,locator,audio in pending:
            name = str(path)
            try:
                if stamp(path) != state:
                    counts['changed'] += 1
                    continue
            except OSError:
                counts['changed'] += 1
                continue
            if not db.execute(f"""SELECT 1 FROM local_tracks WHERE root=? AND path=?
                    AND size=? AND mtime=? AND {recording_ids._LOCAL}=?""",
                    (scope,name,*state[:2],locator)).fetchone():
                counts['changed'] += 1
                continue
            exact,renamed,missing = set(),set(),set()
            for old,dev,ino,prior,rid in previous[audio]:
                if rid in active or (prior and edition and prior != edition):
                    continue
                if name == old:
                    exact.add(rid)
                elif not Path(old).exists():
                    missing.add(rid)
                    if (dev,ino)==state[3:]:
                        renamed.add(rid)
            candidates = exact or renamed
            if not candidates and multiplicity[audio]==1 and len({v[-1] for v in previous[audio]})==1:
                candidates = missing
            if len(candidates)==1:
                rid = next(iter(candidates))
                counts['reused'] += 1
            else:
                rid = recording_ids._get(db,'file',scope,locator)
                if not rid:
                    counts['unknown'] += 1
                    continue
                if rid in active or (rid in contents and contents[rid] != audio):
                    # A replacement can preserve size and mtime. The legacy
                    # path locator must not give different audio the old ID.
                    alternate = json.dumps([name,*state[:3],audio],separators=(',',':'))
                    db.execute("""INSERT INTO metadata_recording_ids(kind,scope,locator)
                        VALUES('file',?,?) ON CONFLICT DO NOTHING""",(scope,alternate))
                    rid = recording_ids._get(db,'file',scope,alternate)
            db.execute("""INSERT INTO metadata_audio_paths VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT DO NOTHING""",(scope,name,*state,audio,edition,rid))
            active.add(rid)
            counts['indexed'] += 1
    return dict(counts)
