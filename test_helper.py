"""Checks the live-tracking helper and its download. Run with: python -m unittest"""
import http.client, json, os, subprocess, tempfile, threading, unittest, zipfile
from pathlib import Path

import build_helper, helper

SITE = 'https://map.example'
SAVE = {'playerData': {'scenesVisited': ['Tut_01'], 'geo': 5, 'timer': 1.5, 'broken': float('inf')}, 'sceneData': {}}


def ask(path='/live', **headers):
    link = http.client.HTTPConnection('127.0.0.1', helper.PORT, timeout=10)
    link.request('GET', path, headers={k.title(): v for k, v in headers.items()})
    return link, link.getresponse()


def events(reply, count):
    text = [reply.readline().decode().strip() for _ in range(3 * count)]
    return [(text[i].removeprefix('event: '), json.loads(text[i + 1].removeprefix('data: '))) for i in range(0, len(text), 3)]


class Helper(unittest.TestCase):
    def setUp(self):
        self.now = {'spot': {'slot': 2, 'room': 'Tut_01', 'x': 1.0, 'y': 2.0}, 'records': (2, SAVE)}
        # These stand in for the running game and the published page's address
        for owner, name, value in ((helper.live, 'position', lambda: self.now['spot']), (helper.live, 'progress', lambda: self.now['records']), (helper, 'SITES', {SITE})):
            self.addCleanup(setattr, owner, name, getattr(owner, name))
            setattr(owner, name, value)
        try:
            server = helper.Server(('127.0.0.1', helper.PORT), helper.Handler)
        except OSError:
            self.skipTest('live tracking is running')
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def test_answers_only_its_own_page(self):
        for headers in ({}, {'origin': 'https://other.example'}, {'origin': 'null'}, {'origin': SITE, 'host': f'other.example:{helper.PORT}'}):
            link, reply = ask(**headers)
            self.assertEqual((reply.status, reply.getheader('Access-Control-Allow-Origin')), (403, None), headers)
            link.close()
        link, reply = ask(origin=SITE)
        self.assertEqual((reply.status, reply.getheader('Access-Control-Allow-Origin')), (200, SITE))
        link.close()

    def test_sends_changes(self):
        link, reply = ask(origin=SITE)
        player = {'scenesVisited': ['Tut_01'], 'geo': 5, 'timer': 1.5}  # without the infinity, which JSON lacks
        self.assertEqual(events(reply, 2), [('records', {'slot': 2, 'save': {'playerData': player, 'sceneData': {}}}), ('message', self.now['spot'])])
        self.now['records'] = 2, SAVE | {'playerData': SAVE['playerData'] | {'timer': 9.5}}  # a timer alone is no news
        self.now['spot'] = None
        self.assertEqual(events(reply, 1), [('message', None)])
        self.now['records'] = None
        self.assertEqual(events(reply, 1), [('records', None)])
        link.close()

    def test_second_copy_cannot_start(self):
        with self.assertRaises(OSError):
            helper.Server(('127.0.0.1', helper.PORT), helper.Handler)


@unittest.skipUnless(os.name == 'nt', 'the download is for Windows')
class Download(unittest.TestCase):
    def test_runs_without_python_installed(self):
        with tempfile.TemporaryDirectory() as folder:
            build_helper.build(Path(folder, 'live.zip'))
            with zipfile.ZipFile(Path(folder, 'live.zip')) as z:
                z.extractall(folder)
            # Starts the server on any free port and reads a page through it, with nothing but Windows on the path
            check = 'import helper, threading, http.client as h; s = helper.Server(("127.0.0.1", 0), helper.Handler); threading.Thread(target=s.serve_forever, daemon=True).start(); c = h.HTTPConnection(*s.server_address); c.request("GET", "/"); print(c.getresponse().status, helper.live.__file__)'
            done = subprocess.run([Path(folder, 'python/python.exe'), '-c', check], cwd=folder, env={'SystemRoot': os.environ['SystemRoot'], 'PATH': ''}, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.stdout.split(maxsplit=1)[0:1], ['403'], done.stderr)
            self.assertTrue(Path(done.stdout.split(maxsplit=1)[1].strip()).samefile(Path(folder, 'app/live.py')))


if __name__ == '__main__':
    unittest.main()
