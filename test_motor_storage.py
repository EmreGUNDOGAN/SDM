"""Real HTTP/SHA A3 storage and A4/A6 scheduling acceptance."""
from contextlib import ExitStack
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from download_engine import DownloadTask, SegmentInfo
from download_checkpoint import checkpoint_path, write_checkpoint, read_sparse_checkpoint, ResumeStateError
from download_storage import data_path
from origin_budget import OriginBudget

BODY = bytes(range(256)) * (8 * 1024 * 1024 // 256)


class MotorTests(unittest.TestCase):
    def setUp(self):
        self.stack = self.enterContext(ExitStack())
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'budget.db')))
        self.requests = []
        self.sample = []
        self.mode = 'uniform'
        self.counter = 0
        self.lock = threading.Lock()
        owner = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            def handle(self):
                try:
                    super().handle()
                except (ConnectionResetError, ConnectionAbortedError):
                    pass
            def log_message(self, *_):
                pass
            def do_GET(self):
                value = self.headers.get('Range')
                start, end = map(int, value[6:].split('-')) if value else (0, len(BODY)-1)
                with owner.lock:
                    owner.requests.append((start, end))
                    owner.counter += int(end > start)
                    slow = owner.mode == 'slow3' and owner.counter % 3 == 0
                self.send_response(206 if value else 200)
                self.send_header('Content-Length', str(end-start+1))
                if value:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(BODY)}')
                self.end_headers()
                try:
                    for offset in range(start, end+1, 16384):
                        self.wfile.write(BODY[offset:min(end+1, offset+16384)])
                        self.wfile.flush()
                        if end > start:
                            time.sleep(.04 if slow else .002)
                except OSError:
                    pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def task(self, connections=4):
        task = DownloadTask(1, f'http://127.0.0.1:{self.server.server_port}/file', self.root/'file.bin', connections)
        task.status = 'İndiriliyor'
        return task

    def test_late_destination_file_survives_without_overwrite_permission(self):
        task=self.task(1);made=[]
        def reserve(did,rows):
            if not made and sum(row['downloaded_bytes'] for row in rows)>0:
                task.dest_path.write_bytes(b'user file created during download');made.append(True)
        task.segment_callback=reserve;task._run()
        self.assertTrue(made)
        self.assertNotEqual(task.status,'Tamamlandı')
        self.assertEqual(task.dest_path.read_bytes(),b'user file created during download')

    def test_generic_name_checkpoint_is_not_orphaned_by_later_content_disposition(self):
        task=self.task(1);task.dest_path=self.root/'file'
        def pause(did,rows):
            if sum(row['downloaded_bytes'] for row in rows)>0:task.pause()
        task.segment_callback=pause;task._run()
        self.assertEqual(task.status,'Duraklatıldı')
        original=task.dest_path
        self.assertTrue(checkpoint_path(original,1).exists())
        handler=self.server.RequestHandlerClass;send=handler.send_header
        def changed(instance,key,value):
            if key=='Content-Length':send(instance,'Content-Disposition','attachment; filename="renamed.bin"')
            return send(instance,key,value)
        with patch.object(handler,'send_header',changed):
            resumed=self.task(1);resumed.dest_path=original;resumed._run()
        self.assertEqual(resumed.status,'Tamamlandı',resumed.error_message)
        self.assertEqual(resumed.dest_path,original)
        self.assertEqual(hashlib.sha256(original.read_bytes()).digest(),hashlib.sha256(BODY).digest())
        self.assertFalse(data_path(original).exists())

    def test_single_sparse_file_pause_resume_and_exact_sha(self):
        task = self.task()
        states = []
        task.status_callback = lambda did, state, error: states.append(state)
        def pause(did, rows):
            done = sum(row['downloaded_bytes'] for row in rows)
            if 0 < done < len(BODY):
                task.pause()
        task.segment_callback = pause
        task._run()
        self.assertEqual(task.status, 'Duraklatıldı', task.error_message)
        self.assertTrue(data_path(task.dest_path).exists())
        self.assertFalse(list(self.root.glob('*.part.*')))
        self.assertFalse(list(self.root.glob('*.temp_final')))
        state = json.loads(checkpoint_path(task.dest_path, 1).read_text())
        self.assertEqual(state['version'], 2)
        self.assertLess(sum(row['downloaded_bytes'] for row in state['segments']), len(BODY))
        resumed = self.task(2)  # A4 layout is independent of next run's limit.
        resumed.status_callback = lambda did, state, error: states.append(state)
        resumed._run()
        self.assertEqual(resumed.status, 'Tamamlandı', resumed.error_message)
        self.assertNotIn('Birleştiriliyor', states)
        self.assertEqual(hashlib.sha256(resumed.dest_path.read_bytes()).digest(), hashlib.sha256(BODY).digest())
        self.assertFalse(data_path(task.dest_path).exists())

    def test_legacy_checkpoint_migration_preserves_prefix_and_sha(self):
        task = self.task(1)
        row = SegmentInfo(0, 0, len(BODY)-1)
        row.downloaded_bytes = 65536
        task.get_part_file(0).write_bytes(BODY[:65536] + b'uncommitted garbage')
        write_checkpoint(checkpoint_path(task.dest_path, 1), len(BODY), [row.to_dict()])
        task._run()
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertIn((65536, len(BODY)-1), self.requests)
        self.assertEqual(task.dest_path.read_bytes(), BODY)
        self.assertFalse(task.get_part_file(0).exists())

    def test_failed_migration_keeps_old_data_and_checkpoint(self):
        task = self.task(1)
        row = SegmentInfo(0, 0, len(BODY)-1)
        row.downloaded_bytes = 65536
        legacy = task.get_part_file(0)
        legacy.write_bytes(BODY[:65536])
        path = checkpoint_path(task.dest_path, 1)
        write_checkpoint(path, len(BODY), [row.to_dict()])
        previous = path.read_bytes()
        with patch('download_storage.os.fsync', side_effect=OSError('fixture sync failed')):
            task._run()
        self.assertEqual(task.status, 'Hata')
        self.assertEqual(path.read_bytes(), previous)
        self.assertEqual(legacy.read_bytes(), BODY[:65536])
        retry = self.task(1)
        retry._run()
        self.assertEqual(retry.status, 'Tamamlandı', retry.error_message)
        self.assertEqual(retry.dest_path.read_bytes(), BODY)
        self.assertFalse(legacy.exists())

    def test_migration_from_real_sqlite_schema_through_adapter(self):
        from database import DownloadDatabase
        from engine_adapter import EngineAdapter
        import engine_contract as c
        class Database(DownloadDatabase):
            _instance = None
        db = Database(self.root/'downloads.db')
        task = self.task(1)
        did = db.add_download(task.url, task.dest_path.name, str(task.dest_path), len(BODY),
                              num_connections=1, status='Duraklatıldı')
        self.assertEqual(did, 1)
        task.get_part_file(0).write_bytes(BODY[:65536])
        row = SegmentInfo(0, 0, len(BODY)-1)
        row.downloaded_bytes = 65536
        write_checkpoint(checkpoint_path(task.dest_path, did), len(BODY), [row.to_dict()])
        db.update_download_progress(did, 65536, len(BODY))
        adapter = EngineAdapter(db)
        try:
            self.assertTrue(adapter.submit(c.Start(did)).ok)
            events, deadline = [], time.monotonic()+10
            while time.monotonic() < deadline:
                events.extend(adapter.drain())
                if any(isinstance(event, (c.Failed, c.Finished)) for event in events):
                    break
                time.sleep(.01)
            self.assertTrue(any(isinstance(event, c.Finished) for event in events), events)
            self.assertEqual(task.dest_path.read_bytes(), BODY)
            self.assertEqual(db.get_download(did)['downloaded_bytes'], len(BODY))
        finally:
            adapter.close()

    def test_atomic_rename_recovery_and_existing_user_file_protection(self):
        task = self.task(1)
        row = SegmentInfo(0, 0, len(BODY)-1)
        row.downloaded_bytes = len(BODY)
        write_checkpoint(checkpoint_path(task.dest_path, 1), len(BODY), [row.to_dict()], version=2)
        task.dest_path.write_bytes(BODY)
        task._run()
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertEqual(task.dest_path.read_bytes(), BODY)
        other = self.task(1)
        write_checkpoint(checkpoint_path(other.dest_path, 1), len(BODY), [row.to_dict()], version=2)
        data_path(other.dest_path).write_bytes(b'preserve partial too')
        other._run()
        self.assertEqual(other.status, 'Hata')
        self.assertEqual(other.dest_path.read_bytes(), BODY)
        self.assertEqual(data_path(other.dest_path).read_bytes(), b'preserve partial too')

    def test_v2_rejects_overlapping_or_missing_intervals_before_writing(self):
        row = SegmentInfo(0, 0, len(BODY)-1)
        path = checkpoint_path(self.root/'file.bin', 1)
        for kind in ('gap', 'overlap', 'duplicate'):
            with self.subTest(kind=kind):
                rows = [row.to_dict()]
                if kind == 'gap':
                    rows[0]['end_byte'] -= 1
                else:
                    rows.append(dict(rows[0], index=1 if kind == 'overlap' else 0))
                write_checkpoint(path, len(BODY), rows, version=2)
                with self.assertRaises(ResumeStateError):
                    read_sparse_checkpoint(path, len(BODY))

    def test_new_sparse_creation_never_truncates_an_existing_file(self):
        from download_storage import SparseData
        target = self.root/'protected.bin'
        data_path(target).write_bytes(b'keep untouched')
        with self.assertRaises(FileExistsError):
            SparseData(target).open(1024*1024)
        self.assertEqual(data_path(target).read_bytes(), b'keep untouched')

    def test_live_connection_increase_can_share_existing_work(self):
        from database import DownloadDatabase
        from engine_adapter import EngineAdapter
        import engine_contract as c
        class Database(DownloadDatabase):
            _instance = None
        adapter = EngineAdapter(Database(self.root/'live.db'))
        try:
            added = adapter.submit(c.Add(self.task().url, str(self.root), 'live.bin', connections=1))
            self.assertTrue(adapter.submit(c.Start(added.download_id)).ok)
            events, increased = [], False
            deadline = time.monotonic()+10
            while time.monotonic() < deadline:
                events.extend(adapter.drain())
                if not increased and any(isinstance(event, c.Progress) and event.done_bytes for event in events):
                    self.assertTrue(adapter.submit(c.SetConnections(added.download_id, 4)).ok)
                    increased = True
                if any(isinstance(event, (c.Failed, c.Finished)) for event in events):
                    break
                time.sleep(.01)
            self.assertTrue(increased)
            self.assertTrue(any(isinstance(event, c.Finished) for event in events), events)
            self.assertTrue(any(isinstance(event, c.Progress) and event.connections_open >= 2 for event in events))
            self.assertEqual((self.root/'live.bin').read_bytes(), BODY)
        finally:
            adapter.close()

    def test_dynamic_layout_has_stable_ids_no_overlaps_and_sha(self):
        self.mode = 'slow3'
        task = self.task()
        task._run()
        self.assertEqual(task.status, 'Tamamlandı', task.error_message)
        self.assertGreater(len(task.segments), 4)
        self.assertEqual(len({row.index for row in task.segments}), len(task.segments))
        position = 0
        for row in sorted(task.segments, key=lambda row: row.start_byte):
            self.assertEqual(row.start_byte, position)
            self.assertEqual(row.downloaded_bytes, row.total_bytes)
            position = row.end_byte + 1
        self.assertEqual(position, len(BODY))
        self.assertEqual(task.dest_path.read_bytes(), BODY)


if __name__ == '__main__':
    unittest.main()
