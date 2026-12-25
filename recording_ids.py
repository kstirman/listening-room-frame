"""Private, durable recording identities. Never infer sameness across editions."""
from contextlib import closing
import json
import re
import sqlite3
from pathlib import Path

import audio_identity
import listening_stats
import local_composition
import timing


# External imports also write these tables. Run in their transaction, including
# INSERT OR REPLACE. An explicit UPSERT keeps the first random ID on replay.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata_recording_ids(
 seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, scope TEXT NOT NULL, locator TEXT NOT NULL,
 rid TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
 UNIQUE(kind,scope,locator));
CREATE INDEX IF NOT EXISTS recording_by_source ON metadata_recording_ids(kind,locator);
CREATE TABLE IF NOT EXISTS metadata_recording_links(
 album TEXT NOT NULL, track TEXT NOT NULL, rid TEXT NOT NULL UNIQUE,
 PRIMARY KEY(album,track));
"""
_LOCAL = """CASE WHEN length(json_extract(payload,'$.verified_file_sha256'))=64
 AND json_extract(payload,'$.local_edition') IS NOT NULL
 THEN json_array(json_extract(payload,'$.local_edition'),json_extract(payload,'$.verified_file_sha256'))
 ELSE json_array(path,size,mtime) END"""
_SOURCES = {
    'local_tracks': ("'file'", "root", _LOCAL, "", "1"),
    'editions': ("'edition'", "src.id", "t.key", ", json_each(src.payload) t", "t.type='object'"),
    'metadata_records': ("'edition'", "src.identity", "t.key",
                         ", json_each(src.payload,'$.tracks') t",
                         "src.provider='jplay' AND json_extract(src.payload,'$.album_id')=src.identity AND t.type='object'"),
}


# Only bind an ordinal to an exact provider ID when a single-disc source
# independently confirms its edition, position, title, version and duration.
# A missing or corrected source must never reassign a prior binding.
_BIND = """
INSERT INTO metadata_recording_links(album,track,rid)
SELECT e.id,t.key,i.rid
FROM metadata_records m JOIN editions e ON e.id=m.identity
JOIN json_each(m.payload,'$.tracks') t
JOIN metadata_recording_ids i ON i.kind='edition' AND i.scope=e.id
 AND i.locator=CAST(json_extract(t.value,'$.track_number') AS TEXT)
JOIN json_each(e.payload) r ON r.key=i.locator
WHERE m.provider='jplay' AND t.type='object' AND r.type='object'
 AND json_extract(m.payload,'$.album_id')=e.id
 AND json_extract(m.payload,'$.provenance.source')='JPLAY local music database'
 AND json_extract(m.payload,'$.volumes')=1
 AND json_extract(m.payload,'$.expected_tracks')=json_extract(r.value,'$._catalog_expected_tracks')
 AND (SELECT count(*) FROM json_each(e.payload))=json_extract(m.payload,'$.expected_tracks')
 AND json_extract(r.value,'$._catalog_complete')=1
 AND json_extract(r.value,'$._edition_verified')=e.id
 AND json_extract(r.value,'$._catalog_album_id')=e.id
 AND json_extract(r.value,'$._catalog_track_id') IS NULL
 AND CAST(json_extract(r.value,'$._source_ordinal') AS TEXT)=r.key
 AND t.key NOT GLOB '*[^0-9]*' AND length(t.key) BETWEEN 1 AND 20
 AND CAST(t.key AS INTEGER)>json_extract(m.payload,'$.expected_tracks')
 AND json_extract(t.value,'$.duration_seconds')>0
 AND json_extract(t.value,'$.duration_seconds')=json_extract(r.value,'$.duration_seconds')
 AND json_extract(t.value,'$.title')=json_extract(r.value,'$.title')
 AND json_extract(t.value,'$.version') IS json_extract(r.value,'$.version')
 AND NOT EXISTS (SELECT 1 FROM json_each(m.payload,'$.tracks') other
     WHERE other.key!=t.key AND json_extract(other.value,'$.track_number')=json_extract(t.value,'$.track_number'))
"""


def install(store):
    import persistent_metadata
    with store.connect() as db:
        audio_identity.install(db)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='recordings_v1_ready'").fetchone():
            return
        db.executescript(persistent_metadata.SCHEMA)
        db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA)
        for table, (kind, scope, locator, join, condition) in _SOURCES.items():
            query = f"""INSERT INTO metadata_recording_ids(kind,scope,locator)
                SELECT {kind},{scope},{locator} FROM {table} src{join}
                WHERE {condition} AND json_valid(src.payload)"""
            db.execute(query + ' ON CONFLICT DO NOTHING')
            for event in ('INSERT', 'UPDATE'):
                guard = " AND NEW.provider='jplay'" if table == 'metadata_records' else ''
                binding = ''
                if table != 'local_tracks':
                    column = 'NEW.id' if table == 'editions' else 'NEW.identity'
                    binding = _BIND + f' AND e.id={column} ON CONFLICT DO NOTHING;'
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS recording_{table}_{event}
                    AFTER {event} ON {table} WHEN json_valid(NEW.payload){guard}
                    BEGIN {query} AND src.rowid=NEW.rowid ON CONFLICT DO NOTHING; {binding} END""")
        db.execute(_BIND + " ON CONFLICT DO NOTHING")
        db.execute("CREATE INDEX IF NOT EXISTS recordings_v1_ready ON metadata_recording_links(rid,album)")


def _get(db, kind, scope, key):
    row = db.execute('SELECT rid FROM metadata_recording_ids WHERE kind=? AND scope=? AND locator=?',
                     (kind, scope, key)).fetchone()
    return row[0] if row else None


def _link(db, album, track):
    return db.execute("""SELECT i.rid,i.locator FROM metadata_recording_links l
        JOIN metadata_recording_ids i ON i.rid=l.rid AND i.scope=l.album AND i.kind='edition'
        WHERE l.album=? AND l.track=?""", (album,track)).fetchone()


def provider(metadata):
    identity = listening_stats.identity(metadata, {})
    return identity[1].split(':', 1)[1] if identity and identity[0] == 'qobuz' else None


def linked_key(store, metadata, rows):
    track = provider(metadata)
    album = metadata.get('album_id')
    if not track or not rows or track in rows:
        return None
    with closing(sqlite3.connect(store.path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.3)) as db:
        link = _link(db, album, track)
    if link:
        import catalog_pages
        if catalog_pages.needs_refresh(rows):
            return None
        row = rows.get(link[1], {})
        if (row.get('_edition_verified') == row.get('_catalog_album_id') == album
                and not row.get('_catalog_track_id')
                and str(row.get('_source_ordinal')) == link[1]
                and (not metadata.get('version') or metadata['version']==row.get('version'))
                and (not metadata.get('duration_seconds') or
                     timing.seconds(row.get('duration_seconds')) == timing.seconds(metadata.get('duration_seconds')))):
            return link[1]
    return None


def _edition(db, album, key, track, row):
    if track and key is None and not _get(db,'edition',album,track):
        db.execute("""INSERT INTO metadata_recording_ids(kind,scope,locator)
            VALUES('edition',?,?) ON CONFLICT DO NOTHING""", (album,track))
    if key is None:
        key = track
    rid = _get(db,'edition',album,key)
    prior = row.get('_previous_reviewed_key')
    if prior:
        rid = _get(db,'edition',album,str(prior)) or rid
    if not rid:
        return None
    # Preserve the first ID issued even when the provider arrives before the
    # reviewed track list. Keep both aliases for reverse lookup.
    link = db.execute("""SELECT track,rid FROM metadata_recording_links
        WHERE album=? AND (rid=? OR track=?)""", (album,rid,key)).fetchone()
    if link:
        if track and track != link[0]:
            return None
        return db.execute("""SELECT rid FROM metadata_recording_ids
            WHERE kind='edition' AND scope=? AND (rid=? OR locator=?)
            ORDER BY seq LIMIT 1""", (album,link[1],link[0])).fetchone()[0]
    return rid


def resolve(store, config, metadata, row, key, local_resource):
    with closing(sqlite3.connect(store.path, timeout=.3)) as db, db:
        if local_resource and config.get('library_root'):
            root = Path(config['library_root']).resolve()
            path = local_composition.target_file(local_resource, root,
                config.get('library_resource_prefix','/minimserver/*/AudirvanaLibrary/'))
            if not path:
                return None
            stat = path.stat()
            found = db.execute(f"""SELECT {_LOCAL} FROM local_tracks
                WHERE root=? AND path=? AND size=? AND mtime=?""",
                (str(root),str(path),stat.st_size,stat.st_mtime_ns)).fetchone()
            if not found:
                return None
            return audio_identity.current(db,root,path) or _get(db,'file',str(root),found[0])
        album = metadata.get('album_id')
        if album:
            return _edition(db,album,key,provider(metadata),row or {})
        if row and row.get('_edition_verified') and row['_edition_verified']==row.get('_catalog_album_id'):
            return _edition(db,row['_edition_verified'],row.get('_catalog_track_id') or str(row.get('_source_ordinal')),None,row)
    return None


def lookup(store, config, rid):
    """Read the latest reviewed fields and timing for a private recording ID."""
    from urllib.parse import quote
    with closing(sqlite3.connect(store.path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.3)) as db:
        record = db.execute("SELECT kind,scope,locator FROM metadata_recording_ids WHERE rid=?",
                            (rid,)).fetchone()
        if not record:
            return None
        kind, scope, locator = record
        if kind == 'file':
            if not config.get('library_root') or str(Path(config['library_root']).resolve()) != scope:
                return None
            parts = json.loads(locator)
            where, args = (' AND path=?', (parts[0],)) if len(parts) == 3 else ('', ())
            files = db.execute(f"""SELECT path,size,mtime FROM local_tracks
                WHERE root=?{where} AND {_LOCAL}=?""", (scope,*args,locator)).fetchall()
            files.extend(audio_identity.paths(db,scope,rid))
            current = []
            for name,size,mtime in set(files):
                path = Path(name)
                if path.is_relative_to(scope) and path.is_file():
                    stat = path.stat()
                    if ((stat.st_size,stat.st_mtime_ns) == (size,mtime)
                            and audio_identity.current(db,scope,path) in (None,rid)):
                        current.append(path)
            if len(current) != 1:
                return None
            prefix = config.get('library_resource_prefix','/minimserver/*/AudirvanaLibrary/')
            url = 'http://local.invalid' + prefix + quote(str(current[0].relative_to(scope)),safe='/')
            return store.local(url, scope, prefix)
        link = _link(db,scope,locator)
    rows = store.edition(scope) or {}
    key = locator if locator in rows else link[1] if link else None
    if key not in rows:
        # A reviewed ordinal can later be promoted to a provider key.
        promoted = [k for k,r in rows.items() if r.get('_previous_reviewed_key') == locator]
        if len(promoted) != 1:
            return None
        key = promoted[0]
    return rows[key], timing.composition(rows,key)


def display_match(store, metadata, artwork):
    """Recover display-only context when a controller omits the parent ID.

    Never convert an artwork hint or a bare numeric object into a provider ID.
    Resolve through the persistent ID and read current rows, not saved captions.
    """
    if metadata.get('album_id') or metadata.get('source') in ('roon','sonos','spotify'):
        return None
    obj = metadata.get('object_id') or ''
    track = re.fullmatch(r'qobuz/track/([0-9]{1,20})', obj)
    if not track and (not artwork or (obj and not obj.isdecimal())):
        return None
    if track:
        with closing(sqlite3.connect(store.path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.3)) as db:
            found = db.execute("""SELECT scope,rid FROM metadata_recording_ids
                WHERE kind='edition' AND locator=?""", (track[1],)).fetchall()
            links = db.execute("SELECT album,rid FROM metadata_recording_links WHERE track=?",
                               (track[1],)).fetchall()
            candidates = dict(found)
            candidates.update(links)
            if len(candidates) != 1:
                return None
            album,rid = next(iter(candidates.items()))
            if artwork and artwork != album:
                return None
            key = db.execute("SELECT locator FROM metadata_recording_ids WHERE rid=?", (rid,)).fetchone()[0]
        saved = lookup(store, {}, rid)
        if not saved:
            return None
        row, context = saved
    else:
        album = artwork
        rows = store.edition(album) or {}
        duration = timing.seconds(metadata.get('duration_seconds'))
        if not duration or not metadata.get('title') or not metadata.get('album'):
            return None
        def norm(value):
            return ' '.join((value or '').split()).casefold()
        title = norm(metadata['title'])
        keys = [k for k,r in rows.items()
                if norm(r.get('_identity_album') or r.get('album')) == norm(metadata['album'])
                and timing.seconds(r.get('duration_seconds')) == duration
                and norm(r.get('title')) and title in (norm(r['title']),
                    norm(r.get('work')) + ': ' + norm(r['title']))]
        if len(keys) != 1:
            return None
        key = keys[0]
        row = rows.get(key)
        context = timing.composition(rows,key)
    if (not row or row.get('_edition_verified') != album or row.get('_catalog_album_id') != album
            or (track and (str(row.get('_catalog_track_id') or '') != track[1]
                           and not any(a == album for a,_ in links)))
            or (metadata.get('version') and metadata['version'] != row.get('version'))):
        return None
    seconds = timing.seconds(metadata.get('duration_seconds'))
    if seconds and seconds != timing.seconds(row.get('duration_seconds')):
        return None
    return dict(row, _recording_slot=key), context
