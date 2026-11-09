"""Contract acceptance: real HTTP/SHA plus deterministic lifecycle races; no UI."""
from contextlib import ExitStack, closing
import hashlib
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import sqlite3
import stat
import threading
import time
import unittest
from unittest.mock import patch
import requests

import engine_contract as c
import engine_adapter as a
from database import DownloadDatabase
from download_storage import data_path
from download_engine import SegmentInfo
from origin_budget import OriginBudget, origin_key


BODY = bytes(range(256)) * 8192


class Server(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError):
            pass  # Expected when the client cancels a keep-alive request.

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers)))
        if self.path.startswith('/missing'):
            self.send_error(404)
            return
        if self.path.startswith('/unauthorized'):
            self.send_error(403)
            return
        if self.path.startswith('/slow-probe'):
            self.server.probe_entered.set()
            self.server.probe_release.wait(5)
        unknown = self.path.startswith('/unknown')
        part = self.headers.get('Range') if not unknown else None
        start, end = 0, len(BODY) - 1
        if part:
            left, right = part.removeprefix('bytes=').split('-')
            start, end = int(left), min(int(right) if right else end, end)
        if self.path.startswith('/retry') and end > start and not self.server.failed_once.is_set():
            self.server.failed_once.set()
            self.send_error(503)
            return
        self.send_response(206 if part else 200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('ETag', '"adapter-test"')
        if not unknown:
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(end - start + 1))
        else:
            self.send_header('Connection', 'close')
            self.close_connection = True
        if part:
            self.send_header('Content-Range', f'bytes {start}-{end}/{len(BODY)}')
        self.end_headers()
        try:
            for pos in range(start, end + 1, 16384):
                self.wfile.write(BODY[pos:min(pos + 16384, end + 1)])
                self.wfile.flush()
                if end > start:
                    time.sleep(.025 if self.path.startswith('/shared') else .008)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.db = IsolatedDatabase(self.root / 'test.db')
        self.budget = OriginBudget(self.root / 'origins.db')
        self.budget_patch = patch('origin_budget.GLOBAL_BUDGET', self.budget)
        self.budget_patch.start()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Server)
        self.server.requests = []
        self.server.probe_entered = threading.Event()
        self.server.probe_release = threading.Event()
        self.server.failed_once = threading.Event()
        self.server.daemon_threads = True
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.adapter = a.EngineAdapter(self.db)
        self.events = []

    def tearDown(self):
        self.server.probe_release.set()
        self.adapter.close()
        self.budget_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(2)
        self.temp.cleanup()

    def add(self, path='/file', name='file.bin', **kwargs):
        reply = self.adapter.submit(c.Add(self.url + path, str(self.root), name, **kwargs))
        self.assertTrue(reply.ok, reply)
        return reply.download_id

    def until(self, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.events.extend(self.adapter.drain())
            if predicate():
                return
            time.sleep(.01)
        self.fail('Timed out waiting for contract event: ' + repr(self.events[-8:]))

    def terminal(self, did, run=None):
        return [v for v in self.events if hasattr(v, 'env') and v.env.download_id == did
                and (run is None or v.env.run_id == run) and
                (isinstance(v, (c.Failed, c.Finished)) or isinstance(v, c.StateChanged)
                 and v.state in (c.State.PAUSED, c.State.CANCELLED))]

    def _assert_external_admission_blocks_preparation(self, maximum, queue_limit, kind):
        from queue_rules import default_queue
        from utils import DEFAULT_SETTINGS
        queue=default_queue();queue['limit']=queue_limit
        self.adapter.close()
        self.adapter=a.EngineAdapter(self.db,max_concurrent=maximum,
            settings=dict(DEFAULT_SETTINGS,download_dir=str(self.root),queues=[queue]))
        key=(kind,'occupied')
        self.assertTrue(self.adapter.reserve_external(key,queue['name']))
        try:
            did=self.add(name='waiting.bin')
            # Add is asynchronous: wait for its entire action, not just the first INSERT.
            initialized=threading.Event()
            with self.adapter.condition:
                self.adapter.actions.append((self.adapter.records[did],initialized.set))
                self.adapter.condition.notify_all()
            self.assertTrue(initialized.wait(3),'initial Add action must finish before counting scheduler writes')
            with patch.object(self.adapter,'_insert',wraps=self.adapter._insert) as insert, \
                 patch.object(self.db,'update_adapter_source',wraps=self.db.update_adapter_source) as source, \
                 patch.object(self.adapter,'_save_settings',wraps=self.adapter._save_settings) as save, \
                 patch.object(a,'_Task',wraps=a._Task) as task:
                self.assertTrue(self.adapter.submit(c.Start(did)).ok)
                self.until(lambda:any(isinstance(e,c.StateChanged) and e.env.download_id==did
                                      and e.state==c.State.QUEUED for e in self.events))
                time.sleep(.3)  # six scheduler turns must do no preparation or SQLite writes.
                self.assertEqual((insert.call_count,source.call_count,save.call_count,task.call_count),(0,0,0,0))
                self.assertEqual(self.server.requests,[])
        finally:self.adapter.release_external(key)
        self.until(lambda:bool(self.terminal(did)))
        self.assertIsInstance(self.terminal(did)[0],c.Finished)
        self.assertEqual(hashlib.sha256((self.root/'waiting.bin').read_bytes()).digest(),hashlib.sha256(BODY).digest())

    def test_external_slot_at_global_capacity_causes_no_http_database_writes(self):
        self._assert_external_admission_blocks_preparation(1,3,'media')

    def test_external_slot_at_queue_capacity_causes_no_http_database_writes(self):
        self._assert_external_admission_blocks_preparation(3,1,'torrent')

    def _assert_post_rate_limit(self, per_file):
        from queue_rules import default_queue
        from utils import DEFAULT_SETTINGS
        payload=b'POST result fixture '*32768
        queue=default_queue();queue['speed_limit_kbs']=0 if per_file else 256
        self.adapter.apply_settings(dict(DEFAULT_SETTINGS,download_dir=str(self.root),queues=[queue]))
        requests_seen=[]
        def post(handler):
            body=handler.rfile.read(int(handler.headers.get('Content-Length','0')))
            requests_seen.append((handler.command,body==b'field=fixture'))
            handler.send_response(200);handler.send_header('Content-Length',str(len(payload)))
            handler.send_header('Content-Type','application/octet-stream');handler.end_headers()
            handler.wfile.write(payload)
        charged=[]
        consume_limits=a._Task._consume_limits
        def consume_once(task,size):
            charged.append(size)
            return consume_limits(task,size)
        with patch.object(Server,'do_POST',post,create=True), patch.object(a._Task,'_consume_limits',consume_once):
            reply=self.adapter.submit(c.Add(self.url+'/form',str(self.root),'result.bin',connections=1,
                method='POST',body=b'field=fixture',speed_limit_bps=256*1024 if per_file else 0))
            self.assertTrue(reply.ok,reply)
            start=time.monotonic();self.adapter.submit(c.Start(reply.download_id))
            self.until(lambda:bool(self.terminal(reply.download_id)),timeout=12)
            elapsed=time.monotonic()-start
        terminal=self.terminal(reply.download_id)[0]
        self.assertIsInstance(terminal,c.Finished)
        self.assertGreaterEqual(elapsed,len(payload)/(256*1024)-.45)
        self.assertLess(elapsed,10,'a response must not pay for the same limiter twice')
        self.assertEqual(sum(charged),len(payload),'per-download and queue credit must cover each response byte once')
        self.assertEqual(requests_seen,[('POST',True)])
        self.assertEqual(self.server.requests,[],'POST must not issue a GET probe')
        self.assertEqual(hashlib.sha256((self.root/'result.bin').read_bytes()).digest(),hashlib.sha256(payload).digest())

    def test_post_respects_per_download_rate_without_replaying_request(self):
        self._assert_post_rate_limit(True)

    def test_post_respects_queue_rate_without_replaying_request(self):
        self._assert_post_rate_limit(False)

    def test_add_is_held_reply_before_events_http_sha_and_sequence(self):
        did = self.add(connections=4)
        self.until(lambda: self.db.get_download(did) is not None)
        self.assertEqual(self.server.requests, [])
        reply = self.adapter.submit(c.Start(did))
        duplicate = self.adapter.submit(c.Start(did))
        self.assertEqual(duplicate.run_id, reply.run_id)
        self.until(lambda: bool(self.terminal(did)))
        end = self.terminal(did)
        self.assertEqual(len(end), 1)
        self.assertIsInstance(end[0], c.Finished)
        self.assertFalse(end[0].verified)  # The server provided no expected hash.
        self.assertEqual(hashlib.sha256((self.root / 'file.bin').read_bytes()).digest(), hashlib.sha256(BODY).digest())
        run = [v for v in self.events if hasattr(v, 'env')]
        self.assertEqual([v.env.seq for v in run], list(range(1, len(run) + 1)))
        self.assertLess(self.events.index(reply), self.events.index(run[0]))
        progress = [v for v in run if isinstance(v, c.Progress)]
        self.assertTrue(any(p.connections_open > 1 for p in progress))
        for p in progress:
            self.assertEqual(p.done_bytes, sum(s.pos - s.start for s in p.segments))
            self.assertTrue(all(s.start <= s.pos <= s.end for s in p.segments))
            self.assertTrue(all(o.open_total <= o.limit for o in p.origins))
        self.assertEqual(self.adapter.snapshot()[0].state, c.State.FINISHED)
        time.sleep(.08)
        self.assertEqual(self.adapter.drain(), ())

    def test_pause_waits_for_worker_checkpoint_and_immediate_start_is_busy(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.assertTrue(self.adapter.submit(c.Pause(did)).ok)
        self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.BUSY)
        self.until(lambda: bool(self.terminal(did)))
        paused = self.terminal(did)[0]
        self.assertEqual(paused.state, c.State.PAUSED)
        self.assertGreater(paused.done_bytes, 0)
        row = self.db.get_download(did)
        self.assertEqual(row['downloaded_bytes'], paused.done_bytes)
        from download_checkpoint import checkpoint_path
        checkpoint = checkpoint_path(self.root / 'file.bin', did)
        self.assertTrue(checkpoint.exists())
        self.assertFalse(self.adapter.records[did].worker and self.adapter.records[did].worker.is_alive())
        self.until(lambda: not self.adapter.records[did].stopping)
        reply = self.adapter.submit(c.Start(did))
        self.assertTrue(reply.ok)
        self.assertEqual(reply.run_id, paused.env.run_id + 1)
        self.until(lambda: bool(self.terminal(did, reply.run_id)))
        self.assertIsInstance(self.terminal(did, reply.run_id)[0], c.Finished)
        self.assertEqual((self.root / 'file.bin').read_bytes(), BODY)

    def test_cancel_keep_then_remove_files_and_single_terminal(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.assertTrue(self.adapter.submit(c.Cancel(did, keep_parts=True)).ok)
        self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].state, c.State.CANCELLED)
        self.assertTrue(list(self.root.glob('*.sdmpart')))
        self.until(lambda: not self.adapter.records[did].stopping)
        self.assertTrue(self.adapter.submit(c.Remove(did, delete_files=True)).ok)
        self.until(lambda: any(isinstance(v, c.Removed) for v in self.events))
        self.assertIsNone(self.db.get_download(did))
        self.assertFalse(list(self.root.glob('*.sdmpart')))
        self.assertEqual(len(self.terminal(did)), 1)
        self.assertEqual(self.adapter.snapshot(), ())

    def test_cancel_delete_finishes_cleanup_before_event(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.adapter.submit(c.Cancel(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].state, c.State.CANCELLED)
        self.assertFalse(list(self.root.glob('*.sdmpart')))
        self.until(lambda: not self.adapter.records[did].stopping)
        self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.UNSUPPORTED)

    def test_unknown_size_single_stream_and_not_found_is_typed(self):
        did = self.add('/unknown', connections=8)
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        progress = [v for v in self.events if isinstance(v, c.Progress) and v.segments]
        self.assertTrue(progress)
        self.assertTrue(all(v.total_bytes is None and v.segments[0].end is None for v in progress))
        self.assertEqual((self.root / 'file.bin').read_bytes(), BODY)
        missing = self.add('/missing', 'missing.bin')
        self.adapter.submit(c.Start(missing))
        self.until(lambda: bool(self.terminal(missing)))
        self.assertEqual(self.terminal(missing)[0].code, c.ErrorCode.NOT_FOUND)

    def test_change_url_async_operation_reply_no_run_and_no_unverified_storage(self):
        did = self.add('/missing')
        old = self.adapter.records[did].url
        reply = self.adapter.submit(c.ChangeUrl(did, self.url + '/slow-probe'))
        self.assertTrue(reply.ok)
        self.assertTrue(self.server.probe_entered.wait(2))
        self.assertEqual(self.adapter.records[did].url, old)
        self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.BUSY)
        self.server.probe_release.set()
        self.until(lambda: any(isinstance(v, c.UrlChecked) for v in self.events))
        checked = next(v for v in self.events if isinstance(v, c.UrlChecked))
        self.assertTrue(checked.ok)
        self.assertEqual(checked.operation_id, reply.operation_id)
        self.assertFalse(hasattr(checked, 'env'))
        self.assertLess(self.events.index(reply), self.events.index(checked))
        self.assertEqual(self.adapter.records[did].url, self.url + '/slow-probe')
        self.adapter.submit(c.ChangeUrl(did, self.url + '/missing'))
        self.until(lambda: sum(isinstance(v, c.UrlChecked) for v in self.events) == 2)
        self.assertEqual(self.adapter.records[did].url, self.url + '/slow-probe')

    def test_change_url_failure_keeps_typed_http_error(self):
        did = self.add()
        self.adapter.submit(c.ChangeUrl(did, self.url + '/missing'))
        self.until(lambda: any(isinstance(v, c.UrlChecked) for v in self.events))
        event = next(v for v in self.events if isinstance(v, c.UrlChecked))
        self.assertFalse(event.ok)
        self.assertEqual(event.code, c.ErrorCode.NOT_FOUND)

    def test_change_url_database_failure_keeps_old_source_and_settings(self):
        did = self.add()
        self.until(lambda: 'adapter' in json.loads(self.db.get_download(did)['options_json'])
                   if self.db.get_download(did) else False)
        old = self.db.get_download(did)
        with closing(self.db._get_connection()) as connection, connection:
            connection.execute('''CREATE TRIGGER reject_options BEFORE UPDATE OF options_json ON downloads
                                  BEGIN SELECT RAISE(ABORT, 'controlled settings write failure'); END''')
        try:
            self.adapter.submit(c.ChangeUrl(did, self.url + '/replacement'))
            self.until(lambda: any(isinstance(v, c.UrlChecked) for v in self.events))
        finally:
            with closing(self.db._get_connection()) as connection, connection:
                connection.execute('DROP TRIGGER reject_options')
        event = next(v for v in self.events if isinstance(v, c.UrlChecked))
        self.assertFalse(event.ok)
        self.assertEqual(self.adapter.records[did].url, old['url'])
        row = self.db.get_download(did)
        self.assertEqual((row['url'], row['options_json']), (old['url'], old['options_json']))

    def test_change_url_success_updates_snapshot_without_new_run_or_sequence(self):
        did = self.add('/unauthorized')
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)) and not self.adapter.records[did].worker)
        before = next(v for v in self.adapter.snapshot() if v.download_id == did)
        self.assertEqual(before.next_action, c.NextAction.CHANGE_URL)
        self.adapter.submit(c.ChangeUrl(did, self.url + '/replacement'))
        self.until(lambda: any(isinstance(v, c.UrlChecked) for v in self.events))
        event = next(v for v in self.events if isinstance(v, c.UrlChecked))
        self.assertTrue(event.ok)
        after = next(v for v in self.adapter.snapshot() if v.download_id == did)
        self.assertEqual(after.next_action, c.NextAction.RETRY)
        self.assertEqual((after.run_id, after.seq), (before.run_id, before.seq))

    def test_secrets_memory_only_and_failed_validation_does_not_consume_handle(self):
        secret = 'adapter-secret-sentinel'
        handle = self.adapter.register_headers({'Cookie': secret, 'Authorization': secret})
        invalid = self.adapter.submit(c.Add(self.url + '/file', str(self.root), '../bad', headers_ref=handle))
        self.assertFalse(invalid.ok)
        did = self.add('/file?signature=' + secret, headers_ref=handle)
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertTrue(any(h.get('Cookie') == secret for _, h in self.server.requests))
        self.assertNotIn(secret, repr(self.events))
        self.assertNotIn(secret.encode(), self.db.db_path.read_bytes())
        self.assertEqual(self.adapter.records[did].headers, {})
        self.assertEqual(self.adapter.records[did].task.headers, {})

    def test_progress_coalesces_fake_clock_and_terminal_never_waits(self):
        did = self.add()
        self.until(lambda: self.adapter.records[did].inserted)
        now = [0.]
        self.adapter.clock = lambda: now[0]
        with self.adapter.condition:
            record = self.adapter.records[did]
            record.run_id, record.terminal = 1, False
            for i in range(10000):
                self.adapter.pending_progress[did] = (1, c.Progress(self.adapter._env(record), i, None, 0, None, 0, 4))
        first = [v for v in self.adapter.drain() if isinstance(v, c.Progress)]
        self.assertEqual([v.done_bytes for v in first], [9999])
        for i in range(1, 25):
            now[0] = i / 100
            with self.adapter.condition:
                self.adapter.pending_progress[did] = (1, c.Progress(self.adapter._env(record), i, None, 0, None, 0, 4))
            self.assertFalse(any(isinstance(v, c.Progress) for v in self.adapter.drain()))
        now[0] = .25
        self.assertEqual(sum(isinstance(v, c.Progress) for v in self.adapter.drain()), 1)
        with self.adapter.condition:
            self.adapter.pending_progress[did] = (2, c.Progress(self.adapter._env(record), 25, None, 0, None, 0, 4))
        self.adapter._event(record, c.StateChanged(self.adapter._env(record), c.State.PAUSED, 26, None), True)
        output = self.adapter.drain()
        self.assertEqual(len(output), 1)
        self.assertEqual(output[0].done_bytes, 26)
        self.assertEqual(output[0].env.seq, 3)
        self.adapter._event(record, c.StateChanged(self.adapter._env(record), c.State.PAUSED), True)
        self.assertEqual(self.adapter.drain(), ())

    def test_coordinator_failure_waits_for_owned_worker_before_terminal(self):
        entered, release = threading.Event(), threading.Event()
        def controlled(task):
            entered.set()
            release.wait(5)
            task.status = 'Duraklatıldı'
        with patch.object(a._Task, '_run', controlled):
            did = self.add()
            self.adapter.submit(c.Start(did))
            self.assertTrue(entered.wait(2))
            task = self.adapter.records[did].task
            try:
                with patch.object(task, 'snapshot', side_effect=RuntimeError('controlled observer failure')):
                    self.until(lambda: task._pause_event.is_set() or bool(self.terminal(did)))
                    self.assertFalse(self.terminal(did), 'Terminal was published while its worker was alive')
                    self.assertIsNotNone(self.adapter.records[did].worker)
                    self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.BUSY)
                    release.set()
                    self.until(lambda: bool(self.terminal(did)))
            finally:
                release.set()
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.INTERNAL_ERROR)
        self.assertEqual(len(self.terminal(did)), 1)

    def test_preference_persistence_error_does_not_end_active_run(self):
        entered, release = threading.Event(), threading.Event()
        def controlled(task):
            entered.set()
            release.wait(5)
            task.status = 'Duraklatıldı'
        with patch.object(a._Task, '_run', controlled):
            did = self.add()
            self.adapter.submit(c.Start(did))
            self.assertTrue(entered.wait(2))
            attempted = threading.Event()
            def refuse(*args, **kwargs):
                attempted.set()
                raise sqlite3.OperationalError('preference write failed')
            try:
                with patch.object(self.db, 'set_options', side_effect=refuse):
                    self.assertTrue(self.adapter.submit(c.SetSpeedLimit(did, 12345)).ok)
                    self.assertTrue(attempted.wait(2))
                    time.sleep(.08)
                    self.events.extend(self.adapter.drain())
                    self.assertFalse(self.terminal(did))
                    self.assertEqual(self.adapter.records[did].task.limiter.rate, 12345)
            finally:
                release.set()

    def test_old_run_callback_is_dropped_and_split_snapshot_uses_unique_bytes(self):
        did = self.add()
        self.until(lambda: self.adapter.records[did].inserted)
        record = self.adapter.records[did]
        record.run_id, record.terminal = 2, False
        task = a._Task(self.adapter, record)
        record.task = task
        task.filesize = 100
        task.segments = [SegmentInfo(9, 0, 49), SegmentInfo(12, 50, 99)]
        task.segments[0].downloaded_bytes = 20
        task.segments[1].downloaded_bytes = 5
        self.assertEqual(task.snapshot()['done_bytes'], 25)
        task.segments[1].end_byte = 74
        task.segments.append(SegmentInfo(13, 75, 99))
        snap = task.snapshot()
        self.assertEqual(snap['done_bytes'], 25)
        self.assertEqual([s.segment_id for s in snap['segments']], [9, 12, 13])
        self.assertEqual([(s.start, s.end) for s in snap['segments']], [(0, 50), (50, 75), (75, 100)])
        stale = a._Task(self.adapter, record)
        stale.run_id = 1
        self.adapter._probed(record, stale)
        self.adapter._event(record, c.StateChanged(c.Envelope(did, 1, 100), c.State.DOWNLOADING))
        self.assertFalse(any(hasattr(v, 'env') for v in self.adapter.drain()))

    def test_budget_zero_wait_is_progress_then_cancel_without_failure(self):
        did = self.add(connections=1)
        with self.budget.connection(self.url, initial=1):
            self.adapter.submit(c.Start(did))
            self.until(lambda: any(isinstance(v, c.Progress) and v.origins for v in self.events))
            self.assertFalse(any(isinstance(v, c.Failed) for v in self.events))
            self.assertEqual(self.server.requests, [])
            self.adapter.submit(c.Cancel(did, keep_parts=True))
            self.until(lambda: bool(self.terminal(did)))
            self.assertEqual(self.terminal(did)[0].state, c.State.CANCELLED)
        self.assertEqual(self.budget.states[origin_key(self.url)]['charged'], 0)

    def test_two_jobs_report_aggregate_origin_budget_and_sha(self):
        with ExitStack() as stack:
            for _ in range(2):
                lease = stack.enter_context(self.budget.connection(self.url, initial=4))
                self.budget.response(lease, 206)
                self.budget.progress(lease)
            denied = stack.enter_context(self.budget.connection(self.url, initial=4))
            self.assertTrue(self.budget.reject(denied))
        first = self.add('/shared', connections=4)
        second = self.add('/shared', name='second.bin', connections=4)
        self.adapter.submit(c.Start(first))
        self.adapter.submit(c.Start(second))
        self.until(lambda: bool(self.terminal(first)) and bool(self.terminal(second)), timeout=12)
        progress = [v for v in self.events if isinstance(v, c.Progress) and v.origins]
        self.assertTrue(any(v.origins[0].open_total == 2 for v in progress))
        self.assertTrue(all(v.origins[0].limit == 2 and v.origins[0].open_total <= 2 for v in progress))
        for name in ('file.bin', 'second.bin'):
            self.assertEqual(hashlib.sha256((self.root / name).read_bytes()).digest(), hashlib.sha256(BODY).digest())

    def test_backoff_is_visible_without_terminal_failure(self):
        did = self.add('/retry', connections=1)
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertTrue(self.server.failed_once.is_set())
        self.assertIsInstance(self.terminal(did)[0], c.Finished)
        progress = [v for v in self.events if isinstance(v, c.Progress)]
        self.assertTrue(any(s.state == c.SegmentState.BACKOFF and s.retry_in_s is not None
                            for p in progress for s in p.segments))
        self.assertEqual((self.root / 'file.bin').read_bytes(), BODY)

    def test_cleanup_failure_is_failed_never_cancelled(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        task = self.adapter.records[did].task
        with open(data_path(task.dest_path), 'rb'):
            self.adapter.submit(c.Cancel(did))
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(len(self.terminal(did)), 1)
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.DISK_ERROR)
        self.assertTrue(list(self.root.glob('*.sdmpart')))

    def removal_fixture(self):
        did = self.add()
        self.until(lambda: self.adapter.records[did].inserted)
        record = self.adapter.records[did]
        task = a._Task(self.adapter, record)
        from download_checkpoint import checkpoint_path
        paths = [checkpoint_path(record.path, did), task.get_part_file(0), task.get_part_file(1), record.path]
        for i, path in enumerate(paths):
            path.write_bytes(bytes([i]) * 100)
        return did, paths

    def removal_failed(self, did):
        return any(isinstance(v, c.RemoveFailed) and v.download_id == did for v in self.events)

    def test_locked_last_file_keeps_every_file_and_record_without_new_run(self):
        did, paths = self.removal_fixture()
        before = self.adapter.snapshot()[0]
        with open(paths[-1], 'rb'):
            reply = self.adapter.submit(c.Remove(did, True))
            self.assertTrue(reply.ok)
            self.until(lambda: self.removal_failed(did))
        event = next(v for v in self.events if isinstance(v, c.RemoveFailed))
        self.assertFalse(hasattr(event, 'env'))
        self.assertEqual(event.code, c.ErrorCode.DISK_ERROR)
        self.assertIsNotNone(self.db.get_download(did))
        self.assertEqual(self.adapter.snapshot()[0], before)
        for i, path in enumerate(paths):
            self.assertEqual(path.read_bytes(), bytes([i]) * 100)
        self.until(lambda: not self.adapter.records[did].stopping)
        self.adapter.submit(c.Remove(did, True))
        self.until(lambda: did not in self.adapter.records)
        self.assertTrue(all(not p.exists() for p in paths))

    def test_readonly_last_file_rolls_back_earlier_delete_marks(self):
        did, paths = self.removal_fixture()
        os.chmod(paths[-1], stat.S_IREAD)
        try:
            self.adapter.submit(c.Remove(did, True))
            self.until(lambda: self.removal_failed(did))
            for i, path in enumerate(paths):
                self.assertEqual(path.read_bytes(), bytes([i]) * 100)
            self.assertIsNotNone(self.db.get_download(did))
        finally:
            os.chmod(paths[-1], stat.S_IWRITE)

    def test_database_delete_error_rolls_back_all_file_marks(self):
        did, paths = self.removal_fixture()
        with patch.object(self.db, 'delete_download', side_effect=sqlite3.OperationalError('not for UI')):
            self.adapter.submit(c.Remove(did, True))
            self.until(lambda: self.removal_failed(did))
        event = next(v for v in self.events if isinstance(v, c.RemoveFailed))
        self.assertEqual(event.code, c.ErrorCode.INTERNAL_ERROR)
        self.assertNotIn('not for UI', event.message)
        self.assertIsNotNone(self.db.get_download(did))
        for i, path in enumerate(paths):
            self.assertEqual(path.read_bytes(), bytes([i]) * 100)

    def test_submit_never_waits_for_sqlite_and_missing_ids_are_rejected(self):
        with self.db._db_lock:
            started = time.monotonic()
            did = self.add()
            self.assertLess(time.monotonic() - started, .1)
            self.assertTrue(self.adapter.submit(c.Start(did)).ok)
            self.assertEqual(self.adapter.submit(c.Pause(99999)).error_code, c.ErrorCode.UNKNOWN_DOWNLOAD)
            self.assertEqual(self.server.requests, [])
        self.until(lambda: bool(self.terminal(did)))

    def test_internal_failure_not_network_and_source_changed_requires_bound_confirmation(self):
        did = self.add()
        self.until(lambda: self.adapter.records[did].inserted)
        with patch.object(a._Task, '_run', side_effect=RuntimeError('not for UI')):
            self.adapter.submit(c.Start(did))
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.INTERNAL_ERROR)
        self.assertNotIn('not for UI', repr(self.events))
        self.until(lambda: self.adapter.records[did].worker is None)
        record = self.adapter.records[did]
        record.error, record.next_action = c.ErrorCode.SOURCE_CHANGED, c.NextAction.CONFIRM_RESTART
        self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.UNSUPPORTED)
        self.assertEqual(self.adapter.submit(c.ConfirmRestart(did, 999)).error_code, c.ErrorCode.UNSUPPORTED)
        reply = self.adapter.submit(c.ConfirmRestart(did, record.run_id))
        self.assertTrue(reply.ok)
        self.until(lambda: bool(self.terminal(did, reply.run_id)))
        self.assertIsInstance(self.terminal(did, reply.run_id)[0], c.Finished)

    def test_live_split_bytes_never_persist_and_invalid_checkpoint_is_distinct(self):
        did = self.add(connections=2)
        self.until(lambda: self.adapter.records[did].inserted)
        record = self.adapter.records[did]
        task = a._Task(self.adapter, record)
        task.filesize = len(BODY)
        task.segments = [SegmentInfo(0, 0, len(BODY) - 1)]
        task.segments[0].downloaded_bytes = 100
        self.assertEqual(task.snapshot()['done_bytes'], 100)
        self.assertEqual(self.db.get_download(did)['downloaded_bytes'], 0)
        from download_checkpoint import checkpoint_path
        checkpoint_path(record.path, did).write_text('{invalid', encoding='utf-8')
        self.adapter.submit(c.Start(did))
        self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.RESUME_STATE_INVALID)
        self.assertTrue(checkpoint_path(record.path, did).exists())

    def test_pending_command_mailbox_is_bounded_when_consumer_stops(self):
        for _ in range(10000):
            self.adapter.submit(c.SetSpeedLimit(None, 0))
        self.assertEqual(len(self.adapter.messages), 1000)
        self.assertEqual(self.adapter.submit(c.SetSpeedLimit(None, 0)).error_code, c.ErrorCode.BUSY)

    def test_settings_survive_restart_without_persisting_secret_url(self):
        did = self.add('/file?signature=ephemeral', speed_limit_bps=12345, connections=2)
        self.until(lambda: self.adapter.records[did].inserted)
        self.adapter.submit(c.SetConnections(did, 3))
        self.until(lambda: json.loads(self.db.get_download(did)['options_json']).get('adapter', {}).get('connections') == 3)
        self.adapter.close()
        self.adapter = a.EngineAdapter(self.db)
        self.assertEqual(self.adapter.records[did].connections, 3)
        self.assertEqual(self.adapter.records[did].speed_limit, 12345)
        self.assertEqual(self.adapter.snapshot()[0].next_action, c.NextAction.CHANGE_URL)
        self.assertEqual(self.adapter.submit(c.Start(did)).error_code, c.ErrorCode.UNSUPPORTED)

    def test_network_error_cannot_leak_signed_query_in_logs_database_or_events(self):
        secret = 'signed-query-do-not-log'
        did = self.add('/file?signature=' + secret)
        with patch('requests.adapters.HTTPAdapter.send', side_effect=requests.ConnectionError(secret)), patch.object(
                a._Task, '_retry_wait'), self.assertLogs('SDM.Engine', level='ERROR') as logged:
            self.adapter.submit(c.Start(did))
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.TRANSIENT_NETWORK)
        self.assertNotIn(secret, repr(logged.output))
        self.assertNotIn(secret, repr(self.events))
        self.assertNotIn(secret.encode(), self.db.db_path.read_bytes())
        self.assertTrue(all(s['charged'] == s['inflight'] == 0 for s in self.budget.states.values()))

    def test_close_persists_accepted_held_job_and_stops_active_writer(self):
        held = self.add(name='held.bin')
        self.adapter.close()
        self.assertIsNotNone(self.db.get_download(held))
        self.assertEqual(self.server.requests, [])
        self.adapter = a.EngineAdapter(self.db)
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.adapter.close()
        row = self.db.get_download(did)
        self.assertEqual(row['status'], 'Duraklatıldı')
        self.assertGreater(row['downloaded_bytes'], 0)
        self.assertTrue(all(s['charged'] == s['inflight'] == 0 for s in self.budget.states.values()))

    def test_cancel_paused_or_failed_is_unsupported_without_second_terminal(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.adapter.submit(c.Pause(did))
        self.until(lambda: bool(self.terminal(did)) and not self.adapter.records[did].stopping)
        before = self.adapter.records[did].run_id
        self.assertEqual(self.adapter.submit(c.Cancel(did)).error_code, c.ErrorCode.UNSUPPORTED)
        self.assertEqual(self.adapter.records[did].run_id, before)
        self.assertEqual(len(self.terminal(did)), 1)
        failed = self.add('/missing', 'missing.bin')
        self.adapter.submit(c.Start(failed))
        self.until(lambda: bool(self.terminal(failed)) and not self.adapter.records[failed].worker)
        self.assertEqual(self.adapter.submit(c.Cancel(failed)).error_code, c.ErrorCode.UNSUPPORTED)
        self.assertTrue(self.adapter.submit(c.Remove(failed, True)).ok)
        self.until(lambda: failed not in self.adapter.records)

    def test_pause_checkpoint_failure_cannot_report_durable_paused(self):
        did = self.add(connections=2)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        task = self.adapter.records[did].task
        with patch.object(task, '_checkpoint', side_effect=OSError(errno.ENOSPC, 'sync failed')):
            self.adapter.submit(c.Pause(did))
            self.until(lambda: bool(self.terminal(did)))
        self.assertEqual(self.terminal(did)[0].code, c.ErrorCode.DISK_FULL)
        self.assertEqual(len(self.terminal(did)), 1)
        self.assertTrue(list(self.root.glob('*.sdmpart')))

    def test_validation_rejects_wrong_types_without_io(self):
        for kwargs in ({'connections': True}, {'connections': 0}, {'connections': 33},
                       {'speed_limit_bps': -1}, {'speed_limit_bps': True}, {'file_name': False},
                       {'file_name': ''}, {'folder': 'bad\0folder'}, {'queue': 'missing'}):
            fields = dict(url=self.url + '/file', folder=str(self.root), file_name='x.bin')
            fields.update(kwargs)
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.adapter.submit(c.Add(**fields)).error_code, c.ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(self.server.requests, [])
        self.assertEqual(self.db.get_all_downloads(), [])
        self.assertEqual(self.adapter.submit(c.Start(True)).error_code, c.ErrorCode.INVALID_ARGUMENT)

    def test_set_connections_after_pause_keeps_checkpoint_layout_and_limits_workers(self):
        # Keep the resumed stream observable beyond the 250 ms publication
        # interval; a completed run correctly drops pending Progress.
        did = self.add('/shared', connections=4)
        self.adapter.submit(c.Start(did))
        self.until(lambda: any(isinstance(v, c.Progress) and v.done_bytes for v in self.events))
        self.adapter.submit(c.Pause(did))
        self.until(lambda: bool(self.terminal(did)) and not self.adapter.records[did].stopping)
        self.assertTrue(self.adapter.submit(c.SetConnections(did, 1)).ok)
        reply = self.adapter.submit(c.Start(did))
        self.assertTrue(reply.ok)
        self.until(lambda: bool(self.terminal(did, reply.run_id)))
        self.assertIsInstance(self.terminal(did, reply.run_id)[0], c.Finished)
        progress = [v for v in self.events if isinstance(v, c.Progress) and v.env.run_id == reply.run_id]
        self.assertTrue(progress)
        self.assertTrue(all(v.connections_target == 1 and v.connections_open <= 1 for v in progress))
        self.assertTrue(any(len(v.segments) == 4 for v in progress))
        self.assertEqual(hashlib.sha256((self.root / 'file.bin').read_bytes()).digest(), hashlib.sha256(BODY).digest())


if __name__ == '__main__':
    unittest.main()
