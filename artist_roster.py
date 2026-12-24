"""Private, additive artist eligibility from position-confirmed UPnP plays."""
import argparse
from contextlib import closing
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import time
import unicodedata
from zoneinfo import ZoneInfo

import background_priority

LOG = logging.getLogger('frame-art')
DAY = 86400
ROLES = ('artist', 'performer', 'composer', 'songwriter')
SCHEMA = """
CREATE TABLE IF NOT EXISTS artists(
    key TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
    added_at INTEGER NOT NULL, excluded_at INTEGER,
    albums INTEGER, recent_plays INTEGER, recent_days INTEGER);
CREATE TABLE IF NOT EXISTS aliases(
    role TEXT NOT NULL, alias TEXT NOT NULL, artist TEXT NOT NULL REFERENCES artists(key),
    PRIMARY KEY(role, alias));
CREATE TABLE IF NOT EXISTS runs(
    completed_at INTEGER PRIMARY KEY, interval_days INTEGER NOT NULL,
    timezone TEXT NOT NULL, additions INTEGER NOT NULL);
"""


def _label(value):
    if not isinstance(value, str) or len(value) > 200:
        return ''
    label = ' '.join(unicodedata.normalize('NFKC', value).split())
    if (len(label) > 100 or not any(c.isalpha() for c in label)
            or re.search(r'://|@|[\\/;]', label)
            or any(unicodedata.category(c).startswith('C') for c in label)
            or label.casefold() in ('unknown', 'unknown artist', 'various artists', 'various',
                                    'not applicable', 'na not applicable', 'audience', 'uncredited',
                                    'none', 'anonymous', 'traditional')):
        return ''
    return label


def _key(value):
    return _label(value).casefold()


def _path(root):
    return Path(root) / 'artist-roster.sqlite3'


def _open(path, mode='ro'):
    if path.is_symlink():
        raise ValueError('Expected a regular database')
    return sqlite3.connect(path.absolute().as_uri() + '?mode=' + mode, uri=True, timeout=.25)


def seed(root, names, aliases=()):
    """Explicit initialization only. Refresh must never recreate a lost roster."""
    path = _path(root)
    if not isinstance(names, (list, tuple)):
        raise ValueError('Expected a list of artist names')
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass
    with closing(_open(path, 'rw')) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(SCHEMA)
        for name in names:
            if not _key(name):
                raise ValueError('Invalid artist')
            db.execute('INSERT INTO artists(key,name,source,added_at) VALUES(?,?,?,?) '
                       'ON CONFLICT(key) DO NOTHING', (_key(name), _label(name), 'seed', int(time.time())))
        for role, alias, name in aliases:
            if role not in ROLES or not _key(alias):
                raise ValueError('Invalid alias')
            db.execute('INSERT INTO aliases VALUES(?,?,?) ON CONFLICT(role,alias) DO NOTHING',
                       (role, _key(alias), _key(name)))
            if db.execute('SELECT artist FROM aliases WHERE role=? AND alias=?',
                          (role, _key(alias))).fetchone()[0] != _key(name):
                raise ValueError('Conflicting alias')


def exclude(root, name):
    """Explicit manual removal. Retain the record so future runs cannot add it back."""
    with closing(_open(_path(root), 'rw')) as db, db:
        changed = db.execute('UPDATE artists SET excluded_at=? WHERE key=?',
                             (int(time.time()), _key(name)))
        if not changed.rowcount:
            raise ValueError('Unknown artist')


def _last(db):
    return db.execute('SELECT max(completed_at) FROM runs').fetchone()[0]


def status(root):
    with closing(_open(_path(root))) as db:
        return dict(artists=db.execute('SELECT count(*) FROM artists WHERE excluded_at IS NULL').fetchone()[0],
                    last_success=_last(db))


class LastMiss:
    """One foreground-only negative result. Never retain permission to spend."""
    def __init__(self):
        self.signature = None

    @staticmethod
    def snapshot(path, groups):
        credits = []
        for role in (*ROLES, "_composer_heads"):
            labels = groups.get(role, ())
            if (not isinstance(labels, (list, tuple)) or len(labels) > 24
                    or any(not isinstance(s, str) or len(s) > 200 for s in labels)):
                return None
            credits.append(tuple(labels))
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                return None
            # A transaction or WAL may change visibility without changing the main file.
            for suffix in ('-journal', '-wal', '-shm'):
                try:
                    os.lstat(str(path) + suffix)
                except FileNotFoundError:
                    continue
                return None
        except (OSError, ValueError):
            return None
        return (tuple(credits), info.st_dev, info.st_ino, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)


def background_groups(metadata, details, groups):
    """Supplement artwork eligibility only, keeping inferred names out of credits."""
    if (not groups or groups.get('composer') or details.get('composer') or metadata.get('composer')
            or details.get('_withheld') or details.get('catalog_status') in
            ('ambiguous', 'local_ambiguous', 'track_mismatch', 'searching')):
        return groups
    genre = metadata.get('genre')
    if not isinstance(genre, str) or genre.strip().casefold() not in {
            'classical', 'classique', 'opera', 'oper', 'orchestral', 'symphony', 'chamber music'}:
        return groups
    album, title = metadata.get('album'), metadata.get('title')
    if any(not isinstance(v, str) or len(v) > 1024 or not v.isprintable()
           or '://' in v or ':' not in v for v in (album, title)):
        return groups
    if details.get('display_album') and details['display_album'] != album:
        return groups
    name, _, release = album.partition(':')
    parts = [part.strip() for part in title.split(':', 3)]
    if not release.strip() or not all(parts) or album.strip().casefold() == title.strip().casefold():
        return groups
    # Some players prepend the work again before the composer and work.
    track_name = parts[1] if len(parts) == 4 and parts[0] == parts[2] else parts[0]
    heads = (_key(name), _key(track_name))
    if not all(heads):
        return groups
    return dict(groups, _composer_heads=heads)


def _same_composer(db, heads):
    """Both headings must resolve uniquely through active composer aliases."""
    if not isinstance(heads, tuple) or len(heads) != 2:
        return False
    resolved = []
    for name in heads:
        rows = db.execute("""SELECT DISTINCT a.key FROM artists a
            JOIN aliases c ON c.artist=a.key AND c.role='composer'
            WHERE a.excluded_at IS NULL AND (a.key=? OR c.alias=?)""", (name, name)).fetchall()
        if len(rows) != 1:
            return False
        resolved.append(rows[0][0])
    return resolved[0] == resolved[1]


def matches(root, groups, *, miss=None):
    """Match credits or opt-in paired headings. A missing or busy roster grants nothing."""
    if not isinstance(groups, dict):
        return False
    try:
        path = _path(root)
        if miss is not None:
            before = miss.snapshot(path, groups)
            if before is not None and before == miss.signature:
                return False
            miss.signature = None
        queried = False
        with closing(_open(path)) as db:
            db.execute('PRAGMA busy_timeout=0')
            if groups.get('_composer_heads'):
                queried = True
                if _same_composer(db, groups['_composer_heads']):
                    return True
            for role in ROLES:
                labels = groups.get(role)
                if not isinstance(labels, (list, tuple)):
                    continue
                for label in labels:
                    key = _key(label)
                    if not key:
                        continue
                    queried = True
                    if db.execute(
                            'SELECT 1 FROM artists WHERE excluded_at IS NULL AND key='
                            'COALESCE((SELECT artist FROM aliases WHERE role=? AND alias=?),?)',
                            (role, key, key)).fetchone():
                        return True
        if miss is not None and queried and before is not None and before == miss.snapshot(path, groups):
            miss.signature = before
    except (sqlite3.Error, OSError, ValueError):
        return False
    return False


def _qualifying(root, now, zone, aliases):
    # Resolve aliases before counting. One event can have several roles for the same person.
    reserved = {alias for role, alias in aliases}

    def person(role, name):
        key = _key(name)
        # Never turn a composer abbreviation into a new performer or songwriter.
        return aliases.get((role, key)) if key in reserved else key or None

    # Copy in small steps so the slower grouping cannot hold up the play writer.
    deadline = time.monotonic() + 30

    def progress(status, remaining, total):
        if remaining and time.monotonic() > deadline:
            raise TimeoutError('Busy listening history')

    with closing(sqlite3.connect(':memory:')) as history:
        with closing(_open(Path(root) / 'listening-stats.sqlite3')) as source:
            source.backup(history, pages=64, progress=progress, sleep=.05)
        history.execute('PRAGMA temp_store=MEMORY')
        history.create_function('person', 2, person)
        history.create_function('local_day', 1, lambda ts: datetime.fromtimestamp(ts, zone).date().isoformat())
        return history.execute("""
            WITH credits AS (
                SELECT person(d.kind, d.label) AS artist, d.label, e.album_key,
                       CASE WHEN e.observed_utc >= ? THEN e.id END AS recent_id,
                       CASE WHEN e.observed_utc >= ? THEN local_day(e.observed_utc) END AS recent_day
                FROM play_events e JOIN play_dimensions d ON e.track_key=d.track_key
                WHERE e.observed_utc BETWEEN 0 AND ?
                  AND d.kind IN ('artist','performer','composer','songwriter')
            )
            SELECT artist, min(label), count(DISTINCT album_key) AS albums,
                   count(DISTINCT recent_id) AS plays, count(DISTINCT recent_day) AS days
            FROM credits WHERE artist IS NOT NULL GROUP BY artist
            HAVING albums >= 10 OR (plays >= 25 AND days >= 5)
        """, (now-90*DAY, now-90*DAY, now)).fetchall()


def refresh(root, days=7, now=None, timezone='UTC'):
    if type(days) is not int or not 1 <= days <= 365:
        raise ValueError('artist_roster_refresh_days must be an integer from 1 to 365')
    now = int(time.time() if now is None else now)
    zone = ZoneInfo(timezone)
    with closing(_open(_path(root), 'rw')) as db, db:
        # Serialize competing refreshes and commit additions and checkpoint together.
        db.execute('BEGIN IMMEDIATE')
        last = _last(db)
        if last is not None and now < last + DAY * days:
            return 0
        aliases = {(role, alias): key for role, alias, key in db.execute('SELECT * FROM aliases')}
        for key, name, albums, plays, dates in _qualifying(root, now, zone, aliases):
            db.execute('INSERT INTO artists(key,name,source,added_at,albums,recent_plays,recent_days) '
                       'VALUES(?,?,?,?,?,?,?) ON CONFLICT(key) DO NOTHING',
                       (key, _label(name), 'albums' if albums >= 10 else 'plays', now, albums, plays, dates))
        additions = db.total_changes
        db.execute('INSERT INTO runs VALUES(?,?,?,?)', (now, days, timezone, additions))
        return additions


class Schedule:
    """Use existing bridge ticks. No timer thread between checks or SQL per poll."""
    def __init__(self, root, config):
        self.root = root
        self.days = config['artist_roster_refresh_days']
        self.background_nice = config.get('background_nice', 0)
        self.timezone = config.get('artist_roster_timezone', 'UTC')
        self.due = 0
        self.worker = None

    def tick(self):
        if time.time() < self.due or (self.worker and self.worker.is_alive()):
            return
        self.due = time.time() + 3600
        try:
            self.worker = threading.Thread(target=self._run, daemon=True, name='artist-roster')
            self.worker.start()
        except RuntimeError:
            LOG.warning('Artist roster worker unavailable')

    def _run(self):
        try:
            nice = background_priority.lower_current_worker(self.background_nice)
            added = refresh(self.root, self.days, timezone=self.timezone)
            saved = status(self.root)
            self.due = saved['last_success'] + DAY * self.days
            LOG.info('Artist roster checked: %d active, %d added, next due %d%s',
                     saved['artists'], added, self.due, '' if nice is None else f', worker nice {nice}')
        except Exception as error:
            self.due = time.time() + 3600
            LOG.warning('Artist roster check deferred: %s', type(error).__name__)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--seed', type=Path, help='private JSON with names and optional role aliases')
    action.add_argument('--exclude', help='canonical name to exclude permanently')
    args = parser.parse_args()
    if args.seed:
        data = json.loads(args.seed.read_text())
        seed(args.state_dir, data['names'], data.get('aliases', []))
    elif args.exclude:
        exclude(args.state_dir, args.exclude)
    print(json.dumps(status(args.state_dir)))
