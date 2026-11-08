"""A13 motor proof: disposable login site, real bridge/Range, no UI or real profile."""
from contextlib import ExitStack
import hashlib
import logging
import sqlite3
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import requests
import browser_bridge
import engine_contract as c
from download_storage import data_path
from download_engine import DownloadTask, DownloadEngine
from budget_http import budget_session
import secret_headers
import test_engine_adapter as fixture


COOKIE = 'session=synthetic-A13-cookie-sentinel'


class LoginHandler(fixture.Server):
    def do_GET(self):
        path = self.path.split('?', 1)[0]
        self.server.auth_seen.append((self.headers['Host'].split(':')[0], path,
                                     self.headers.get('Cookie'), self.headers.get('Authorization')))
        self.server.private_seen.append(self.headers.get('X-Private'))
        if path in ('/same-hop', '/cross-hop'):
            target = '127.0.0.1' if path == '/same-hop' else 'localhost'
            self.send_response(302)
            self.send_header('Location', f'http://{target}:{self.server.server_port}/auth')
            self.send_header('Set-Cookie', 'session=server-value-must-not-replace-browser')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        denied = int(path.rsplit('/', 1)[-1]) if path.startswith('/denied/') else None
        if path != '/public' and (self.headers.get('Cookie') != self.server.expected_cookie or denied):
            self.send_error(denied or 401)
            return
        if path == '/slow-auth':
            self.path = '/shared'
        super().do_GET()


class EngineAuthTests(unittest.TestCase):
    add = fixture.AdapterTests.add
    until = fixture.AdapterTests.until
    terminal = fixture.AdapterTests.terminal

    def setUp(self):
        fixture.AdapterTests.setUp(self)
        self.server.RequestHandlerClass = LoginHandler
        self.server.auth_seen = []
        self.server.private_seen = []
        self.server.expected_cookie = COOKIE
        self.store = secret_headers.SecretHeaders()
        self.store_patch = patch.object(secret_headers, 'STORE', self.store)
        self.store_patch.start()

    def tearDown(self):
        try:
            fixture.AdapterTests.tearDown(self)
        finally:
            self.store_patch.stop()

    def reference(self, cookie=COOKIE):
        return self.store.put('127.0.0.1', {'Cookie': cookie})

    def run_download(self, path='/auth', reference=None, **kwargs):
        reference = reference or self.reference()
        did = self.add(path, headers_ref=reference, connections=2, **kwargs)
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        return did, reference

    def assert_no_secret(self, *values):
        self.assertNotIn(COOKIE, repr(values))
        self.assertNotIn(COOKIE.encode(), self.db.db_path.read_bytes())
        for suffix in ('-wal', '-shm', '-journal'):
            try:
                data = self.db.db_path.with_name(self.db.db_path.name + suffix).read_bytes()
            except FileNotFoundError:
                continue
            self.assertNotIn(COOKIE.encode(), data, 'secret leaked to SQLite sidecar ' + suffix)
        self.assertNotIn(COOKIE, repr(self.adapter.snapshot()))
        self.assertNotIn(COOKIE, repr(self.events))

    def test_bridge_to_adapter_authenticated_range_sha_and_cleanup(self):
        with patch.object(browser_bridge, 'PORT', 0), patch.object(browser_bridge, 'SECRET_HEADERS', self.store), patch(
                'browser_bridge.ensure_config_dir', return_value=self.root), patch.dict(
                'os.environ', {'SDM_ALLOW_LOCAL_TEST_URLS': '1', 'NO_PROXY': '*'}):
            bridge = browser_bridge.BrowserBridge()
            browser_bridge.PORT = bridge.server.server_port
            bridge.start()
            try:
                response = requests.post(f'http://127.0.0.1:{browser_bridge.PORT}/file',
                    headers={'Origin': browser_bridge.ORIGIN, 'Authorization': 'Bearer ' + bridge.token},
                    json={'url': self.url + '/auth', 'filename': 'file.bin', 'cookie': COOKIE}, timeout=5)
                self.assertEqual(response.status_code, 202, response.text)
                request = bridge.pending.get_nowait()
                self.assert_no_secret(request, response.json())
                bridge.decide(request['ticket'], 'start')
                did, reference = self.run_download('/auth', request['headers_ref'])
            finally:
                bridge.stop()
        self.assertIsInstance(self.terminal(did)[0], c.Finished)
        self.assertEqual(hashlib.sha256((self.root / 'file.bin').read_bytes()).digest(), hashlib.sha256(fixture.BODY).digest())
        self.assertTrue(all(cookie == COOKIE for _, _, cookie, _ in self.server.auth_seen))
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        self.assert_no_secret()

    def test_redirect_looks_up_each_hop_and_never_sends_cookie_to_other_host(self):
        for path, expected, last_cookie in (('/same-hop', c.Finished, COOKIE), ('/cross-hop', c.Failed, None)):
            with self.subTest(path=path):
                self.server.auth_seen.clear()
                reference = self.reference()
                with patch.object(self.store, 'get', wraps=self.store.get) as get:
                    did, _ = self.run_download(path, reference, name=path[1:] + '.bin')
                self.assertIsInstance(self.terminal(did)[0], expected)
                self.assertEqual(self.server.auth_seen[-1][2], last_cookie)
                hosts = [call.args[1] for call in get.call_args_list]
                self.assertIn('127.0.0.1', hosts)
                if path == '/cross-hop':
                    self.assertIn('localhost', hosts)
                    event = self.terminal(did)[0]
                    self.assertEqual((event.code, event.next_action), (c.ErrorCode.AUTH_REQUIRED, c.NextAction.CHANGE_URL))
                self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
                self.assert_no_secret()

    def test_401_and_403_require_fresh_url_and_drop_reference(self):
        for status in (401, 403):
            with self.subTest(status=status):
                did, reference = self.run_download('/denied/' + str(status), name=str(status) + '.bin')
                failed = self.terminal(did)[0]
                self.assertEqual((failed.code, failed.next_action), (c.ErrorCode.AUTH_REQUIRED, c.NextAction.CHANGE_URL))
                self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
                self.assert_no_secret(failed)

    def test_pause_keeps_reference_but_cancel_and_remove_drop_it(self):
        did = self.add('/slow-auth', headers_ref=(reference := self.reference()), connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(event, c.Progress) and event.done_bytes for event in self.events))
        self.adapter.submit(c.Pause(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {'Cookie': COOKIE})
        self.adapter.submit(c.Start(did))
        self.until(lambda: self.adapter.records[did].worker is not None)
        self.adapter.submit(c.Cancel(did, keep_parts=True))
        self.until(lambda: len(self.terminal(did)) == 2)
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        held = self.add('/auth', name='held.bin', headers_ref=(held_ref := self.reference()))
        self.adapter.submit(c.Remove(held))
        self.until(lambda: any(isinstance(event, c.Removed) and event.download_id == held for event in self.events))
        self.assertEqual(self.store.get(held_ref, '127.0.0.1'), {})
        self.assert_no_secret()

    def test_expired_reference_gets_auth_required_not_unsupported_command(self):
        reference = self.reference()
        self.store.drop(reference)
        did, _ = self.run_download('/auth', reference)
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.AUTH_REQUIRED)
        self.assert_no_secret()

    def test_unknown_and_ttl_expired_reference_never_reaches_the_wire(self):
        for kind in ('unknown', 'ttl'):
            with self.subTest(kind=kind):
                reference = 'missing-reference' if kind == 'unknown' else self.reference()
                future = time.monotonic() + secret_headers.TTL + 1
                # Replace only this module's clock, not the process-wide time
                # module used by the adapter, budget and test deadlines.
                with patch.object(secret_headers, 'time', SimpleNamespace(monotonic=lambda: future)):
                    did, _ = self.run_download('/auth', reference, name=kind + '.bin')
                failed = self.terminal(did)[0]
                self.assertEqual((failed.code, failed.next_action), (c.ErrorCode.AUTH_REQUIRED, c.NextAction.CHANGE_URL))
                self.assertIsNone(self.server.auth_seen[-1][2])
                self.assertFalse((self.root / (kind + '.bin')).exists())
                self.assert_no_secret()

    def test_budget_wait_cancel_opens_no_socket_and_drops_reference(self):
        reference = self.reference()
        did = self.add('/auth', headers_ref=reference, connections=2)
        with self.budget.reserve(self.url, 2, 2), patch.object(self.store, 'get', wraps=self.store.get) as get:
            self.assertTrue(self.adapter.submit(c.Start(did)).ok)
            self.until(lambda: self.adapter.records[did].task is not None
                       and bool(self.adapter.records[did].task.seen_origins))
            self.assertEqual(get.call_count, 0)
            self.assertEqual(self.server.auth_seen, [])
            self.assertTrue(self.adapter.submit(c.Cancel(did, keep_parts=True)).ok)
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].state, c.State.CANCELLED)
        self.assertEqual(len(self.terminal(did)), 1)
        self.assertEqual(self.server.auth_seen, [])
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        self.assertTrue(all(state['charged'] == state['inflight'] == 0 for state in self.budget.states.values()))

    def test_every_parallel_range_resolves_the_reference_independently(self):
        reference = self.reference()
        with patch.object(self.store, 'get', wraps=self.store.get) as get:
            did, _ = self.run_download('/auth', reference)
        self.assertIsInstance(self.terminal(did)[0], c.Finished)
        ranges = [headers['Range'] for _, headers in self.server.requests]
        self.assertIn('bytes=0-0', ranges)
        self.assertGreaterEqual(len([value for value in ranges if value != 'bytes=0-0']), 2)
        self.assertEqual(len(get.call_args_list), len(self.server.auth_seen))
        self.assertTrue(all(call.args == (reference, '127.0.0.1') for call in get.call_args_list))
        self.assertEqual(hashlib.sha256((self.root / 'file.bin').read_bytes()).digest(), hashlib.sha256(fixture.BODY).digest())
        self.assert_no_secret()

    def test_network_exception_never_exposes_cookie_in_logs_error_or_events(self):
        did = self.add('/auth', headers_ref=(reference := self.reference()), connections=1)
        with patch('requests.adapters.HTTPAdapter.send', side_effect=requests.exceptions.InvalidHeader(COOKIE)), self.assertLogs(
                'SDM', level=logging.ERROR) as captured:
            self.adapter.submit(c.Start(did))
            self.until(lambda: bool(self.terminal(did)))
        self.assert_no_secret(captured.output, self.adapter.records[did].task.error_message)
        self.assertEqual(self.terminal(did)[0].next_action, c.NextAction.RETRY)
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {'Cookie': COOKIE})
        self.adapter.submit(c.Start(did))
        self.until(lambda: len(self.terminal(did)) == 2)
        self.assertIsInstance(self.terminal(did)[-1], c.Finished)
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        self.assert_no_secret()

    def test_reference_is_reloaded_per_request_and_all_secret_names_are_host_bound(self):
        reference = self.store.put('127.0.0.1', {'Cookie': COOKIE, 'Authorization': COOKIE, 'X-Private': COOKIE})
        with budget_session(2, lambda: False, headers_ref=reference) as session:
            with session.get(self.url + '/auth', timeout=3) as response:
                self.assertEqual(response.status_code, 200)
            with session.get(self.url.replace('127.0.0.1', 'localhost') + '/auth', timeout=3) as response:
                self.assertEqual(response.status_code, 401)
            self.assertEqual(self.server.auth_seen[-1][2:], (None, None))
            self.assertIsNone(self.server.private_seen[-1])
            self.store.drop(reference)
            with session.get(self.url + '/auth', timeout=3) as response:
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.server.auth_seen[-1][2:], (None, None))
        self.assertIsNone(self.server.private_seen[-1])

    def test_reference_revoked_or_expired_while_waiting_for_budget_is_not_sent(self):
        for expired in (False, True):
            with self.subTest(expired=expired), ExitStack() as stack:
                reference = self.reference()
                waiting = threading.Event()
                statuses = []
                errors = []
                def work():
                    try:
                        with budget_session(2, lambda: False, observer=lambda event, origin: waiting.set() if event == 'waiting' else None,
                                            headers_ref=reference) as session:
                            with session.get(self.url + '/auth', timeout=3) as response:
                                statuses.append(response.status_code)
                    except Exception as error:
                        errors.append(error)
                with self.budget.reserve(self.url, 2, 2):
                    thread = threading.Thread(target=work, daemon=True)
                    thread.start()
                    try:
                        self.assertTrue(waiting.wait(2))
                    finally:
                        if expired:
                            future = time.monotonic() + secret_headers.TTL + 1
                            stack.enter_context(patch.object(secret_headers, 'time', SimpleNamespace(monotonic=lambda: future)))
                        else:
                            self.store.drop(reference)
                thread.join(4)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(statuses, [401])
                self.assertIsNone(self.server.auth_seen[-1][2])

    def test_change_url_transfers_reference_only_after_success(self):
        old = self.reference()
        did = self.add('/auth', headers_ref=old)
        self.until(lambda: self.adapter.records[did].inserted)
        rejected = self.reference('session=wrong')
        reply = self.adapter.submit(c.ChangeUrl(did, self.url + '/auth', headers_ref=rejected))
        self.assertTrue(reply.ok)
        self.until(lambda: any(isinstance(event, c.UrlChecked) and event.operation_id == reply.operation_id for event in self.events))
        self.assertEqual(self.store.get(old, '127.0.0.1'), {'Cookie': COOKIE})
        self.until(lambda: self.store.get(rejected, '127.0.0.1') == {})
        self.assertEqual(self.adapter.records[did].headers_ref, old)
        fresh = self.reference()
        reply = self.adapter.submit(c.ChangeUrl(did, self.url + '/auth', headers_ref=fresh))
        self.until(lambda: any(isinstance(event, c.UrlChecked) and event.operation_id == reply.operation_id and event.ok for event in self.events))
        self.assertEqual(self.store.get(old, '127.0.0.1'), {})
        self.assertEqual(self.adapter.records[did].headers_ref, fresh)
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertIsInstance(self.terminal(did)[0], c.Finished)
        self.assertEqual(self.store.get(fresh, '127.0.0.1'), {})
        self.assert_no_secret()

    def test_authenticated_403_is_not_learned_as_connection_capacity(self):
        with self.budget.connection(self.url, 2) as active:
            self.budget.response(active, 206)
            self.budget.progress(active)
            with budget_session(2, lambda: False, capacity=lambda: True, headers_ref=self.reference()) as session:
                with session.get(self.url + '/denied/403', timeout=3) as response:
                    self.assertEqual(response.status_code, 403)
                    self.assertFalse(response._sdm_capacity_limited)
            self.assertEqual(self.budget.states[active.origin]['limit'], 2)
            self.assertFalse(self.budget.states[active.origin]['learned'])

    def test_change_url_database_failure_drops_only_new_reference(self):
        old = self.reference()
        did = self.add('/auth', headers_ref=old)
        self.until(lambda: self.adapter.records[did].inserted)
        fresh = self.reference()
        with patch.object(self.db, 'update_adapter_source', side_effect=sqlite3.IntegrityError('fixture rejected update')):
            reply = self.adapter.submit(c.ChangeUrl(did, self.url + '/auth', headers_ref=fresh))
            self.until(lambda: any(isinstance(event, c.UrlChecked) and event.operation_id == reply.operation_id and not event.ok for event in self.events))
            self.until(lambda: self.store.get(fresh, '127.0.0.1') == {})
        self.assertEqual(self.adapter.records[did].headers_ref, old)
        self.assertEqual(self.store.get(old, '127.0.0.1'), {'Cookie': COOKIE})
        self.assert_no_secret()

    def test_clear_headers_is_committed_only_after_successful_probe(self):
        reference = self.reference()
        did = self.add('/auth', headers_ref=reference)
        self.until(lambda: self.adapter.records[did].inserted)
        failed = self.adapter.submit(c.ChangeUrl(did, self.url + '/auth', clear_headers=True))
        self.until(lambda: any(isinstance(event, c.UrlChecked) and event.operation_id == failed.operation_id
                               and not event.ok for event in self.events))
        self.assertEqual(self.adapter.records[did].headers_ref, reference)
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {'Cookie': COOKIE})
        checked = self.adapter.submit(c.ChangeUrl(did, self.url + '/public', clear_headers=True))
        self.until(lambda: any(isinstance(event, c.UrlChecked) and event.operation_id == checked.operation_id
                               and event.ok for event in self.events))
        self.assertIsNone(self.adapter.records[did].headers_ref)
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda: bool(self.terminal(did)))
        self.assertIsInstance(self.terminal(did)[0], c.Finished)
        self.assertIsNone(self.server.auth_seen[-1][2])
        self.assertEqual(hashlib.sha256((self.root / 'file.bin').read_bytes()).digest(), hashlib.sha256(fixture.BODY).digest())
        self.assert_no_secret()

    def test_remove_database_failure_keeps_record_and_all_files(self):
        reference = self.reference()
        did = self.add('/auth', headers_ref=reference)
        self.until(lambda: self.adapter.records[did].inserted)
        record = self.adapter.records[did]
        state = record.state
        final = record.path
        part = final.with_name(f'{final.name}.sdm-{did}.part.0')
        final.write_bytes(b'keep final')
        part.write_bytes(b'keep partial')
        with patch.object(self.db, 'delete_download', side_effect=sqlite3.IntegrityError('fixture delete failed')):
            self.assertTrue(self.adapter.submit(c.Remove(did, delete_files=True)).ok)
            self.until(lambda: any(isinstance(event, c.RemoveFailed) and event.download_id == did for event in self.events))
        self.assertIsNotNone(self.db.get_download(did))
        self.assertEqual(record.state, state)
        self.assertEqual(final.read_bytes(), b'keep final')
        self.assertEqual(part.read_bytes(), b'keep partial')
        self.assertFalse(any(isinstance(event, c.Removed) and event.download_id == did for event in self.events))
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        self.assert_no_secret()

    def test_close_revokes_held_and_active_references_after_stopping_workers(self):
        held_ref, active_ref = self.reference(), self.reference()
        held = self.add('/auth', headers_ref=held_ref, name='held-close.bin')
        active = self.add('/slow-auth', headers_ref=active_ref, name='active-close.bin', connections=2)
        self.adapter.submit(c.Start(active))
        self.until(lambda: any(isinstance(event, c.Progress) and event.env.download_id == active
                               and event.done_bytes for event in self.events))
        self.adapter.close()
        self.events.extend(self.adapter.drain())
        for did, reference in ((held, held_ref), (active, active_ref)):
            self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
            worker = self.adapter.records[did].worker
            self.assertFalse(worker and worker.is_alive())
        self.assertEqual(self.terminal(active)[0].state, c.State.PAUSED)
        self.assertEqual(len(self.terminal(active)), 1)
        self.assertFalse(self.adapter.thread.is_alive())
        self.assertTrue(all(state['charged'] == state['inflight'] == 0 for state in self.budget.states.values()))
        self.assert_no_secret()

    def test_queued_cancel_drops_reference_without_starting_network(self):
        reference = self.reference()
        did = self.add('/auth', headers_ref=reference)
        with patch.object(self.adapter, '_queue_ready', return_value=False):
            self.assertTrue(self.adapter.submit(c.Start(did)).ok)
            self.assertTrue(self.adapter.submit(c.Cancel(did)).ok)
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].state, c.State.CANCELLED)
        self.assertEqual(len(self.terminal(did)), 1)
        self.assertEqual(self.server.auth_seen, [])
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})

    def test_active_remove_stops_writer_before_revoking_and_removing_record(self):
        for delete_files in (False, True):
            with self.subTest(delete_files=delete_files):
                reference = self.reference()
                did = self.add('/slow-auth', headers_ref=reference, name=f'remove-{delete_files}.bin', connections=2)
                self.adapter.submit(c.Start(did))
                self.until(lambda: any(isinstance(event, c.Progress) and event.env.download_id == did
                                       and event.done_bytes for event in self.events))
                task = self.adapter.records[did].task
                parts = [data_path(task.dest_path)]
                self.assertTrue(self.adapter.submit(c.Remove(did, delete_files=delete_files)).ok)
                self.until(lambda: any(isinstance(event, c.Removed) and event.download_id == did for event in self.events))
                self.assertFalse(task._worker.is_alive())
                self.assertEqual(len(self.terminal(did)), 1)
                self.assertEqual(self.terminal(did)[0].state, c.State.PAUSED)
                self.assertIsNone(self.db.get_download(did))
                self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
                self.assertEqual(any(path.exists() for path in parts), not delete_files)
                self.assertTrue(all(state['charged'] == state['inflight'] == 0 for state in self.budget.states.values()))
                self.assert_no_secret()

    def test_cookie_never_reaches_log_file_or_live_sqlite_wal(self):
        keeper = sqlite3.connect(self.db.db_path)
        log_path = self.root / 'a13-captured.log'
        handler = logging.FileHandler(log_path, encoding='utf-8')
        logger = logging.getLogger('SDM')
        logger.addHandler(handler)
        try:
            self.assertEqual(keeper.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            keeper.execute('BEGIN')
            keeper.execute('SELECT COUNT(*) FROM downloads').fetchone()
            did = self.add('/auth', headers_ref=self.reference(), connections=1)
            with patch('requests.adapters.HTTPAdapter.send', side_effect=requests.exceptions.InvalidHeader(COOKIE)):
                self.adapter.submit(c.Start(did))
                self.until(lambda: bool(self.terminal(did)))
            handler.flush()
            self.assertTrue(self.db.db_path.with_name(self.db.db_path.name + '-wal').exists())
            self.assert_no_secret(log_path.read_text(encoding='utf-8'), self.adapter.records[did].task.error_message)
        finally:
            logger.removeHandler(handler)
            handler.close()
            keeper.close()

    def test_legacy_task_accepts_reference_and_drops_on_complete_cancel_remove(self):
        task = DownloadTask(31, self.url + '/auth', self.root / 'legacy.bin', 2, headers_ref=(reference := self.reference()))
        task._run()
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertEqual(hashlib.sha256(task.dest_path.read_bytes()).digest(), hashlib.sha256(fixture.BODY).digest())
        self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
        engine = DownloadEngine()
        try:
            waiting = engine.add_task(32, self.url + '/auth', self.root / 'held-legacy.bin', auto_start=False,
                                     headers_ref=(reference := self.reference()))
            engine.remove_task(32)
            self.assertEqual(self.store.get(reference, '127.0.0.1'), {})
            self.assertEqual(waiting.headers, {})
        finally:
            engine.stop_engine()


if __name__ == '__main__':
    unittest.main()
