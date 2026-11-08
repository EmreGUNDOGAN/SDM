import hashlib
from contextlib import closing
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from download_engine import DownloadTask, SegmentInfo
from download_checkpoint import checkpoint_path, write_checkpoint
from download_storage import data_path, SparseData
from download_cleanup import delete_download_files

DATA = b'SDM test payload' * 10000


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        start, end = map(int, self.headers['Range'].split('=')[1].split('-'))
        body = DATA[start:end + 1]
        self.send_response(200 if self.path == '/ignored' else 206)
        self.send_header('Content-Range', f'bytes {start}-{end}/{len(DATA)}')
        if self.path == '/short' and (start != 0 or end != 0):
            body = body[:-1]
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class DownloadSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def download(self, route):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'result.bin'
            task = DownloadTask(1, f'http://127.0.0.1:{self.server.server_port}/{route}', target, 4)
            if route == 'ignored':
                task.filesize = len(DATA)
                task.supports_ranges = True
            with patch('download_engine.time.sleep'):
                task._run()
            return task.status, target.read_bytes() if target.exists() else None

    def test_parallel_download_is_exact(self):
        self.assertEqual(self.download('valid'), ('Tamamlandı', DATA))

    def test_ignored_range_never_publishes_file(self):
        self.assertEqual(self.download('ignored'), ('Hata', None))

    def test_truncated_response_never_publishes_file(self):
        self.assertEqual(self.download('short'), ('Hata', None))


class CheckpointTests(unittest.TestCase):
    def prepared(self, folder):
        task = DownloadTask(7, 'https://example.invalid/file', Path(folder) / 'file.bin', 1)
        task.filesize = 1024
        task.supports_ranges = True
        task.status = 'İndiriliyor'
        task.segments = [SegmentInfo(0, 0, 1023)]
        return task

    def test_data_sync_then_atomic_record_then_durable_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.prepared(folder)
            events = []
            actual_fsync, actual_replace = os.fsync, os.replace
            with open(task.get_part_file(0), 'wb') as handle:
                task._part_files[0] = handle
                handle.write(b'x' * 512)
                task.segments[0].downloaded_bytes = 512

                def sync(fd):
                    if fd == handle.fileno():
                        # flush happened before fsync; data is visible to another handle.
                        self.assertEqual(task.get_part_file(0).read_bytes(), b'x' * 512)
                        events.append('data-fsync')
                    else:
                        events.append('record-fsync')
                    actual_fsync(fd)

                def replace(source, target):
                    self.assertEqual(events, ['data-fsync', 'record-fsync'])
                    actual_replace(source, target)
                    events.append('record-replace')

                task.progress_callback = lambda did, received, *_: events.append(('progress', received))
                with patch('download_engine.os.fsync', side_effect=sync), patch(
                        'download_checkpoint.os.replace', side_effect=replace):
                    task._notify_progress(force=True)
                self.assertEqual(events, ['data-fsync', 'record-fsync', 'record-replace', ('progress', 512)])
                handle.write(b'y' * 512)
                task.segments[0].downloaded_bytes = 1024
                task._last_report = 0
                task._notify_progress()  # Before the next two-second checkpoint.
                self.assertEqual(events[-1], ('progress', 512))
                self.assertEqual(task.transfer_snapshot()['rows'][0]['received'], 1024)
                del task._part_files[0]

    def test_failed_data_or_metadata_sync_preserves_previous_record(self):
        for failure in ('data', 'metadata', 'replace'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                task = self.prepared(folder)
                task.get_part_file(0).write_bytes(b'a' * 512)
                task.segments[0].downloaded_bytes = 512
                task._checkpoint(force=True)
                path = checkpoint_path(task.dest_path, task.download_id)
                previous = path.read_bytes()
                task.get_part_file(0).write_bytes(b'a' * 1024)
                task.segments[0].downloaded_bytes = 1024
                actual = os.fsync
                calls = []

                def sync(fd):
                    calls.append(fd)
                    if len(calls) == (1 if failure == 'data' else 2):
                        raise OSError('injected sync failure')
                    actual(fd)

                mocked = patch('download_checkpoint.os.replace', side_effect=OSError('injected replace failure')) if failure == 'replace' else patch('download_engine.os.fsync', side_effect=sync)
                with mocked, self.assertRaises(OSError):
                    task._checkpoint(force=True)
                self.assertEqual(path.read_bytes(), previous)
                self.assertEqual(task._durable_bytes, 512)
                self.assertFalse(path.with_name(path.name + '.tmp').exists())

    def test_completion_sync_failure_never_publishes_or_deletes_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.prepared(folder)
            task.storage = SparseData(task.dest_path)
            task.storage.open(1024)
            self.addCleanup(task.storage.close)
            task.storage.write(0, b'x' * 1024)
            task.segments[0].downloaded_bytes = 1024
            task._checkpoint(force=True)
            with patch('download_engine.os.fsync', side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):
                    task._finalize_storage()
            self.assertFalse(task.dest_path.exists())
            self.assertTrue(data_path(task.dest_path).exists())
            self.assertTrue(checkpoint_path(task.dest_path, task.download_id).exists())
            task.storage.close()

    def test_cleanup_removes_only_own_checkpoint_and_temporary(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.prepared(folder)
            path = checkpoint_path(task.dest_path, task.download_id)
            other = checkpoint_path(task.dest_path, task.download_id + 1)
            for p in (path, path.with_name(path.name + '.tmp'), other):
                p.write_bytes(b'fixture')
            task.get_part_file(0).write_bytes(b'partial')
            delete_download_files({'id': 7, 'filepath': str(task.dest_path)})
            self.assertFalse(path.exists())
            self.assertFalse(path.with_name(path.name + '.tmp').exists())
            self.assertFalse(task.get_part_file(0).exists())
            self.assertEqual(other.read_bytes(), b'fixture')


class CheckpointHTTPTests(unittest.TestCase):
    """Real Range responses and SHA checks, without a UI or user profile."""
    @classmethod
    def setUpClass(cls):
        cls.data = bytes(range(256)) * 16384
        cls.ranges = []

        class SlowHandler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                raw = self.headers.get('Range') if self.path != '/single' else None
                start, end = map(int, raw.split('=')[1].split('-')) if raw else (0, len(cls.data) - 1)
                cls.ranges.append((start, end))
                self.send_response(206 if raw else 200)
                if raw:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(cls.data)}')
                self.send_header('Content-Length', str(end - start + 1))
                self.end_headers()
                try:
                    for offset in range(start, end + 1, 16384):
                        self.wfile.write(cls.data[offset:min(offset + 16384, end + 1)])
                        if self.path == '/slow':
                            time.sleep(.05)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), SlowHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(5)

    def setUp(self):
        self.ranges.clear()

    def task(self, folder, conns=4, route='fast', did=7):
        task = DownloadTask(did, f'http://127.0.0.1:{self.server.server_port}/{route}',
                            Path(folder) / 'file.bin', conns)
        task.status = 'İndiriliyor'
        return task

    def assert_complete(self, task):
        task._run()
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertEqual(hashlib.sha256(task.dest_path.read_bytes()).digest(),
                         hashlib.sha256(self.data).digest())
        self.assertFalse(checkpoint_path(task.dest_path, task.download_id).exists())

    def test_resume_trims_uncommitted_tail_and_ignores_unpublished_tmp(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.task(folder, 1)
            task.filesize = len(self.data)
            task.supports_ranges = True
            segment = SegmentInfo(0, 0, len(self.data) - 1)
            segment.downloaded_bytes = 65536
            task.get_part_file(0).write_bytes(self.data[:65536] + b'bad tail')
            path = checkpoint_path(task.dest_path, 7)
            write_checkpoint(path, len(self.data), [segment.to_dict()])
            path.with_name(path.name + '.tmp').write_text('incomplete', encoding='utf-8')
            self.assert_complete(task)
            # A2 verifies the durable prefix before appending new data.
            self.assertEqual(self.ranges, [(0, 65535), (65536, len(self.data) - 1)])

    def test_legacy_parts_are_adopted_and_synced_before_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.task(folder, 1)
            task.resume_legacy_parts = True
            task.dest_path.with_name('file.bin.part.0').write_bytes(self.data[:65536])
            self.assert_complete(task)
            self.assertIn((65536, len(self.data) - 1), self.ranges)

    def test_no_range_restarts_instead_of_trusting_old_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.task(folder, route='single')
            task.get_part_file(0).write_bytes(b'partial')
            checkpoint_path(task.dest_path, 7).write_text('old layout', encoding='utf-8')
            self.assert_complete(task)
            self.assertFalse(task.supports_ranges)

    def test_invalid_or_short_checkpoint_preserves_data_and_stops(self):
        for case in ('invalid', 'short', 'layout', 'missing'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as folder:
                task = self.task(folder, 1)
                part = task.get_part_file(0)
                if case != 'missing':
                    part.write_bytes(b'preserve')
                segment = SegmentInfo(0, 0, len(self.data) - 1)
                segment.downloaded_bytes = 65536
                path = checkpoint_path(task.dest_path, 7)
                write_checkpoint(path, len(self.data), [segment.to_dict()])
                if case == 'invalid':
                    path.write_text('{', encoding='utf-8')
                if case == 'layout':
                    task.num_connections = 4
                previous = path.read_bytes()
                task._run()
                self.assertEqual(task.status, 'Hata')
                self.assertFalse(task.dest_path.exists())
                self.assertEqual(path.read_bytes(), previous)
                if case != 'missing':
                    self.assertEqual(part.read_bytes(), b'preserve')

    def test_periodic_pause_resume_multisegment_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.task(folder, 4, 'slow')
            observed = []

            def pause_after_periodic(did, received, *_):
                observed.append(received)
                if 0 < received < len(self.data):
                    task.pause()

            task.progress_callback = pause_after_periodic
            task._run()
            self.assertEqual(task.status, 'Duraklatıldı')
            self.assertTrue(any(0 < count < len(self.data) for count in observed))
            path = checkpoint_path(task.dest_path, 7)
            rows = json.loads(path.read_text(encoding='utf-8'))['segments']
            self.assertEqual(sum(row['downloaded_bytes'] for row in rows), observed[-1])
            self.assertEqual(data_path(task.dest_path).stat().st_size, len(self.data))
            with open(data_path(task.dest_path), 'rb') as handle:
                for row in rows:
                    handle.seek(row['start_byte'])
                    self.assertEqual(handle.read(row['downloaded_bytes']), self.data[row['start_byte']:row['start_byte']+row['downloaded_bytes']])
            self.assert_complete(self.task(folder))

    def test_storage_failure_stops_without_completion_or_network_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            task = self.task(folder)
            synced = []
            actual = os.fsync

            def sync(fd):
                synced.append(fd)
                if sum(segment.downloaded_bytes for segment in task.segments):
                    raise OSError('injected disk failure')
                actual(fd)

            with patch('download_engine.os.fsync', side_effect=sync), self.assertLogs('SDM.Engine', level='ERROR'):
                task._run()
            self.assertEqual(task.status, 'Hata')
            self.assertFalse(task.dest_path.exists())
            path = checkpoint_path(task.dest_path, 7)
            self.assertEqual(sum(row['downloaded_bytes'] for row in
                                 json.loads(path.read_text(encoding='utf-8'))['segments']), 0)
            self.assertEqual(len(self.ranges), 5)  # One probe, four data requests; no disk-error retry.

    @unittest.skipUnless(os.name == 'nt', 'taskkill proof is Windows-specific')
    def test_forced_process_exit_before_after_checkpoint_and_during_finalize(self):
        # Each child owns a temporary fake profile; never locate or kill SDM.
        script = r'''
import os, sys, threading
from pathlib import Path
from download_engine import DownloadTask
from database import DownloadDatabase
root, url, phase = sys.argv[1:]
db = DownloadDatabase()
did = db.add_download(url, 'file.bin', str(Path(root)/'file.bin'))
task = DownloadTask(did, url, Path(root)/'file.bin', 4)
task.status = 'İndiriliyor'
def hold():
    (Path(root)/'ready').write_text('ready')
    threading.Event().wait(45)
    raise RuntimeError('Parent failed to terminate owned child')
original = task._checkpoint
def checkpoint(force=False):
    if phase == 'before' and sum(s.downloaded_bytes for s in task.segments) > 0:
        hold()
    original(force=force)
task._checkpoint = checkpoint
def progress(did, received, total, *args):
    db.update_download_progress(did, received, total)
    if phase == 'after' and 0 < received < total:
        hold()
task.progress_callback = progress
if phase == 'finalize':
    def finalize():
        task.storage.sync()
        hold()
    task._finalize_storage = finalize
task._run()
raise RuntimeError('Expected to be terminated at the checkpoint boundary')
'''
        for phase in ('before', 'after', 'finalize'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder:
                env = dict(os.environ, SDM_DATA_DIR=folder, PYTHONDONTWRITEBYTECODE='1')
                child = subprocess.Popen([sys.executable, '-c', script, folder,
                                          self.task(folder, route='slow').url, phase],
                                         env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 25
                    while not (Path(folder) / 'ready').exists() and child.poll() is None and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertTrue((Path(folder) / 'ready').exists(), 'Child did not reach the test boundary')
                    result = subprocess.run(['taskkill', '/PID', str(child.pid), '/F', '/T'],
                                            capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                    child.communicate(timeout=10)
                    path = checkpoint_path(Path(folder) / 'file.bin', 1)
                    rows = json.loads(path.read_text(encoding='utf-8'))['segments']
                    received = sum(row['downloaded_bytes'] for row in rows)
                    with closing(sqlite3.connect(Path(folder) / 'downloads.db')) as conn:
                        persisted = conn.execute('SELECT downloaded_bytes FROM downloads').fetchone()[0]
                    self.assertLessEqual(persisted, received)
                    if phase == 'before':
                        self.assertEqual(received, 0)
                    elif phase == 'after':
                        self.assertGreater(received, 0)
                        self.assertLess(received, len(self.data))
                        self.assertEqual(persisted, received)
                    else:
                        self.assertEqual(received, len(self.data))
                    self.assert_complete(self.task(folder, did=1))
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.communicate(timeout=10)
