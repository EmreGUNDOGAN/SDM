"""A8/A5 proofs: real HTTP, persisted limits, aggregate admission and bounded retries."""
from contextlib import ExitStack
from types import SimpleNamespace
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import origin_budget
from origin_budget import BudgetCancelled, OriginBudget, origin_key
from budget_http import budget_session, budget_yt_dlp
from download_engine import DownloadTask


class BudgetTests(unittest.TestCase):
    def test_normalized_origin_and_persistent_limit_without_url_secrets(self):
        self.assertEqual(origin_key('HTTPS://EXAMPLE.COM/a?secret=x'), ('https', 'example.com', 443))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'limits.db'
            budget = OriginBudget(path)
            with budget.connection('https://example.com/a', initial=4) as first:
                budget.response(first, 206)
                budget.progress(first)
                with budget.connection('https://example.com/secret?token=value', initial=4) as denied:
                    self.assertTrue(budget.reject(denied))
            second = OriginBudget(path)
            with second.reserve('https://example.com/new', 4, 4) as granted:
                self.assertEqual(granted.count, 1)
            self.assertNotIn(b'token', path.read_bytes())
            self.assertNotIn(b'secret', path.read_bytes())

    def test_refusal_with_nothing_mid_body_halves_the_limit(self):
        """2.0.9: HLS fragments end before the next 429; the origin still learns 8, 4, 2."""
        with tempfile.TemporaryDirectory() as folder:
            budget = OriginBudget(Path(folder) / 'limits.db')
            with budget.connection('https://cdn.example/a', initial=8) as first:
                budget.response(first, 200);budget.progress(first)
            for limit in (4, 2):
                with budget.connection('https://cdn.example/b', initial=8) as denied:
                    self.assertTrue(budget.reject(denied))
                self.assertEqual(budget.states[origin_key('https://cdn.example/')]['limit'], limit)

    def test_body_read_to_the_end_frees_its_slot(self):
        """2.0.9: a chunked playlist read with read() held the only slot; the next request waited forever."""
        from budget_http import BudgetRaw
        with tempfile.TemporaryDirectory() as folder:
            budget = OriginBudget(Path(folder) / 'limits.db')
            lease = budget.connection('https://cdn.example/a', initial=1)
            raw = BudgetRaw(SimpleNamespace(read=lambda amt=None: b'#EXTM3U', close=lambda: None,
                                            length_remaining=None), lease, True)
            self.assertEqual(raw.read(None), b'#EXTM3U')
            self.assertTrue(lease.closed)
            with budget.reserve('https://cdn.example/b', 1, 1, stopped=lambda: False) as again:
                self.assertEqual(again.count, 1)

    def test_exhausted_budget_waits_and_cancellation_does_not_acquire(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = OriginBudget(Path(folder) / 'limits.db')
            stopped, acquired, cancelled = threading.Event(), threading.Event(), threading.Event()
            with budget.connection('http://host', initial=1):
                def work():
                    try:
                        with budget.connection('http://host', initial=1, stopped=stopped.is_set):
                            acquired.set()
                    except BudgetCancelled:
                        cancelled.set()
                thread = threading.Thread(target=work)
                thread.start()
                self.assertFalse(acquired.wait(.15))
                stopped.set()
                thread.join(2)
                self.assertTrue(cancelled.is_set())
            self.assertEqual(budget.states[origin_key('http://host')]['charged'], 0)

    def test_two_reservations_borrow_without_double_charge_and_redirect_release(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = OriginBudget(Path(folder) / 'limits.db')
            with budget.reserve('http://a', 3, 4) as group:
                with budget.reserve('http://a', 3, 4) as other:
                    self.assertEqual((group.count, other.count), (3, 1))
                    with budget.connection('http://a', 4, reservation=group):
                        with budget.connection('http://a', 4, reservation=other):
                            state = budget.states[origin_key('http://a')]
                            self.assertEqual((state['charged'], state['inflight']), (4, 2))
                with budget.connection('http://b', 4, reservation=group):
                    self.assertTrue(group.closed)
                    self.assertEqual(budget.states[origin_key('http://a')]['charged'], 0)
            self.assertTrue(all(s['charged'] == s['inflight'] == 0 for s in budget.states.values()))

    def test_only_one_upward_probe_after_24_hours(self):
        with tempfile.TemporaryDirectory() as folder:
            now = [100.]
            budget = OriginBudget(Path(folder) / 'limits.db', clock=lambda: now[0])
            with budget.connection('http://host', 2) as first:
                budget.response(first, 206);budget.progress(first)
                with budget.connection('http://host', 2) as denied:
                    budget.reject(denied)
            now[0] += 86401
            with budget.reserve('http://host', 2, 2) as group:
                self.assertEqual(group.count, 2)
                with budget.connection('http://host', 2, reservation=group):
                    with budget.connection('http://host', 2, reservation=group) as probe:
                        self.assertTrue(probe.probe)
                        state = budget.states[probe.origin]
                        self.assertTrue(state['probing'])
                        budget.response(probe, 206);budget.progress(probe)
                        self.assertEqual(state['limit'], 2)
                        self.assertFalse(state['probing'])

    def test_backoff_is_exponential_bounded_and_interruptible(self):
        task = DownloadTask(1, 'https://example.invalid/file', 'unused.bin')
        for failures, delay in ((1, .5), (2, 1.), (3, 2.), (20, 30.)):
            with self.subTest(failures=failures), patch('download_engine.random.uniform', return_value=1), patch(
                    'download_engine.time.monotonic', side_effect=[0, delay - .01, delay + .01]), patch.object(
                    task._pause_event, 'wait') as wait:
                task._retry_wait(failures)
                self.assertAlmostEqual(wait.call_args.args[0], .01)
        thread = threading.Thread(target=task._retry_wait, args=(20,))
        thread.start();task.pause();thread.join(1)
        self.assertFalse(thread.is_alive())

    def test_opposite_redirects_release_idle_reservations_without_deadlock(self):
        with tempfile.TemporaryDirectory() as folder:
            budget = OriginBudget(Path(folder) / 'limits.db')
            barrier, stop = threading.Barrier(2), threading.Event()
            errors = []
            def run(source, target):
                try:
                    with budget.reserve(source, 2, 2) as group:
                        barrier.wait(2)
                        with budget.connection(target, 2, stop.is_set, group):
                            pass
                except Exception as error:errors.append(error)
            threads = [threading.Thread(target=run, args=pair, daemon=True) for pair in
                       (('http://a', 'http://b'), ('http://b', 'http://a'))]
            for thread in threads:thread.start()
            for thread in threads:thread.join(2)
            stop.set()
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            self.assertTrue(all(s['charged'] == 0 for s in budget.states.values()))


class BudgetHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = bytes(range(251)) * 18000
        cls.lock = threading.Lock()
        cls.active = cls.peak = cls.rejected = 0
        cls.requests = []
        cls.limit = 4

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                path = self.path
                with cls.lock:
                    cls.requests.append((path, self.headers.get('Range')))
                if path == '/redirect':
                    self.send_response(302);self.send_header('Location', '/limit')
                    self.end_headers();return
                if path == '/cross':
                    self.send_response(302);self.send_header('Location', cls.cross_target)
                    self.end_headers();return
                if path.startswith('/status/'):
                    self.send_response(int(path.rsplit('/', 1)[1]));self.end_headers();return
                if path == '/data404' and self.headers.get('Range') != 'bytes=0-0':
                    self.send_response(404);self.end_headers();return
                with cls.lock:
                    if path == '/limit' and cls.active >= cls.limit:
                        cls.rejected += 1
                        self.send_response(503);self.end_headers();return
                    cls.active += 1
                    cls.peak = max(cls.peak, cls.active)
                released = False
                try:
                    raw = self.headers.get('Range') if path != '/no-range-drop' else None
                    start, end = map(int, raw.split('=')[1].split('-')) if raw else (0, len(cls.data) - 1)
                    self.send_response(206 if raw else 200)
                    if raw:self.send_header('Content-Range', f'bytes {start}-{end}/{len(cls.data)}')
                    self.send_header('Content-Length', str(end - start + 1));self.end_headers()
                    sent = 0
                    for offset in range(start, end + 1, 16384):
                        data = cls.data[offset:min(offset + 16384, end + 1)]
                        if path in ('/drop', '/no-range-drop') and sent >= 98304:
                            return
                        if path in ('/limit', '/slow'):time.sleep(.01)
                        if offset + len(data) > end:
                            # End-of-body and admission accounting are one
                            # critical section. Do not count a sleeping handler
                            # as an active transfer after the client got EOF.
                            with cls.lock:
                                self.wfile.write(data)
                                cls.active -= 1
                                released = True
                        else:
                            self.wfile.write(data)
                        sent += len(data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                finally:
                    if not released:
                        with cls.lock:cls.active -= 1

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(5)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.budget = OriginBudget(Path(self.folder.name) / 'limits.db')
        self.observed_peak = 0
        original = self.budget.connection
        def connection(*args, **kwargs):
            lease = original(*args, **kwargs)
            with self.budget.condition:
                self.observed_peak = max(self.observed_peak, self.budget.states[lease.origin]['inflight'])
            return lease
        self.budget.connection = connection
        self.patch = patch.object(origin_budget, 'GLOBAL_BUDGET', self.budget)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.__class__.peak = self.__class__.rejected = 0
        self.__class__.requests.clear()

    def url(self, route):
        return f'http://127.0.0.1:{self.server.server_port}{route}'

    def task(self, did, route, connections=8):
        task = DownloadTask(did, self.url(route), Path(self.folder.name) / f'{did}.bin', connections)
        task.status = 'İndiriliyor'
        return task

    def exact(self, task):
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertEqual(hashlib.sha256(task.dest_path.read_bytes()).digest(), hashlib.sha256(self.data).digest())

    def test_progress_resets_failure_counter_across_many_drops(self):
        task = self.task(1, '/drop', 1)
        with patch.object(task, '_retry_wait'):
            task._run()
        self.exact(task)
        self.assertGreater(len(self.requests), 10)

    def test_permanent_errors_stop_after_one_probe(self):
        for status, code in ((401, 'auth_required'), (403, 'auth_required'), (404, 'not_found'), (410, 'not_found')):
            with self.subTest(status=status):
                self.requests.clear()
                task = self.task(status, f'/status/{status}')
                task._run()
                self.assertEqual(task.status, 'Hata')
                self.assertEqual(task.error_code, code)
                self.assertEqual(len(self.requests), 1)
                self.assertFalse(task.dest_path.exists())

    def test_no_progress_exhausts_three_attempts_and_nonrange_restarts(self):
        for route in ('/status/503', '/no-range-drop'):
            with self.subTest(route=route):
                self.requests.clear()
                task = self.task(1, route, 1)
                with patch.object(task, '_retry_wait'):
                    task._run()
                self.assertEqual(task.status, 'Hata')
                self.assertEqual(task.error_code, 'transient_network')
                self.assertFalse(task.dest_path.exists())
                self.assertEqual(len(self.requests), 3 if route == '/status/503' else 4)

    def test_permanent_data_error_does_not_retry_after_successful_probe(self):
        task = self.task(1, '/data404', 1)
        task._run()
        self.assertEqual(task.status, 'Hata')
        self.assertEqual(task.error_code, 'not_found')
        self.assertEqual(len(self.requests), 2)

    def test_learn_limit_then_second_download_avoids_503(self):
        task = self.task(1, '/limit')
        task._run();self.exact(task)
        self.assertGreater(self.rejected, 0)
        state = self.budget.states[origin_key(self.url('/limit'))]
        self.assertLessEqual(state['limit'], self.limit)
        self.__class__.rejected = 0
        # Reload the learned capacity from disk, not just process memory.
        self.budget = OriginBudget(self.budget.path)
        with patch.object(origin_budget, 'GLOBAL_BUDGET', self.budget):
            second = self.task(2, '/limit')
            second._run();self.exact(second)
        self.assertEqual(self.rejected, 0)

    def test_two_tasks_share_aggregate_origin_budget(self):
        first, second = self.task(1, '/slow', 4), self.task(2, '/slow', 4)
        first.start();second.start()
        for task in (first, second):
            task._worker.join(15)
            self.assertFalse(task._worker.is_alive())
            self.exact(task)
        self.assertLessEqual(self.peak, 4)
        self.assertLessEqual(self.observed_peak, 4)
        self.assertEqual(self.budget.states[origin_key(first.url)]['charged'], 0)

    def test_redirect_releases_origin_before_next_connection(self):
        with budget_session(1, lambda: False) as session:
            with session.get(self.url('/redirect'), stream=True, timeout=5) as response:
                self.assertEqual(response.content, self.data)
        self.assertEqual(self.budget.states[origin_key(self.url('/'))]['charged'], 0)

    def test_existing_yt_dlp_requests_and_reservation_share_budget(self):
        from yt_dlp import YoutubeDL
        class Owner:
            connections = 4
            _cancel_flag = threading.Event()
            _origin_reservation = None
        owner = Owner()
        with YoutubeDL({'quiet': True}) as ydl:
            budget_yt_dlp(ydl, owner)
            with self.budget.reserve(self.url('/slow'), 4, 4) as group:
                owner._origin_reservation = group
                ydl.params['concurrent_fragment_downloads'] = group.count
                with ydl.urlopen(self.url('/slow')) as response:
                    self.assertEqual(response.read(), self.data)
                self.assertEqual(ydl.params['concurrent_fragment_downloads'], 4)
                state = self.budget.states[group.origin]
                self.assertEqual((state['charged'], state['inflight']), (4, 0))
        self.assertEqual(state['charged'], 0)

    def test_redirect_waits_for_actual_target_origin_budget(self):
        target = ThreadingHTTPServer(('127.0.0.1', 0), self.server.RequestHandlerClass)
        target_thread = threading.Thread(target=target.serve_forever, daemon=True)
        target_thread.start()
        self.__class__.cross_target = f'http://127.0.0.1:{target.server_port}/slow'
        errors = []
        done = threading.Event()
        def get():
            try:
                with budget_session(1, lambda: False) as session:
                    with session.get(self.url('/cross'), timeout=5) as response:
                        self.assertEqual(response.content, self.data)
            except Exception as error:errors.append(error)
            finally:done.set()
        try:
            with self.budget.connection(self.cross_target, initial=1):
                thread = threading.Thread(target=get, daemon=True);thread.start()
                deadline = time.monotonic() + 3
                while not any(path == '/cross' for path, _ in self.requests) and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertFalse(done.wait(.15))
                self.assertFalse(any(path == '/slow' for path, _ in self.requests))
                self.assertEqual(self.budget.states[origin_key(self.url('/'))]['charged'], 0)
            self.assertTrue(done.wait(5))
            thread.join(1)
            self.assertEqual(errors, [])
        finally:
            target.shutdown();target.server_close();target_thread.join(5)

    def test_yt_dlp_first_forbidden_is_auth_not_a_capacity_signal(self):
        from yt_dlp import YoutubeDL
        from yt_dlp.networking.exceptions import HTTPError
        class Owner:
            connections = 4
            downloaded_bytes = 0
            _cancel_flag = threading.Event()
        owner = Owner()
        with self.budget.connection(self.url('/slow'), initial=4) as active:
            self.budget.response(active, 206);self.budget.progress(active)
            with YoutubeDL({'quiet': True}) as ydl:
                budget_yt_dlp(ydl, owner)
                with self.assertRaises(HTTPError):ydl.urlopen(self.url('/status/403'))
                self.assertFalse(self.budget.states[active.origin]['learned'])
                owner.downloaded_bytes = 1
                with self.assertRaises(HTTPError):ydl.urlopen(self.url('/status/403'))
                self.assertTrue(self.budget.states[active.origin]['learned'])
