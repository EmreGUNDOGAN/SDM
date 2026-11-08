"""A1/A2/A10/A11: real HTTP, SQLite and bytes; no real user profile."""
import base64
from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import engine_adapter as a
import engine_contract as c
from database import DownloadDatabase
from download_checkpoint import checkpoint_path
from download_storage import data_path
from origin_budget import OriginBudget


BODY = bytes(range(256)) * 8192


class SourceIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        class Database(DownloadDatabase):
            _instance = None
        self.db = Database(self.root / 'source.db')
        self.budget_patch = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root/'budget.db'))
        self.budget_patch.start()
        self.body, self.etag, self.modified = BODY, '"first"', ''
        self.hash_header = None
        self.body_md5 = False
        self.ignore_if_range = False
        self.mime = 'application/octet-stream'
        self.requests = []
        fixture = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                body, etag, modified = fixture.body, fixture.etag, fixture.modified
                fixture.requests.append(dict(self.headers))
                start, end = 0, len(body)-1
                part = self.headers.get('Range')
                validator = etag if etag and not etag.startswith('W/') else modified
                if not fixture.ignore_if_range and self.headers.get('If-Range') and self.headers['If-Range'] != validator:
                    part = None
                if part:
                    left, right = part.removeprefix('bytes=').split('-')
                    start, end = int(left), min(int(right) if right else end, end)
                self.send_response(206 if part else 200)
                self.send_header('Content-Type', fixture.mime)
                self.send_header('Content-Length', str(end-start+1))
                self.send_header('Accept-Ranges', 'bytes')
                if part:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(body)}')
                if etag:
                    self.send_header('ETag', etag)
                if modified:
                    self.send_header('Last-Modified', modified)
                if fixture.hash_header:
                    self.send_header(*fixture.hash_header)
                if fixture.body_md5:
                    self.send_header('Content-MD5', base64.b64encode(hashlib.md5(body[start:end+1]).digest()).decode())
                self.end_headers()
                try:
                    for pos in range(start, end+1, 16384):
                        self.wfile.write(body[pos:min(pos+16384, end+1)])
                        self.wfile.flush()
                        if end > start:
                            time.sleep(.002)
                except (BrokenPipeError, ConnectionError):
                    pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/file'
        self.adapter = a.EngineAdapter(self.db)
        self.events = []

    def tearDown(self):
        self.adapter.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.budget_patch.stop()
        self.temp.cleanup()

    def until(self, predicate, timeout=12):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            self.events.extend(self.adapter.drain())
            if predicate():
                return
            time.sleep(.01)
        self.fail('Expected source lifecycle event did not arrive')

    def add(self, name='fixture.bin', connections=1):
        reply = self.adapter.submit(c.Add(self.url, str(self.root), name, connections=connections))
        self.assertTrue(reply.ok)
        self.until(lambda: self.db.get_download(reply.download_id) is not None)
        return reply.download_id

    def finish(self, did, command=None):
        reply = self.adapter.submit(command or c.Start(did))
        self.assertTrue(reply.ok)
        def terminals():
            return [e for e in self.events if isinstance(e, (c.Finished, c.Failed))
                    and e.env.download_id == did and e.env.run_id == reply.run_id]
        self.until(terminals)
        self.assertEqual(len(terminals()), 1)
        return terminals()[0]

    def paused(self, connections=1):
        did = self.add(connections=connections)
        self.assertTrue(self.adapter.submit(c.Start(did)).ok)
        self.until(lambda: self.adapter.records[did].task is not None
                   and sum(s.downloaded_bytes for s in self.adapter.records[did].task.segments) >= 65536
                   and sum(bool(s.downloaded_bytes) for s in self.adapter.records[did].task.segments) >= min(2, connections))
        self.assertTrue(self.adapter.submit(c.Pause(did)).ok)
        self.until(lambda: self.adapter.snapshot()[0].state == c.State.PAUSED)
        self.until(lambda: self.adapter.records[did].worker is None)
        self.assertLess(self.adapter.snapshot()[0].done_bytes, len(self.body))
        self.requests.clear()
        return did

    def test_etag_change_preserves_partial_and_requires_bound_restart(self):
        did = self.paused()
        partial = data_path(self.root/'fixture.bin')
        before = partial.read_bytes()
        self.body, self.etag = b'z'*len(BODY), '"second"'
        failed = self.finish(did)
        self.assertIsInstance(failed, c.Failed)
        self.assertEqual(failed.code, c.ErrorCode.SOURCE_CHANGED)
        self.assertEqual(failed.next_action, c.NextAction.CONFIRM_RESTART)
        self.assertEqual(partial.read_bytes(), before)
        self.assertEqual(self.requests[0].get('If-Range'), '"first"')
        self.assertFalse(self.adapter.submit(c.Start(did)).ok)
        self.assertFalse(self.adapter.submit(c.ConfirmRestart(did, failed.env.run_id+1)).ok)
        self.adapter.close()
        self.adapter = a.EngineAdapter(self.db)
        self.events.clear()
        self.assertEqual(self.adapter.records[did].error, c.ErrorCode.SOURCE_CHANGED)
        self.assertFalse(self.adapter.submit(c.Start(did)).ok)
        result = self.finish(did, c.ConfirmRestart(did, failed.env.run_id))
        self.assertIsInstance(result, c.Finished)
        self.assertEqual((self.root/'fixture.bin').read_bytes(), self.body)

    def test_unchanged_validator_survives_database_restart(self):
        did = self.paused()
        metadata = json.loads(self.db.get_download(did)['source_json'])
        self.assertEqual(metadata['etag'], self.etag)
        self.assertEqual(metadata['size'], len(BODY))
        self.adapter.close()
        self.adapter = a.EngineAdapter(self.db)
        self.events.clear()
        self.assertIsInstance(self.finish(did), c.Finished)
        self.assertEqual(self.requests[0].get('If-Range'), self.etag)
        self.assertEqual(hashlib.sha256((self.root/'fixture.bin').read_bytes()).digest(), hashlib.sha256(BODY).digest())

    def test_weak_etag_uses_last_modified(self):
        self.etag, self.modified = 'W/"weak"', 'Mon, 02 Nov 2026 10:00:00 GMT'
        did = self.paused()
        self.assertIsInstance(self.finish(did), c.Finished)
        self.assertEqual(self.requests[0].get('If-Range'), self.modified)

    def test_weak_etag_without_date_never_goes_in_if_range(self):
        self.etag = 'W/"weak"'
        did = self.paused()
        self.assertIsInstance(self.finish(did), c.Finished)
        self.assertTrue(all('If-Range' not in headers for headers in self.requests))

    def test_size_change_and_ignored_if_range_are_source_changed(self):
        for size_change in (False, True):
            with self.subTest(size_change=size_change):
                self.body, self.etag, self.ignore_if_range = BODY, '"first"', False
                # Separate name/record so a previous failed partial is preserved.
                did = self.add(name=f'source-{size_change}.bin')
                self.assertTrue(self.adapter.submit(c.Start(did)).ok)
                self.until(lambda: self.adapter.records[did].task is not None and
                           sum(s.downloaded_bytes for s in self.adapter.records[did].task.segments) >= 65536)
                self.assertTrue(self.adapter.submit(c.Pause(did)).ok)
                self.until(lambda: self.adapter.records[did].state == c.State.PAUSED)
                self.until(lambda: self.adapter.records[did].worker is None)
                self.ignore_if_range = True
                self.body = BODY+b'x' if size_change else BODY
                self.etag = '"second"'
                result = self.finish(did)
                self.assertIsInstance(result, c.Failed)
                self.assertEqual(result.code, c.ErrorCode.SOURCE_CHANGED)

    def test_no_validator_changed_overlap_is_detected(self):
        self.etag = ''
        did = self.paused(connections=2)
        self.body = b'q'*len(BODY)
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.SOURCE_CHANGED)
        self.assertFalse((self.root/'fixture.bin').exists())

    def test_each_restored_interval_is_checked_even_with_same_validator(self):
        did = self.paused(connections=4)
        state = json.loads(checkpoint_path(self.root/'fixture.bin', did).read_text())
        rows = [r for r in state['segments'] if r['downloaded_bytes']]
        self.assertGreater(len(rows), 1)
        last = max(rows, key=lambda r:r['start_byte'])
        position = last['start_byte']+last['downloaded_bytes']-1
        changed = bytearray(BODY)
        changed[position] ^= 255
        self.body = bytes(changed)
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.SOURCE_CHANGED)
        overlap = f"bytes={max(last['start_byte'],position+1-65536)}-{position}"
        self.assertTrue(any(h.get('Range') == overlap for h in self.requests))

    def test_announced_digest_variants_and_partial_md5_verify_actual_bytes(self):
        sha = base64.b64encode(hashlib.sha256(BODY).digest()).decode()
        md5 = base64.b64encode(hashlib.md5(BODY).digest()).decode()
        for header in (('Digest', 'sha-256='+sha), ('x-goog-hash', 'md5='+md5),
                       ('Repr-Digest', 'unknown=:YWJj:, sha-256=:'+sha+':'), None):
            with self.subTest(header=header):
                self.hash_header, self.body_md5 = header, header is None
                did = self.add(name='hash-'+str(len(self.events))+'.bin', connections=3)
                result = self.finish(did)
                self.assertIsInstance(result, c.Finished)
                self.assertTrue(result.verified)
                self.assertEqual(hashlib.sha256(Path(result.path).read_bytes()).digest(), hashlib.sha256(BODY).digest())

    def test_wrong_partial_md5_is_not_treated_as_whole_file_digest(self):
        self.hash_header = ('Content-MD5', base64.b64encode(b'0'*16).decode())
        did = self.add(connections=3)
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.CHECKSUM_MISMATCH)
        self.assertFalse((self.root/'fixture.bin').exists())

    def test_wrong_representation_hash_never_publishes_and_retry_starts_clean(self):
        self.hash_header = ('Repr-Digest', 'sha-256=:'+base64.b64encode(b'0'*32).decode()+':')
        did = self.add()
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.CHECKSUM_MISMATCH)
        self.assertFalse((self.root/'fixture.bin').exists())
        self.assertTrue(data_path(self.root/'fixture.bin').exists())
        self.adapter.close()
        self.adapter = a.EngineAdapter(self.db)
        self.events.clear()
        self.assertEqual(self.adapter.records[did].error, c.ErrorCode.CHECKSUM_MISMATCH)
        self.hash_header = ('Repr-Digest', 'sha-256=:'+base64.b64encode(hashlib.sha256(BODY).digest()).decode()+':')
        result = self.finish(did)
        self.assertIsInstance(result, c.Finished)
        self.assertTrue(result.verified)

    def test_unknown_hash_is_not_reported_verified_and_malformed_hash_is_safe(self):
        self.hash_header = ('Digest', 'unknown=synthetic')
        did = self.add(name='unknown.bin')
        result = self.finish(did)
        self.assertIsInstance(result, c.Finished)
        self.assertFalse(result.verified)
        self.hash_header = ('Repr-Digest', 'sha-256=:synthetic-invalid:')
        did = self.add(name='malformed.bin')
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.PROTOCOL_ERROR)
        self.assertEqual(result.message, a.MESSAGES[c.ErrorCode.PROTOCOL_ERROR])
        self.assertNotIn('synthetic-invalid', repr(result))

    def test_google_crc32c_known_vector(self):
        self.body = b'123456789'
        self.hash_header = ('x-goog-hash', 'crc32c=4waSgw==')
        did = self.add()
        result = self.finish(did)
        self.assertIsInstance(result, c.Finished)
        self.assertTrue(result.verified)
        self.assertEqual(Path(result.path).read_bytes(), b'123456789')

    def test_resume_uses_database_validator_for_pre_identity_checkpoint(self):
        did = self.paused()
        path = checkpoint_path(self.root/'fixture.bin', did)
        checkpoint = json.loads(path.read_text())
        checkpoint.pop('source')
        path.write_text(json.dumps(checkpoint))
        self.adapter.close()
        self.adapter = a.EngineAdapter(self.db)
        self.events.clear()
        result = self.finish(did)
        self.assertIsInstance(result, c.Finished)
        self.assertEqual(self.requests[0].get('If-Range'), self.etag)
        self.assertEqual(Path(result.path).read_bytes(), BODY)

    def test_corrupt_identity_stays_local_and_failure_message_is_from_table(self):
        did = self.paused()
        path = checkpoint_path(self.root/'fixture.bin', did)
        checkpoint = json.loads(path.read_text())
        checkpoint['source']['etag'] = 'synthetic-private-value\r\n'
        path.write_text(json.dumps(checkpoint))
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.RESUME_STATE_INVALID)
        self.assertEqual(result.message, a.MESSAGES[c.ErrorCode.RESUME_STATE_INVALID])
        self.assertNotIn('synthetic-private-value', repr(result))
        self.assertFalse(self.requests)

    def test_corrupt_database_identity_is_rejected_without_network(self):
        did = self.add()
        self.db.set_source_metadata(did, dict(size=10, hashes={'synthetic-private-value':'bad'}))
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.RESUME_STATE_INVALID)
        self.assertEqual(result.message, a.MESSAGES[c.ErrorCode.RESUME_STATE_INVALID])
        self.assertFalse(self.requests)

    def test_resumed_overlap_rejects_wrong_body_md5(self):
        self.body_md5 = True
        did = self.paused()
        self.body_md5 = False
        self.hash_header = ('Content-MD5', base64.b64encode(b'0'*16).decode())
        result = self.finish(did)
        self.assertIsInstance(result, c.Failed)
        self.assertEqual(result.code, c.ErrorCode.CHECKSUM_MISMATCH)

    def test_cancel_during_real_crc_verification_keeps_partial_without_finished(self):
        self.body = BODY*2
        self.hash_header = ('x-goog-hash', 'crc32c=AAAAAA==')
        did = self.add(connections=4)
        reply = self.adapter.submit(c.Start(did))
        self.assertTrue(reply.ok)
        self.until(lambda: self.adapter.records[did].state == c.State.VERIFYING)
        started = time.monotonic()
        self.assertTrue(self.adapter.submit(c.Cancel(did, keep_parts=True)).ok)
        self.assertLess(time.monotonic()-started, .25)
        self.until(lambda: self.adapter.snapshot()[0].state == c.State.CANCELLED)
        self.assertFalse(any(isinstance(e, (c.Finished, c.Failed)) and e.env.download_id == did for e in self.events))
        self.assertTrue(data_path(self.root/'fixture.bin').exists())
        self.assertFalse((self.root/'fixture.bin').exists())

    def test_old_database_schema_expands_without_losing_records(self):
        path = self.root/'old-schema.db'
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE downloads (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT, '
                         'filename TEXT, filepath TEXT, filesize INTEGER, downloaded_bytes INTEGER, '
                         'status TEXT, date_added TEXT, date_completed TEXT, category TEXT, '
                         'num_connections INTEGER, headers TEXT, error_message TEXT, download_type TEXT)')
            conn.execute('INSERT INTO downloads(url,filename,filepath,downloaded_bytes) VALUES(?,?,?,?)',
                         ('https://example.test/file', 'old.bin', 'old.bin', 321))
        class OldDatabase(DownloadDatabase):
            _instance = None
        db = OldDatabase(path)  # Real migration preparation; no template shortcut.
        row = db.get_download(1)
        self.assertEqual(row['downloaded_bytes'], 321)
        self.assertEqual(json.loads(row['source_json']), {})
        metadata = dict(etag='"fixture"', last_modified='', size=123, hashes={})
        db.set_source_metadata(1, metadata)
        db._init_db()  # Repeated preparation is idempotent.
        self.assertEqual(json.loads(db.get_download(1)['source_json']), metadata)

    def test_html_header_and_signature_block_binary_but_html_file_is_allowed(self):
        for mime in ('text/html; charset=utf-8', 'application/octet-stream'):
            with self.subTest(mime=mime):
                self.mime, self.body = mime, b'\xef\xbb\xbf  <!DOCTYPE html><html>fixture login</html>'
                did = self.add(name='bad'+str(len(self.events))+'.zip')
                result = self.finish(did)
                self.assertIsInstance(result, c.Failed)
                self.assertEqual(result.code, c.ErrorCode.WEB_PAGE)
        did = self.add(name='page.html')
        self.assertIsInstance(self.finish(did), c.Finished)
        self.assertEqual((self.root/'page.html').read_bytes(), self.body)
