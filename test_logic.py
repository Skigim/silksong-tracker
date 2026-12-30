"""Checks logic.js and save.js, which the page runs, against tracker.py. Needs Node.js. Run with: python -m unittest

Set CASES to try more random saves than the usual few.
"""
import base64, json, math, os, random, shutil, subprocess, unittest

import tracker
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from test_tracker import Isolated

D = tracker.DATA
RUN = '''
import {readFileSync} from 'node:fs';
import {makeTracker} from './logic.js';
import {decode, newest} from './save.js';
const read = name => JSON.parse(readFileSync(name, 'utf8')), {states, files} = JSON.parse(readFileSync(0, 'utf8'));
const {state, place} = makeTracker(read('data.json'), read('gates.json'), read('climbs.json'));
const bytes = text => new Uint8Array(Buffer.from(text, 'base64'));
const out = {states: states.map(([save, {spot, ...options}]) => state(save, {...options, here: spot && place(spot)})), files: [], newest: null};
for (const f of files) out.files.push(await decode(bytes(f.data)).catch(() => null));
out.newest = await newest(files.map(f => ({size: 1, lastModified: f.date, arrayBuffer: async () => bytes(f.data).buffer})));
process.stdout.write(JSON.stringify(out));
'''


def node(states=(), files=()):
    done = subprocess.run(['node', '--input-type=module', '-e', RUN], input=json.dumps({'states': states, 'files': files}), cwd=tracker.HERE, capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def flags():
    """Every PlayerData field the rules read as true or false."""
    names = {field for field, _ in tracker.ABILITIES.values()} | {flag for *_, flag in tracker.STATIONS.values()} | {g['pd'][0] for v in tracker.GATES.values() for g in v['b'] if g['pd']}
    names |= {x.get(k) for x in D['pickups'] + D['unlocks'] for k in ('only', 'until')} | {s['gone'] for s in D['shops']} | {p['id'] for p in D['pickups'] if p['id'].startswith('SavedFlea_')}
    names |= {n[1] for p in D['pins'] for n in p['needs'] if n[0] != 'bool'} | {u['key'][1] for u in D['unlocks'] if u['key'][0] == 'flag'} | {w[1] for u in D['unlocks'] for w in u.get('wants', ()) if w[0] == 'flag'}
    for s in D['shops']:
        names |= {n for z in s.get('stalls', ()) for n in ('SeenMapper' + z[0], 'MapperLeft' + z[0])}
        for item in s['stock']:
            names |= {n for group in item['when'] for n, _ in group} | ({item['got'][1]} if item['got'] and item['got'][0] == 'flag' else set())
    names |= {'metMapper', 'UnlockedFastTravel', 'UnlockedFastTravelTeleport', 'bellCentipedeAppeared', 'UnlockedExtraBlueSlot', 'UnlockedExtraYellowSlot', 'CaravanLechSaved', 'MetTroupeHunterWild', 'tamedGiantFlea', 'BelltownHouseUnlocked', 'spinnerDefeated'}
    return sorted(names - {None})


FLAGS = flags()


def random_save(r):
    """A made-up save, anywhere from a new game to a finished one."""
    far = r.random()

    def some(names):
        return [n for n in sorted(names) if r.random() < far]

    def records(names, **fields):
        return {'savedData': [{'Name': n, 'Data': {k: make() for k, make in fields.items()}} for n in names]}

    def yes():
        return r.random() < .8
    wants = [w for u in D['unlocks'] for w in u.get('wants', ())]
    tools = {k for u in D['unlocks'] if u['key'][0] == 'tool' for k in u['key'][1:]} | {n for s in D['shops'] for i in s['stock'] if i['got'] and i['got'][0] == 'tool' for n in i['got'][1:]} | {'Mosscreep Tool 1'}
    items = {w[1] for w in wants if w[0] in ('item', 'had')} | {i[0] for w in wants if w[0] == 'wish' for i in w[3]} | {'Mossberry', 'Pale_Oil'}
    owned = {p['item'] for p in D['pickups'] if p['item']}
    crests = {k for u in D['unlocks'] if u['key'][0] == 'crest' for k in u['key'][1:]} | set(D['crestSlots'])
    quests = {q[0] for s in D['shops'] for i in s['stock'] for q in i['quests']} | {w[1] for w in wants if w[0] == 'wish'}
    ids = {(p['scene'], p['id']) for p in D['pickups']} | {(room, key) for room, v in tracker.GATES.items() for g in v['b'] for key in (g['id'], *(lever for lever, _ in g['lev'])) if key} | {(n[1], n[2]) for p in D['pins'] for n in p['needs'] if n[0] == 'bool'}
    bench, corpse = r.choice(D['benches']), r.choice(sorted(D['size']))
    pd = {f: True for f in some(FLAGS)} | {
        'scenesVisited': some(D['rooms']) + [bench[0]], 'respawnScene': bench[0], 'respawnMarkerName': r.choice([bench[1], '']), 'completionPercentage': round(far * 100), 'playTime': far * 1e5, 'profileID': 1,
        'nailUpgrades': r.randint(0, 4), 'ToolKitUpgrades': r.randint(0, 4), 'ToolPouchUpgrades': r.randint(0, 4), 'druidMossBerriesSold': r.randint(0, 3), 'CaravanTroupeLocation': r.randint(0, 5),
        'HeroCorpseScene': r.choice(['', None, corpse]), 'HeroCorpseMoneyPool': r.choice([0, 250]), 'HeroDeathScenePos': {'x': r.uniform(0, 40), 'y': r.uniform(0, 40)},
        'Collectables': records(some(items), Amount=lambda: r.randint(0, 12)), 'Tools': records(some(tools | owned), IsUnlocked=yes), 'Relics': records(some(owned), IsCollected=yes, IsDeposited=yes),
        'QuestCompletionData': records(some(quests), IsCompleted=yes, WasEverCompleted=yes), 'ToolEquips': records(some(crests), IsUnlocked=yes),
        'EnemyJournalKillData': {'list': [{'Name': str(i), 'Record': {'Kills': r.randint(0, 2)}} for i in range(r.randint(0, 250))]}}
    for c in pd['ToolEquips']['savedData']:
        if r.random() < .7:
            c['Data']['Slots'] = [{'IsUnlocked': yes()} for _ in range(r.randint(0, 7))]
    return {'playerData': pd, 'sceneData': {
        'persistentBools': {'serializedList': [{'SceneName': s, 'ID': i, 'Value': yes()} for s, i in some(ids)]},
        'persistentInts': {'serializedList': [{'SceneName': p['scene'], 'ID': s, 'Value': r.randint(-1, 5)} for p in D['pickups'] for s in p.get('strings', ()) if r.random() < far]}}}


def random_options(r, save):
    p = r.choice([p for p in D['pickups'] if p['x'] is not None])
    return {'origin': r.choice([None, r.choice(save['playerData']['scenesVisited'])]), 'been': r.random() < .3, 'ride': r.random() < .6, 'everything': r.random() < .4,
            'target': r.choice([None, {'scene': p['scene'], 'x': p['x'], 'y': p['y'], 'needs': p['needs']}])}


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed')
class Page(Isolated):
    maxDiff = 2000

    def python(self, save, options):
        """What tracker.py makes of a save, without the parts that only a running server has."""
        self.swap(tracker, 'load_slot', lambda slot: (0, save))  # these stand in for the save folder, the settings and the running game
        self.swap(tracker, 'show_all', lambda: options['everything'])
        self.swap(tracker.live, 'position', lambda: options.get('spot'))
        self.swap(tracker.live, 'progress', lambda: None)
        self.swap(tracker, 'LAST_SPOT', [None, 0])
        self.swap(tracker, 'WALKED', {1: {room.lower() for room in options.get('walked', ())}})
        self.swap(tracker, 'SEEN', {})
        to = options['target'] and {'label': '', 'zone': '', 'marker': None, 'status': 'left', **options['target']}
        out = json.loads(json.dumps(tracker.state(1, options['origin'], to, options['been'], options['ride'])))
        for p in out['pickups']:
            p.pop('wants', None)
            p.setdefault('unlock', False)
        return {k: v for k, v in out.items() if k not in ('slot', 'saved', 'version', 'removed', 'rev')}

    def same(self, a, b, at='state'):
        """Equal, but for the last digits of a decimal."""
        if isinstance(a, dict) and isinstance(b, dict):
            self.assertEqual(sorted(a), sorted(b), at)
            for k in a:
                self.same(a[k], b[k], f'{at}.{k}')
        elif isinstance(a, list) and isinstance(b, list):
            self.assertEqual(len(a), len(b), at)
            for i, pair in enumerate(zip(a, b)):
                self.same(*pair, f'{at}[{i}]')
        elif type(a) in (int, float) and type(b) in (int, float):
            self.assertTrue(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9), f'{at}: {a} in Python, {b} in JavaScript')
        else:
            self.assertEqual(a, b, at)

    def compare(self, cases):
        for i, ((save, options), got) in enumerate(zip(cases, node(cases)['states'], strict=True)):
            got.pop('rev')
            for p in got['pickups']:
                p.setdefault('unlock', False)
            with self.subTest(case=i, options=options):
                self.same(self.python(save, options), got)

    def test_random_saves(self):
        r = random.Random(1)
        saves = [random_save(r) for _ in range(int(os.environ.get('CASES', 8)))]
        self.compare([(save, random_options(r, save)) for save in saves])

    def test_live_position(self):
        r, cases = random.Random(3), []
        for room in [*r.sample(sorted(D['size']), 6), *r.sample(sorted(tracker.SIDE_ROOMS), 2), 'Not_A_Room']:
            save = random_save(r)
            w, h = D['size'].get(room, (40, 40))
            spot = {'slot': 1, 'room': room.upper(), 'x': r.uniform(0, w), 'y': r.uniform(0, h)}
            walked = r.sample(sorted(D['rooms']), 3) + ([room] if room in D['rooms'] else [])
            cases += [(save, random_options(r, save) | {'spot': spot, 'walked': walked, 'origin': origin}) for origin in (None, 'Tut_01')]
        self.compare(cases)

    def test_saves_on_this_computer(self):
        cases, r = [], random.Random(2)
        for slot in (1, 2, 3, 4):
            try:
                save = tracker.load_slot(slot)[1]
            except FileNotFoundError:
                continue
            cases += [(save, {'origin': None, 'been': False, 'ride': True, 'everything': False, 'target': None}), (save, random_options(r, save) | {'everything': True})]
        if not cases:
            self.skipTest('no saves here')
        self.compare(cases)

    def test_save_files(self):
        def pack(value):
            text = json.dumps(value, ensure_ascii=False).encode()
            text += bytes([16 - len(text) % 16]) * (16 - len(text) % 16)
            lock = Cipher(algorithms.AES(tracker.KEY), modes.ECB()).encryptor()
            body, size = base64.b64encode(lock.update(text) + lock.finalize()), b''
            n = len(body)
            while n > 127:
                size, n = size + bytes([n & 127 | 128]), n >> 7
            return bytes(22) + size + bytes([n]) + body + b'\x0b'

        def slot(number, played, **more):
            return {'playerData': {'profileID': number, 'playTime': played, **more}, 'sceneData': {}}
        saves = [slot(1, 50), slot(1, 90, name='Sherma ♪'), slot(1, 10), slot(2, 5), *(slot(3, 1, pad='x' * n) for n in range(16))]
        dates = [2000, 2000, 1000, 1000, *range(16)]
        files = [{'data': base64.b64encode(pack(s)).decode(), 'date': d} for s, d in zip(saves, dates)]
        self.assertEqual(tracker.decode(pack(saves[1])), saves[1])
        others = [b'', b'\0' * 84, bytes(range(256)) * 2, pack({'data': 1, 'date': 2}), pack(saves[0])[:-40]]
        out = node(files=files + [{'data': base64.b64encode(o).decode(), 'date': 9000} for o in others])
        self.assertEqual(out['files'], saves + [None] * len(others))
        self.assertEqual({k: (v['saved'], v['save']) for k, v in out['newest'].items()}, {'1': (2, saves[1]), '2': (1, saves[3]), '3': (.015, saves[-1])})


if __name__ == '__main__':
    unittest.main()
