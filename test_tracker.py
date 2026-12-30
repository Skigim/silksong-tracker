"""Run with: python -m unittest"""
import http.client, io, json, tempfile, threading, time, unittest
from contextlib import redirect_stderr
from http.server import ThreadingHTTPServer
from pathlib import Path

import tracker


def save(rooms=(), crests=(), tools=(), relics=(), bools=(), **player):
    """The parts of a decoded save that the tracker reads."""
    def records(names, flag):
        return {'savedData': [{'Name': n, 'Data': {flag: True}} for n in names]}
    return {'playerData': {'scenesVisited': list(rooms), 'ToolEquips': {'savedData': list(crests)}, 'Tools': records(tools, 'IsUnlocked'),
                           'Relics': records(relics, 'IsCollected'), 'Collectables': {'savedData': []}, 'EnemyJournalKillData': {'list': []},
                           'nailUpgrades': 0, 'playTime': 0, **player},
            'sceneData': {'persistentBools': {'serializedList': [{'SceneName': s, 'ID': i, 'Value': v} for s, i, v in bools]}, 'persistentInts': {'serializedList': []}}}


class Isolated(unittest.TestCase):
    """Keeps the user's own removed.json, and rooms walked in other tests, out of the way."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in (('REMOVED', Path(folder.name) / 'removed.json'), ('WALKED', {}), ('SEEN', {})):
            self.swap(tracker, name, value)

    def swap(self, owner, name, value):
        self.addCleanup(setattr, owner, name, getattr(owner, name))
        setattr(owner, name, value)


class Saves(Isolated):
    def test_crest_without_slots_counts_its_open_ones(self):
        reaper = {'Name': 'Reaper', 'Data': {'IsUnlocked': True}}
        always_open = tracker.DATA['crestSlots']['Reaper'].count(0)
        pd = save(crests=[reaper])['playerData']
        self.assertEqual(tracker.wants(pd, {'wants': [['slots', always_open]]}), [])
        self.assertEqual(tracker.wants(pd, {'wants': [['slots', always_open + 1]]}),
                         [f'{always_open + 1} open tool slots on crests other than Hunter (you have {always_open})'])

    def test_items_sharing_a_record_have_their_own_status(self):
        room = 'Bone_East_Weavehome'
        taken = save([room], relics=['Weaver Record Sprint_Challenge'], bools=[(room, 'Collectable Item Pickup', True)])
        status = {p['label']: p['status'] for p in tracker.found(1, taken)[3] if p['scene'] == room and not p.get('unlock')}
        self.assertEqual(status, {'Weaver Record Sprint Challenge': 'taken', 'Silkspeed Anklets': 'left'})

    def test_revision_follows_the_cocoon(self):
        def at(x):
            return tracker.revision(1, save(['Tut_01'], HeroCorpseScene='Tut_01', HeroCorpseMoneyPool=100, HeroDeathScenePos={'x': x, 'y': 5}))
        self.assertEqual(at(5), at(5))
        self.assertNotEqual(at(5), at(50))

    def walk(self):
        """Slot 1 has seen two rooms in the running game and walked a third; slot 2 has walked one."""
        self.play(['Tut_01', 'Bonetown'])
        tracker.WALKED.update({1: {'song_enclave'}, 2: {'tut_01'}})

    def play(self, rooms):
        self.swap(tracker.live, 'progress', lambda: (1, save(rooms)))  # stands in for the running game, which a test cannot start
        tracker.records(1)

    def close_game(self, mtime, rooms):
        self.swap(tracker.live, 'progress', lambda: None)  # as above
        self.swap(tracker, 'load_slot', lambda slot: (mtime, save(rooms)))  # stands in for the Xbox app's save folder
        tracker.records(1)

    def test_walked_rooms_last_as_long_as_the_playthrough(self):
        self.walk()
        self.play(['Tut_01', 'Bonetown', 'Tut_02'])
        self.assertEqual(tracker.WALKED[1], {'song_enclave'})
        self.close_game(time.time() - 60, ['Tut_01'])  # an older file only lags behind
        self.assertEqual(tracker.WALKED[1], {'song_enclave'})

    def test_a_new_game_forgets_the_rooms_walked_before(self):
        self.walk()
        self.play(['Tut_01', 'Tut_02', 'Tut_03'])
        self.assertEqual(tracker.WALKED, {2: {'tut_01'}})

    def test_a_new_save_file_forgets_the_rooms_walked_before(self):
        self.walk()
        self.close_game(time.time() + 60, ['Tut_01'])
        self.assertEqual(tracker.WALKED, {2: {'tut_01'}})


class Watch(Isolated):
    def test_it_outlives_an_error(self):
        calls = []

        def progress():  # stands in for the running game, which a test cannot start
            calls.append(1)
            if len(calls) == 1:
                raise ValueError('half-written')
            return 1, save(['Tut_01'])
        self.swap(tracker.live, 'progress', progress)
        self.swap(tracker, 'STREAMS', [1])
        self.swap(tracker, 'REVISION', [None])
        log = io.StringIO()
        with redirect_stderr(log):
            threading.Thread(target=tracker.watch, daemon=True).start()
            end = time.monotonic() + 5
            while tracker.REVISION[0] is None and time.monotonic() < end:
                time.sleep(.05)
            tracker.STREAMS[0] = 0
        self.assertIsNotNone(tracker.REVISION[0])
        self.assertIn('half-written', log.getvalue())


class Server(Isolated):
    def setUp(self):
        super().setUp()
        server = ThreadingHTTPServer(('127.0.0.1', 0), tracker.Handler)
        self.port = server.server_port
        self.swap(tracker, 'HOSTS', {f'127.0.0.1:{self.port}'})
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def ask(self, method, path, body=None, host=None, **headers):
        link = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        self.addCleanup(link.close)
        link.request(method, path, body, {'Host': host or f'127.0.0.1:{self.port}', 'Content-Type': 'application/json', **headers})
        return link.getresponse().status

    def test_only_its_own_names_are_served(self):
        body = json.dumps({'slot': 1, 'changes': {'SK-AAAAA': 'none'}})
        self.assertEqual(self.ask('GET', '/', host='evil.example:8765'), 403)
        self.assertEqual(self.ask('POST', '/removed', body, host='evil.example:8765'), 403)
        self.assertEqual(tracker.removed(), {})
        self.assertEqual(self.ask('GET', '/'), 200)
        self.assertEqual(self.ask('POST', '/removed', body), 200)
        self.assertEqual(tracker.removed(), {'1': {'SK-AAAAA': 'none'}})

    def test_a_negative_length_is_refused_at_once(self):
        self.assertEqual(self.ask('POST', '/removed', **{'Content-Length': '-1'}), 400)

    def test_removals_survive_constant_reading(self):
        done, errors = threading.Event(), []

        def read():
            while not done.is_set():
                try:
                    tracker.removed()
                except OSError as e:
                    errors.append(e)
        readers = [threading.Thread(target=read) for _ in range(4)]
        for r in readers:
            r.start()
        try:
            for i in range(100):
                tracker.set_removed(1, {f'SK-{i:05}': 'none'})
        finally:
            done.set()
            for r in readers:
                r.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(tracker.removed()['1']), 100)


if __name__ == '__main__':
    unittest.main()
