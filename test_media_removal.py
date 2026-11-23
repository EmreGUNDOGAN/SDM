"""A real writer must close before the adapter can remove its files/record."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import subprocess

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-media-removal-'))
import engine_contract as c
from database import DownloadDatabase
from media_adapter import MediaAdapter


class MediaRemovalTests(unittest.TestCase):
    def test_real_writer_shutdown_precedes_permanent_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            class IsolatedDatabase(DownloadDatabase):
                _instance = None
            media = MediaAdapter(IsolatedDatabase(root/'test.db'))
            reply = media.submit(c.AddMedia('http://127.0.0.1/video', str(root), file_name='example.mp4'))
            self.assertTrue(reply.ok)
            did = reply.download_id
            record = media.records[did]
            written, cancelled, release = threading.Event(), threading.Event(), threading.Event()
            keep = root/'keep.txt'
            keep.write_bytes(b'keep')
            class Producer:
                dest_folder = root
                def start(self):
                    self._thread = threading.Thread(target=self.run, daemon=True)
                    self._thread.start()
                def run(self):
                    with record.path.open('wb') as output:
                        output.write(b'actual writer'); output.flush()
                        written.set()
                        cancelled.wait(5)
                        media._status(record.run_id, did, 'İptal Edildi', '')
                        release.wait(5)  # writer remains open after its terminal callback
                def cancel(self):
                    cancelled.set()
                def pause(self):
                    self.cancel()
            try:
                with patch.object(media, '_task', return_value=Producer()):
                    self.assertTrue(media.submit(c.Start(did)).ok)
                self.assertTrue(written.wait(3))
                start = time.monotonic()
                self.assertTrue(media.submit(c.Remove(did, delete_files=True)).ok)
                self.assertLess(time.monotonic()-start, .5)
                self.assertTrue(record.path.is_file())
                self.assertIsNotNone(media.database.get_download(did))
                self.assertFalse(any(isinstance(e, c.Removed) for e in media.drain()))
                release.set()
                end = time.monotonic()+5
                while did in media.records and time.monotonic() < end:
                    time.sleep(.01)
                self.assertNotIn(did, media.records)
                self.assertIsNone(media.database.get_download(did))
                self.assertFalse(record.path.exists())
                self.assertEqual(keep.read_bytes(), b'keep')
                events = []  # Removed is queued just after the record leaves media.records
                while not any(isinstance(e, c.Removed) for e in events) and time.monotonic() < end:
                    events += media.drain()
                    time.sleep(.01)
                self.assertTrue(any(isinstance(e, c.Removed) for e in events))
            finally:
                cancelled.set(); release.set()
                media.close()

    def test_locked_payload_preserves_record_and_all_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            class IsolatedDatabase(DownloadDatabase):
                _instance = None
            media = MediaAdapter(IsolatedDatabase(root/'test.db'))
            self.addCleanup(media.close)
            reply = media.submit(c.AddMedia('http://127.0.0.1/video', str(root), file_name='file.mp4'))
            record = media.records[reply.download_id]
            record.path.write_bytes(b'one')
            other = root/'other.mp4'
            other.write_bytes(b'two')
            record.options['output_files'] = [str(record.path), str(other)]
            with other.open('rb'):
                media.submit(c.Remove(record.did, delete_files=True))
                end = time.monotonic()+5
                failed = False
                while not failed and time.monotonic() < end:
                    failed = any(isinstance(e, c.RemoveFailed) for e in media.drain())
                    time.sleep(.01)
                self.assertTrue(failed)
                self.assertIsNotNone(media.database.get_download(record.did))
                self.assertEqual(record.path.read_bytes(), b'one')
                self.assertEqual(other.read_bytes(), b'two')
            media.submit(c.Remove(record.did, delete_files=True))
            end = time.monotonic()+5
            while record.did in media.records and time.monotonic() < end:
                time.sleep(.01)
            self.assertIsNone(media.database.get_download(record.did))
            self.assertFalse(record.path.exists())
            self.assertFalse(other.exists())


import test_media_adapter as media_fixture


class RealAlbumRemovalTests(unittest.TestCase):
    setUp = media_fixture.MediaAdapterTests.setUp
    tearDown = media_fixture.MediaAdapterTests.tearDown
    until = media_fixture.MediaAdapterTests.until

    def audio_entries(self):
        from file_tools import tool_path
        ffmpeg = tool_path('ffmpeg')
        source = self.root/'source.m4a'
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '1',
                        '-c:a', 'aac', '-b:a', '64k', str(source)], check=True)
        self.server.files.update({'/one.m4a': source.read_bytes(), '/two.m4a': source.read_bytes()})
        entries = tuple(f'http://127.0.0.1:{self.server.server_port}/{name}.m4a' for name in ('one', 'two'))
        return entries

    def test_real_local_audio_album_deletes_only_owned_outputs_and_empty_folders(self):
        entries = self.audio_entries()
        for keep_foreign in (False, True):
            with self.subTest(keep_foreign=keep_foreign):
                self.events.clear()
                reply = self.media.submit(c.AddMedia(url=entries[0], folder=str(self.root), audio_codec='m4a',
                    entries=entries, title=f'Örnek albüm {int(keep_foreign)}'))
                self.assertTrue(reply.ok)
                self.media.submit(c.Start(reply.download_id))
                done = self.until(c.Finished)
                folder = Path(done.path)
                outputs = [Path(p) for p in self.media.records[reply.download_id].options['output_files']]
                self.assertEqual(len(outputs), 2)
                self.assertTrue(folder.is_dir())
                self.assertTrue(all(p.is_file() and p.is_relative_to(self.root) for p in outputs))
                foreign = folder/'keep.txt'
                if keep_foreign:
                    foreign.write_bytes(b'not downloaded')
                self.media.submit(c.Remove(reply.download_id, delete_files=True))
                self.until(c.Removed)
                self.assertTrue(all(not p.exists() for p in outputs))
                if keep_foreign:
                    self.assertEqual(foreign.read_bytes(), b'not downloaded')
                else:
                    self.assertFalse(folder.exists())
                self.assertTrue(self.root.is_dir())

    def test_album_pause_finishes_on_worker_then_resumes_real_audio(self):
        entries = self.audio_entries()
        reply = self.media.submit(c.AddMedia(url=entries[0], folder=str(self.root), audio_codec='m4a',
                                            entries=entries, title='Duraklatılan albüm'))
        self.assertTrue(reply.ok)
        self.media.submit(c.Start(reply.download_id))
        self.assertTrue(self.media.submit(c.Pause(reply.download_id)).ok)
        end = time.monotonic()+5
        while self.media.records[reply.download_id].state != c.State.PAUSED and time.monotonic() < end:
            time.sleep(.01)
        record = self.media.records[reply.download_id]
        self.assertEqual(record.state, c.State.PAUSED)
        record.task._thread.join(3)
        self.assertFalse(record.task._thread.is_alive())
        self.assertTrue(self.media.submit(c.Start(reply.download_id)).ok)
        done = self.until(c.Finished)
        self.assertTrue(Path(done.path).is_dir())
        self.assertEqual(len(record.options['output_files']), 2)
