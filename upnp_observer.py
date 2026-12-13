"""Decode one UPnP observation. Both engines share XML and display limits."""
import hashlib
import logging
import re

import timing
from network_limits import xml_root
from playback_text import limit_texts

MAX_UPNP_METADATA_CODEPOINTS = 131_072
MAX_UPNP_METADATA_UTF8_BYTES = 262_144
UPNP_DISPLAY_FIELDS = ('title', 'album', 'artist', 'albumArtist', 'composer',
                       'conductor', 'orchestra', 'performer', 'soloist', 'genre',
                       'date', 'work', 'group', 'movement', 'movementName',
                       'movementNumber')


def _fields(root, seconds=timing.seconds):
    result = {}
    for item in root.iter():
        if item.tag.split('}')[-1] == 'item':
            result['object_id'] = item.get('id', '')
            match = re.fullmatch(r'qobuz/album/([a-zA-Z0-9]+)', item.get('parentID', ''))
            if not match:
                # BubbleUPnP may prefix albums with its browse/search context.
                # Require a Qobuz root and a terminal album/track pair; never
                # infer identity from a proxy URL or fetch the context as a URL.
                match = re.fullmatch(
                    r'qobuz/(?:[a-zA-Z0-9_-]+/)*albums/([a-zA-Z0-9]+)/[0-9]+',
                    item.get('id', ''))
            if match:
                result['album_id'] = match[1]
        name = item.tag.split('}')[-1]
        if name in ('albumArtURI', 'album', 'title', 'genre', 'date') and item.text:
            result[name] = item.text
        if name in ('artist', 'author') and item.text:
            role = item.get('role', '').lower()
            key = {'albumartist': 'albumArtist', 'composer': 'composer',
                   'conductor': 'conductor', 'orchestra': 'orchestra',
                   'performer': 'performer', 'soloist': 'soloist'}.get(role)
            if not role:
                key = 'artist'
            if key:
                existing = result.get(key, '').split('; ') if result.get(key) else []
                if item.text not in existing:
                    result[key] = '; '.join(existing + [item.text])
        if name == 'userAnnotation' and item.text and item.text.startswith('tag.'):
            field, separator, value = item.text[4:].partition('=')
            key = {'work': 'work', 'group': 'group', 'movement': 'movement',
                   'movementname': 'movementName', 'movementnumber': 'movementNumber'}.get(field.lower())
            if key and separator:
                result[key] = value
        if name == 'res' and item.text:
            result['resource'] = item.text
            duration = seconds(item.get('duration'))
            if duration: result['duration_seconds'] = duration
    return result


def _limit(result):
    fields = [name for name in UPNP_DISPLAY_FIELDS if name in result]
    for name, value in zip(fields, limit_texts([result[name] for name in fields])):
        result[name] = value
    return result


def _root(xml):
    if isinstance(xml, bytes):
        if len(xml) > MAX_UPNP_METADATA_UTF8_BYTES:
            return None
    elif isinstance(xml, str):
        sample = xml[:MAX_UPNP_METADATA_CODEPOINTS + 1]
        if (len(sample) > MAX_UPNP_METADATA_CODEPOINTS
                or len(sample.encode('utf-8')) > MAX_UPNP_METADATA_UTF8_BYTES):
            return None
    else:
        return None
    return xml_root(xml, max_bytes=MAX_UPNP_METADATA_UTF8_BYTES, max_depth=32,
                    max_nodes=10_000, max_text=1_500_000)


def metadata_fields(root):
    """Library browse uses the reference decoder on an existing item."""
    return _limit(_fields(root))


def metadata_values(xml):
    root = _root(xml)
    return metadata_fields(root) if root is not None else {}


def python_observe(root, track_uri, seconds):
    fields = _fields(root, seconds) if root is not None else {}
    uri = track_uri or fields.get('resource', '')
    fingerprint = hashlib.sha256(uri.encode()).hexdigest()[:12] if uri else 'missing'
    return fields, uri, fingerprint


def select(engine):
    if engine == 'python':
        return python_observe
    if engine != 'rust':
        raise ValueError('upnp_observer must be python or rust')
    try:
        import frame_observer
    except ImportError:
        frame_observer = None
    if (getattr(frame_observer, 'API_VERSION', None) != 1 or
            not callable(getattr(frame_observer, 'observe', None))):
        logging.getLogger('frame-art').warning('Rust observer unavailable. Using Python.')
        return python_observe
    logging.getLogger('frame-art').info('Using Rust UPnP observer')
    return frame_observer.observe


def _decode(metadata, uri, duration, observe):
    root = _root(metadata) if metadata and metadata != 'NOT_IMPLEMENTED' else None
    result, uri, fingerprint = observe(root, uri, timing.seconds)
    duration = timing.seconds(duration)
    if duration:
        result['duration_seconds'] = duration
    return _limit(result), uri, fingerprint


class Observer:
    """Reuse at most one bounded snapshot. Never cache elapsed time or local lookups."""

    def __init__(self, engine='python'):
        self.observe = select(engine)
        self.clear()

    def clear(self):
        self._key = self._snapshot = None
        self.repeated = False

    def decode(self, position):
        key = (position.get('TrackMetaData'), position.get('TrackURI') or '',
               position.get('TrackDuration'))
        self.repeated = key == self._key
        if not self.repeated:
            self.clear()
            snapshot = _decode(*key, self.observe)
            # Don't retain oversized inputs, even if the parser ignored them.
            if not all(v is None or (isinstance(v, (str, bytes)) and len(v) <= limit)
                       for v, limit in zip(key, (MAX_UPNP_METADATA_CODEPOINTS, 8192, 64))):
                return snapshot
            self._key, self._snapshot = key, snapshot
        fields, uri, fingerprint = self._snapshot
        # Downstream artwork fallback and enrichment may mutate the returned dict.
        return fields.copy(), uri, fingerprint


class Cadence:
    """Opt-in slower polling only between reliable, advancing track boundaries."""

    def __init__(self, seconds):
        if type(seconds) is not int or not 2 <= seconds <= 10:
            raise ValueError('upnp_steady_seconds must be an integer from 2 to 10')
        self.seconds = seconds
        self.reset()

    def reset(self):
        self.previous = self.end = None

    def sample(self, now, repeated, position, duration):
        previous = self.previous
        self.reset()
        if position is None or not duration or position >= duration:
            return
        self.previous = now, position
        if repeated and previous:
            elapsed, progress = now - previous[0], position - previous[1]
            if 0 < elapsed <= self.seconds + 2 and progress > 0 and abs(progress - elapsed) <= 1.5:
                self.end = now + duration - position

    def delay(self, normal, now, tv_check, collage):
        if self.end is None:
            return normal
        # Return to the normal cadence two polls before the expected change.
        deadline = min(self.end - 2 * normal, tv_check, collage)
        return max(normal, min(self.seconds, deadline - now))
