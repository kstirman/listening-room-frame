"""Opt-in, edition-keyed backgrounds for the Frame album card."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import threading

from PIL import Image, ImageDraw, ImageOps
import requests
import artist_roster
from network_limits import fetch, json_value
from cover_images import normalized_cover

LOG = logging.getLogger(__name__)
API = "https://api.openai.com/v1/images/"
MAX_RESPONSE = 24_000_000
SIZE = (1536, 1024)


def build_prompt(title, artist, portrait=False):
    prompt = ('Create a cinematic text-free background for this entire album: '
              + json.dumps([title, artist], ensure_ascii=False)
              + '. Use the musical setting and mood. Compose for the final centered 16:9 crop. '
              'Use a deliberately asymmetric composition: the only focal point belongs in the '
              'upper right, centered roughly 78% from the left and 25% from the top of the '
              'final crop. Keep the important parts of that subject between 62–92% from '
              'the left and 12–39% from the top, away from the top and right edges. '
              'Reserve the entire left 43% for an album-cover overlay: continuous subdued '
              'atmosphere only, with no faces, objects, bright highlights or sharp detail. '
              'Keep the right side below the upper 40% dark, quiet and low contrast for text; '
              'do not place the subject behind that text. Fill the canvas edge to edge with '
              'coherent scenery and texture, not panels or blank blocks. No words, logos, '
              'floating instruments, album sleeves, or interface elements.')

    if portrait:
        prompt += (' Use the supplied real portrait as the upper-right focal point. Keep the '
                   'entire face clear of the album and text zones; preserve likeness and blend '
                   'the portrait into the setting.')
    else:
        prompt += ' Evoke a place in light and atmosphere. Omit human figures.'
    return prompt


class Backgrounds:
    def __init__(self, root, config):
        self.root = Path(root) / 'album-backgrounds'
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.paid = config.get('album_background_generation_enabled') is True
        self.use_roster = config.get('album_background_use_artist_roster') is True
        approved = config.get('album_background_generation_editions', [])
        self.approved = frozenset(k for k in approved if isinstance(k, str)) if isinstance(approved, list) else frozenset()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='album-background')
        self.lock = threading.Lock()
        self.pending = None

    def path_for(self, edition):
        return self.root / (hashlib.sha256(edition.encode()).hexdigest() + '.jpg')

    def lookup(self, edition, title, artist, *, groups=None):
        if not edition:
            return None
        path = self.path_for(edition)
        if path.is_file() and not path.is_symlink():
            return path
        key = os.environ.get('OPENAI_API_KEY', '').strip()
        if not (self.paid and key and title):
            return None
        if path.with_suffix('.attempt').exists():
            return None
        roster_credits = None
        if edition not in self.approved:
            if not (self.use_roster and groups and artist_roster.matches(self.root.parent, groups)):
                return None
            roster_credits = groups
        with self.lock:
            # A slow request must not queue a backlog of old playback events.
            if self.pending is None:
                self.pending = path
                self.worker.submit(self.generate, path, str(title)[:220], str(artist or '')[:180],
                                   key, roster_credits)
        return None

    def generate(self, path, title, artist, key, roster_credits=None):
        temp = None
        try:
            if path.exists():
                return
            if roster_credits is not None and not artist_roster.matches(self.root.parent, roster_credits):
                return
            # One paid attempt per edition across restarts/processes. Do not
            # retry automatically after an ambiguous network timeout.
            try:
                path.with_suffix('.attempt').touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                return
            portrait = self.root / 'portraits' / path.name
            has_portrait = portrait.is_file() and not portrait.is_symlink() and portrait.stat().st_size <= 10_000_000
            data = dict(model='gpt-image-2', size='1536x1024', quality='medium',
                        n=1, prompt=build_prompt(title, artist, has_portrait))
            opts = dict(max_bytes=MAX_RESPONSE, total_seconds=240,
                        headers={'Authorization': 'Bearer ' + key}, timeout=(10, 240))
            if has_portrait:
                with portrait.open('rb') as photo:
                    result = fetch(requests.post, API + 'edits', data=data,
                                   files={'image': ('portrait.jpg', photo, 'image/jpeg')}, **opts)
            else:
                result = fetch(requests.post, API + 'generations', json=data, **opts)
            body = json_value(result.content, max_bytes=MAX_RESPONSE)
            pixels = base64.b64decode(body['data'][0]['b64_json'], validate=True)
            with Image.open(io.BytesIO(pixels)) as im:
                if im.size != SIZE:
                    raise ValueError('unexpected background dimensions')
                with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as file:
                    temp = Path(file.name)
                    im.convert('RGB').save(file, 'JPEG', quality=93)
            os.replace(temp, path)
        except Exception as error:
            LOG.warning('Album background deferred: %s', type(error).__name__)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
            with self.lock:
                self.pending = None


def render(path, cover, title, artist, details, output, layouts):
    with Image.open(path) as image:
        canvas = ImageOps.fit(image.convert('RGB'), (3840,2160), method=Image.Resampling.LANCZOS)
    ramp = Image.new('L',(1,2160))
    ramp.putdata([int(192*min(1,max(0,(y-540)/850))) for y in range(2160)])
    canvas.paste((11,22,20),(0,0,3840,2160),ramp.resize(canvas.size))
    with normalized_cover(cover) as src:
        art = ImageOps.contain(src,(1480,1600),Image.Resampling.LANCZOS)
    canvas.paste(art,(136+(1480-art.width)//2,(2160-art.height)//2))
    col = layouts.Column(canvas,y=890,bottom=1790)
    col.x,col.width=1750,1950
    work = details.get('work') or title
    track = details.get('movement') or details.get('display_track')
    col.block(work,62,(241,216,166),2,20)
    if track and track != work:
        col.block(track,96,lines=2,gap=40)
    notes = details.get('liner_notes') or {}
    if details.get('programme_context'):
        layouts.programme(col,details['programme_context'])
    elif details.get('connections') and (not notes.get('note') or any(
            r.get('scope') in ('track','recording','composition') for r in details['connections'])):
        layouts.connection(col,details)
    elif notes.get('note'):
        col.block(notes['note'],66,lines=5)
    elif notes.get('personnel'):
        col.block(', '.join(p['name']+' ('+p['role']+')' for p in notes['personnel'][:4]),54,lines=3)
    col.y,col.bottom=1720,1940
    credits = list(dict.fromkeys(v for v in (details.get('conductor'),details.get('orchestra'),artist) if v))
    col.block(' · '.join(credits),49,lines=1,gap=12)
    col.block(layouts.dates.display_line(details),48,lines=1,gap=10)
    layouts.track_timing(ImageDraw.Draw(canvas),details,col.x,1920,col.width)
    canvas.save(output, quality=95)
