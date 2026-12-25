"""Private, permanent recording catalog shared by playback sources.

Source editions and local files retain independent identities. Similar titles
never merge recordings. JSON payloads retain original fields and provenance;
SQLite indexes exact aliases for bounded, conservative playback lookup.
"""
from contextlib import closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
import functools
import encounter_captions
import hashlib
import itertools
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import unicodedata
from urllib.parse import quote, unquote, urlparse
import local_composition
import local_match
import timing
import classical
import dates
import library_authority
import catalog_repairs
import background_priority
from playback_text import comparison_key

LOG = logging.getLogger(__name__)
SCHEMA = '''
CREATE TABLE IF NOT EXISTS catalogs(album TEXT, artist TEXT, version INTEGER,
 saved_at REAL, payload TEXT, PRIMARY KEY(album,artist));
CREATE TABLE IF NOT EXISTS editions(id TEXT PRIMARY KEY, saved_at REAL, payload TEXT);
CREATE TABLE IF NOT EXISTS documents(kind TEXT PRIMARY KEY, source TEXT, stamp TEXT,
 saved_at REAL, payload TEXT);
CREATE TABLE IF NOT EXISTS local_tracks(path TEXT PRIMARY KEY, root TEXT,
 size INTEGER, mtime INTEGER, payload TEXT);
CREATE TABLE IF NOT EXISTS aliases(title TEXT, album TEXT, artist TEXT, duration REAL,
 path TEXT, PRIMARY KEY(title,album,artist,path));
CREATE INDEX IF NOT EXISTS alias_lookup ON aliases(title,album,artist,duration);
CREATE TABLE IF NOT EXISTS observations(identity TEXT PRIMARY KEY, saved_at REAL,
 payload TEXT);
CREATE TABLE IF NOT EXISTS encountered_albums(identity TEXT PRIMARY KEY,
 album_id TEXT, first_seen REAL, last_seen REAL, payload TEXT);
CREATE TABLE IF NOT EXISTS source_outcomes(album_id TEXT PRIMARY KEY, payload TEXT);
CREATE TABLE IF NOT EXISTS encountered_tracks(identity TEXT PRIMARY KEY,
 album_identity TEXT, first_seen REAL, last_seen REAL, payload TEXT);
'''


def key(value):
    return local_match.key(value)


def original_names(filename):
    """Try only complete audio filenames, including composed/decomposed accents."""
    names = {filename}
    for match in re.finditer(r'\.(?:flac|wav|aiff?|m4a|mp3|dsf|ape|ogg|opus|wv)', filename, re.I):
        names.add(filename[:match.end()])
        if len(names) > 5:
            return set()
    return {unicodedata.normalize(form, name) for name in names for form in ('NFC', 'NFD')} | names


def same_local_credit(metadata, fields, *, exact_alias=False):
    """Only a specific indexed filename allows these display variants."""
    title = comparison_key(metadata.get('title'))
    work = comparison_key(fields.get('work'))
    movement = comparison_key(fields.get('movementName'))
    titles = {comparison_key(fields.get('title'))}
    if work and movement:
        titles.update((movement, work + ':' + movement))
    if work and metadata.get('work') and comparison_key(metadata['work']) != work:
        return False
    expected, actual = timing.number(fields), timing.number(metadata)
    if expected and actual and expected != actual:
        return False
    if exact_alias:
        return True

    def credit(value):
        return comparison_key(value).replace(';', ',')

    artist = credit(metadata.get('artist'))
    duration = timing.seconds(fields.get('duration_seconds'))
    supplied = timing.seconds(metadata.get('duration_seconds'))
    return (title in titles and comparison_key(metadata.get('album')) == comparison_key(fields.get('album'))
            and artist in (credit(fields.get('artist')), credit(fields.get('albumArtist')))
            and duration and supplied and abs(duration - supplied) <= 1)


def edition_id(rows):
    ids = {r.get('_catalog_album_id') for r in rows.values()}
    return next(iter(ids)) if len(ids) == 1 and None not in ids else None


def retain_edition(db, edition, rows):
    import source_outcomes
    old = db.execute('SELECT payload FROM editions WHERE id=?',(edition,)).fetchone()
    if old:
        prior = json.loads(old[0])
        if prior == rows:
            return prior
        merged = source_outcomes.merge_refresh(prior, rows, edition)
        if merged is None:
            db.execute('INSERT OR REPLACE INTO source_outcomes VALUES(?,?)', (edition,
                       json.dumps({'category':'pending_identity_conflict','next_retry_at':None})))
            return prior
        rows = merged
    text = json.dumps(rows)
    if not old or text != old[0]:
        db.execute('INSERT OR REPLACE INTO editions VALUES(?,?,?)', (edition,time.time(),text))
    return rows


def apple_double(path):
    """Recognize Mac resource metadata without confusing it with audio."""
    path = Path(path)
    if not path.name.startswith('._'):
        return False
    try:
        with path.open('rb') as stream:
            return stream.read(4) == b'\x00\x05\x16\x07'
    except OSError:
        return False


def available(default=None):
    """Storage failures degrade to existing metadata paths, never stop artwork."""
    def decorate(fn):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            try:return fn(*args, **kwargs)
            except (OSError, sqlite3.Error, ValueError, TypeError):
                LOG.warning('Music catalog unavailable: %s', fn.__name__)
                return default
        return call
    return decorate


class Store:
    def dated_rows(self, rows):
        registry=self.document('work_dates',[]) or []
        rows=catalog_repairs.apply(rows,self.document('catalog_repairs',[]) or [])
        return {k:dates.catalog_fields(v,registry) for k,v in classical.catalog(rows).items()}

    def __init__(self, path):
        self.path = Path(path)
        self.sync_lock = threading.Lock()
        self.last_sync = time.monotonic()
        self.revision = 0

    def cache_revision(self):
        """Observe external commits without opening a DB or holding a read lock."""
        versions = []
        for path in (self.path, Path(str(self.path) + '-wal')):
            try:
                stat = path.stat()
                versions.append((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns))
            except OSError:
                versions.append(None)
        return self.revision, tuple(versions)

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.executescript(SCHEMA)
            with db:
                yield db

    @available({})
    def encountered_album(self, metadata):
        """Return vetted exact-ID album captions, without asserting a track match."""
        with self.connect() as db:
            return encounter_captions.encountered_album(db, metadata)

    @available({})
    def encountered_track(self, metadata):
        album_id, obj = metadata.get('album_id'), metadata.get('object_id', '')
        if not album_id or not re.fullmatch(r'qobuz/track/[0-9]{1,20}', obj):
            return {}
        key = 'qobuz:' + album_id
        identity = hashlib.sha256(json.dumps([key, obj], ensure_ascii=False).encode()).hexdigest()
        with self.connect() as db:
            row = db.execute('SELECT payload FROM encountered_tracks WHERE identity=? AND album_identity=?',
                             (identity, key)).fetchone()
        fields = json.loads(row[0]) if row else {}
        if fields.get('album_id') != album_id or fields.get('object_id') != obj:
            return {}
        return {k: fields[k] for k in ('album', 'artist', 'albumArtist', 'title', 'duration_seconds') if fields.get(k)}

    def migrate(self, old):
        """Idempotent copy; never delete or mutate the legacy cache."""
        if not Path(old).is_file():
            return
        with closing(sqlite3.connect('file:'+str(Path(old).resolve())+'?mode=ro', uri=True)) as src:
            rows = src.execute('SELECT album,artist,version,saved_at,payload FROM catalogs').fetchall()
        with self.connect() as db:
            db.executemany('INSERT OR IGNORE INTO catalogs VALUES(?,?,?,?,?)', rows)

    def load(self, lookup_key):
        if not self.path.exists():
            return None
        try:
            with self.connect() as db:
                row = db.execute('SELECT saved_at,payload FROM catalogs WHERE album=? AND artist=? AND version=1', lookup_key).fetchone()
            if not row or len(row[1]) > 2_000_000:
                return None
            albums = json.loads(row[1])
            if not isinstance(albums, list) or not 1 <= len(albums) <= 12 or any(
                    not isinstance(rows, dict) or not 1 <= len(rows) <= 2048 or
                    any(not isinstance(v, dict) for v in rows.values()) for rows in albums):
                return None
            with self.connect() as db:
                for index, rows in enumerate(albums):
                    edition = edition_id(rows)
                    if edition:
                        current = db.execute('SELECT payload FROM editions WHERE id=?',(edition,)).fetchone()
                        if current:
                            albums[index] = json.loads(current[0])
            for rows in albums:
                for track_id, fields in rows.items():
                    fields.setdefault('_catalog_track_id', track_id)
                    fields.setdefault('_provenance', 'saved public catalog')
            # Keep original source fields on disk; apply current grouping rules
            # when reading saved editions so fixes do not require a refetch.
            # Saved musical facts never become stale merely because time passes.
            return [self.dated_rows(rows) for rows in albums], False
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return None

    @available(False)
    def ambiguous_name(self, lookup_key):
        if not self.path.exists():
            return False
        with self.connect() as db:
            return bool(db.execute('SELECT 1 FROM catalogs WHERE album=? AND artist=? AND version=2',
                                   lookup_key).fetchone())

    def save(self, lookup_key, albums):
        """Persist a discovery without dropping a known edition or its reviewed fields."""
        albums = [self.dated_rows(rows) for rows in albums]
        if not albums or len(json.dumps(albums)) > 2_000_000:
            return
        try:
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                prior = db.execute('SELECT payload,version FROM catalogs WHERE album=? AND artist=?',lookup_key).fetchone()
                alternatives = json.loads(prior[0]) if prior else []
                for rows in albums:
                    edition = edition_id(rows)
                    if edition:
                        rows = retain_edition(db, edition, rows)
                        alternatives = [r for r in alternatives if edition_id(r) != edition]
                    if rows not in alternatives:
                        alternatives.append(rows)
                # Never discard alternatives to force an apparently unique match.
                # Oversized name-only results are deliberately unreadable by load.
                data = json.dumps(alternatives)
                overflow = len(alternatives) > 12 or len(data) > 2_000_000
                version = 2 if overflow or (prior and prior[1] == 2) else 1
                if overflow and prior:
                    data = prior[0]
                if prior != (data,version):
                    db.execute('INSERT OR REPLACE INTO catalogs VALUES(?,?,?,?,?)',
                               (*lookup_key,version,time.time(),data))
        except (OSError, sqlite3.Error):
            LOG.warning('Music catalog write unavailable')

    def edition(self, album_id):
        try:
            with self.connect() as db:
                row = db.execute('SELECT payload FROM editions WHERE id=?',(album_id,)).fetchone()
            return self.dated_rows(json.loads(row[0])) if row else None
        except (OSError, sqlite3.Error, ValueError):
            return None

    @available()
    def put_edition(self, album_id, rows, album, artist):
        """Save an explicit edition and add it to, never replace, known alternatives."""
        if not re.fullmatch(r'[A-Za-z0-9]{1,64}', album_id) or not rows:
            return
        if any(r.get('_catalog_album_id',album_id) != album_id for r in rows.values()):
            return
        if album and artist and edition_id(rows) == album_id:
            self.save((key(album),key(artist)),[rows])
        else:
            rows = self.dated_rows(rows)
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                retain_edition(db, album_id, rows)

    @available()
    def source_outcome(self, album_id):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM source_outcomes WHERE album_id=?', (album_id,)).fetchone()
        return json.loads(row[0]) if row else None

    @available()
    def put_source_outcome(self, album_id, outcome):
        if not re.fullmatch(r'[A-Za-z0-9]{1,64}', album_id):
            return
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO source_outcomes VALUES(?,?)', (album_id, json.dumps(outcome)))
        return True

    def sync_documents(self, config, source_dir):
        if config.get('library_root') and self.adopted(config['library_root']):
            return
        paths = {'liner':config.get('liner_notes_file'),
                 'music_context':config.get('music_context_file'),
                 'catalog_repairs':Path(source_dir)/'catalog-repairs.json',
                 'work_dates':Path(source_dir)/'work-dates.json',
                 'recording_dates':Path(source_dir)/'recording-dates.json'}
        with self.connect() as db:
            for kind, filename in paths.items():
                if not filename or not Path(filename).is_file():
                    continue
                p = Path(filename); s = p.stat(); stamp = f'{s.st_mtime_ns}:{s.st_size}'
                old = db.execute('SELECT source,stamp FROM documents WHERE kind=?',(kind,)).fetchone()
                if old == (str(p),stamp):
                    continue
                payload = p.read_text(); json.loads(payload)
                db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)', (kind,str(p),stamp,time.time(),payload))
                self.revision += 1

    @available()
    def document(self, kind, default=None):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM documents WHERE kind=?',(kind,)).fetchone()
        return json.loads(row[0]) if row else default

    @available(True)
    def adopted(self, root):
        with self.connect() as db:
            return library_authority.adopted(db, root)

    @available({})
    def art_overrides(self, root, legacy):
        if root:
            with self.connect() as db:
                if library_authority.adopted(db, root):
                    value = db.execute('SELECT artwork FROM library_authority_roots WHERE root=?',
                                       (str(Path(root).resolve()),)).fetchone()[0]
                    return json.loads(value) if value is not None else legacy
        return legacy

    @available()
    def local_edition(self, resource, root, prefix):
        target = local_composition.target_file(resource,root,prefix)
        if target:
            with self.connect() as db:
                row = db.execute("SELECT size,mtime,json_extract(payload,'$.local_edition') "
                                 "FROM local_tracks WHERE path=? AND root=?",
                                 (str(target),str(Path(root).resolve()))).fetchone()
            stat = target.stat()
            if row and row[:2] == (stat.st_size,stat.st_mtime_ns):
                return row[2]
        return None

    def portable_status(self, resource, root, prefix):
        """Observed tags, desired differences and evidence. No write or install claim."""
        target = local_composition.target_file(resource, root, prefix)
        if not target:
            return None
        with self.connect() as db:
            row = db.execute('SELECT size,mtime,payload FROM local_tracks WHERE path=? AND root=?',
                             (str(target),str(Path(root).resolve()))).fetchone()
        stat = target.stat()
        if not row or row[:2] != (stat.st_size, stat.st_mtime_ns):
            return {'identity_status':'verification_required'}
        data = json.loads(row[2])
        _, observed, desired = library_authority.projections(data, [])
        publication = None
        edition = data.get('local_edition')
        if edition:
            with self.connect() as db:
                receipt = db.execute("SELECT destination,manifest FROM intake_publications WHERE "
                                     "edition=? AND state='published'",(edition,)).fetchone()
            if receipt:
                folder = Path(root).resolve()/receipt[0]
                if target.is_relative_to(folder):
                    relative = target.relative_to(folder).as_posix()
                    publication = next((r for r in json.loads(receipt[1])['tracks']
                                        if r['path'] == relative and r['prepared_sha256'] ==
                                        data.get('verified_file_sha256')), None)
        return {'authority_version':data.get('authority_version',0), 'local_edition':edition,
                'verified_file_sha256':data.get('verified_file_sha256'), 'publication':publication,
                'observed_tags':observed, 'reviewed_desires':desired,
                'research':data.get('catalog_research',{}),
                'reviewed':data.get('reviewed',{}), 'protected':data.get('overrides',{})}

    def sync_library(self, root):
        """Refresh observed file tags. An adopted catalog owns its reviewed evidence.

        No audio writes. A failed probe is reported and never replaces good data.
        Retired paths remain in the catalog but cannot match a missing file.
        """
        root = Path(root).resolve(); meta = root/'.listening-room-metadata'
        inventory_path = meta/'inventory.json'
        managed = self.adopted(root)
        reviewed_path = meta/'enriched.json'; overrides_path = meta/'track-overrides.json'
        reviewed = json.loads(reviewed_path.read_text()).get('tracks',{}) if not managed and reviewed_path.exists() else {}
        overrides = json.loads(overrides_path.read_text()) if not managed and overrides_path.exists() else {}
        paths = sorted(p for p in root.rglob('*') if p.suffix.lower() in {'.flac','.wav','.aiff','.aif','.m4a','.mp3','.dsf','.ape','.ogg','.opus','.wv'} and p.is_file())
        sidecars = {p for p in paths if apple_double(p)}
        paths = [p for p in paths if p not in sidecars]
        result = {'files':len(paths),'saved':0,'probed':0,'errors':0,
                  'excluded_sidecars':len(sidecars), 'identity_pending':0}
        date_registry=self.document('work_dates',[]) or []
        with self.connect() as db:
            receipts = library_authority.publication_tracks(db, root) if managed else {}
            prior = {name:(size,mtime,payload) for name,size,mtime,payload in db.execute(
                'SELECT path,size,mtime,payload FROM local_tracks WHERE root=?',(str(root),))}
        def read(path):
            p = path.resolve()
            if not p.is_relative_to(root):return None
            try:
                stat = p.stat(); old = prior.get(str(p))
                unchanged = old and old[:2] == (stat.st_size,stat.st_mtime_ns)
                receipt = receipts.get(p)
                if receipt and receipt[1] != 'published':
                    return p,stat,old,None,False
                if receipt and (not unchanged or json.loads(old[2]).get('local_edition') != receipt[0]):
                    with p.open('rb') as file:
                        actual = hashlib.file_digest(file, 'sha256').hexdigest()
                    if actual != receipt[2]:
                        return p,stat,old,None,False
                    if old and json.loads(old[2]).get('local_edition') not in (None, receipt[0]):
                        return p,stat,old,None,False
                if managed and old and not unchanged:
                    previous = json.loads(old[2])
                    restoring_known_edition = receipt and previous.get('local_edition') == receipt[0]
                    if not restoring_known_edition:
                        expected = previous.get('verified_file_sha256')
                        if not expected:
                            return p,stat,old,None,False
                        with p.open('rb') as file:
                            if hashlib.file_digest(file,'sha256').hexdigest() != expected:
                                return p,stat,old,None,False
                tags = json.loads(old[2])['tags'] if unchanged else local_composition.probe(p)
                after = p.stat()
                if (after.st_size,after.st_mtime_ns) != (stat.st_size,stat.st_mtime_ns):return None
                return p,stat,old,tags,not unchanged
            except Exception:return None
        with ThreadPoolExecutor(max_workers=4) as readers, self.connect() as db:
            # Old scans treated resource forks as songs. Remove only confirmed
            # sidecar rows and aliases; preserve source documents and files.
            for path in sidecars:
                name = str(path.resolve())
                if path.resolve().is_relative_to(root):
                    db.execute('DELETE FROM aliases WHERE path=?', (name,))
                    db.execute('DELETE FROM local_tracks WHERE path=? AND root=?', (name,str(root)))
            for item in readers.map(read,paths):
                if item is None:
                    result['errors'] += 1
                    continue
                p,stat,old,tags,probed = item
                if managed:
                    if tags is None:
                        db.execute('INSERT INTO library_identity_pending VALUES(?,?,?,?) ON CONFLICT(root,path) '
                                   'DO UPDATE SET size=excluded.size,mtime=excluded.mtime '
                                   'WHERE size!=excluded.size OR mtime!=excluded.mtime',
                                   (str(root),str(p.relative_to(root)),stat.st_size,stat.st_mtime_ns))
                        # A reused path alone does not prove recording identity.
                        result['identity_pending'] += 1
                        continue
                    db.execute('DELETE FROM library_identity_pending WHERE root=? AND path=?',
                               (str(root), str(p.relative_to(root))))
                    record = json.loads(old[2]) if old else {
                        'authority_version':1, 'source':str(p),
                        'reviewed':{}, 'overrides':{}, 'catalog_research':{}}
                    receipt = receipts.get(p)
                    if not old or probed or (receipt and record.get('local_edition') != receipt[0]):
                        record['tags'] = tags
                        if receipt:
                            record['local_edition'] = receipt[0]
                            record['verified_file_sha256'] = receipt[2]
                        library_authority.save_fields(db,p,root,stat.st_size,stat.st_mtime_ns,record,date_registry)
                    result['probed'] += int(probed)
                    result['saved'] += 1
                    continue
                result['probed'] += int(probed)
                name = str(p.relative_to(root))
                try:
                    fields = tag_fields(tags)
                    fields.update(reviewed.get(name,{}).get('fields',{}))
                    fields.update(overrides.get(name,{}).get('fields',{}))
                    fields=dates.catalog_fields(fields,date_registry)
                    # Current tags plus reviewed aliases, not unverified old inventory.
                    identities = local_match.identities({}, {}, fields, tags)
                    payload = json.dumps({'tags':tags,'fields':fields,
                        'reviewed':reviewed.get(name,{}),'overrides':overrides.get(name,{}),
                        'source':str(p),'review_source':str(reviewed_path),'override_source':str(overrides_path)})
                    if old and not probed and old[2] == payload:
                        result['saved'] += 1
                        continue
                    db.execute('INSERT OR REPLACE INTO local_tracks VALUES(?,?,?,?,?)', (str(p),str(root),stat.st_size,stat.st_mtime_ns,payload))
                    db.execute('DELETE FROM aliases WHERE path=?',(str(p),))
                    duration = timing.seconds(tags.get('duration_seconds'))
                    if duration:
                        db.executemany('INSERT OR IGNORE INTO aliases VALUES(?,?,?,?,?)',
                            [(t,a,r,duration,str(p)) for t,a,r in itertools.product(*identities)])
                    result['saved'] += 1
                    if result['saved'] % 25 == 0:db.commit()
                except Exception:
                    result['errors'] += 1
            # Keep inventory and reviewed source provenance within the same DB.
            for kind,p in [] if managed else [('inventory',inventory_path),('enriched',reviewed_path),('overrides',overrides_path)]:
                if p.exists():
                    stamp = str(p.stat().st_mtime_ns)
                    old_doc = db.execute('SELECT source,stamp FROM documents WHERE kind=?',(kind,)).fetchone()
                    if old_doc != (str(p),stamp):
                        db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)',
                                   (kind,str(p),stamp,time.time(),p.read_text()))
        # No audio decoding while holding the catalog writer lock.
        try:
            import audio_identity
            audio_identity.scan(self, root)
        except (OSError, ValueError, sqlite3.Error) as error:
            LOG.warning('Audio identity scan deferred: %s',type(error).__name__)
        self.revision += 1
        return result

    def refresh(self, config, source_dir):
        if time.monotonic()-self.last_sync < 900 or not self.sync_lock.acquire(False):
            return
        self.last_sync = time.monotonic()
        def run():
            try:
                background_priority.lower_current_worker(config.get('background_nice', 0))
                with library_authority.maintenance_lock():
                    self.sync_documents(config, source_dir)
                    if config.get('library_root'):
                        self.sync_library(config['library_root'])
            except Exception as error:
                LOG.warning('Music catalog refresh deferred: %s',type(error).__name__)
            finally:
                self.sync_lock.release()
        threading.Thread(target=run, daemon=True).start()

    @available()
    def local(self, resource, root, prefix):
        target = local_composition.target_file(resource,root,prefix)
        if not target:
            return None
        with self.connect() as db:
            row = db.execute('SELECT size,mtime,payload FROM local_tracks WHERE path=?',(str(target),)).fetchone()
            if not row:
                return None
            stat = target.stat()
            if row[:2] != (stat.st_size,stat.st_mtime_ns):
                return None
            data = json.loads(row[2])
            fields = data['fields']
            managed = data.get('authority_version') == 1
            if not managed:
                fields = dates.catalog_fields(fields, self.document('work_dates',[]) or [])
            if data.get('local_edition'):
                fields = dict(fields, local_edition=data['local_edition'], source_album_key=data['local_edition'])
            context = None
            if fields.get('work') and fields.get('composer'):
                candidates = {}
                for path,size,mtime,payload in db.execute('SELECT path,size,mtime,payload FROM local_tracks WHERE root=?',(str(Path(root).resolve()),)):
                    other = json.loads(payload)
                    item = other['fields']
                    if managed and not fields.get('composition_group'):
                        edition = data.get('local_edition')
                        if not edition or other.get('local_edition') != edition:
                            continue
                    if (item.get('work'),item.get('composer')) != (fields['work'],fields['composer']):
                        continue
                    p = Path(path)
                    if not p.is_file() or (p.stat().st_size,p.stat().st_mtime_ns) != (size,mtime):
                        import audio_identity
                        if audio_identity.relocated(db,str(Path(root).resolve()),path,size,mtime):
                            continue
                        return fields,None
                    candidates[path] = item
                context = local_composition.build(candidates,str(target))
            return fields,context

    @available()
    def local_sibling(self, metadata, root, prefix):
        """Resolve a missing transport filename inside its original library folder.

        Only return display facts. Never turn this inference into a media URL,
        an artwork identity or authorization for a paid background.
        """
        uri = urlparse(metadata['resource'])
        title, album, artist = (key(metadata.get(k)) for k in ('title', 'album', 'artist'))
        duration = timing.seconds(metadata.get('duration_seconds'))
        if not (title and album and artist and duration and prefix and prefix.endswith('/')
                and uri.path.startswith(prefix)):
            return None
        relative = unquote(re.sub(r'\*([0-9a-fA-F]{2})', r'%\1', uri.path[len(prefix):]))
        if (not relative or any(unicodedata.category(c) == 'Cc' for c in relative)
                or '\\' in relative or '\ufffd' in relative or
                any(part in ('', '.', '..') for part in relative.split('/'))):
            return None
        root = Path(root).resolve()
        missing = root / relative
        # A changed file or a retired catalog path must not pick up a sibling.
        if missing.parent.resolve() != missing.parent or os.path.lexists(missing):
            return None
        with self.connect() as db:
            if db.execute('SELECT 1 FROM local_tracks WHERE path=?', (str(missing),)).fetchone():
                return None
            # A transport suffix can hide an otherwise exact filename. Resolve
            # indexed paths before aliases so a disagreement cannot pick a neighbor.
            names = original_names(missing.name)
            if not names:
                return None
            known = {missing.with_name(n) for n in names if n != missing.name and db.execute(
                'SELECT 1 FROM local_tracks WHERE path=? AND root=?',
                (str(missing.with_name(n)), str(root))).fetchone()}
            if len(known) > 1:
                return None
            aliases = db.execute(
                'SELECT path,artist FROM aliases WHERE title=? AND album=? '
                'AND duration BETWEEN ? AND ? LIMIT 65',
                (title, album, duration-1, duration+1)).fetchall()
        if len(aliases) > 64:
            return None
        # Preserve every name in order, including commas inside a name.
        exact = {Path(path) for path, credit in aliases
                 if Path(path).parent == missing.parent and
                 artist in (credit, re.sub(r'\s*;\s*', ', ', credit))}
        matches = known or exact
        if len(matches) != 1:
            return None
        candidate = next(iter(matches))
        if candidate.resolve() != candidate:
            return None
        resource = 'http://local.invalid' + prefix + quote(candidate.relative_to(root).as_posix())
        result = self.local(resource, root, prefix)
        if result and not same_local_credit(metadata, result[0], exact_alias=candidate in exact):
            return None
        return result

    @available((None, 'local_unavailable'))
    def match_local(self, metadata, root, prefix):
        wanted = tuple(key(metadata.get(k)) for k in ('title','album','artist'))
        duration = timing.seconds(metadata.get('duration_seconds'))
        if not all(wanted) or not duration:
            return None,'local_insufficient'
        with self.connect() as db:
            paths = db.execute('SELECT DISTINCT path FROM aliases WHERE title=? AND album=? AND artist=? AND duration BETWEEN ? AND ?',(*wanted,duration-1,duration+1)).fetchall()
        matches = []
        root = Path(root).resolve()
        for (name,) in paths:
            path = Path(name)
            if not path.is_relative_to(root):
                continue
            resource = 'http://local.invalid'+prefix+quote(str(path.relative_to(root)),safe='/')
            item = self.local(resource,root,prefix)
            if item:
                matches.append((resource,item[0]))
        if len(matches)>1:
            return None,'local_ambiguous'
        return (matches[0],'local_matched') if matches else (None,'local_unmatched')

    def remember(self, metadata, details):
        """Retain resolved facts; never use opaque proxy URLs as recording IDs."""
        if not details or details.get('catalog_status') not in ('matched','matched_track','local_matched','catalog_id'):
            return
        identity = json.dumps([metadata.get(k) for k in ('album_id','album','artist','title','duration_seconds')])
        # Source identifiers and complete fields remain in editions/local_tracks.
        with self.connect() as db:
            previous = db.execute('SELECT payload FROM observations WHERE identity=?', (identity,)).fetchone()
            if not previous or json.loads(previous[0]) != details:
                db.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?)',
                           (identity,time.time(),json.dumps(details)))

    @available()
    def encounter(self, metadata):
        """Retain unresolved listening identities too, without proxy URLs/secrets.

        This is an intake record, not evidence of a verified recording match.
        No expiry or count-based eviction applies to these private records.
        """
        if metadata.get('source') == 'spotify':
            return True
        album_id = metadata.get('album_id')
        if not album_id:
            from urllib.parse import urlparse
            cover = urlparse(metadata.get('albumArtURI', ''))
            match = re.fullmatch(r'/images/covers/[A-Za-z0-9]{2}/[A-Za-z0-9]{2}/([A-Za-z0-9]{1,64})_[0-9]{2,4}\.jpg', cover.path)
            if cover.scheme == 'https' and cover.netloc == 'static.qobuz.com' and match:
                album_id = match[1]
        if album_id and not re.fullmatch(r'[A-Za-z0-9]{1,64}', str(album_id)):
            album_id = None
        if not album_id and not metadata.get('album'):
            return True
        fields = {k: metadata[k] for k in ('album', 'artist', 'albumArtist', 'title',
                  'composer', 'genre', 'duration_seconds', 'source') if metadata.get(k) not in (None, '')}
        if album_id:
            fields['album_id'] = str(album_id)
        # An artwork-derived ID is a discovery candidate, not verified metadata.
        fields['identity_status'] = 'candidate' if album_id else 'unresolved'
        album_key = 'qobuz:' + str(album_id) if album_id else 'unresolved:' + hashlib.sha256(
            json.dumps([fields.get(k) for k in ('source', 'album', 'artist')], ensure_ascii=False).encode()).hexdigest()
        fields = {k:v for k,v in fields.items() if not isinstance(v, str) or v.strip()}
        if 'duration_seconds' in fields and not timing.seconds(fields['duration_seconds']):
            fields.pop('duration_seconds')
        # Keep only a recognized provider object ID, never an opaque URL/token.
        object_id = metadata.get('object_id')
        if album_id and isinstance(object_id, str) and re.fullmatch(r'qobuz/track/[0-9]{1,20}', object_id):
            fields['object_id'] = object_id
            identity_parts = [album_key, object_id]
        else:
            identity_parts = [album_key, fields.get('title'), timing.seconds(fields.get('duration_seconds'))]
        identity = hashlib.sha256(json.dumps(identity_parts, ensure_ascii=False).encode()).hexdigest()
        now = time.time()
        with self.connect() as db:
            album_fields = {k:v for k,v in fields.items() if k not in ('title','duration_seconds','object_id')}
            previous = db.execute('SELECT payload FROM encountered_albums WHERE identity=?', (album_key,)).fetchone()
            if previous:
                album_fields = {**json.loads(previous[0]), **album_fields}
            db.execute('INSERT INTO encountered_albums VALUES(?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET last_seen=excluded.last_seen, payload=excluded.payload',
                       (album_key, album_id, now, now, json.dumps(album_fields)))
            if fields.get('title') or fields.get('object_id'):
                previous = db.execute('SELECT payload FROM encountered_tracks WHERE identity=?', (identity,)).fetchone()
                if previous:
                    fields = {**json.loads(previous[0]), **fields}
                db.execute('INSERT INTO encountered_tracks VALUES(?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET last_seen=excluded.last_seen, payload=excluded.payload',
                           (identity, album_key, now, now, json.dumps(fields)))
        return True



def tag_fields(tags):
    fields = dict(tags)
    aliases = {'albumartist':'albumArtist','album_artist':'albumArtist','movementname':'movementName',
        'movementnumber':'movementNumber','recordingdate':'recordingDate','recording_date':'recordingDate',
        'compositiondate':'compositionDate','composition_date':'compositionDate',
        'originaldate':'originalReleaseDate','originalyear':'originalReleaseDate',
        'releasedate':'releaseDate','soloists':'soloist','year':'date','ensemble':'orchestra',
        'composition':'work','recordeddate':'recordingDate','recordingyear':'recordingDate',
        'recording_year':'recordingDate','compositionyear':'compositionDate',
        'composition_year':'compositionDate','composedate':'compositionDate',
        'originalreleasedate':'originalReleaseDate'}
    for src,dest in aliases.items():
        if tags.get(src):fields[dest]=tags[src]
    if tags.get('movement'):
        field = 'movementNumber' if re.fullmatch(r'\d+(?:/\d+)?',tags['movement']) else 'movementName'
        fields.setdefault(field,tags['movement'])
    return fields


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--library-root')
    parser.add_argument('--legacy-cache')
    args = parser.parse_args(); store = Store(args.database)
    if args.legacy_cache:store.migrate(args.legacy_cache)
    if args.library_root:
        with library_authority.maintenance_lock():
            print(json.dumps(store.sync_library(args.library_root)))
