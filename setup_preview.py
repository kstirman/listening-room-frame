"""Publish actual rendered images with separate preparation/selection evidence."""
import colorsys
import hashlib
import json
from pathlib import Path
import time

from PIL import Image
from bridge import Bridge


def atomic(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_bytes(data)
    temp.replace(path)


class PreviewBridge(Bridge):
    def _output(self, name):
        # The setup console republishes these files after a confirmed TV selection.
        return self.root / name

    def publish(self, image, confirmed=False, kind='album'):
        image = Path(image)
        content = image.read_bytes()
        revision = hashlib.sha256(content).hexdigest()
        palette = '#a3442e'
        with Image.open(image) as art:
            art = art.convert('RGB').resize((48,27))
            colors = sorted(art.getcolors(1296) or [], reverse=True)
            for _, rgb in colors:
                hue, saturation, value = colorsys.rgb_to_hsv(*(x/255 for x in rgb))
                if saturation > .25 and value > .25:
                    palette = '#%02x%02x%02x' % tuple(round(c*255) for c in colorsys.hls_to_rgb(hue,.34,.48))
                    break
        manager = self.root.parent
        atomic(manager/'preview.jpg',content)
        data = {'revision':revision,'prepared_at':time.time(),'confirmed_at':time.time() if confirmed else None,
                'kind':kind,'accent':palette,'status':'confirmed' if confirmed else 'prepared',
                'catalog_status':getattr(self, 'catalog_status', None),
                'source_url':getattr(self, 'source_url', ''),
                'source':getattr(self, 'source', ''),
                'prepared_title':getattr(self, 'prepared_title', ''),
                'connections':getattr(self, 'connections', []) if kind == 'album' else [],
                'liner_notes':getattr(self, 'liner_notes', {}) if kind == 'album' else {}}
        atomic(manager/'presentation.json',json.dumps(data).encode())

    def card(self, metadata, details):
        self.catalog_status = (details or {}).get('catalog_status')
        self.connections = (details or {}).get('connections', [])
        self.liner_notes = (details or {}).get('liner_notes', {})
        self.source = metadata.get('source', '')
        self.prepared_title = metadata.get('album', '')
        self.source_url = metadata.get('source_url', '') if self.source == 'spotify' else ''
        image, title = super().card(metadata,details)
        self.publish(image)
        return image,title

    def select(self, tv, content):
        # Bridge.select verifies the returned current content ID before returning.
        super().select(tv,content)
        collage = content == self.state.get('collage_image')
        photo = self.phase == 'tv-select' and getattr(self, '_selecting_photo', False)
        kind = 'photo' if photo else 'collage' if collage else 'album'
        image = self.root/('idle-photo.jpg' if photo else 'collage.jpg' if collage else 'current-cover.jpg')
        if image.exists():
            self.publish(image,confirmed=True,kind=kind)

    def restore(self):
        had_owned = bool(self.owned_ids() or self.state.get('pending'))
        super().restore()
        if had_owned and not self.owned_ids() and not self.state.get('pending'):
            path = self.root.parent/'presentation.json'
            try:
                data = json.loads(path.read_text())
                data.update(status='released',released_at=time.time())
                atomic(path,json.dumps(data).encode())
            except (OSError,ValueError):
                pass
