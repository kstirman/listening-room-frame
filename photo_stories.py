"""Offline selection for idle photo stories. Only small, complete cards enter ready.json."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import combinations
import json
import re

# Nine fresh selections between retrospectives. Count screens, never individual tiles.
# Each half starts with room for a three-picture sequence of single exposures.
PROGRAM = (
    'single', 'single', 'single', 'pair', 'story', 'calendar', 'single', 'pair', 'single',
    'single', 'single', 'single', 'pair', 'story', 'story', 'calendar', 'pair', 'single',
)
LONG_WALK = (
    'single', 'single', 'single', 'single', 'single', 'single', 'single', 'pair', 'story',
    'single', 'pair', 'story', 'calendar', 'single', 'pair', 'story', 'pair', 'calendar',
)
SIZES = {'single': (1,), 'pair': (2,), 'story': (3, 4), 'calendar': (2, 3, 4)}
SPLIT = 9
KINDS = {'photograph', 'panorama'}


def similar(a, b):
    try:
        return bool(a and b and len(a) == len(b) == 16 and (int(a, 16) ^ int(b, 16)).bit_count() <= 3)
    except (ValueError, TypeError):
        return False


def iso(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        return ''


def _corner(region):
    """Accept only broad, unambiguous placement hints. Everything else gets a mat."""
    words = set(re.findall('[a-z]+', str(region).lower()))
    horizontal = words & {'left', 'right'}
    vertical = words & {'upper', 'lower', 'top', 'bottom'}
    if len(horizontal) == len(vertical) == 1 and words & {
            'sky', 'wall', 'floor', 'ceiling', 'space', 'grass', 'pavement', 'water'}:
        return ('t' if words & {'upper', 'top'} else 'b') + horizontal.pop()[0]
    return ''


@dataclass(frozen=True, slots=True)
class Facts:
    motifs: frozenset = frozenset()
    roles: frozenset = frozenset()
    sports: tuple = ()
    pose: tuple = ()
    style: str = ''
    corner: str = ''
    position: str = ''
    mono: bool = False


def analyze(record):
    """Reduce an existing annotation. Never promote inferred text to a display caption."""
    visual = record.get('visual') or {}
    people = visual.get('people') or {}
    activity = visual.get('activities') or {}
    environment = visual.get('environment') or {}
    display = visual.get('display') or {}
    objects = visual.get('objects') or {}
    composition = visual.get('composition') or {}
    motifs, sports, roles = set(), [], set()
    for animal in visual.get('animals') or []:
        if str(animal.get('kind')).lower() not in ('dog', 'puppy', 'dogs'):
            continue
        motifs.add('dog')
        action = str(animal.get('action')).lower()
        if re.search(r'\b(sofas?|couch(?:es)?|sectional|loveseat|settee)\b', action):
            motifs.add('couch')
        if re.search(r'\bin (?:the )?background\b', action):
            motifs.add('cameo')
    for entry in activity.get('sports') or []:
        name = str(entry.get('name')).strip().casefold()
        participation = entry.get('participation')
        if not name or name in ('none', 'unknown', 'uncertain') or entry.get('confidence') == 'low':
            continue
        if re.search(r'\b(futsal|soccer)\b', name):
            name = 'soccer'
        elif re.search(r'\bskiing\b', name):
            name = 'skiing'
        if participation in ('active', 'stationary_with_equipment'):
            sports.append((name, participation))
            motifs.add('sport:' + name)
    gear = ' '.join(str(objects.get(k) or '') for k in ('distinctive', 'clothing_accessories')).casefold()
    scenery = ' '.join(str(environment.get(k) or '') for k in ('features', 'terrain_water', 'scene_types', 'weather')).casefold()
    for token, pattern in (('goggles', r'\bgoggles\b'), ('helmet', r'\bhelmets?\b'),
                           ('hat', r'\b(?:oversized|large|wide.brimmed) hats?\b'),
                           ('instrument', r'\b(?:piano|guitar|violin|cello|drums?)\b')):
        if re.search(pattern, gear):
            motifs.add(token)
    for token, pattern in (('snow', r'\bsnow(?:y|fall|field)?\b'), ('pool', r'\b(?:swimming pool|poolside)\b'),
                           ('beach', r'\b(?:beach|seashore|sandy shore)\b'), ('sunset', r'\bsunset\b')):
        if re.search(pattern, scenery):
            motifs.add(token)
    if 'goggles' in motifs and motifs & {'helmet', 'sport:skiing', 'snow'}:
        motifs.add('winter-gear')
    if 'establishing' in str(display.get('suggested_roles')).lower():
        roles.add('wide')
    if 'close' in str(composition.get('subject_scale')).lower():
        roles.add('detail')
    if activity.get('energy') == 'active':
        roles.add('action')
    setting = str(environment.get('setting') or '').casefold().strip(' .')
    grouping = people.get('grouping')
    count = people.get('main_count')
    pose = ()
    if (setting not in ('', 'indoor', 'outdoor', 'indoors', 'outdoors', 'mixed', 'unknown', 'unidentified')
            and grouping in ('solo', 'pair', 'small_group', 'group') and isinstance(count, int) and count > 0):
        pose = (setting, grouping, count)
    style = people.get('capture_style')
    position = str(composition.get('subject_position') or '').lower()
    mono = (style in ('posed', 'candid') and people.get('prominence') == 'primary'
            and grouping in ('solo', 'pair') and (visual.get('appearance') or {}).get('saturation') != 'vivid')
    return Facts(frozenset(motifs), frozenset(roles), tuple(sports), pose, style,
                 _corner(display.get('caption_region')), position, mono)


def sourced_place(row):
    try:
        extra = json.loads(row.get('extra') or '{}')
    except (ValueError, TypeError):
        return ''
    if isinstance(extra, dict) and extra.get('location_source') and isinstance(extra.get('location'), str):
        return ' '.join(extra['location'].split())[:160]
    return ''


def valid_card(recipe, rows, step, version):
    """A missing, reordered, expired or corrected member invalidates the entire print."""
    return (recipe.get('step') == step and recipe.get('version') == version
            and len(rows) in SIZES.get(recipe.get('layout'), ())
            and recipe.get('members') == [r['content_key'] for r in rows]
            and recipe.get('dates') == [iso(r.get('date')) for r in rows]
            and len(set(recipe['members'])) == len(rows))


def groups(queue, step, version):
    """Yield a contiguous prefix only. Never quietly turn half a pair into a single."""
    while queue:
        recipe = queue[0].get('theme') or {}
        size = len(recipe.get('members', []))
        card = queue[:size]
        if not size or not valid_card(recipe, card, step, version):
            return
        yield card
        step += 1
        queue = queue[size:]


def confirmed(state, presentation):
    """Called only after a confirmed selection. Keep pending chains across restarts."""
    if not presentation or not presentation.get('mix'):
        return
    step = state.get('photo_story_step', 0)
    if presentation['layout'] == 'mosaic':
        state['photo_story_wall'] = step
    else:
        recipe = presentation['recipe']
        state['photo_story_step'] = step + 1
        state['photo_story_next'] = recipe.get('following', [])
        state['photo_story_recent'] = (state.get('photo_story_recent', []) + recipe['members'])[-100:]


TITLES = {
    'couch': 'Who gets the couch?',
    'cameo': 'Best supporting dog',
    'winter-gear': 'Winter uniform',
    'hat': 'One size fits everyone?',
    'instrument': 'Practice makes progress',
    'goggles': 'Behind the goggles',
}


class Editor:
    """One bounded background planning pass. No downloads, model calls or TV reads."""

    def __init__(self, planner, rows, state, queued, data, capacity):
        recipes, members, self.features, self.exposure, recent, _ = data
        self.planner = planner
        self.rng = planner.rng
        self.today = planner.today()
        self.version = planner.story_version()
        self.capacity = capacity
        self.step = state.get('photo_story_step', 0)
        self.pending = state.get('photo_story_next', [])
        self.last = [r for r, _, layout in recent if layout != 'single'][:8]
        self.families = [f for _, f, layout in recent if layout != 'single'][:2]
        self.used_dates = list(state.get('photo_recent_dates', [])[-7:])
        self.facts = planner.story_facts
        self.titles = {**TITLES, **{'recipe:' + k: v['title'] for k, v in recipes.items()}}
        self.names = {'recipe:' + k: v['family'] for k, v in recipes.items()}
        self.rows = {r['content_key']: r for r in rows}
        self.dates = {k: iso(r.get('date')) for k, r in self.rows.items()}
        self.used = set(state.get('photo_story_recent', []))
        files = set(state.get('photo_recent', []))
        self.used.update(k for k, r in self.rows.items() if 'images/' + r['key'] + '.jpg' in files)
        self.hashes = [self.features[k][1] for k in state.get('photo_story_recent', [])[-28:]
                       if k in self.features and self.features[k][1]]
        for card in queued:
            self.advance(card[0]['theme'])
        self.days = defaultdict(list)
        self.anniversaries = defaultdict(list)
        self.places = defaultdict(list)
        self.poses = defaultdict(lambda: defaultdict(list))
        self.sports = defaultdict(lambda: defaultdict(list))
        self.motifs = defaultdict(list)
        self.links = defaultdict(set)
        self.months = defaultdict(lambda: defaultdict(list))
        for k, row in self.rows.items():
            day = self.dates[k]
            if k in self.used or not day or day > self.today.isoformat():
                continue
            self.days[day].append(k)
            self.months[day[:4]][day[5:7]].append(k)
            self.anniversaries[day[5:]].append(k)
            place = sourced_place(row)
            if place:
                self.places[place].append(k)
            facts = self.facts.get(k)
            if not facts:
                continue
            if facts.pose and facts.style in ('posed', 'candid'):
                self.poses[day, facts.pose][facts.style].append(k)
            for sport, participation in facts.sports:
                self.sports[day, sport][participation].append(k)
            self.links[k].update(facts.motifs)
        for ident, keys in members.items():
            for k in keys:
                if k in self.rows and k not in self.used and self.dates[k] and self.dates[k] <= self.today.isoformat():
                    self.links[k].add('recipe:' + ident)
        for k, links in self.links.items():
            for token in sorted(links):
                self.motifs[token].append(k)

    def advance(self, recipe):
        self.step += 1
        self.pending = recipe.get('following', [])
        self.used.update(recipe['members'])
        for k in recipe['members']:
            self.hashes.append(self.features.get(k, ('', ''))[1])
        self.used_dates = (self.used_dates + recipe['dates'])[-7:]
        if recipe['layout'] != 'single':
            self.last = [recipe['id'], *self.last[:7]]
            self.families = [recipe['family'], *self.families[:1]]

    def distinct(self, keys):
        if len(set(keys)) != len(keys) or self.used.intersection(keys):
            return False
        hashes = self.hashes.copy()
        for k in keys:
            h = self.features.get(k, ('', ''))[1]
            if h and any(similar(h, other) for other in hashes):
                return False
            hashes.append(h)
        return True

    def pick(self, keys, avoid=(), prefer=()):
        candidates = [k for k in keys if k not in avoid and k not in self.used]
        if not candidates:
            return None
        # Sample first so a large burst can't force an unbounded cross product.
        sample = self.rng.sample(candidates, min(12, len(candidates)))
        return min(sample, key=lambda k: (not bool(self.links.get(k, set()) & set(prefer)),
                                          self.exposure.get(k, (0, 0)), self.dates[k] in self.used_dates))

    def card(self, layout, ident, title, keys, family=None, **extra):
        facts = self.facts.get(keys[0], Facts())
        return dict(layout=layout, id=ident, family=family or ident, title=title,
                    members=keys, dates=[self.dates[k] for k in keys], step=self.step,
                    version=self.version, corner=facts.corner, **extra)

    def singles(self, keys, ident):
        return [self.card('single', ident, '', [k]) for k in keys]

    def handoff(self, length=3):
        # Each edge has a visible connection, but the motif changes at the middle.
        best = []
        bridges = [k for k, links in self.links.items() if len(links) > 1 and k not in self.used]
        for mid in self.rng.sample(bridges, min(60, len(bridges))):
            links = sorted(self.links[mid])
            self.rng.shuffle(links)
            for a, b in combinations(links[:5], 2):
                ends = []
                for token, other in ((a, b), (b, a)):
                    pool = [k for k in self.motifs[token] if other not in self.links[k]
                            and self.dates[k] != self.dates[mid]]
                    ends.append(self.pick(pool))
                if all(ends) and self.distinct([*ends, mid]) and self.dates[ends[0]] != self.dates[ends[1]]:
                    keys = [ends[0], mid, ends[1]]
                    seen = set(links) | self.links[ends[0]]
                    while len(keys) < length:
                        extensions = []
                        for token in sorted(self.links[keys[-1]] - seen):
                            for k in self.motifs[token]:
                                if (k not in self.used and k not in keys and not self.links[k] & seen
                                        and self.dates[k] not in {self.dates[item] for item in keys}):
                                    extensions.append(k)
                        if not extensions:
                            break
                        onward = [k for k in extensions if self.links[k] - self.links[keys[-1]]]
                        choice = self.pick(onward or extensions)
                        if not self.distinct(keys + [choice]):
                            break
                        seen.update(self.links[keys[-1]])
                        keys.append(choice)
                    if len(keys) == length:
                        return self.singles(keys, 'handoff')
                    if len(keys) > len(best):
                        best = keys
        if best:
            return self.singles(best, 'handoff')

    def day_trip(self):
        pools = [group for group in self.days.values() if len(group) >= 3]
        self.rng.shuffle(pools)
        for pool in pools:
            selected = []
            for role in ('wide', 'action', 'detail'):
                choice = self.pick([k for k in pool if role in self.facts.get(k, Facts()).roles], selected)
                if not choice:
                    break
                selected.append(choice)
            if len(selected) == 3 and self.distinct(selected):
                return selected

    def year(self):
        years = [year for year, months in self.months.items() if len(months) == 12]
        self.rng.shuffle(years)
        for year in years:
            keys = [self.pick(self.months[year][f'{month:02}']) for month in range(1, 13)]
            if all(keys) and self.distinct(keys):
                return [self.card(layout, 'year', year, keys[start:start+4], 'calendar',
                                  quarter=start // 4 + 1, contact=True)
                        for start, layout in zip((0, 4, 8), ('story', 'story', 'calendar'))]

    def everyday(self):
        days = [d for d, keys in self.days.items() if any(k not in self.used for k in keys)]
        days = [d for d in days if d not in self.used_dates] or days
        if days:
            if self.rng.random() < 1/3:
                exact = [d for d in days if d[5:] == self.today.isoformat()[5:] and int(d[:4]) < self.today.year]
                days = exact or [d for d in days if d[5:7] == self.today.isoformat()[5:7]] or days
            elif self.step % 6:
                recent = self.rng.random() < .6
                days = [d for d in days if (int(d[:4]) >= self.today.year - 5) == recent] or days
            sample = self.rng.sample(days, min(len(days), 12))
            pool = [self.pick(self.days[d]) for d in sample]
        else:
            pool = []
        remaining = [k for k in self.rows if k not in self.used]
        if not pool:
            pool = self.rng.sample(remaining, min(32, len(remaining)))
        elif any(not self.dates[k] for k in remaining) and self.rng.randrange(len(days)+1) == 0:
            pool = [k for k in remaining if not self.dates[k]][:12]
        eligible = [k for k in pool if k and self.distinct([k])]
        if not eligible:
            eligible = [k for k in self.rng.sample(remaining, min(64, len(remaining))) if self.distinct([k])]
        if eligible:
            key = self.pick(eligible[:12])
            return self.singles([key], 'rediscovery' if self.step % 6 == 0 else 'single')

    def calendar(self):
        target = self.today.isoformat()[5:]
        options = []
        for day, keys in self.days.items():
            year = int(day[:4])
            later = [self.days.get(str(year + n) + day[4:]) for n in (10, 20)]
            if later[0]:
                options.append(('decade', [keys, later[0]] + ([later[1]] if later[1] and self.capacity >= 3 else [])))
        for suffix, keys in self.anniversaries.items():
            by_year = defaultdict(list)
            for k in keys:
                if self.dates[k] < self.today.isoformat():
                    by_year[self.dates[k][:4]].append(k)
            if len(by_year) >= 2:
                selected = sorted(self.rng.sample(list(by_year), min(len(by_year), self.capacity, 4)))
                options.append(('today' if suffix == target else 'anniversary', [by_year[y] for y in selected]))
        for place, keys in self.places.items():
            years = defaultdict(list)
            for k in keys:
                years[self.dates[k][:4]].append(k)
            if len(years) >= 2:
                selected = sorted(self.rng.sample(list(years), min(len(years), self.capacity, 3)))
                options.append(('return', [years[y] for y in selected]))
        self.rng.shuffle(options)
        preferred = self.rng.choice(['decade', 'decade', 'today', 'return', 'anniversary'])
        options.sort(key=lambda item: (item[0] in self.last[:2], item[0] != preferred))
        for ident, pools in options[:80]:
            keys = []
            for pool in pools:
                k = self.pick(pool, prefer=self.links.get(keys[0], ()) if keys else ())
                if not k:
                    break
                keys.append(k)
            if len(keys) != len(pools) or not self.distinct(keys):
                continue
            title = {'decade': 'Ten years at a time' if len(keys) == 3 else 'Ten years to the day',
                     'today': 'On this day', 'anniversary': 'Across the years',
                     'return': sourced_place(self.rows[keys[0]]) if ident == 'return' else ''}[ident]
            return [self.card('calendar', ident, title, keys, 'calendar')]
        # Sparse calendars still support same-month comparisons across years.
        for month in [self.today.strftime('%m'), *sorted({d[5:7] for d in self.days})]:
            keys = [self.pick(m[month]) for m in self.months.values() if month in m]
            keys = sorted(filter(None, keys), key=self.dates.get)
            if len(keys) > 1:
                selected = [keys[0], keys[-1]]
                if self.distinct(selected):
                    title = date.fromisoformat(self.dates[keys[0]]).strftime('%B through the years')
                    return [self.card('calendar', 'month', title, selected, 'calendar')]

    def matched_pair(self, ident):
        if ident == 'outtake':
            groups = self.poses
            roles = ('posed', 'candid')
        else:
            groups = self.sports
            roles = ('active', 'stationary_with_equipment')
        choices = [group for group in groups.values() if all(group.get(r) for r in roles)]
        self.rng.shuffle(choices)
        for group in choices[:40]:
            first = self.pick(group[roles[0]])
            if first:
                second = self.pick(group[roles[1]], [first], self.links.get(first, ()))
                if second and self.distinct([first, second]):
                    title = 'One for the camera' if ident == 'outtake' else 'In motion, at rest'
                    return self.card('pair', ident, title, [first, second])

    def contrast(self):
        """A quartet of two pairs from the same month, with two different rituals."""
        for left, right in [('couch', 'winter-gear'), ('recipe:story-cooks', 'recipe:story-icecream'),
                            ('recipe:story-art', 'recipe:story-costume')]:
            for month in self.rng.sample(range(1, 13), 12):
                keys = []
                for token in (left, right):
                    pool = [k for k in self.motifs.get(token, []) if self.dates[k][5:7] == f'{month:02}']
                    first = self.pick(pool)
                    if not first:
                        break
                    second = self.pick([k for k in pool if self.dates[k][:4] != self.dates[first][:4]])
                    if not second:
                        break
                    keys.extend(sorted([first, second], key=self.dates.get))
                if len(keys) == 4 and self.distinct(keys):
                    title = date(2000, month, 1).strftime('Two ways to spend %B')
                    return self.card('story', 'contrast', title, keys, 'ritual')

    def ritual(self, token, size):
        # Prefer different years and a shared framing cue within the specific activity.
        pool = [k for k in self.motifs.get(token, []) if k not in self.used]
        years = defaultdict(list)
        for k in pool:
            years[self.dates[k][:4]].append(k)
        if len(years) < size:
            return
        selected = sorted(self.rng.sample(list(years), size))
        keys = []
        for year in selected:
            candidates = years[year]
            if keys:
                position = self.facts[keys[0]].position
                matches = [k for k in candidates if position and self.facts[k].position == position]
                candidates = matches or candidates
            keys.append(self.pick(candidates))
        if self.distinct(keys):
            return self.card('pair' if size == 2 else 'story', token, self.titles[token], keys,
                             self.names.get(token, token), contact=size == 4 and self.rng.random() < .45)

    def collection(self, layout):
        pair = layout == 'pair'
        size = 2 if pair else self.rng.choice([3, min(4, self.capacity)])
        specials = ['outtake', 'sidelines'] if pair else ['day', 'contrast']
        tokens = list(self.titles)
        self.rng.shuffle(tokens)
        self.rng.shuffle(specials)
        tokens = specials + tokens if self.rng.random() < .55 else tokens + specials
        tokens.sort(key=lambda t: (t in self.last, self.names.get(t, t) in self.families))
        candidates = []
        for token in tokens:
            if token in ('outtake', 'sidelines'):
                card = self.matched_pair(token)
            elif token == 'day':
                keys = self.day_trip()
                card = self.card('story', 'day', 'A day in three pictures', keys) if keys else None
            elif token == 'contrast':
                card = self.contrast() if self.capacity >= 4 else None
            else:
                card = self.ritual(token, size)
                if not card and size == 4:
                    card = self.ritual(token, 3)
            if card:
                candidates.append(card)
                if len(candidates) >= 4:
                    break
        if candidates:
            # Consult only the few finalist pairs, never the full co-display ledger.
            with self.planner.connect() as db:
                def repeats(card):
                    total = 0
                    for a, b in combinations(card['members'], 2):
                        row = db.execute('SELECT count FROM pairs WHERE a=? AND b=?', sorted((a, b))).fetchone()
                        total += row[0] if row else 0
                    return total
                return [min(candidates, key=repeats)]

    def next_card(self):
        pos = self.step % len(PROGRAM)
        program = LONG_WALK if self.step // len(PROGRAM) % 4 == 2 else PROGRAM
        layout = program[pos]
        if self.pending:
            pending = self.pending[0]
            rows = [self.rows[k] for k in pending['members'] if k in self.rows]
            if (pending['layout'] == layout and len(rows) <= self.capacity
                    and valid_card(pending, rows, self.step, self.version)
                    and self.distinct(pending['members'])):
                return dict(pending, following=self.pending[1:])
        cards = None
        if pos == 0:
            cards = self.handoff(7 if program is LONG_WALK else 3)
        elif pos == SPLIT and program is PROGRAM:
            keys = self.day_trip()
            cards = self.singles(keys, 'day') if keys else self.handoff()
        elif pos == 13 and self.step // len(PROGRAM) % 4 == 1 and self.capacity >= 4:
            cards = self.year()
        if not cards and layout == 'calendar' and self.capacity >= 2:
            cards = self.calendar()
        if not cards and layout in ('pair', 'story') and self.capacity >= min(SIZES[layout]):
            cards = self.collection(layout)
        cards = cards or self.everyday()
        if not cards:
            return None
        for i, card in enumerate(cards):
            card['step'] = self.step + i
            card['mono'] = (card['id'] in ('outtake', 'single', 'rediscovery')
                            and all(self.facts.get(k, Facts()).mono for k in card['members'])
                            and self.rng.random() < .28)
        return dict(cards[0], following=cards[1:])
