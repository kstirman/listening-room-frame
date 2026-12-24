"""Static 4K artwork layouts for the listening-room display."""
from datetime import date
import math
import re
import threading
import unicodedata
from functools import lru_cache
import timing
import signal_card
import dates
import programme_context
from playback_text import limit_text
from cover_images import normalized_cover
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter


_FONTS = Path(__file__).resolve().parent / 'fonts'
_WESTERN = (_FONTS / 'DejaVuSans.ttf',
            '/usr/share/fonts/google-noto-vf/NotoSans[wght].ttf',
            '/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf',
            '/usr/share/fonts/TTF/DejaVuSans.ttf',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
            '/System/Library/Fonts/Helvetica.ttc')
_JAPANESE = (_FONTS / 'NotoSansCJK-Regular.ttc',
             '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
             '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
             '/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc')
_CJK = re.compile(r'[\u3000-\u30ff\u31f0-\u31ff\u3400-\u9fff\uf900-\ufaff\uff01-\uffef\U00020000-\U000323af]')
_faces = threading.local()


def _load_font(size, japanese):
    for path in ((_JAPANESE + _WESTERN) if japanese else _WESTERN):
        try:
            if Path(path).is_file():
                return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def font(size, text=''):
    # Avoid reopening each face for every row. Never key the cache by private text
    # or share mutable FreeType faces across rendering threads.
    if not hasattr(_faces, 'get'):
        _faces.get = lru_cache(maxsize=24)(_load_font)
    return _faces.get(size, bool(_CJK.search(text)))


def fit_text(draw, text, maximum, size):
    text = ' '.join(unicodedata.normalize('NFC', limit_text(text)).split())
    f = font(size, text)
    while draw.textlength(text, font=f) > maximum and size > 34:
        size -= 2
        f = font(size, text)
    if draw.textlength(text, font=f) <= maximum or len(text) <= 1:
        return text, f
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        candidate = text[:middle].rstrip() + '…'
        if draw.textlength(candidate, font=f) <= maximum:
            low = middle
        else:
            high = middle - 1
    text = text[:low].rstrip() + '…'
    return text, f


def palette(cover):
    colors = cover.resize((64, 64)).quantize(colors=5).convert('RGB').getcolors(4096)
    color = max(colors, key=lambda pair: pair[0])[1]
    return tuple(round(18 + component * .14) for component in color)


def sleeve(cover_path):
    """Keep the complete original cover in a fixed, nearly full-height area."""
    with normalized_cover(cover_path) as cover:
        canvas = Image.new('RGB', (3840, 2160), (25, 25, 27))
        art = ImageOps.contain(cover, (2080, 2080), Image.Resampling.LANCZOS)
        canvas.paste(art, (40+(2080-art.width)//2, 40+(2080-art.height)//2))
    return canvas


class Column:
    def __init__(self, canvas, y=200, bottom=1880):
        self.draw = ImageDraw.Draw(canvas)
        self.x, self.width, self.y, self.bottom = 2250, 1490, y, bottom

    def block(self, value, size=48, color=(242,235,219), lines=2, gap=28):
        if not value:
            return
        value = unicodedata.normalize('NFC', limit_text(str(value)))
        rows, line = [], ''
        for word in value.split():
            candidate = (line+' '+word).strip()
            if line and self.draw.textlength(candidate, font=font(size, candidate)) > self.width:
                rows.append(line); line = word
            else:
                line = candidate
        if line: rows.append(line)
        step = round(size*1.3)
        limit = min(lines, max(0, int((self.bottom-self.y)//step)))
        if not limit:
            return
        clipped = len(rows) > limit
        rows = rows[:limit]
        if not clipped and len(rows) > 1 and size >= 62:
            # Balance the last two lines so a short word does not hang on its own.
            while ' ' in rows[-2]:
                left, word = rows[-2].rsplit(' ', 1)
                right = word+' '+rows[-1]
                if (self.draw.textlength(right, font=font(size, right)) >
                        min(self.width, self.draw.textlength(left, font=font(size, left)))):
                    break
                rows[-2:] = [left, right]
        if clipped: rows[-1] += '…'
        for row in rows:
            value, face = fit_text(self.draw, row, self.width, size)
            self.draw.text((self.x, self.y), value, font=face, fill=color, anchor='lt')
            self.y += step
        self.y += gap


def connection(column, details):
    rows = details.get('connections') or []
    if not rows:
        return
    row = rows[0]
    column.block(row['label'].upper()+' · '+row['scope'], 40, (221,190,135), 1, 18)
    column.block(row['target_title']+' · '+row['target_artist'], 56, lines=2, gap=18)
    column.block(row['explanation'], 52, (220,216,203), 3, 20)
    column.block('Source: '+row['source_title'], 40, (205,201,187), 1)


def music_identity(column, album, artist, track=''):
    """Keep the sleeve's album and artist prominent as individual tracks change."""
    album, artist, track = (' '.join(limit_text(str(value or '')).split())
                            for value in (album, artist, track))
    column.block(album or track, 96, lines=3, gap=36)
    column.block(artist, 64, (210,206,194), 2, 48)
    if album and track and album.casefold() != track.casefold():
        column.block('NOW PLAYING', 40, (221,190,135), 1, 14)
        column.block(track, 56, (226,221,209), 3, 40)


def current(cover_path, title, artist, output, recording_year='', date_line='', duration_seconds=None, track_title='', signal=None):
    details = dict(display_track=track_title, duration_seconds=duration_seconds,
                   _signal=signal, date_line=date_line or ('Recorded · '+recording_year if recording_year else ''))
    music_card(sleeve(cover_path), title, artist, output, details)


def spotify(cover_path, metadata, output):
    """Current-track companion with an uncropped sleeve and official attribution."""
    with normalized_cover(cover_path) as cover:
        canvas = Image.new('RGB', (3840, 2160), palette(cover))
        art = ImageOps.contain(cover, (2080, 2080), Image.Resampling.LANCZOS)
        mask = Image.new('L', art.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, art.width-1, art.height-1), radius=8, fill=255)
        canvas.paste(art, (40+(2080-art.width)//2, 40+(2080-art.height)//2), mask)
    draw = ImageDraw.Draw(canvas)
    column = Column(canvas, y=360, bottom=1620)
    x, width = column.x, column.width
    with Image.open(Path(__file__).parent/'assets/spotify-logo-white.png') as original_logo:
        logo = ImageOps.contain(original_logo.convert('RGBA'), (400, 120), Image.Resampling.LANCZOS)
    canvas.paste(logo, (x, 110), logo)

    music_identity(column, metadata.get('album'), metadata.get('artist'), metadata.get('title'))
    column.y, column.bottom = 1780, 2000
    if metadata.get('releaseDate'):
        column.block('Released · '+metadata['releaseDate'], 52, (210,205,191), 1)
    duration = timing.label(metadata.get('duration_seconds'))
    if duration:
        column.block('Track length · '+duration, 52, (210,205,191), 1)
    # The same link is clickable in the listening console.
    text, face = fit_text(draw, metadata['source_url'].removeprefix('https://'), width, 44)
    draw.text((x, 2035), text, font=face, fill=(211, 207, 195), anchor='lt')
    canvas.save(output, quality=95)


def collage_grid(count, inches):
    # Complete rows only. Each step keeps cells close to square on a 16:9 panel.
    grids = [(7, 4), (5, 3), (4, 2), (3, 2), (2, 1), (1, 1)]
    max_columns = 7 if inches >= 60 else 5 if inches >= 48 else 4
    return next((c, r) for c, r in grids if c <= max_columns and c*r <= count)


def _wall_order(count, cells):
    """Place every distinct cover before reusing the least repeated, most distant one."""
    order = list(range(count))
    for x, y, _ in cells[count:]:
        def priority(index):
            positions = [cells[i] for i, value in enumerate(order) if value == index]
            distance = min((x-u)**2 + (y-v)**2 for u, v, _ in positions)
            return -len(positions), distance
        order.append(max(range(1, count), key=priority))
    return order


def _wall_tile(cover, width, height):
    """Fill to the cell boundary while keeping the entire sleeve proportional."""
    art = ImageOps.contain(cover, (width, height), Image.Resampling.LANCZOS)
    if art.size == (width, height):
        return art
    tile = ImageOps.fit(cover, (32, 32)).filter(ImageFilter.GaussianBlur(5))
    tile = tile.resize((width, height), Image.Resampling.BILINEAR)
    tile.paste(art, ((width-art.width)//2, (height-art.height)//2))
    return tile


def featured_collage(history, root, output):
    """Keep the active cover unique and fill the large wall with distinct art first."""
    sleeves, samples = [], []
    for entry in history:
        with normalized_cover(Path(root)/entry['cover']) as cover:
            sample = cover.resize((16, 16), Image.Resampling.BOX).tobytes()
            if any(sum(abs(a-b) for a, b in zip(sample, old)) <= 3*len(sample) for old in samples):
                continue
            samples.append(sample)
            side = 1098 if not sleeves else 549
            sleeves.append(ImageOps.contain(cover, (side, side), Image.Resampling.LANCZOS))
        if len(sleeves) == 25:
            break
    if len(sleeves) < 2:
        return False

    canvas = Image.new('RGB', (3840, 2160))
    columns, rows = 7, 4
    cx, cy = columns//2, 1
    cells = [(cx, cy, 2)] + [(x, y, 1) for y in range(rows) for x in range(columns)
                             if x not in (cx, cx+1) or y not in (cy, cy+1)]
    for index, (x, y, span) in zip(_wall_order(len(sleeves), cells), cells):
        left, top = x*canvas.width//columns, y*canvas.height//rows
        right, bottom = (x+span)*canvas.width//columns, (y+span)*canvas.height//rows
        canvas.paste(_wall_tile(sleeves[index], right-left, bottom-top), (left, top))
    canvas.save(output, quality=95, subsampling=0)
    return True


def grid_collage(history, root, output, inches, *, featured=True):
    if featured and inches >= 60 and len(history) >= 25 and featured_collage(history, root, output):
        return
    canvas = Image.new('RGB', (3840, 2160))
    columns, rows = collage_grid(len(history), inches)
    for index, entry in enumerate(history[:columns * rows]):
        row, col = divmod(index, columns)
        x, y = col * canvas.width // columns, row * canvas.height // rows
        width = (col + 1) * canvas.width // columns - x
        height = (row + 1) * canvas.height // rows - y
        with normalized_cover(Path(root)/entry['cover']) as cover:
            canvas.paste(_wall_tile(cover, width, height), (x, y))
    canvas.save(output, quality=95, subsampling=0)


def collage(history, root, output, *, inches=None, featured=True):
    if inches is not None and history:
        return grid_collage(history, root, output, inches, featured=featured)
    canvas = Image.new('RGB', (3840,2160), (24,25,27))
    count = len(history)
    # Square artwork, 7 x 4 at capacity: nearly fills 16:9 without cropping.
    columns = min(7, max(1, math.ceil(math.sqrt(count * 16 / 9))))
    rows = math.ceil(count / columns)
    gap = 8
    size = min((3840 - (columns-1)*gap)//columns, (2160-(rows-1)*gap)//rows)
    y0 = (2160 - (rows*size+(rows-1)*gap))//2
    for row in range(rows):
        row_items = history[row*columns:(row+1)*columns]
        x0 = (3840 - (len(row_items)*size+(len(row_items)-1)*gap))//2
        for column, entry in enumerate(row_items):
            with normalized_cover(Path(root)/entry['cover']) as cover:
                image = ImageOps.contain(cover,(size,size),Image.Resampling.LANCZOS)
                x = x0 + column*(size+gap) + (size-image.width)//2
                y = y0 + row*(size+gap) + (size-image.height)//2
                canvas.paste(image,(x,y))
    canvas.save(output,quality=95)


def programme(column, context):
    """Keep the coverage caveat separate and ahead of compact work/date rows."""
    column.block(programme_context.LABEL, 40, (221,190,135), 1, 14)
    column.block(programme_context.caveat(context), 52, (214,210,198), 2, 18)
    for row in context['rows']:
        column.block(row['work']+' · '+row['year'], 52, lines=1, gap=10)


def classical(cover_path, details, output):
    music_card(sleeve(cover_path), details.get('display_album'), details.get('display_artist'), output, details)


def roon(cover_path, lines, output, duration_seconds=None):
    """Preserve provider display lines without inventing classical roles."""
    canvas = sleeve(cover_path)
    column = Column(canvas, y=480)
    track, artist, album = (list(lines)+['','',''])[:3]
    music_identity(column, album, artist, track)
    duration = timing.label(duration_seconds)
    if duration:
        column.y, column.bottom = 2020, 2120
        column.block('Track length · '+duration, 52, (210,205,191), 1)
    canvas.save(output, quality=95)


def track_timing(draw, details, x, y, width):
    """Static duration-proportional bars; no elapsed-time animation."""
    duration = timing.label(details.get('duration_seconds'))
    group = details.get('composition') or {}
    lengths = [timing.seconds(v) for v in group.get('durations', [])]
    index = group.get('index', -1)
    valid = (2 <= len(lengths) <= 128 and isinstance(index, int) and
             0 <= index < len(lengths) and all(lengths))
    kind = group.get('label') if group.get('label') in {'Part','Excerpt'} else 'Movement'
    heading = ('%s %d of %d' % (kind, index + 1, len(lengths))) if valid else ''
    heading = ' · '.join(filter(None, [heading, duration]))
    if not heading:
        return
    draw.text((x, y), heading, font=font(66), fill=(246,245,243), anchor='lt')
    if not valid:
        return
    gap = min(12, width / (len(lengths)*5))
    usable = width - gap * (len(lengths) - 1)
    total = sum(lengths)
    # Never call a selection of excerpts the whole work.
    summary = ('Selected excerpts' if kind == 'Excerpt' else 'Whole work') + ' · ' + timing.label(total)
    if len(lengths) <= 16 and width >= 1400:
        available = width - draw.textlength(heading, font=font(66)) - 56
        if available >= draw.textlength(summary, font=font(48)):
            draw.text((x+width, y+10), summary, font=font(48), fill=(213,214,216), anchor='rt')
    cursor = x
    for i, length in enumerate(lengths):
        end = cursor + usable * length / total
        draw.rectangle((cursor, y+94, end, y+115), fill=(237,197,125) if i == index else (113,114,117))
        if i == index and len(lengths) > 16:
            mid = (cursor+end)/2
            draw.polygon([(max(x, mid-16), y+78), (min(x+width, mid+16), y+78), (mid, y+94)],
                         fill=(237,197,125))
        cursor = end + gap
    # Fixed legend cells keep short movements readable without distorting bars.
    if len(lengths) > 16:
        draw.text((x, y+153), summary, font=font(53), fill=(213,214,216), anchor='lt')
        return
    columns = 4
    for i, length in enumerate(lengths):
        text = f'{i+1}  {timing.label(length)}'
        draw.text((x+(i%columns)*width/columns, y+142+(i//columns)*51), text,
                  font=font(50 if len(lengths) <= 12 else 43), fill=(237,197,125) if i == index else (205,201,187), anchor='lt')


def liner(cover_path, title, artist, output, details):
    music_card(sleeve(cover_path), title, artist, output, details)


def _split_repeated_work(value):
    """Collapse an exact nested work heading for display only. Never infer credits."""
    parts = [part.strip() for part in value.split(':', 3)]
    if (len(parts) == 4 and all(parts) and len(parts[0]) >= 6 and
            parts[0] == parts[2] and len(parts[1]) <= 60):
        return parts[1]+': '+parts[0], parts[3]
    return value, ''


def music_card(canvas, album, artist, output, details, *, landscape=False):
    """One hierarchy for plain and illustrated cards. Reserve timing and signal first."""
    signal = details.get('_signal')
    notes = details.get('liner_notes') or {}
    context = programme_context.extract(details)
    group = details.get('composition')
    pending = details.get('catalog_status') == 'searching'
    work = details.get('work')
    title = (album if pending else work) or details.get('display_track') or album
    movement = details.get('movement') or (details.get('display_track') if pending else '')
    if work and not movement and not pending and isinstance(title, str):
        title, movement = _split_repeated_work(title)
    composer = details.get('composer')
    credits = list(dict.fromkeys(details[k] for k in ('soloist', 'performer', 'conductor', 'orchestra')
                                 if details.get(k)))
    performers = ' · '.join(credits)
    if not performers and not details.get('_withheld') and artist != composer:
        performers = artist
    muted, white = (201, 202, 206), (250, 250, 250)
    top = 535 if landscape else 155
    if landscape and (context or (group and len(title or "") > 42)):
        top = 320
    col = Column(canvas, y=top)
    if landscape:
        col.x, col.width = 1750, 1950
    signal_card.draw(canvas, signal, font, left=col.x)
    end = 1910 if signal else 2070
    if group:
        track_timing(col.draw, details, col.x, end-350, col.width)
        end -= 385
    release = notes.get('originalReleaseDate') or notes.get('releaseDate')
    date = details.get('date_line') or dates.display_line(details, include_composition=not context)
    if not work and (notes.get('recordingDate') or release):
        date = ' · '.join(filter(None, [
            'Recorded '+notes['recordingDate'] if notes.get('recordingDate') else '',
            ('Originally released ' if notes.get('originalReleaseDate') else 'Released ')+release if release else '']))
    caption = '   ·   '.join(filter(None, (date, notes.get('label'))))
    if caption:
        foot = Column(canvas, y=end-145, bottom=end)
        foot.x, foot.width = col.x, col.width
        foot.block(caption, 54, muted, 2, 0)
        end -= 170

    # Keep the heading independent of the title length, with a quiet sky above it.
    duration = timing.label(details.get('duration_seconds'))
    width = col.width
    if duration and not group:
        face = font(62)
        col.draw.text((col.x+width, col.y), duration, font=face, anchor='rt', fill=white)
        col.width -= round(col.draw.textlength(duration, font=face)) + 60
    col.block(composer or 'NOW PLAYING', 64 if composer else 50, muted, 1, 0)
    col.width = width
    rich = bool(context or details.get('connections') or notes.get('note') or notes.get('personnel'))
    col.bottom = end - (540 if context else 0)
    if rich:
        col.y += 55
    elif landscape:
        col.y += 85 if movement else 148
    else:
        col.y += 150 if movement else 325
    compact = col.bottom-col.y < 850 or rich or (bool(movement) and len(title or "") > 42)
    col.block(title, 104 if compact else 134, white, 2 if compact else 3, 30)
    if movement and movement != title:
        col.block(movement, 76 if compact else 88, white, 2 if compact else 4, 36)
    if pending:
        col.block('Looking up work and credits…', 52, muted, 1)
    if performers:
        if work and len(credits) == 2 and not rich and col.bottom-col.y >= 260:
            for credit in credits:
                col.block(credit, 62, muted, 2, 12)
        else:
            col.block(performers, 62 if work else 84, muted if work else white, 2, 28)
    if not work and album and title and album.casefold() != title.casefold():
        col.block(album, 64, muted, 2)
    col.bottom = end
    if context:
        col.y = end-540
        programme(col, context)
    elif details.get('connections') and (not notes.get('note') or any(
            row.get('scope') in ('track', 'recording', 'composition') for row in details['connections'])):
        connection(col, details)
    else:
        col.y += 36
        if notes.get('note'):
            col.block(notes['note'], 60, muted, 4)
        elif notes.get('personnel'):
            for person in notes['personnel'][:4]:
                col.block(person['name']+' · '+person['role'], 56, muted, 1, 14)
        for field, lead in [('songwriters','Written by '), ('producer','Produced by '), ('engineer','Engineering · ')]:
            if notes.get(field):
                col.block(lead+notes[field], 54, muted, 2)
                break
    canvas.save(output, quality=95)


def _print_heading(draw, line, available, size):
    text, face = fit_text(draw, line, available, size)
    if not _CJK.search(text):
        for path in (_FONTS / 'DejaVuSerif.ttf',
                     '/System/Library/Fonts/Supplemental/Georgia.ttf',
                     '/usr/share/fonts/TTF/DejaVuSerif.ttf',
                     '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf'):
            try:
                serif = ImageFont.truetype(str(path), face.size)
            except OSError:
                continue
            if draw.textlength(text, font=serif) <= available:
                face = serif
            break
    return text, face


def _photo_caption(picture, caption, inset, size, rows=None, corner='bl'):
    """Keep the first line on a shared baseline even with optional place names."""
    lines = [part.strip() for part in caption.split('  ·  ') if part.strip()][:3]
    if not lines:
        return
    width, height = picture.size
    inset = min(inset, width // 8)
    available = width - 2 * inset
    step = size + 12
    baseline = height - 92 - ((rows or len(lines)) - 1) * step
    depth = min(height, height - baseline + size + 240)
    mask = Image.linear_gradient('L').resize((1, depth)).point(lambda n: n * .82)
    top = height - depth
    if corner.startswith('t'):
        mask = ImageOps.flip(mask)
        top = 0
        baseline = 86 + size
    picture.paste((0, 0, 0), (0, top, width, top + depth), mask.resize((width, depth)))
    draw = ImageDraw.Draw(picture)
    right = corner.endswith('r')
    for i, line in enumerate(lines):
        text, face = fit_text(draw, line, available, 58) if i else _print_heading(draw, line, available, size)
        draw.text((width-inset if right else inset, baseline+i*step), text, font=face,
                  anchor='rs' if right else 'ls', fill=(255, 250, 240),
                  stroke_width=1, stroke_fill=(30, 28, 26))


def print_boxes(ratios, contact=False, anchor=False):
    """Compare rows and columns at native aspect ratios, keeping the reading order."""
    choices = {2: [(1, 1)], 3: [(1, 2), (2, 1), (1, 1, 1)],
               4: [(1, 2, 1), (2, 2), (1, 3), (3, 1), (1, 1, 1, 1)]}
    gap = 24
    best = None
    for sizes in choices[len(ratios)]:
        for transpose in (False, True):
            w, h = (1816, 3680) if transpose else (3680, 1816)
            aspects = [1/r for r in ratios] if transpose else ratios
            # The items in a column share a width. Solve once for the common height.
            factors = []
            start = 0
            for n in sizes:
                factors.append(1 / sum(1/r for r in aspects[start:start+n]))
                start += n
            gutters = sum(f*(n-1)*gap for f, n in zip(factors, sizes))
            height = min(h, (w-gap*(len(sizes)-1)+gutters)/sum(factors))
            widths = [(height-gap*(n-1))*f for n, f in zip(sizes, factors)]
            if min(widths) < 1:
                continue
            x = (w-sum(widths)-gap*(len(sizes)-1))/2
            boxes = []
            for n, width in zip(sizes, widths):
                y = (h-height)/2
                for _ in range(n):
                    tile = width/aspects[len(boxes)]
                    rect = (y, x, tile, width) if transpose else (x, y, width, tile)
                    boxes.append(tuple(round(v) for v in rect))
                    y += tile + gap
                x += width + gap
            areas = [tw*th for _, _, tw, th in boxes]
            score = sum(areas) + .25 * min(areas)
            if anchor:
                score += .45 * areas[0]
            if contact and sizes == (2, 2) and transpose:
                score *= 1.36
            if best is None or score > best[0]:
                best = score, boxes
    if best is None:
        raise ValueError('Unusable photo proportions')
    return [(x+80, y+80, max(1, w), max(1, h)) for x, y, w, h in best[1]]


def _print_dates(photos):
    days = [date.fromisoformat(p['date']) for p in photos if p.get('date')]
    if not days:
        return ''
    if len(set(days)) == 1:
        return days[0].strftime('%B ') + str(days[0].day) + days[0].strftime(', %Y')
    if len({d.year for d in days}) == 1:
        return '   ·   '.join(d.strftime('%b ') + str(d.day) for d in days) + days[0].strftime(', %Y')
    if len({(d.month, d.day) for d in days}) == 1:
        return days[0].strftime('%B ') + str(days[0].day) + '     /     ' + '   ·   '.join(str(d.year) for d in days)
    return '   ·   '.join(d.strftime('%b %Y') for d in days)


def photo_story(photos, recipe, output):
    """Render a complete cached selection. Never modify a source photograph."""
    if not 1 <= len(photos) <= 4:
        raise ValueError('Expected one to four photographs')
    ratios, colors = [], []
    for row in photos:
        with Image.open(row['path']) as image:
            w, h = image.size
            ratios.append(h/w if image.getexif().get(274) in (5, 6, 7, 8) else w/h)
            image.draft('RGB', (48, 48))
            colors.append(image.convert('RGB').resize((1, 1)).getpixel((0, 0)))
    paper = recipe.get('contact') or recipe.get('mono')
    # Blend the print colors into a low-luminance mat, keeping text contrast stable.
    mat = (239, 234, 222) if paper else tuple(round(16+.24*sum(c)/len(c)) for c in zip(*colors))
    ink = (40, 38, 35) if paper else (255, 249, 235)
    canvas = Image.new('RGB', (3840, 2160), mat)
    single = len(photos) == 1
    corner = recipe.get('corner')
    if single:
        title, _, detail = photos[0]['caption'].partition('  ·  ')
        height = 2160 if corner or not title else 1936
        boxes = [(0, 0, 3840, height)]
    else:
        title, detail = recipe.get('title', ''), _print_dates(photos)
        if recipe.get('id') == 'year':
            title = f"{title}    /    {recipe['quarter']} of 3"
        boxes = print_boxes(ratios, recipe.get('contact'), recipe.get('id') == 'day')
    for row, (x, y, w, h) in zip(photos, boxes):
        with Image.open(row['path']) as image:
            tile = ImageOps.exif_transpose(image).convert('RGB')
        tile = ImageOps.contain(tile, (w, h), Image.Resampling.LANCZOS)
        if recipe.get('mono'):
            tile = ImageOps.grayscale(tile).convert('RGB')
        if single and corner:
            _photo_caption(tile, row['caption'], 100, 90, corner=corner)
        canvas.paste(tile, (x+(w-tile.width)//2, y+(h-tile.height)//2))
    if not single or (title and not corner):
        draw = ImageDraw.Draw(canvas)
        y = 2042 if single else 2016
        detail, face = fit_text(draw, detail, 1850, 64)
        heading, serif = _print_heading(draw, title, 3580-draw.textlength(detail, font=face), 92 if single else 100)
        draw.text((80, y), heading, fill=ink, font=serif, anchor='lm')
        draw.text((3760, y), detail, fill=ink, font=face, anchor='rm')
    canvas.save(output, quality=95)


def photo(path, caption, output):
    """Anchor the caption in the lower left over a feathered gradient."""
    with Image.open(path) as original:
        picture = ImageOps.exif_transpose(original).convert('RGB')
    canvas = ImageOps.fit(picture, (3840, 2160), Image.Resampling.LANCZOS)
    if picture.height > picture.width:
        canvas = Image.new('RGB', (3840, 2160), (12, 12, 12))
        art = ImageOps.contain(picture, canvas.size, Image.Resampling.LANCZOS)
        canvas.paste(art, ((3840-art.width)//2, (2160-art.height)//2))
    _photo_caption(canvas, caption, 116, 98)
    canvas.save(output, quality=95)


def photo_panels(photos, output):
    """Two or three portraits, each with its own sourced caption."""
    if not 2 <= len(photos) <= 3:
        raise ValueError('Portrait panels require two or three photos')
    pictures = []
    for row in photos:
        with Image.open(row['path']) as image:
            pictures.append(ImageOps.exif_transpose(image).convert('RGB'))
    gap = 16
    available = 3840 - gap * (len(pictures) - 1)
    height = min(2160, int(available / sum(p.width / p.height for p in pictures)))
    widths = [round(height * p.width / p.height) for p in pictures]
    # A 3:4 pair can fill the display. Keep tall or mismatched pairs intact.
    if len(pictures) == 2 and all(
            .84 <= (p.width / p.height) / (1912 / 2160) <= 1 / .84 for p in pictures):
        widths, height = [1912, 1912], 2160
    canvas = Image.new('RGB', (3840, 2160), (12, 12, 12))
    x = (3840 - sum(widths) - gap * (len(pictures) - 1)) // 2
    y = (2160 - height) // 2
    captions = [row.get('caption', '') for row in photos]
    rows = min(3, max(len(c.split('  ·  ')) for c in captions))
    for caption, picture, width in zip(captions, pictures, widths):
        panel = ImageOps.fit(picture, (width, height), Image.Resampling.LANCZOS)
        _photo_caption(panel, caption, 90, 88, rows)
        canvas.paste(panel, (x, y))
        x += width + gap
    canvas.save(output, quality=95)


def mosaic_boxes(ratios, width=3840, height=2160, gap=6):
    """Justified edge-to-edge rows, choosing proportions that minimize cropping."""
    from functools import lru_cache
    @lru_cache(None)
    def partitions(n,k):
        if not k:return [()] if n==0 else []
        return [(a,)+tail for a in range(2,min(10,n)+1)
                if 2*(k-1)<=n-a<=10*(k-1) for tail in partitions(n-a,k-1)]
    best=None
    for nr in ([4,5] if len(ratios)>16 else [2,3] if len(ratios)>=6 else [1]):
        for sizes in partitions(len(ratios),nr):
            pos=0;natural=[]
            for size in sizes:
                natural.append((width-gap*(size-1))/sum(ratios[pos:pos+size]));pos+=size
            factor=(height-gap*(nr-1))/sum(natural)
            # Prefer little cropping and keep every row large enough to read.
            score=abs(math.log(factor))+.12*(max(natural)-min(natural))/(sum(natural)/nr)
            if best is None or score<best[0]:best=(score,sizes,natural,factor)
    if best is None:raise ValueError('Unsupported mosaic size')
    _,sizes,natural,factor=best;boxes=[];pos=0;y=0
    for index,(size,h) in enumerate(zip(sizes,natural)):
        bottom=height if index==len(sizes)-1 else y+round(h*factor)
        usable=width-gap*(size-1);total=sum(ratios[pos:pos+size]);used=0;x=0
        for j in range(size):
            used+=ratios[pos+j]
            right=width if j==size-1 else round(usable*used/total)+gap*j
            boxes.append((x,y,right,bottom));x=right+gap
        pos+=size;y=bottom+gap
    return boxes


def photo_mosaic(photos, recipe, output):
    """One full-screen collage with tight seams and a local caption overlay."""
    ratios=[]
    for row in photos:
        with Image.open(row['path']) as image:
            w,h=image.size
            if image.getexif().get(274) in (5,6,7,8):w,h=h,w
            ratios.append(w/h)
    canvas=Image.new('RGB',(3840,2160),(17,20,23))
    for row,(x,y,right,bottom) in zip(photos,mosaic_boxes(ratios)):
        with Image.open(row['path']) as source:
            picture=ImageOps.exif_transpose(source).convert('RGB')
            tile=ImageOps.fit(picture,(right-x,bottom-y),Image.Resampling.LANCZOS,centering=(.5,.42))
            canvas.paste(tile,(x,y))
    draw=ImageDraw.Draw(canvas)
    title,tf=fit_text(draw,recipe.get('title','Photographs together'),3000,76)
    explanation,ef=fit_text(draw,recipe.get('explanation',''),3000,46)
    # Feathered shading stays behind the words; no separate footer or margins.
    text_width=max(draw.textlength(title,font=tf),draw.textlength(explanation,font=ef))
    mask=Image.new('L',(384,216),0);pixels=mask.load();left=max(0,(3760-text_width-180)/10)
    for y in range(180,216):
        for x in range(int(left),384):
            pixels[x,y]=round(205*min(1,(y-180)/18)*min(1,(x-left)/18))
    shade=Image.new('RGBA',canvas.size,(0,0,0,0));shade.putalpha(mask.resize(canvas.size,Image.Resampling.BILINEAR))
    canvas=Image.alpha_composite(canvas.convert('RGBA'),shade).convert('RGB');draw=ImageDraw.Draw(canvas)
    draw.text((3760,1940),title,font=tf,fill='white',anchor='rt',stroke_width=1,stroke_fill=(25,25,25))
    draw.text((3760,2045),explanation,font=ef,fill='white',anchor='rt',stroke_width=1,stroke_fill=(25,25,25))
    canvas.save(output,quality=93)


def _timeline_label(draw, x, y, width, value):
    try:
        day = date.fromisoformat(value)
    except (ValueError, TypeError):
        return
    year = day.isoformat()[:4]
    detail = day.strftime('%b ') + str(day.day)
    face, secondary = font(68), font(50)
    offset = round(draw.textlength(year, font=face)) + 28
    if offset + draw.textlength(detail, font=secondary) <= width:
        draw.text((x+offset, y), detail, font=secondary, fill='#c1bdb4', anchor='ls')
    else:
        year, face = fit_text(draw, year, width, 68)
    if draw.textlength(year, font=face) <= width:
        draw.text((x, y), year, font=face, fill='#fffaf0', anchor='ls')


def photo_montage(photos, recipe, output, layout='gallery'):
    """Recent photographs with an explicit connection and a full-bleed mosaic."""
    if not 2<=len(photos)<=28:raise ValueError('Montage needs 2–28 photos')
    if layout=='mosaic':return photo_mosaic(photos,recipe,output)
    canvas=Image.new('RGB',(3840,2160),(17,20,23));draw=ImageDraw.Draw(canvas)
    from functools import lru_cache
    timeline = layout == 'timeline'
    gap, top, bottom, band = (20, 36, 2136, 112) if timeline else (16, 24, 1850, 48)
    count = len(photos)
    ratios = []
    for row in photos:
        with Image.open(row['path']) as image:
            w,h=image.size
            if image.getexif().get(274) in (5,6,7,8):w,h=h,w
            ratios.append(w/h)
    @lru_cache(None)
    def partitions(n,k):
        if not k:return [()] if n==0 else []
        return [(a,)+tail for a in range(2,min(10,n)+1) if 2*(k-1)<=n-a<=10*(k-1) for tail in partitions(n-a,k-1)]
    best=None
    for nr in ([4,5] if count>16 else [2,3] if count>=6 else [1]):
        for sizes in partitions(count,nr):
            pos=0;heights=[]
            for size in sizes:
                heights.append((3840-gap*(size+1))/sum(ratios[pos:pos+size]));pos+=size
            scale=min(1,(bottom-top-nr*band-gap*(nr-1))/sum(heights))
            area=sum((3840-gap*(n+1))*h*scale*scale for n,h in zip(sizes,heights))
            score=area-0.15*(max(heights)-min(heights))*scale*3840
            if best is None or score>best[0]:best=(score,sizes,heights,scale)
    if best is None:raise ValueError('Unsupported montage size')
    _,sizes,heights,scale=best;y=top+(bottom-top-sum(int(h*scale)+band for h in heights)-gap*(len(sizes)-1))//2;pos=0
    for count,height in zip(sizes,heights):
        height=max(1,int(height*scale));widths=[int(ratios[i]*height) for i in range(pos,pos+count)]
        if timeline:
            # Expand justified rows toward the edges with at most 10% vertical trim.
            growth = min(1 / .9, (3840-gap*(count+1)) / sum(widths))
            widths = [max(1, int(w * growth)) for w in widths]
        x=(3840-sum(widths)-gap*(count-1))//2
        for row,width in zip(photos[pos:pos+count],widths):
            with Image.open(row['path']) as image:
                image=ImageOps.exif_transpose(image).convert('RGB')
                tile = (ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS)
                        if timeline else image.resize((width, height), Image.Resampling.LANCZOS))
                canvas.paste(tile, (x, y))
            label=row.get('date','')
            if timeline:
                _timeline_label(draw, x, y + height + 72, width, label)
            elif label:draw.text((x+width//2,y+height+8),label,font=font(28),fill=(183,186,188),anchor='mt')
            x+=width+gap
        pos+=count;y+=height+band+gap
    if timeline:
        canvas.save(output, quality=93)
        return
    title,tf=fit_text(draw,recipe.get('title','Photographs together'),3680,76)
    explanation,ef=fit_text(draw,recipe.get('explanation',''),3680,46)
    draw.text((3760,1900),title,font=tf,fill=(247,241,226),anchor='rt')
    draw.text((3760,2010),explanation,font=ef,fill=(205,211,214),anchor='rt')
    canvas.save(output,quality=93)
