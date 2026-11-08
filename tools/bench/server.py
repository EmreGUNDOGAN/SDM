"""Local benchmark HTTP server with fault scenarios (2.0.0 measurement harness).

URL: /<scenario>/<size_mib>/file.bin   Stats: /stats   Reset: /stats?reset=1
  free      no limits
  throttle  each connection capped at 4 MiB/s
  limit4    at most 4 concurrent connections per file (more get 503), each 2 MiB/s
  drop      every response is cut after a random 4-12 MiB
Content is deterministic (seed 42), so expected_sha() gives the right SHA-256.
Binds 127.0.0.1 only. Do not use port 8765 (Stenwick Scout).
"""
import hashlib
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MIB = 1 << 20
BLOCK = random.Random(42).randbytes(MIB)
RATES = {'throttle': 4 * MIB, 'limit4': 2 * MIB}
LOCK = threading.Lock()
ACTIVE = {}
STATS = {}


def chunk(offset, n):
    out = bytearray()
    while n > 0:
        i = offset % MIB
        take = min(n, MIB - i)
        out += BLOCK[i:i + take]
        offset += take
        n -= take
    return bytes(out)


def expected_sha(size):
    h = hashlib.sha256()
    for off in range(0, size, MIB):
        h.update(chunk(off, min(MIB, size - off)))
    return h.hexdigest()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def _empty(self, code):
        self.send_response(code)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if self.path.startswith('/stats'):
            with LOCK:
                body = json.dumps(STATS).encode()
                if 'reset=1' in self.path:
                    STATS.clear()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            _, scen, size_mib, _name = self.path.split('/', 3)
            size = int(size_mib) * MIB
        except ValueError:
            return self._empty(404)
        key = f'{scen}/{size_mib}'
        with LOCK:
            if scen == 'limit4' and ACTIVE.get(key, 0) >= 4:
                return self._empty(503)
            ACTIVE[key] = ACTIVE.get(key, 0) + 1
            st = STATS.setdefault(key, {'bytes': 0, 'requests': 0, 'peak_conns': 0})
            st['requests'] += 1
            st['peak_conns'] = max(st['peak_conns'], ACTIVE[key])
        try:
            self._serve(scen, size, st)
        except OSError:
            pass
        finally:
            with LOCK:
                ACTIVE[key] -= 1

    def _serve(self, scen, size, st):
        start, end = 0, size - 1
        rng = self.headers.get('Range', '')
        if rng.startswith('bytes='):
            a, b = rng[6:].split('-', 1)
            start = int(a) if a else 0
            end = min(int(b), size - 1) if b else size - 1
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('ETag', f'"{scen}-{size}"')
        self.end_headers()
        rate = RATES.get(scen)
        cut = random.randint(4 * MIB, 12 * MIB) if scen == 'drop' else None
        pos, sent, t0 = start, 0, time.time()
        while pos <= end:
            n = min(256 * 1024, end - pos + 1)
            if cut is not None and sent + n > cut:
                self.wfile.flush()
                self.connection.shutdown(2)
                return
            self.wfile.write(chunk(pos, n))
            pos += n
            sent += n
            with LOCK:
                st['bytes'] += n
            if rate:
                ahead = sent / rate - (time.time() - t0)
                if ahead > 0:
                    time.sleep(ahead)


def serve(port):
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    srv.daemon_threads = True
    return srv


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18765
    print('ready', port, flush=True)
    serve(port).serve_forever()
