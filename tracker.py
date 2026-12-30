"""Silksong pickup tracker. Reads the Xbox-app save (never writes it) and serves http://127.0.0.1:8765"""
import base64, heapq, json, math, os, struct, sys, threading, time, uuid, zlib
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import live

HERE = Path(__file__).parent
WGS = Path(os.environ['LOCALAPPDATA']) / 'Packages/TeamCherry.HollowKnightSilksong_y4jvztpgccj42/SystemAppData/wgs'
KEY = b'UKu52ePUBwetZ9wNX88o54dnfKRu0T1l'
DATA = json.loads((HERE / 'data.json').read_text(encoding='utf-8'))
GATES = json.loads((HERE / 'gates.json').read_text(encoding='utf-8'))
CLIMBS = json.loads((HERE / 'climbs.json').read_text(encoding='utf-8'))

def show_all():
    """settings.json is personal: {"show_all": true} turns the spoiler filter off. Leave it out when sharing."""
    try:
        return json.loads((HERE / 'settings.json').read_text(encoding='utf-8-sig')).get('show_all') is True
    except FileNotFoundError:
        return False


ABILITIES = {'W': ('hasWalljump', 'Cling Grip'), 'D': ('hasDash', 'Swift Step'), 'B': ('hasBrolly', "Drifter's Cloak"),
             'H': ('hasHarpoonDash', 'Clawline'), 'J': ('hasDoubleJump', 'Faydown Cloak'), 'N': ('hasNeedolin', 'Needolin'),
             'S': ('hasSuperJump', 'Silk Soar'), '3': ('blackThreadWorld', 'Act 3'),
             'A': ('ArchitectLeft', "the Architect's departure"), 'C': ('MottledChildNewTool', 'the Curveclaw trade-in'),
             'P': ('IsPinGallerySetup', 'the pin challenge, which opens once you beat Widow')}


def missing(pd, needs):
    """What the player lacks, as [] or one phrase. 'HW' needs both; 'W/J' needs either; 'S/DHJ' needs S, or all of D, H and J."""
    lacks = [[ABILITIES[c][1] for c in way if not pd.get(ABILITIES[c][0])] for way in needs.split('/')]
    least = [way for i, way in enumerate(lacks) if way not in lacks[:i] and not any(set(o) < set(way) for o in lacks)]
    return [] if not all(lacks) else [' or '.join(' + '.join(way) for way in least)]


def wants(pd, u):
    """What an unlock waits for beyond abilities, from its 'wants' list in data.json: hand-ins for a wish, fleas, crest slots and so on."""
    held = {c['Name']: c['Data'].get('Amount', 0) for c in pd['Collectables']['savedData']}
    quests = {q['Name']: q['Data'] for q in pd.get('QuestCompletionData', {}).get('savedData', [])}
    crests = {c['Name']: c['Data'] for c in pd['ToolEquips']['savedData']}
    fleas = [k for k in pd if k.startswith('SavedFlea_')] + ['CaravanLechSaved', 'MetTroupeHunterWild', 'tamedGiantFlea']

    def short(have, count, name):
        return [] if have >= count else [f'{count} {name} (you have {have})']

    out = []
    for kind, *a in u.get('wants', ()):
        if kind == 'flag':  # field, phrase
            out += [] if pd.get(a[0]) else [a[1]]
        elif kind == 'is':  # field, value, phrase
            out += [] if pd.get(a[0]) == a[1] else [a[2]]
        elif kind == 'item':  # item, count, name
            out += short(held.get(a[0], 0), a[1], a[2])
        elif kind == 'had':  # item, name; it may have been used since
            out += [] if a[0] in held else [a[1]]
        elif kind == 'wish':  # quest, title, [[item, count, name], ...]
            if not quests.get(a[0], {}).get('IsCompleted'):
                lacks = [x for item, count, name in a[2] for x in short(held.get(item, 0), count, name)]
                out += [f'{", ".join(lacks)} for the wish "{a[1]}"'] if lacks else []
        elif kind == 'fleas':  # count, or 0 for all of them
            out += short(sum(bool(pd.get(k)) for k in fleas), a[0] or len(fleas), 'rescued fleas')
        elif kind == 'journal':  # count
            out += short(sum(e['Record']['Kills'] > 0 for e in pd['EnemyJournalKillData']['list']), a[0], "kinds of enemy in the Hunter's Journal")
        elif kind == 'slots':  # count. The Hunter crest stops counting once Eva upgrades it, which she does first
            saved = {c: crests[c].get('Slots') or [] for c in DATA['crestSlots'] if crests.get(c, {}).get('IsUnlocked')}  # the game may leave Slots out
            open_slots = sum(not locked or i < len(saved[c]) and saved[c][i]['IsUnlocked'] for c in saved for i, locked in enumerate(DATA['crestSlots'][c]))
            out += short(open_slots, a[0], 'open tool slots on crests other than Hunter')
        elif kind == 'berries':  # three for the wish, then three trades
            eye = any(x['Name'] == 'Mosscreep Tool 1' and x['Data']['IsUnlocked'] for x in pd['Tools']['savedData'])
            out += short(held.get('Mossberry', 0), 3 - pd.get('druidMossBerriesSold', 0) + (0 if eye else 3), 'Mossberries')
        elif kind == 'needle':
            level = pd['nailUpgrades']
            out += ([] if pd.get('spinnerDefeated') else ['Bellhart saved from Widow']) if level == 0 else short(held.get('Pale_Oil', 0), 1, 'Pale Oil')
    return out


def uid(*parts):
    """A short, stable ID such as SK-7F3QA, made from what identifies the item in the game."""
    n = zlib.crc32('|'.join(map(str, parts)).encode())
    return 'SK-' + ''.join('0123456789ABCDEFGHJKMNPQRSTVWXYZ'[n >> 5 * i & 31] for i in range(5))


REASONS = {'absent', 'ability', 'route', 'have', 'later', 'none'}
REMOVED = HERE / 'removed.json'  # {slot: {item ID: reason}}, the items taken out of Nearest by hand
REMOVED_LOCK = threading.RLock()  # held for reads too: Windows cannot replace a file that is open


def removed():
    with REMOVED_LOCK:
        try:
            return json.loads(REMOVED.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {}


def set_removed(slot, changes):
    with REMOVED_LOCK:
        all_slots = removed()
        mine = all_slots.setdefault(str(slot), {})
        for item, why in changes.items():
            if why is None:
                mine.pop(item, None)
            else:
                mine[item] = why
        part = REMOVED.with_suffix('.tmp')
        part.write_text(json.dumps(all_slots, indent=1), encoding='utf-8')
        part.replace(REMOVED)


DOORS = {(d[0].lower(), d[1]): d for d in DATA['doors']}
ROOM_CASE = {name.lower(): name for name in DATA['rooms']}


def to_map(scene, x, y):
    rx, ry, rw, rh, _ = DATA['rooms'][scene]
    w, h = DATA['size'][scene]
    return [rx + (x / w - .5) * rw, ry + (y / h - .5) * rh]


def to_room(scene, x, y):
    rx, ry, rw, rh, _ = DATA['rooms'][scene]
    w, h = DATA['size'][scene]
    return ((x - rx) / rw + .5) * w, ((y - ry) / rh + .5) * h


def map_pins(pd, bools, visited, everything):
    """The game's own map pins: 'locked' until their unlock condition holds, dropped once the thing itself is gone."""
    def met(need):
        if need[0] == 'bool':
            return bool(bools.get((need[1], need[2]))) == bool(need[3])
        if need[1] == 'UnlockedAnyTube':
            value = any(v is True for k, v in pd.items() if k.startswith('Unlocked') and k.endswith('Tube'))
        else:
            value = pd.get(need[1], False)
        return bool(value) == bool(need[2])

    out = []
    for p in DATA['pins']:
        if not everything and p['room'].lower() not in visited:
            continue
        if p['caravan'] is not None and p['caravan'] != pd.get('CaravanTroupeLocation'):
            continue
        unmet = [n for n in p['needs'] if not met(n)]
        if any(not n[-1] for n in unmet):
            continue
        out.append({'uid': uid('pin', p['kind'], p['room'], p['x'], p['y']), 'kind': p['kind'], 'room': (start_in(p['room']) or ('',))[0], 'at': p['room'], 'x': p['x'], 'y': p['y'], 'locked': bool(unmet)})
    return out


def unlocks(pd, tools, visited, everything):
    """Abilities, crests, tools and upgrades. The save counts some upgrades without saying where each came from: those are 'unknown' when only some are found."""
    crests = {c['Name'] for c in pd['ToolEquips']['savedData'] if c['Data']['IsUnlocked']}
    items = DATA['unlocks']

    def has(key):
        kind, *keys = key
        if kind == 'flag':
            return bool(pd.get(keys[0]))
        if kind == 'needle':
            return pd['nailUpgrades'] >= 4
        if kind == 'slots':
            return bool(pd.get('UnlockedExtraBlueSlot')) + bool(pd.get('UnlockedExtraYellowSlot')) >= keys[0]
        if kind == 'rest':
            alike = [u['key'] for u in items if u['label'] == ('Crafting Kit Upgrade' if keys[0] == 'ToolKitUpgrades' else 'Tool Pouch Upgrade')]
            spare = pd.get(keys[0], 0) - sum(has(k) for k in alike if k[0] == 'flag')
            return False if spare <= 0 else True if spare >= sum(k[0] == 'rest' for k in alike) else None
        return any(k in (crests if kind == 'crest' else tools) for k in keys)

    out = []
    for u in items:
        if u.get('shop'):
            continue  # listed in the shop's stock
        got, seen = has(u['key']), bool(u['scene']) and u['scene'].lower() in visited
        if not (everything or got or seen):
            continue
        if not got and (u.get('only') and not pd.get(u['only']) or u.get('until') and pd.get(u['until'])):
            continue  # not in this world
        label = f"{u['label']} ({pd['nailUpgrades']} of 4)" if u['key'][0] == 'needle' else u['label']
        out.append({k: u[k] for k in ('scene', 'zone', 'marker', 'x', 'y', 'group', 'needs')} |
                   {'wants': [] if got else wants(pd, u), 'uid': uid('unlock', u['label'], u['scene'], *u['key']), 'label': label, 'status': 'unknown' if got is None else 'taken' if got else 'left' if seen else 'new'})
    return out


CONDITIONS = {'blackThreadWorld': 'Act 3 begins', 'defeatedBellBeast': 'you beat the Bell Beast', 'spinnerDefeated': 'you beat Widow', 'visitedBellhartSaved': 'you visit Bellhart after saving it',
              'visitedDeepDocks': 'you visit the Deep Docks', 'visitedCrawl': 'you visit Wormways', 'visitedGreymoor': 'you visit Greymoor', 'visitedBellhart': 'you visit Bellhart', 'visitedCitadel': 'you reach the Citadel',
              'hasBrolly': "you have Drifter's Cloak", 'hasHarpoonDash': 'you have Clawline', 'mapperSellingTubePins': 'Shakra offers them', 'ForgeDaughterMentionedWebShot': 'you bring her the Ruined Tool',
              'ArchitectMentionedWebShot': 'you bring them the Ruined Tool', 'BelltownHouseVisited': 'you have a house in Bellhart', 'IsAnyRelicsDeposited': 'you hand in a relic', 'BelltownFurnishingSpaAvailable': 'the spa is on offer',
              'BelltownFurnishingDesk': 'you own the Desk', 'LibrarianCollectionComplete': 'you complete the relic collection', 'HasMelodyLibrarian': "you learn the librarian's melody"}
WISHES = {'Save Courier Short': 'My Missing Courier', 'Save City Merchant Bridge': 'The Lost Merchant', 'Courier Delivery Pilgrims Rest': "Pilgrim's Rest Supplies"}
STALLS = {'BoneForest': 'the Marrow', 'Docks': 'the Deep Docks', 'Wilds': 'the Far Fields', 'Crawl': 'Wormways', 'HuntersNest': "Hunter's March", 'JudgeSteps': 'the Blasted Steps', 'Dustpens': "Sinner's Road",
          'Peak': 'Mount Fay', 'Shadow': 'Bilewater', 'CoralCaverns': 'the Sands of Karak'}


def shops(pd, visited, everything):
    """Each shopkeeper with what they sell: 'sale', 'bought', 'always' (restocks) or 'later', with what it waits for."""
    tools = {t['Name'] for t in pd['Tools']['savedData'] if t['Data']['IsUnlocked']}
    relics = {t['Name']: t['Data'] for t in pd['Relics']['savedData']}
    quests = {q['Name']: q['Data'] for q in pd.get('QuestCompletionData', {}).get('savedData', [])}

    def flag(name):
        if name == 'IsAnyRelicsDeposited':
            return any(r.get('IsDeposited') for r in relics.values())
        return bool(pd.get('BelltownHouseUnlocked' if name == 'BelltownHouseVisited' else name))

    def owned(got):
        kind, *names = got
        return any(n in tools for n in names) if kind == 'tool' else bool(relics.get(names[0], {}).get('IsCollected')) if kind == 'relic' else bool(pd.get(names[0]))

    def waits_for(item):
        waits = [f'you complete the wish "{WISHES.get(name, name)}"' for name, want, field in item['quests'] if bool(quests.get(name, {}).get(field)) != bool(want)]
        unmet = [[(name, want) for name, want in group if flag(name) != bool(want)] for group in item['when']]
        if unmet and all(unmet):
            waits.append(' or '.join(' and '.join(CONDITIONS.get(n) or (f"you meet Shakra in {STALLS.get(n[10:], n[10:])}" if n.startswith('SeenMapper') else n) for n, _ in group) for group in unmet))
        if item['tools'] and len(tools) < item['tools']:
            waits.append(f"you own {item['tools']} tools (you have {len(tools)})")
        return ' and '.join(waits)

    out = []
    for s in DATA['shops']:
        scene, x, y, note = s['scene'], s['x'], s['y'], ''
        if s['key'] == 'shakra':
            known = pd.get('metMapper')
            stall = next((z for z in s['stalls'] if pd.get('SeenMapper' + z[0]) and not pd.get('MapperLeft' + z[0])), None)
            if stall:
                _, scene, x, y = stall
            note = 'She moves around; this is her likeliest spot' if stall else 'She moves around'
        else:
            known = (s['pin'] or scene).lower() in visited or scene.lower() in visited
        if not everything and not known:
            continue
        gone = bool(s['gone'] and pd.get(s['gone']))
        stock, hidden = [], 0
        for item in s['stock']:
            waits = '' if item['got'] and owned(item['got']) else waits_for(item)
            status = 'bought' if item['got'] and owned(item['got']) else 'later' if waits else 'sale' if item['got'] else 'always'
            if status == 'later' and not everything:
                hidden += 1
            else:
                stock.append({'name': item['name'], 'cost': item['cost'], 'also': item['also'], 'status': status, 'waits': waits})
        out.append({'uid': uid('shop', s['key']), 'name': s['name'], 'scene': scene, 'pin': s['pin'], 'zone': DATA['rooms'][scene][4] if scene else None, 'x': x, 'y': y,
                    'note': 'Has left' if gone else note, 'gone': gone, 'stock': stock, 'hidden': hidden})
    return out


BLOCKED = 1_000_000  # cost of a gate you cannot open; routes use one only when nothing else connects
UNSURE = 10_000  # cost where the way through is in doubt; more than any walk, so a sure route always comes first

DOUBTS = 'no clear way', 'a one-way wall', 'a gate whose state', 'a closed gate; its lever is elsewhere'


CLIMBERS = 'WJH'  # bit order of the ability sets in climbs.json


def climb_needs(reach):
    """The fewest abilities that make a climb possible, in `needs` form. Bit m of reach is set if the ability set m gets there."""
    ways = [m for m in range(8) if reach >> m & 1]
    least = [m for m in ways if not any(o != m and o & m == o for o in ways)]
    return '/'.join(''.join(c for i, c in enumerate(CLIMBERS) if m >> i & 1) for m in least)


def twins():
    """(room, gate id) -> the next room, where both rooms record the same gate. The game marks it open only in the room you opened it from."""
    rooms = {}
    for room, v in GATES.items():
        for g in v['b']:
            if g['id']:
                rooms.setdefault(g['id'], set()).add(room)
    joined = {(d[0], d[2]) for d in DATA['doors']}
    return {(a, key): b for key, two in rooms.items() if len(two) == 2 for a in two for b in two if (a, b) in joined}


TWINS = twins()


class Passages:
    """Which parts of a room connect right now. gates.json splits each room into walled-off areas and lists the gates and breakable walls between them.
    climbs.json lists each room's ledges and exits, with the ability sets that get Hornet from one to another."""

    def __init__(self, pd, bools, visited):
        self.pd, self.bools, self.visited, self.links, self.known = pd, bools, visited, {}, {}
        self.able = sum(bool(pd.get(ABILITIES[c][0])) << i for i, c in enumerate(CLIMBERS))

    def ledge(self, room, spot):
        """The climbs.json index of an exit (given by name), a listed item, or the ledge below a point. None if unknown."""
        c = CLIMBS.get(room)
        if not c:
            return None
        if isinstance(spot, str):
            return c['n'] + c['d'].index(spot) if spot in c['d'] else None
        for i, p in enumerate(c['p']):
            if math.dist(p, spot) < .2:
                return c['n'] + len(c['d']) + i
        area = self.area(room, *spot, c['g'])
        return area - 1 if area else None

    def climb(self, room, a, b):
        """(extra cost, notes) for the climb from a to b, each an exit name or a point."""
        c, i = CLIMBS.get(room), self.ledge(room, a)
        j = self.ledge(room, b) if i is not None else None
        if j is None or i >= len(c['m']) or i == j:
            return 0, ()
        reach = c['k'][ord(c['m'][i][j]) - 48]
        if not reach or reach >> self.able & 1:  # when no ability set gets there, the climb data is wrong, so ignore it
            return 0, ()
        return BLOCKED, ('needs ' + missing(self.pd, climb_needs(reach))[0] + ' to climb',)

    def area(self, room, x, y, grid=None):
        grid = grid or (GATES[room]['g'] if room in GATES else None)
        if not grid:
            return 0
        for reach in range(4):
            for dy in range(-reach, reach + 1):
                for dx in range(-reach, reach + 1):
                    if max(abs(dx), abs(dy)) == reach and 0 <= int(y) + dy < len(grid):
                        row, at = grid[int(y) + dy], int(x) + dx
                        for k in range(0, len(row), 2):
                            if 0 <= at < row[k + 1]:
                                if row[k]:
                                    return row[k]
                                break
                            at -= row[k + 1]
        return 0

    def door(self, d):
        return GATES[d[0]]['d'].get(d[1], 0) if d[0] in GATES else 0

    def cost(self, room, gate):
        """(cost, note, areas you can open it from or None for any)"""
        def on(key):
            return bool(key) and bool(self.bools.get((room.lower(), key)))

        levers = gate['lev']
        twin = TWINS.get((room, gate['id']))
        if on(gate['id']) or twin and self.bools.get((twin.lower(), gate['id'])) or any(on(key) for key, _ in levers) or any(w in gate['n'] for w in ('Battle', 'Boss', 'Ambush')):
            return 0, None, None
        if gate['pd']:
            name, gone_when = gate['pd']
            return (0, None, None) if bool(self.pd.get(name)) == gone_when else (BLOCKED, 'a closed gate', None)
        if gate['t'] == 'break':
            return 40, 'break the wall', None
        if gate['t'] == 'oneway':
            return UNSURE, 'a one-way wall, which may break only from the other side', None
        if gate['t'] == 'toll':
            return 60, 'pay the toll', None
        if levers:
            beside, sides = {area for areas in gate['j'] for area in areas}, {area for _, area in levers}
            if not gate['id'] and not any(key for key, _ in levers):
                return 40, 'a gate with a lever', None  # the game keeps no record of these
            if not sides <= beside:
                return UNSURE, 'a closed gate; its lever is elsewhere in the room', None
            return 40, 'use the lever to open the gate', sides
        if gate['id']:
            return BLOCKED, 'a closed gate', None
        return (0, None, None) if room.lower() in self.visited else (UNSURE, 'a gate whose state is unknown', None)

    def links_in(self, room):
        if room not in self.links:
            out = self.links[room] = {}
            for gate in GATES[room]['b']:
                cost, note, sides = self.cost(room, gate)
                for areas in gate['j']:
                    for a in areas:
                        for b in areas:
                            if a != b:
                                shut = sides is not None and a not in sides
                                out.setdefault(a, []).append((b, BLOCKED if shut else cost, 'a closed gate; its lever is on the other side' if shut else note))
        return self.links[room]

    def cross(self, room, a, b, area_a, area_b):
        """(extra cost, notes) for going from a to b in a room, counting gates and climbs."""
        gate, climb = self.way(room, area_a, area_b), self.climb(room, a, b)
        return gate[0] + climb[0], gate[1] + climb[1]

    def way(self, room, a, b):
        """(extra cost, notes) for crossing a room from area a to area b."""
        if not a or not b or a == b:
            return 0, ()
        if (room, a) not in self.known:
            best, heap = {}, [(0, a, ())]
            while heap:
                cost, at, notes = heapq.heappop(heap)
                if at in best:
                    continue
                best[at] = cost, notes
                for to, extra, note in self.links_in(room).get(at, []):
                    if to not in best:
                        heapq.heappush(heap, (cost + extra, to, notes + (note,) if note and note not in notes else notes))
            self.known[room, a] = best
        return self.known[room, a].get(b, (UNSURE, ('no clear way through',)))


RIDE = 200  # what a ride costs in tiles, so short trips stay on foot
HOP = 'door_fastTravelExit', 'door_tubeEnter'
# Exit beside each platform -> (network, name in the game, PlayerData flag or None if it opens with the network).
# The map lacks Bone Bottom's station room, so the door that leads to it stands in.
STATIONS = {('bonetown', 'door1'): ('bell', 'Bone Bottom', None), ('bone_05', HOP[0]): ('bell', 'The Marrow', None),
            ('bellway_02', HOP[0]): ('bell', 'Deep Docks', 'UnlockedDocksStation'), ('bellway_03', HOP[0]): ('bell', 'Far Fields', 'UnlockedBoneforestEastStation'),
            ('bellway_04', HOP[0]): ('bell', 'Greymoor', 'UnlockedGreymoorStation'), ('belltown_basement', HOP[0]): ('bell', 'Bellhart', 'UnlockedBelltownStation'),
            ('shellwood_19', HOP[0]): ('bell', 'Shellwood', 'UnlockedShellwoodStation'), ('bellway_08', HOP[0]): ('bell', 'Blasted Steps', 'UnlockedCoralTowerStation'),
            ('slab_06', HOP[0]): ('bell', 'The Slab', 'UnlockedPeakStation'), ('bellway_shadow', HOP[0]): ('bell', 'Bilewater', 'UnlockedShadowStation'),
            ('bellway_aqueduct', HOP[0]): ('bell', 'Putrified Ducts', 'UnlockedAqueductStation'), ('bellway_city', HOP[0]): ('bell', 'Grand Bellway', 'UnlockedCityStation'),
            ('tube_hub', HOP[1]): ('tube', 'Terminus', None), ('song_01b', HOP[1]): ('tube', 'Choral Chambers', 'UnlockedSongTube'),
            ('under_22', HOP[1]): ('tube', 'Underworks', 'UnlockedUnderTube'), ('bellway_city', HOP[1]): ('tube', 'Grand Bellway', 'UnlockedCityBellwayTube'),
            ('hang_06b', HOP[1]): ('tube', 'High Halls', 'UnlockedHangTube'), ('song_enclave_tube', HOP[1]): ('tube', 'First Shrine', 'UnlockedEnclaveTube'),
            ('arborium_tube', HOP[1]): ('tube', 'Memorium', 'UnlockedArboriumTube')}


def stations(pd):
    """The stations you can ride between now."""
    # The Bell Beast is gone from Act 3's start, or the Bell Centipede's, until you learn the Beastling Call
    beast = pd.get('UnlockedFastTravel') and (pd.get('UnlockedFastTravelTeleport') or not (pd.get('blackThreadWorld') or pd.get('bellCentipedeAppeared')))
    tube = any(pd.get(flag) for kind, _, flag in STATIONS.values() if kind == 'tube' and flag)
    runs = {'bell': beast, 'tube': tube}
    return [node for node, (kind, _, flag) in STATIONS.items() if runs[kind] and (pd.get(flag) if flag else kind == 'bell' or not pd.get('blackThreadWorld'))]


def is_ride(a, b):
    return a in STATIONS and b in STATIONS and a[0] != b[0] and STATIONS[a][0] == STATIONS[b][0] and (DOORS[a][2].lower(), DOORS[a][3]) != b


def routes(scene, pos, shown, ways, stops=()):
    """Cheapest walk from pos to every door in shown rooms: straight lines within a room, plus the cost of gates, and rides between the stations in stops. Values are (cost, length)."""
    by_room = {}
    for (room, name), d in DOORS.items():
        if room in shown:
            by_room.setdefault(room, []).append(((room, name), d))
    dist, prev, heap = {}, {}, []

    def push(node, cost, length, came, notes=()):
        if cost < dist.get(node, (math.inf,))[0]:
            dist[node], prev[node] = (cost, length), (came, notes)
            heapq.heappush(heap, (cost, node))

    here = ways.area(scene, *pos)
    for node, d in by_room.get(scene.lower(), []):
        extra, notes = ways.cross(d[0], pos, d[1], here, ways.door(d))
        step = math.dist(pos, d[4:6])
        push(node, step + extra, step, None, notes)
    while heap:
        cost, node = heapq.heappop(heap)
        if cost > dist[node][0]:
            continue
        d, length = DOORS[node], dist[node][1]
        for other, o in by_room[node[0]]:
            extra, notes = ways.cross(d[0], d[1], o[1], ways.door(d), ways.door(o))
            step = math.dist(d[4:6], o[4:6])
            push(other, cost + step + extra, length + step, node, notes)
        far = (d[2].lower(), d[3])
        if far in DOORS and far[0] in shown:
            push(far, cost + 5, length + 5, node)
        if node in stops:
            for other in stops:
                if other[0] in shown and is_ride(node, other):
                    push(other, cost + RIDE, length, node)
    return dist, prev, by_room


def start_in(room, marker=None):
    """The room's bench (the named one if given), else its centre. Map segments such as Bone_10_left use their parent room."""
    scene = ROOM_CASE.get(room.lower())
    while scene not in DATA['size']:
        if not room or '_' not in room:
            return None
        room = room.rsplit('_', 1)[0]
        scene = ROOM_CASE.get(room.lower())
    benches = [b for b in DATA['benches'] if b[0] == scene]
    bench = next((b for b in benches if b[1] == marker), benches[0] if benches else None)
    w, h = DATA['size'][scene]
    return scene, tuple(bench[2:4]) if bench else (w / 2, h / 2), bool(bench)


PARENT = {name: (start_in(name) or (name,))[0] for name in DATA['art']}
DRAWN = set(PARENT.values())  # the map shows no picture of the other rooms, so their exits land in unrelated places


def exit_side(d):
    w, h = DATA['size'].get(d[0], (1, 1))
    x, y = d[4] / w, d[5] / h
    side = min((x, 'left'), (1 - x, 'right'), (y, 'bottom'), (1 - y, 'top'))[1]
    if side in ('left', 'right'):
        part = 'upper' if y > .66 else 'lower' if y < .33 else 'middle'
    else:
        part = 'left side' if x < .33 else 'right side' if x > .66 else 'middle'
    return f'{side} exit ({part})'


def notes_on(chain, prev, last):
    return [note for node in chain for note in prev[node][1]] + list(last)


def guide(pd, visited, shown, pickups, start, ways, stops=()):
    scene, pos, _ = start
    dist, prev, by_room = routes(scene, pos, shown, ways, stops)
    here, out = ways.area(scene, *pos), []
    for p in pickups:
        if p['status'] == 'taken' or p['scene'] not in DATA['size'] or p['x'] is None:
            continue
        spot = to_room(p['scene'], p['x'], p['y'])
        area = ways.area(p['scene'], *spot)
        best = math.inf, 0, None, ()
        if p['scene'].lower() == scene.lower():
            extra, notes = ways.cross(p['scene'], pos, spot, here, area)
            best = math.dist(pos, spot) + extra, math.dist(pos, spot), None, notes
        for node, d in by_room.get(p['scene'].lower(), []):
            if node in dist:
                extra, notes = ways.cross(p['scene'], d[1], spot, ways.door(d), area)
                step = math.dist(d[4:6], spot)
                if dist[node][0] + step + extra < best[0]:
                    best = dist[node][0] + step + extra, dist[node][1] + step, node, notes
        if best[0] == math.inf:
            continue
        chain, node = [], best[2]
        while node:
            chain.append(node)
            node = prev[node][0]
        chain.reverse()
        steps = []
        for k, node in enumerate(chain):
            steps += [f'{DOORS[node][0]}: {note}' for note in prev[node][1]]
            after = chain[k + 1] if k + 1 < len(chain) else None
            if after and is_ride(node, after):
                kind, name, _ = STATIONS[after]
                steps.append(f"{DOORS[node][0]}: {'ride the Bell Beast' if kind == 'bell' else 'take the Ventrica'} to {name}")
            elif after and after[0] != node[0]:
                steps.append(f'{DOORS[node][0]}: {exit_side(DOORS[node])} to {DOORS[after][0]}{"" if after[0] in visited else " (not visited yet)"}')
        steps += [f"{p['scene']}: {note}" for note in best[3]]
        drawn = [n for n in chain if DOORS[n][0] in DRAWN and DOORS[n][0] in DATA['size']]
        line = [to_map(scene, *pos)] + [to_map(DOORS[n][0], *DOORS[n][4:6]) for n in drawn] + [[p['x'], p['y']]]
        rides = [sum(n in drawn for n in chain[:k + 1]) for k, (a, b) in enumerate(zip(chain, chain[1:])) if is_ride(a, b)]  # line[i] to line[i + 1]
        for i in range(1, len(drawn)):  # the two sides of a doorway overlap a little on the map, so meet in the middle
            if i not in rides and drawn[i - 1][0] != drawn[i][0] and math.dist(line[i], line[i + 1]) < .4:
                line[i] = line[i + 1] = [(a + b) / 2 for a, b in zip(line[i], line[i + 1])]
        changes = sum(a[0] != b[0] for a, b in zip(chain, chain[1:])) - len(rides)
        out.append({'uid': p.get('uid'), 'label': p['label'], 'zone': p['zone'], 'scene': p['scene'], 'marker': p['marker'], 'status': p['status'],
                    'distance': round(best[1]), 'cost': best[0], 'changes': changes, 'rides': rides, 'blocked': best[0] >= BLOCKED, 'why': next((n for n in notes_on(chain, prev, best[3]) if n.startswith('needs ')), 'closed gate') if best[0] >= BLOCKED else next((n for n in notes_on(chain, prev, best[3]) if n.startswith(DOUBTS)), None) if best[0] >= UNSURE else None, 'steps': steps, 'line': line, 'at': [scene] + [DOORS[n][0] for n in drawn] + [p['scene']], 'unlock': bool(p.get('unlock')),
                    'rooms': list(dict.fromkeys([scene, *(DOORS[n][0] for n in chain), p['scene']])), 'missing': p['missing'] if 'missing' in p else missing(pd, p['needs'])})
    return sorted(out, key=lambda r: r['cost'])


def decode(raw):
    i, n, shift = 22, 0, 0
    while True:
        byte = raw[i]
        i += 1
        n |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            break
    dec = Cipher(algorithms.AES(KEY), modes.ECB()).decryptor()
    text = dec.update(base64.b64decode(raw[i:i + n])) + dec.finalize()
    return json.loads(text[:-text[-1]].decode('utf-8'))


def load_slot(slot):
    found = []
    for index in WGS.glob('*/*/container.*'):
        raw = index.read_bytes()
        for i in range(struct.unpack('<I', raw[4:8])[0]):
            entry = raw[8 + i * 160:168 + i * 160]
            if entry[:128].decode('utf-16-le').rstrip('\0') != f'user{slot}.dat':
                continue
            for guid in (entry[128:144], entry[144:160]):
                blob = index.parent / uuid.UUID(bytes_le=guid).hex.upper()
                if blob.exists():
                    found.append((blob.stat().st_mtime, blob))
    if not found:
        raise FileNotFoundError(f'No save in slot {slot}')
    mtime, blob = max(found)
    return mtime, decode(blob.read_bytes())


WALKED = {}  # slot -> rooms entered since the tracker started; the save lists them only once the game saves
SEEN = {}  # slot -> (time, rooms) of the newest records read
SEEN_LOCK = threading.RLock()


LAST_SPOT = [None, 0]


def side_rooms():
    """Rooms the map lacks -> the one mapped door that leads to them, such as Bone Bottom's station."""
    ways = {}
    for d in DATA['doors']:
        if d[2] and d[2] != '[dynamic]' and d[2].lower() not in ROOM_CASE and d[0] in DATA['size'] and d[0] in DATA['rooms']:
            ways.setdefault(d[2].lower(), []).append(d)
    return {room: doors[0] for room, doors in ways.items() if len(doors) == 1}


SIDE_ROOMS = side_rooms()


def here_now():
    """Live position with its map coordinates (None in a room the map lacks), or None. Holds the last one for 15 s to cover loading screens."""
    spot = live.position()
    if not spot:
        return LAST_SPOT[0] if time.monotonic() - LAST_SPOT[1] < 15 else None
    room = ROOM_CASE.get(spot['room'].lower())
    if room:
        WALKED.setdefault(spot['slot'], set()).add(room.lower())
    door = None if room else SIDE_ROOMS.get(spot['room'].lower())
    if door:  # stand at the door while inside
        LAST_SPOT[:] = [spot | {'at': to_map(door[0], *door[4:6]), 'room': door[0], 'x': door[4], 'y': door[5], 'inside': spot['room']}, time.monotonic()]
        return LAST_SPOT[0]
    LAST_SPOT[:] = [spot | {'at': to_map(room, spot['x'], spot['y']) if room in DATA['size'] else None, 'room': room or spot['room']}, time.monotonic()]
    return LAST_SPOT[0]


def check_rooms(slot, when, save):
    """Forgets the rooms walked in a slot if records as of `when` lack a room that earlier ones had, as in a new game."""
    rooms = {s.lower() for s in save['playerData']['scenesVisited']}
    with SEEN_LOCK:
        before, known = SEEN.get(slot, (0, set()))
        if when < before:
            return  # the save file lags behind the running game
        if not known <= rooms:
            WALKED.pop(slot, None)
        SEEN[slot] = when, rooms


def playing():
    """The running game's (slot, save), or None."""
    with SEEN_LOCK:  # so that threads check their readings in the order they took them
        now = live.progress()
        if now:
            check_rooms(now[0], time.time(), now[1])
        return now


def records(slot):
    """The running game's records if this slot is open in it, else the save file's. Returns (save time or None, save)."""
    now = playing()
    if now and now[0] == slot:
        return None, now[1]
    mtime, save = load_slot(slot)
    check_rooms(slot, mtime, save)
    return mtime, save


def shared_ids():
    """(room, id) of the records that two different items share, so the record cannot say which one was taken."""
    items = {(p['scene'].lower(), p['id'], p['item']) for p in DATA['pickups']}
    return {key for key, n in Counter(item[:2] for item in items).items() if n > 1}


SHARED = shared_ids()


def found(slot, save):
    """(visited rooms, shown rooms, room records, pickups with their status)"""
    pd = save['playerData']
    visited = {s.lower() for s in pd['scenesVisited']} | WALKED.get(slot, set())
    visited |= {name.lower() for name, others in DATA['act3']['with'].items() if visited.issuperset(o.lower() for o in others)}  # pieces the game reveals along with other rooms
    shown = set(ROOM_CASE) if show_all() else visited
    bools = {(e['SceneName'].lower(), e['ID']): e['Value'] for e in save['sceneData']['persistentBools']['serializedList']}
    hits = {(e['SceneName'].lower(), e['ID']): e['Value'] for e in save['sceneData']['persistentInts']['serializedList']}
    tools = {t['Name'] for t in pd['Tools']['savedData'] if t['Data']['IsUnlocked']}
    relics = {t['Name'] for t in pd['Relics']['savedData'] if t['Data']['IsCollected']}
    pickups = []
    for p in DATA['pickups']:
        if p['scene'].lower() not in shown or p.get('only') and not pd.get(p['only']):
            continue
        saved = bools.get((p['scene'].lower(), p['id']))
        if not saved and p.get('until') and pd.get(p['until']):
            continue  # no longer in the world
        if p['id'].startswith('SavedFlea_'):
            status = 'taken' if pd.get(p['id']) else 'left' if p['scene'].lower() in visited else 'new'
        elif 'strings' in p:
            # Most rosary strings count hits up from -1 and break at a set number; those with none count down to 0
            broken = [n <= 0 if goal is None else n >= goal for n, goal in ((hits.get((p['scene'].lower(), s), -1 if goal is not None else 1), goal) for s, goal in p['strings'].items())]
            status = 'taken' if all(broken) else 'left' if p['scene'].lower() in visited else 'new'
        elif (p['scene'].lower(), p['id']) in SHARED:
            status = 'taken' if p['item'] in tools or p['item'] in relics else 'left' if p['scene'].lower() in visited else 'new'
        elif saved is not None:
            status = 'taken' if saved else 'left'
        elif p['item'] in tools or p['item'] in relics:
            status = 'taken'
        else:
            status = 'unknown' if p['scene'].lower() in visited else 'new'
        pickups.append({k: p[k] for k in ('scene', 'label', 'zone', 'marker', 'x', 'y', 'needs')} | {'uid': uid('pickup', p['label'], p['scene'], p['id']), 'status': status, 'group': p.get('group')})
    corpse = ROOM_CASE.get((pd.get('HeroCorpseScene') or '').lower())
    if corpse in DATA['size'] and pd.get('HeroCorpseMoneyPool'):
        x, y = to_map(corpse, pd['HeroDeathScenePos']['x'], pd['HeroDeathScenePos']['y'])
        pickups.append({'uid': uid('cocoon'), 'scene': corpse, 'label': f"Your cocoon ({pd['HeroCorpseMoneyPool']} rosaries)", 'zone': DATA['rooms'][corpse][4],
                        'marker': None, 'x': x, 'y': y, 'needs': '', 'status': 'left', 'group': None})
    pickups += [u | {'unlock': True} for u in unlocks(pd, tools, visited, show_all())]
    for p in pickups:
        lacks = [] if p['status'] == 'taken' else missing(pd, p['needs']) + p.pop('wants', [])
        p['missing'] = [' and '.join(lacks)] if lacks else []
    return visited, shown, bools, pickups


def revision(slot, save):
    """Changes whenever something on the map would."""
    visited, _, bools, pickups = found(slot, save)
    pins = map_pins(save['playerData'], bools, visited, show_all())
    ways = Passages(save['playerData'], bools, visited)
    gates = [[ways.cost(room, g)[0] for g in v['b']] for room, v in GATES.items()]
    return zlib.crc32(json.dumps([shops(save['playerData'], visited, show_all()), stations(save['playerData']), ways.able, gates, sorted(visited), [[p['label'], p['status'], p['missing'], p['scene'], p['x'], p['y']] for p in pickups], [[p['at'], p['locked']] for p in pins]]).encode())


def state(slot, origin=None, target=None, been=False, ride=False):
    now = here_now()
    mtime, save = records(slot)
    pd = save['playerData']
    visited, shown, bools, pickups = found(slot, save)
    last = start_in(pd['respawnScene'], pd['respawnMarkerName'])
    tracking = not origin and bool(now) and now['slot'] == slot and bool(now['at'])
    if tracking:
        start = now['room'], (now['x'], now['y']), False
    else:
        start = start_in(origin) if origin else last
        if start and last and start[0] == last[0]:
            start = last
    ways = Passages(pd, bools, visited)
    if target:  # a listed item knows more about what it needs than the page sends
        target |= next(({'missing': p['missing']} for p in pickups if (p['scene'], p['x'], p['y']) == (target['scene'], target['x'], target['y'])), {})
    allowed = shown & visited | {start[0].lower()} if been and start else shown  # rooms a route may use
    if not pd.get('blackThreadWorld'):  # the ruins do not exist before Act 3
        allowed = allowed - {name.lower() for name in DATA['act3']['in']}
    stops = stations(pd) if ride else []
    aim = guide(pd, visited, allowed, [target], start, ways, stops) if target and start else []
    rooms = [[name, *r, name.lower() in visited] for name, r in DATA['rooms'].items() if name.lower() in shown]
    return {'slot': slot, 'saved': mtime, 'rev': revision(slot, save), 'version': int((HERE / 'data.json').stat().st_mtime), 'removed': removed().get(str(slot), {}), 'percent': pd['completionPercentage'], 'playTime': pd['playTime'],
            'here': pd['respawnScene'], 'live': tracking, 'target': aim[0] if aim else None,
            'start': [start[0], *to_map(start[0], *start[1]), start[2]] if start else None,
            'guide': guide(pd, visited, allowed, pickups, start, ways, stops) if start else [], 'rooms': rooms, 'pins': map_pins(pd, bools, visited, show_all()), 'shops': shops(pd, visited, show_all()), 'art': {r[0]: DATA['art'][r[0]] for r in rooms if r[0] in DATA['art']},
            'parent': {r[0]: PARENT[r[0]] for r in rooms if r[0] in PARENT}, 'pickups': pickups, 'act3': {'on': bool(pd.get('blackThreadWorld')), 'out': DATA['act3']['out'], 'in': DATA['act3']['in']}}


STREAMS = [0]  # open live streams
REVISION = [None]


def watch():
    failed = None
    while True:
        time.sleep(.25)
        if STREAMS[0]:
            try:
                now = playing()
                REVISION[0] = revision(*now) if now else None
                failed = None
            except Exception as e:  # this thread must outlive any one bad read, such as a half-written settings.json
                if repr(e) != failed:
                    failed = repr(e)
                    print(f'Could not check for changes, still trying: {failed}', file=sys.stderr, flush=True)


HOSTS = {'127.0.0.1:8765', 'localhost:8765'}  # names the page may be opened under; others could be a hostile site pointing its own name here


class Handler(BaseHTTPRequestHandler):
    def refused(self):
        if self.headers.get('Host', '').lower() in HOSTS:
            return False
        self.send_error(403)
        return True

    def do_GET(self):
        if self.refused():
            return
        url = urlparse(self.path)
        code, kind = 200, 'application/json'
        if url.path == '/':
            body, kind = (HERE / 'index.html').read_bytes().replace(b'<body>', b'<body data-tracker>', 1), 'text/html; charset=utf-8'  # tells the page to ask this server
        elif url.path.startswith('/art/') and unquote(url.path[5:-4]) in DATA['art']:
            body, kind = (HERE / 'art' / (unquote(url.path[5:-4]) + '.png')).read_bytes(), 'image/png'
        elif url.path.startswith('/pins/') and url.path[6:-4] in {p['kind'] for p in DATA['pins']}:
            body, kind = (HERE / 'pins' / (url.path[6:-4] + '.png')).read_bytes(), 'image/png'
        elif url.path == '/live':
            return self.stream()
        elif url.path == '/state':
            try:
                query = parse_qs(url.query)
                origin = query.get('room', [None])[0]
                target = None
                if 'to' in query:
                    to = json.loads(query['to'][0])
                    target = {'label': '', 'zone': '', 'marker': None, 'status': 'left', 'scene': to['scene'], 'x': float(to['x']), 'y': float(to['y']),
                              'needs': ''.join(c for c in to.get('needs') or '' if c in ABILITIES or c == '/')}
                body = json.dumps(state(int(query.get('slot', ['1'])[0]), origin, target, 'been' in query, 'ride' in query)).encode()
            except Exception as e:
                code, body = 500, json.dumps({'error': f'{type(e).__name__}: {e}'}).encode()
        else:
            code, body = 404, b'{}'
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'max-age=86400' if kind == 'image/png' else 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        """/removed takes {slot, changes: {item ID: reason, or null to put it back}}. Other sites cannot send this content type here."""
        if self.refused():
            return
        code = 400
        try:
            size = int(self.headers.get('Content-Length', 0))
            if self.path == '/removed' and self.headers.get('Content-Type') == 'application/json' and 0 <= size < 100_000:
                sent = json.loads(self.rfile.read(size))
                changes = sent['changes']
                if sent['slot'] in (1, 2, 3) and all(k.startswith('SK-') and len(k) == 8 and (v is None or v in REASONS) for k, v in changes.items()):
                    set_removed(sent['slot'], changes)
                    code = 200
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{}')

    def stream(self):
        """Server-sent events: the live position, checked every 30 ms and sent when it changes."""
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        sent, sent_at, due, rev = '', 0, time.perf_counter(), None
        STREAMS[0] += 1
        try:
            while True:
                text = json.dumps(here_now())
                if text != sent or time.monotonic() - sent_at > 5:
                    self.wfile.write(f'data: {text}\n\n'.encode())
                    self.wfile.flush()
                    sent, sent_at = text, time.monotonic()
                if REVISION[0] != rev:
                    rev = REVISION[0]
                    self.wfile.write(f'event: found\ndata: {json.dumps(rev)}\n\n'.encode())
                    self.wfile.flush()
                due = max(due + .03, time.perf_counter())
                time.sleep(due - time.perf_counter() if due > time.perf_counter() else 0)
        except OSError:
            pass
        finally:
            STREAMS[0] -= 1

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    if not all(any((HERE / folder).glob('*.png')) for folder in ('art', 'pins')):
        raise SystemExit('The map pictures are missing. Run extract_art.py first.')
    print('Tracker running at http://127.0.0.1:8765 (Ctrl+C stops it)', flush=True)
    threading.Thread(target=watch, daemon=True).start()
    ThreadingHTTPServer.request_queue_size = 128  # the page asks for hundreds of pictures at once
    ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
