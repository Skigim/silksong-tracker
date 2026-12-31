"""Live tracking for the web page: tells it where Hornet is and what the running game has recorded. Needs nothing but Python and live.py.

It only reads the game, listens only on this computer, and answers only the pages in SITES. build_helper.py packs it for download.
"""
import json, math, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import live

PORT = 8766
SITES = {'http://127.0.0.1:8770', 'https://silksong-pickups.vercel.app'}  # the local test address and the public page


def records():
    """The running game's (slot, records), or None. JSON has no infinity, so fields that hold it are left out."""
    now = live.progress()
    return now and (now[0], now[1] | {'playerData': {k: v for k, v in now[1]['playerData'].items() if type(v) is not float or math.isfinite(v)}})


def settled(now):
    """The records without their decimals, which are timers that never rest."""
    return now and (now[0], {k: v for k, v in now[1]['playerData'].items() if type(v) is not float}, now[1]['sceneData'])


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.headers.get('Origin')
        if self.headers.get('Host') != f'127.0.0.1:{PORT}' or site not in SITES:
            return self.send_error(403)
        if self.path != '/live':
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', site)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            self.stream()
        except OSError:
            pass  # the page closed

    def send(self, value, event='message'):
        self.wfile.write(f'event: {event}\ndata: {json.dumps(value, separators=(",", ":"))}\n\n'.encode())
        self.wfile.flush()

    def stream(self):
        """Records, checked twice a second, and position, checked every 30 ms. Each goes out when it changes."""
        spot, spot_at, known, known_at = '', 0, '', 0
        while True:
            now, here = time.monotonic(), live.position()
            if now - known_at > .5:
                held, known_at = records(), now
                if settled(held) != known:
                    self.send(held and {'slot': held[0], 'save': held[1]}, 'records')
                    known = settled(held)
            if here != spot or now - spot_at > 5:
                self.send(here)
                spot, spot_at = here, now
            time.sleep(.03)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows, reuse would let two copies share the port
    daemon_threads = True


if __name__ == '__main__':
    try:
        server = Server(('127.0.0.1', PORT), Handler)
    except OSError:
        raise SystemExit('Live tracking could not start. It may be running already, in another window.')
    print('Live tracking is on. Go back to the map page and press "Connect to the game".\nClose this window to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
