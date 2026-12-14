"""Exact, opt-in album favorites from private, local snapshots."""
from datetime import datetime
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading
import time
from urllib.parse import urlsplit

HEX = re.compile(r'[0-9a-f]{64}')
ALBUM = re.compile(r'[a-zA-Z0-9]{1,64}')
LIMIT = 4 * 1024**2


def local_resource_key(identity, uri):
    """Match the original digest of an edition plus a specific MinimServer track."""
    try:
        if not isinstance(uri, str) or not isinstance(identity, str) or not identity.startswith('local:'):
            return ''
        url = urlsplit(uri)
        if (url.scheme not in ('http', 'https') or not url.hostname or url.username is not None
                or not url.path.startswith('/minimserver/') or url.query or url.fragment or url.port == 0):
            return ''
        port = url.port or (443 if url.scheme == 'https' else 80)
        fields = [identity, url.scheme, url.hostname, str(port), url.path]
        return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    except ValueError:
        return ''


def _directory(path):
    info = path.lstat()
    if (path.resolve() != path or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or info.st_mode & 0o022):
        raise ValueError('Untrusted favorites directory')


def _stamp(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
            or info.st_mode & 0o022 or info.st_size > LIMIT):
        raise ValueError('Untrusted favorites file')
    return path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _set(values, checksum, pattern):
    if (not isinstance(values, list) or not all(isinstance(v, str) and pattern.fullmatch(v) for v in values)
            or values != sorted(set(values))
            or hashlib.sha256('\n'.join(values).encode()).hexdigest() != checksum):
        raise ValueError('Invalid favorite set')
    return frozenset(values)


@lru_cache(maxsize=64)
def _snapshot(stamp, account):
    path = stamp[0]
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)), 'rb') as f:
        raw = f.read(LIMIT + 1)
    if _stamp(path) != stamp or len(raw) != stamp[3]:
        raise ValueError('Favorite source changed during read')
    data = json.loads(raw)
    if account is None:
        if (data['format'] != 'listening-room/jplay-local-favorite-tracks-v1'
                or data['source'] != 'jplay:favorite-album-tracks'):
            raise ValueError('Unknown local favorite source')
        return _set(data['resource_sha256'], data['set_sha256'], HEX)
    if hashlib.sha256(raw).hexdigest() != path.stem:
        raise ValueError('Favorite source checksum mismatch')
    if 'editions' in data and 'favorite_source' in data:
        return None
    if data['format'] != 'listening-room/qobuz-favorites-v1':
        raise ValueError('Unknown favorite capture')
    if data['account'] != account:
        return None
    source = data['source']
    ids = _set(data['album_ids'], data['id_set_sha256'], ALBUM)
    if (data['coverage'] != 'complete-account-album-favorites'
            or not (source == 'qobuz:favorite/getUserFavorites'
                    or source.startswith('Signed-in Qobuz Library / Releases / Favorites only'))
            or type(data['count']) is not int or len(ids) != data['count']):
        raise ValueError('Incomplete favorite capture')
    stamp_text = data['captured_at']
    captured = datetime.fromisoformat(stamp_text[:-1] + '+00:00' if stamp_text.endswith('Z') else stamp_text)
    if captured.utcoffset() is None or not 0 < captured.timestamp() <= time.time() + 300:
        raise ValueError('Invalid favorite capture time')
    return captured.timestamp(), ids


class Favorites:
    def __init__(self, config):
        self.inbox = config.get('album_background_qobuz_inbox')
        self.account = config.get('album_background_qobuz_account')
        self.local = config.get('album_background_local_favorites')
        self.latest = None
        self.lock = threading.Lock()

    def _qobuz(self):
        folder = Path(self.inbox)
        _directory(folder)
        latest = None
        count = 0
        conflict = False
        for path in folder.iterdir():
            if path.suffix != '.json' or not HEX.fullmatch(path.stem):
                continue
            count += 1
            if count > 1024:
                raise ValueError('Too many favorites inputs')
            candidate = _snapshot(_stamp(path), self.account)
            if candidate is None:
                continue
            if latest is None or candidate[0] > latest[0]:
                latest = candidate
                conflict = False
            elif candidate[0] == latest[0] and candidate != latest:
                conflict = True
        # A deleted or replaced capture must not resurrect older approvals.
        if conflict or latest is None or (self.latest and latest[0] <= self.latest[0] and latest != self.latest):
            return frozenset()
        self.latest = latest
        return latest[1]

    def matches(self, edition, resource=None):
        if not isinstance(edition, str):
            return False
        try:
            if (edition.startswith('qobuz:') and self.inbox and isinstance(self.account, str)
                    and self.account.strip() and ALBUM.fullmatch(edition[6:])):
                with self.lock:
                    return edition[6:] in self._qobuz()
            if edition.startswith('local:') and self.local:
                key = local_resource_key(edition, resource)
                if key:
                    path = Path(self.local)
                    _directory(path.parent)
                    return key in _snapshot(_stamp(path), None)
        except (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
            pass
        return False
