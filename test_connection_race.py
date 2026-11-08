"""Real loopback TCP: saturated first listener, reachable second address."""
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import threading
import time
import unittest

from connection_race import race_addresses
from budget_http import budget_session


class ConnectionRaceTests(unittest.TestCase):
    def test_saturated_first_address_connects_to_second_under_one_second(self):
        with ExitStack() as stack:
            blocked = stack.enter_context(socket.socket())
            blocked.bind(('127.0.0.2', 0))
            blocked.listen(1)
            port = blocked.getsockname()[1]
            # Fill the real listener backlog; no mocked socket/clock/network.
            for _ in range(8):
                filler = stack.enter_context(socket.socket())
                filler.settimeout(.05)
                try:
                    filler.connect(('127.0.0.2', port))
                except socket.timeout:
                    break
            ready = stack.enter_context(socket.socket())
            ready.bind(('127.0.0.1', port))
            ready.listen(2)
            addresses = [socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0]
                         for host in ('127.0.0.2', '127.0.0.1')]
            started = time.monotonic()
            with race_addresses(addresses, 2) as winner:
                elapsed = time.monotonic()-started
                self.assertEqual(winner.getpeername(), ('127.0.0.1', port))
                self.assertLess(elapsed, 1.)
                self.assertGreaterEqual(elapsed, .20)
            ready.settimeout(1)
            accepted, _ = ready.accept()
            with accepted:
                self.assertEqual(accepted.recv(1), b'')

    def test_cancellation_and_all_refused_leave_no_live_socket(self):
        stopped = threading.Event()
        stopped.set()
        with self.assertRaises(OSError):
            race_addresses(socket.getaddrinfo('127.0.0.1', 1, socket.AF_INET, socket.SOCK_STREAM), 1, stopped.is_set)
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        with self.assertRaises(OSError):
            race_addresses(socket.getaddrinfo('127.0.0.1', port, socket.AF_INET, socket.SOCK_STREAM), .3)

    @unittest.skipUnless(socket.has_ipv6, 'dual-stack loopback required')
    def test_real_requests_dns_pool_preserves_hostname_and_remembers_winner(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                seen.append(self.headers['Host'])
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')
        with ExitStack() as stack:
            addresses = socket.getaddrinfo('localhost', 80, 0, socket.SOCK_STREAM)
            first = addresses[0][0]
            host = '::1' if first == socket.AF_INET6 else '127.0.0.1'
            blocked = stack.enter_context(socket.socket(first, socket.SOCK_STREAM))
            if first == socket.AF_INET6:
                blocked.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            blocked.bind((host, 0));blocked.listen(1)
            port = blocked.getsockname()[1]
            for _ in range(8):
                filler = stack.enter_context(socket.socket(first, socket.SOCK_STREAM))
                filler.settimeout(.05)
                try:
                    filler.connect((host, port))
                except socket.timeout:
                    break
            if first == socket.AF_INET6:
                server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            else:
                class V6Server(ThreadingHTTPServer):
                    address_family = socket.AF_INET6
                server = V6Server(('::1', port), Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with budget_session(1, lambda: False) as session:
                    session.trust_env = False
                    for repeat in range(2):
                        started = time.monotonic()
                        with session.get(f'http://localhost:{port}/', timeout=2) as response:
                            self.assertEqual(response.content, b'ok')
                        self.assertLess(time.monotonic()-started, 1 if repeat == 0 else .2)
                self.assertEqual(seen, [f'localhost:{port}']*2)
            finally:
                server.shutdown();server.server_close();thread.join(2)
