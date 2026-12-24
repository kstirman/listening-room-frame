"""Optional, private, position-confirmed listening analytics for the UPnP renderer."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import unicodedata
from urllib.parse import urlparse

import local_composition

IDLE = frozenset({'STOPPED', 'NO_MEDIA_PRESENT', 'PAUSED_PLAYBACK', 'PAUSED'})
HARD_STOP = frozenset({'STOPPED', 'NO_MEDIA_PRESENT'})
KINDS = ('genre', 'recording_year', 'composition_year', 'release_year', 'composer', 'performer')
SCHEMA = """
CREATE TABLE IF NOT EXISTS play_events (
 id INTEGER PRIMARY KEY, observed_utc INTEGER NOT NULL, track_key TEXT NOT NULL,
 album_key TEXT NOT NULL, source TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS play_events_time ON play_events(observed_utc);
CREATE TABLE IF NOT EXISTS play_dimensions (
 track_key TEXT NOT NULL, kind TEXT NOT NULL, value_key TEXT NOT NULL,
 label TEXT NOT NULL, PRIMARY KEY(track_key, kind, value_key));
CREATE TABLE IF NOT EXISTS play_tracker (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), salt TEXT NOT NULL,
 active_key TEXT);
"""

def integer_option(config, key, default, low, high):
    value = config.get(key, default)
    return max(low, min(high, value)) if type(value) is int else default

def position(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{1,2}:\d{2}:\d{2}(?:\.\d{1,3})?', value):
        return None
    h, m, s = map(float, value.split(':'))
    return h*3600+m*60+s if h < 24 and m < 60 and s < 60 else None

def identity(metadata, config, *, matched_resource=None):
    obj = metadata.get('object_id', '')
    album = metadata.get('album_id', '')
    match = re.fullmatch(r'qobuz/(?:track/|(?:[\w-]+/)*albums/([a-zA-Z0-9]+)/)([0-9]{1,20})', obj) if isinstance(obj, str) else None
    if (match and isinstance(album, str) and re.fullmatch(r'[A-Za-z0-9]{1,64}', album)
            and match[1] in (None, album)):
        return 'qobuz', f'{album}:{match[2]}', album
    resource = metadata.get('resource')
    root = config.get('library_root')
    if not isinstance(resource, str) or not root or not metadata.get('album'):
        return None
    uri = urlparse(resource)
    # Only a trusted internal catalog match can authorize the synthetic host.
    matched = resource == matched_resource and uri.netloc == 'local.invalid'
    if uri.scheme not in ('http','https') or not (matched or uri.hostname in config.get('local_art_hosts', ())):
        return None
    root = Path(root).resolve()
    file = local_composition.target_file(resource, root, config.get('library_resource_prefix', '/minimserver/*/AudirvanaLibrary/'))
    if file:
        path = file.relative_to(root)
        folder = path.parent
        if re.fullmatch(r'(?:CD|Disc|Disk)[ _-]*\d+', folder.name, re.I):
            folder = folder.parent
        source = 'audirvana' if matched else 'local'
        return source, path.as_posix(), str(folder)+'\0'+str(metadata['album'])

def _labels(value):
    if isinstance(value,str):
        value = value.split(';')
    if not isinstance(value, (list,tuple)):
        return []
    result = {}
    for label in value[:24]:
        if not isinstance(label,str) or len(label)>200:
            continue
        label = ' '.join(unicodedata.normalize('NFKC',label).split())
        if (not label or len(label)>100 or re.search(r'://|@|[\\/]',label)
                or any(unicodedata.category(c).startswith('C') for c in label)
                or label.casefold() in {'unknown','not applicable','n/a','various artists','none'}):
            continue
        result[label.casefold()] = label
    return list(result.values())

def dimensions(metadata, details=None, *, roster=False):
    details = details or {}
    liner = details.get('liner_notes') or {}
    participants = []
    for k in ('performer','soloist','soloists','conductor','orchestra'):
        participants += _labels(details.get(k) or metadata.get(k))
    for person in (liner.get('personnel') or [])[:24]:
        if isinstance(person,dict) and re.search(r'perform|solo|conduct|orchestr|ensemble|sing|vocal|piano|guitar|bass|drum|sax|trumpet|violin|viola|cello|flute|clarinet|oboe|trombone|horn|percussion|keyboard|organ|harp|banjo|mandolin|synth',str(person.get('role','')),re.I):
            participants += _labels(person.get('name'))
    if not participants:
        participants = _labels(metadata.get('performer') or metadata.get('artist'))
    groups = {k:_labels(details.get(k) or metadata.get(k)) for k in ('genre','composer')}
    groups['performer'] = _labels(participants)
    if roster:
        groups['artist'] = _labels(_labels(metadata.get('artist')) +
                                   _labels(metadata.get('albumArtist')) +
                                   _labels(details.get('display_artist')))
        groups['songwriter'] = _labels(_labels(liner.get('songwriters')) +
                                       _labels(details.get('songwriters')) +
                                       _labels(metadata.get('songwriters')))
    for kind in ('recording_year','composition_year','release_year'):
        year = details.get(kind) or metadata.get(kind)
        if not year and kind=='release_year':
            raw = metadata.get('releaseDate')
            if isinstance(raw,str) and re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?',raw):
                year = raw[:4]
        # Preserve qualifications/ranges as separate categories; do not turn a
        # bound into an exact or substitute one kind of year for another.
        if isinstance(year,str) and re.fullmatch(r'(?:(?:c\.|by|before|after|probably) )?\d{4}(?:[–-]\d{4})?',year):
            groups[kind] = [year.replace('-', '–')]
    return {kind: labels for kind,labels in groups.items() if labels}

class Ledger:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(self.path,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
        try:
            os.fchmod(fd,0o600)
        finally:
            os.close(fd)
        with self.connect() as d:
            d.executescript(SCHEMA)
            d.execute('INSERT OR IGNORE INTO play_tracker VALUES (1,?,NULL)',(secrets.token_hex(32),))
            self.salt=bytes.fromhex(d.execute('SELECT salt FROM play_tracker WHERE singleton=1').fetchone()[0])

    @contextmanager
    def connect(self):
        # Catalog maintenance must never stall playback polling.
        with closing(sqlite3.connect(self.path,timeout=.1)) as d, d:
            yield d

    def key(self,kind,*fields):
        return hmac.new(self.salt,'\0'.join((kind,*fields)).encode(),hashlib.sha256).hexdigest()

    def last(self):
        with self.connect() as d:
            return d.execute('SELECT active_key FROM play_tracker WHERE singleton=1').fetchone()[0]

    def stop(self):
        with self.connect() as d:
            d.execute('UPDATE play_tracker SET active_key=NULL WHERE singleton=1 AND active_key IS NOT NULL')

    def record(self,ts,track,album,source):
        with self.connect() as d:
            d.execute('INSERT INTO play_events(observed_utc,track_key,album_key,source) VALUES (?,?,?,?)',(int(ts),track,album,source))
            d.execute('UPDATE play_tracker SET active_key=? WHERE singleton=1',(track,))

    def classify(self,track,groups):
        # More recent known categories refine the index, but an unavailable
        # source does not overwrite previously known facts with blanks.
        with self.connect() as d:
            for kind,labels in groups.items():
                if kind not in KINDS + ('artist', 'songwriter') or not labels:
                    continue
                d.execute('DELETE FROM play_dimensions WHERE track_key=? AND kind=?',(track,kind))
                d.executemany('INSERT INTO play_dimensions VALUES (?,?,?,?)',
                    ((track,kind,v.casefold(),v) for v in labels))

    def summary(self,days,now=None):
        now=int(time.time() if now is None else now)
        bounds=(now-days*86400,now)
        with self.connect() as d:
            row=d.execute("SELECT COUNT(*),COUNT(DISTINCT track_key),COUNT(DISTINCT album_key),COUNT(DISTINCT strftime('%Y-%m-%d',observed_utc,'unixepoch')) FROM play_events WHERE observed_utc BETWEEN ? AND ?",bounds).fetchone()
            leaders={}
            for k in KINDS:
                leaders[k]=d.execute("""SELECT MIN(x.label), COUNT(*)
                    FROM play_events e JOIN play_dimensions x USING(track_key)
                    WHERE e.observed_utc BETWEEN ? AND ? AND x.kind=?
                    GROUP BY x.value_key ORDER BY COUNT(*) DESC,x.value_key LIMIT 2""",(*bounds,k)).fetchall()
        return {'days':days,'as_of':datetime.fromtimestamp(now,timezone.utc).date().isoformat(),
                'plays':row[0],'tracks':row[1],'albums':row[2],'active_days':row[3],'leaders':leaders}

class Observer:
    def __init__(self,ledger,min_seconds=10,poll_seconds=3):
        self.ledger=ledger
        self.minimum=min_seconds
        self.gap=max(18,min(120,poll_seconds*3+2))
        self.restart_key=ledger.last()
        self.track_key=None
        self.last_sample=None
        self.was_counted=False
        self.seconds=0.
        self.start_utc=None
        self.stops=0
        self.restart_checked=False
        self.classified={}

    def observe(self,status,ident,pos,duration,mono=None,wall=None):
        if status!='PLAYING':
            self.last_sample=None
            self.stops=self.stops+1 if status in HARD_STOP else 0
            if self.stops==2:
                try:self.ledger.stop()
                except (OSError,sqlite3.Error):
                    self.stops-=1
                    raise
                self.restart_key=self.track_key=None
                self.start_utc=None
                self.seconds=0.
                self.was_counted=False
            return
        self.stops=0
        if (not ident or type(pos) not in (float,int) or not math.isfinite(pos)
                or not 0<=pos<=86400):
            self.last_sample=None
            return
        mono=time.monotonic() if mono is None else mono
        wall=time.time() if wall is None else wall
        source,track,album=ident
        # A verified catalog recording shares its local keys across routes.
        # Keep the observed Studio route in play_events without guessing its provider.
        collection = 'local' if source == 'audirvana' else source
        track=self.ledger.key('track',collection,track)
        album=self.ledger.key('album',collection,album)
        if track!=self.track_key:
            self.track_key=track
            self.last_sample=None
            self.was_counted=not self.restart_checked and track==self.restart_key
            self.restart_checked=True
            self.seconds=0.
            self.start_utc=None
            self.classified={}
        prev=self.last_sample
        self.last_sample=(pos,mono,wall)
        if prev is None:
            return
        old,prev_mono,prev_wall=prev
        elapsed=mono-prev_mono
        if not 0<elapsed<=self.gap:
            self.seconds=0.
            self.start_utc=None
            return
        valid_duration=type(duration) in (int,float) and 2<=duration<=86400
        if self.was_counted and valid_duration and pos<=6 and old>=max(duration*.82,duration-15,12):
            # Natural repeat (or indistinguishable end-to-start replay).
            self.was_counted=False
            self.seconds=0.
            self.start_utc=None
            return
        delta=pos-old
        if not 0<delta<=elapsed+2:
            if delta!=0:
                self.seconds=0.
                self.start_utc=None
            return
        if self.start_utc is None:
            self.start_utc=prev_wall
        self.seconds+=min(delta,elapsed)
        minimum=min(self.minimum,max(2,duration*.60)) if valid_duration else self.minimum
        if not self.was_counted and self.seconds>=minimum:
            self.ledger.record(self.start_utc,track,album,source)
            self.was_counted=True

    def classify(self,groups):
        # Missing or invalid position can leave the previous track active.
        if self.last_sample is None:
            return
        if self.track_key and self.was_counted and groups and groups!=self.classified:
            self.ledger.classify(self.track_key,groups)
            self.classified=groups
