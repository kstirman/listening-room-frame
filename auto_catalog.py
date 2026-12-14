"""Bounded background catalog discovery; no credentials or playback control."""
from html.parser import HTMLParser
import re
import threading
import time
import unicodedata
from urllib.parse import urlparse
import requests
import classical
import catalog_pages
import background_priority
import timing
import music_catalog
import liner_notes
from network_limits import fetch as bounded_fetch, json_value
from reviewed_catalog import select

MAX_CANDIDATES = 12
CACHE_VERSION = 1
CACHE_AGE = 7 * 86400


class CatalogCache(music_catalog.Store):
    """Backward-compatible interface to the permanent shared catalog."""
    pass


def canonical(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())


def artwork_edition(url):
    """A Qobuz cover is a candidate identity, never a track match by itself."""
    try:
        u = urlparse(url or '')
        if u.scheme != 'https' or u.netloc != 'static.qobuz.com':return None
        m = re.fullmatch(r'/images/covers/[A-Za-z0-9]{2}/[A-Za-z0-9]{2}/([A-Za-z0-9]{1,64})_[0-9]{2,4}\.jpg', u.path)
        return m[1] if m else None
    except (ValueError, TypeError):return None


def edition_rows(page, album, edition):
    # Independently corroborate the candidate with source SKU and cover identity.
    # Exact source identity handles different credited artist strings without
    # fuzzy artist matching. Exact track title/duration are still checked below.
    products = [r for r in records(page) if r.get('@type') == 'Product']
    for p in products:
        images = p.get('image', [])
        if isinstance(images, str):images = [images]
        if (canonical(p.get('name')) == canonical(album) and p.get('sku') == edition
                and isinstance(images, list) and any(isinstance(i, str) and artwork_edition(i) == edition for i in images)):
            rows = parsed_rows(page, edition)
            for row in rows.values():
                row['_edition_verified'] = edition
                row['_identity_album'] = canonical(album)
            return rows
    return None


def records(page):
    for text in re.findall(r'<script\b[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json_value(text, max_bytes=1_000_000, max_depth=32,
                              max_nodes=20_000, max_text=500_000)
        except (ValueError, TypeError, requests.RequestException):
            continue
        yield from walk(data)


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def candidates(page, album):
    ids = []
    for item in records(page):
        if item.get('@type') != 'MusicAlbum' or canonical(item.get('name')) not in {canonical(album), canonical(re.sub(r' \([^()]+\)$', '', album))}:
            continue
        url = urlparse(item.get('url', ''))
        if url.hostname not in (None, 'www.qobuz.com', 'qobuz.com'):
            continue
        match = re.fullmatch(r'/[a-z]{2}-[a-z]{2}/album/[^/]+/([A-Za-z0-9]{1,64})', url.path)
        if match and match[1] not in ids:
            ids.append(match[1])
    return ids


class Headings(HTMLParser):
    def __init__(self):
        super().__init__(); self.active = False; self.text = []; self.headings = []
    def handle_starttag(self, tag, attrs):
        if tag == 'h1': self.active = True; self.text = []
    def handle_data(self, data):
        if self.active: self.text.append(data)
    def handle_endtag(self, tag):
        if tag == 'h1' and self.active:
            self.headings.append(''.join(self.text)); self.active = False


def parsed_rows(page, album_id=None):
    parser = classical.Tracks(); parser.feed(page)
    rows = classical.catalog(parser.tracks)
    expected = catalog_pages.Page(page).expected
    for row in rows.values():
        row["_catalog_complete"] = expected is None or len(rows) == expected
        if expected is not None:row["_catalog_expected_tracks"] = expected
    releases = [r for r in records(page) if r.get("@type") in ("Product", "MusicAlbum")]
    for track_id, row in rows.items():
        row["_catalog_track_id"] = track_id
        if album_id:
            row["_catalog_album_id"] = album_id
            row["_source"] = "https://www.qobuz.com/us-en/album/-/" + album_id
        for item in releases:
            date = item.get("releaseDate") or item.get("datePublished")
            if date:row.setdefault("releaseDate", date)
            label = item.get("recordLabel")
            if isinstance(label, dict):label = label.get("name")
            if isinstance(label, str):row.setdefault("label", label)
        row.update(liner_notes.from_credits(row.get("credits", "")))
    return rows


def album_rows(page, album, artist):
    products = [r for r in records(page) if r.get('@type') == 'Product']
    matching = [p for p in products if canonical(p.get('name')) == canonical(album)]
    # Search results/Product may omit an edition subtitle. Require the exact
    # full album in the visible catalog heading before accepting that candidate.
    headings = Headings(); headings.feed(page)
    full_heading = any(canonical(h).startswith(canonical(album) + ' by ') for h in headings.headings)
    if not matching and not full_heading:return None
    rows = parsed_rows(page)
    album_artist = any(isinstance(p.get('brand'), dict) and
                       canonical(p['brand'].get('name')) == canonical(artist) for p in (matching or products))
    for row in rows.values():
        names = [person.partition(', ')[0] for person in row.get('credits', '').split(' - ')
                 if 'MainArtist' in [r.strip() for r in person.partition(', ')[2].split(',')]]
        row['_artist_matches'] = album_artist or canonical(artist) in {canonical(n) for n in names}
    return rows if any(row['_artist_matches'] for row in rows.values()) else None


def fetch(path, params=None):
    deadline = time.monotonic() + 30
    response = bounded_fetch(requests.get, 'https://www.qobuz.com/us-en/' + path,
                             max_bytes=2_000_000, total_seconds=8,
                             same_origin_redirects=2, params=params, timeout=(3, 5),
                             headers={'User-Agent': 'ListeningRoomArtwork/1.0'})
    page = response.text
    if path.startswith('album/-/'):
        page = catalog_pages.complete(page, path.rsplit('/', 1)[-1], requests.get,
                                      deadline=deadline,
                                      initial_bytes=len(response.content))
    return page


class Resolver:
    def __init__(self, get=fetch, cache_path=None, *, background_nice=0):
        self.background_nice = background_nice
        self.get = get
        self.disk = CatalogCache(cache_path) if cache_path else None
        self.cache = {}
        self.cache_versions = {}
        self.revision = 0
        self.lock = threading.Lock()
        self.busy = False

    def discover(self, album, artist, edition=None):
        if edition:
            try:
                rows = edition_rows(self.get('album/-/' + edition), album, edition)
                if rows:return [rows], 'ready'
            except Exception:
                pass  # Retain bounded discovery when the candidate is unavailable.
        albums = []
        seen = set()
        # Generic titles can hide the requested performer beyond the first
        # search page. Refine only when the first search finds no matching artist.
        for query in (album, album + ' ' + artist):
            ids = candidates(self.get('search', {'q': query, 'i': 'boutique'}), album)
            if len(set(ids) | seen) > MAX_CANDIDATES:
                return [], 'ambiguous'
            for album_id in ids:
                if album_id in seen:continue
                seen.add(album_id)
                rows = album_rows(self.get('album/-/' + album_id), album, artist)
                if rows:
                    for row in rows.values():
                        row['_catalog_album_id'] = album_id
                        row['_source'] = 'https://www.qobuz.com/us-en/album/-/' + album_id
                    albums.append(rows)
            if albums:break
        return albums, 'ready' if albums else 'unmatched'

    def _run(self, key, album, artist, keep_ready=False):
        background_priority.lower_current_worker(self.background_nice)
        try:
            edition = key[2] if len(key) > 2 else None
            albums, status = self.discover(album, artist, edition)
        except Exception:
            albums, status = [], 'unavailable'
        if self.disk and status == 'ready':
            if edition and all(r.get('_edition_verified') == edition for r in albums[0].values()):
                self.disk.put_edition(edition, albums[0], album, artist)
                retained = self.disk.edition(edition)
                if retained:
                    albums = [retained]
            else:
                self.disk.save(key[:2], albums)
                retained = self.disk.load(key[:2])
                if retained:
                    albums = retained[0]
        with self.lock:
            if keep_ready and status != 'ready' and key in self.cache and self.cache[key][2] == 'ready':
                # A transient outage must not discard a usable saved recording.
                _, albums, status = self.cache[key]
            if len(self.cache) >= 32:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (time.monotonic(), albums, status)
            self.revision += 1
            self.busy = False

    def lookup(self, metadata, allow_network=True):
        album, artist = metadata.get('album'), metadata.get('artist')
        if not album or not artist or not metadata.get('title') or not timing.seconds(metadata.get('duration_seconds')):
            return None, 'insufficient'
        edition = artwork_edition(metadata.get('albumArtURI'))
        key = (canonical(album), canonical(artist)) + ((edition,) if edition else ())
        if not edition and self.disk and self.disk.ambiguous_name(key[:2]):
            return None, 'ambiguous'
        with self.lock:
            cached = self.cache.get(key)
            version = self.disk.cache_revision() if self.disk else None
            self.cache_versions = {k: v for k, v in self.cache_versions.items() if k in self.cache}
            fresh = cached and time.monotonic() - cached[0] < (1800 if cached[2] == 'ready' else 300)
            changed = self.disk and self.cache_versions.get(key) != version
            if fresh and not changed:
                _, albums, status = cached
            else:
                # Record the pre-read token so a concurrent commit is never hidden.
                self.cache_versions[key] = version
                saved = self.disk.load(key[:2]) if self.disk and not edition else None
                if self.disk and edition:
                    rows = self.disk.edition(edition)
                    if rows and all(r.get('_edition_verified') == edition and r.get('_identity_album') == key[0] for r in rows.values()):
                        saved = ([rows], False)
                    if not saved:
                        prior = self.disk.load(key[:2])
                        if prior:
                            matching = [rows for rows in prior[0] if rows and all(r.get('_catalog_album_id') == edition for r in rows.values())]
                            if matching:saved = (matching, prior[1])
                if saved:
                    albums, stale = saved
                    stale = stale or any(catalog_pages.needs_refresh(rows) for rows in albums)
                    status = 'ready'
                    if len(self.cache) >= 32:
                        self.cache.pop(next(iter(self.cache)))
                    # Disk revalidation must not extend the existing retry/refresh TTL.
                    self.cache[key] = (cached[0] if fresh else time.monotonic(), albums, status)
                    if allow_network and stale and not fresh and not self.busy:
                        self.busy = True
                        threading.Thread(target=self._run, args=(key, album, artist, True), daemon=True).start()
                elif fresh:
                    # Unrelated writes must not defeat negative-result cooldowns.
                    _, albums, status = cached
                elif not allow_network:
                    return None, 'unmatched'
                elif not self.busy:
                    self.busy = True
                    threading.Thread(target=self._run, args=(key, album, artist), daemon=True).start()
                    return None, 'searching'
                else:
                    return None, 'searching'
        if status != 'ready':
            return None, status
        # Reject editions that match the track even if only one has a complete work.
        selected = [select(metadata, rows) for rows in albums]
        selected = [item for item in selected if item is not None and item[0].get('_artist_matches', True)]
        if len(selected) > 1:
            return None, 'ambiguous'
        if not selected:
            return None, 'track_mismatch'
        row, context = selected[0]
        # A unique recording/track match still supplies authoritative credits
        # when it is a standalone work or has incomplete movement timing.
        # Only the strip depends on a complete composition group.
        return (row, context), 'matched' if context else 'matched_track'
