"""F1b: media_adapter turns real yt-dlp runs (local HTTP, temp database) into engine_contract events."""
import hashlib
import os
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-media-'))
import mutagen  # noqa: E402

import engine_contract as c  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from file_tools import tool_path  # noqa: E402
from media_adapter import MediaAdapter  # noqa: E402

BODY = os.urandom(3 << 20)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = self.server.files.get(self.path, BODY)
        start, end = 0, len(body) - 1
        if self.headers.get('Range'):
            first, last = self.headers['Range'].removeprefix('bytes=').split('-')
            start, end = int(first or 0), min(int(last) if last else end, end)
        self.send_response(206 if self.headers.get('Range') else 200)
        self.send_header('Content-Type', 'audio/ogg' if self.path.endswith('.opus') else 'video/mp4')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        if self.headers.get('Range'):
            self.send_header('Content-Range', f'bytes {start}-{end}/{len(body)}')
        self.end_headers()
        try:
            for offset in range(start, end + 1, 64 << 10):
                self.wfile.write(body[offset:min(end + 1, offset + (64 << 10))])
                time.sleep(self.server.delay)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


class MediaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.db = IsolatedDatabase(self.root / 'test.db')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads, self.server.delay, self.server.files = True, 0.0, {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/clip.mp4'
        self.media = MediaAdapter(self.db)
        self.events = []

    def tearDown(self):
        self.media.close()
        self.server.shutdown()
        self.server.server_close()
        time.sleep(0.3)  # let a paused yt-dlp thread release its .part file
        self.temp.cleanup()

    def until(self, kind, limit=60):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.events += self.media.drain()
            found = [e for e in self.events if isinstance(e, kind)]
            if found:
                return found[-1]
            time.sleep(0.05)
        self.fail(f'no {kind.__name__}: {self.events}')

    def add(self, **kw):
        reply = self.media.submit(c.AddMedia(url=self.url, folder=str(self.root), **kw))
        self.assertTrue(reply.ok, reply)
        return reply.download_id

    def test_video_runs_to_finished_with_exact_bytes_and_ordered_events(self):
        did = self.add()
        start = self.media.submit(c.Start(did))
        self.assertTrue(start.ok and start.run_id == 1, start)
        done = self.until(c.Finished)
        self.assertEqual(hashlib.sha256(Path(done.path).read_bytes()).digest(), hashlib.sha256(BODY).digest())
        seqs = [e.env.seq for e in self.events if hasattr(e, 'env')]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(seqs), len(set(seqs)))
        self.assertIs(self.events[-1], done)
        view = next(v for v in self.media.snapshot() if v.download_id == did)
        self.assertEqual((view.state, view.done_bytes, view.file_name), (c.State.FINISHED, len(BODY), Path(done.path).name))
        self.assertEqual(self.db.get_download(did)['status'], 'Tamamlandı')
        self.assertEqual(self.media.submit(c.Start(did)).error_code, c.ErrorCode.UNSUPPORTED)

    def test_pause_ends_after_the_worker_stops_and_start_resumes(self):
        # Range fanout can finish before the consumer polls. Hold one real partial
        # progress callback so this test pauses a live writer instead of racing Finished.
        self.server.delay = 0.05
        partial,release = threading.Event(),threading.Event()
        progress = self.media._progress
        def observed(run,did,done,total,speed,eta,status):
            progress(run,did,done,total,speed,eta,status)
            if run == 1 and total and 0 < done < total and not partial.is_set():
                partial.set()
                if not release.wait(10):raise TimeoutError('pause test did not release its partial transfer')
        did = self.add(connections=1)
        with patch.object(self.media,'_progress',side_effect=observed):
            try:
                self.assertTrue(self.media.submit(c.Start(did)).ok)
                self.assertTrue(partial.wait(10),'a real partially written transfer must be observed')
                current = self.until(c.Progress)
                self.assertGreater(current.done_bytes,0)
                self.assertLess(current.done_bytes,current.total_bytes)
                self.assertTrue(self.media.submit(c.Pause(did)).ok)
            finally:release.set()
            paused = self.until(c.StateChanged)
            while paused.state != c.State.PAUSED:
                paused = self.until(c.StateChanged)
            self.assertFalse(self.media.records[did].task._thread.is_alive())
            self.server.delay = 0.0
            self.assertEqual(self.media.submit(c.Start(did)).run_id, 2)
            done = self.until(c.Finished)
            self.assertEqual(done.env.run_id, 2)
            self.assertEqual(Path(done.path).read_bytes(), BODY)


    def test_rows_survive_restart_and_remove_drops_the_record(self):
        did = self.add(audio_codec='mp3', audio_bitrate=192)
        again = MediaAdapter(self.db)
        view = next(v for v in again.snapshot() if v.download_id == did)
        self.assertEqual((view.state, view.file_name), (c.State.PAUSED, 'Ses.mp3'))
        self.assertTrue(again.submit(c.Remove(did)).ok)
        self.assertIsInstance(again.drain()[-1], c.Removed)
        self.assertIsNone(self.db.get_download(did))

    def test_m4a_and_opus_keep_the_sites_audio_and_get_tags(self):
        ffmpeg, ffprobe = tool_path('ffmpeg'), tool_path('ffprobe')
        for codec, encoder in (('opus', 'libopus'), ('m4a', 'aac')):
            source = self.root / f'song.{codec}'
            subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '3',
                            '-c:a', encoder, '-b:a', '96k', str(source)], check=True)
            self.server.files[f'/song.{codec}'] = source.read_bytes()
            self.url = f'http://127.0.0.1:{self.server.server_port}/song.{codec}'
            did = self.add(audio_codec=codec)
            self.media.submit(c.Start(did))
            done = self.until(c.Finished)
            self.events.clear()
            self.assertEqual(Path(done.path).suffix, f'.{codec}')
            probe = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0',
                                    done.path], capture_output=True, text=True).stdout.strip()
            self.assertEqual(probe, 'opus' if codec == 'opus' else 'aac')
            self.assertEqual(mutagen.File(done.path, easy=True)['title'], ['song'])

    def test_bad_values_are_refused(self):
        for kw in (dict(audio_codec='mp3', audio_bitrate=100), dict(audio_codec='mp3'), dict(audio_bitrate=192),
                   dict(audio_codec='opus', audio_bitrate=192), dict(audio_codec='flac'), dict(start_s=5.0), dict(start_s=9.0, end_s=3.0)):
            self.assertEqual(self.media.submit(c.AddMedia(url=self.url, folder=str(self.root), **kw)).error_code,
                             c.ErrorCode.INVALID_ARGUMENT, kw)
        self.assertFalse(self.media.submit(c.AddMedia(url='file:///C:/x', folder=str(self.root))).ok)
        self.assertEqual(self.media.submit(c.Pause(999)).error_code, c.ErrorCode.UNKNOWN_DOWNLOAD)
        for kw in (dict(stream_kind='rtmp', page_url='https://p.example.org/'),
                   dict(stream_kind='hls', page_url='https://p.example.org/', start_s=1.0, end_s=2.0),
                   dict(entries=('https://e.example.org/1',)),  # a list is audio only
                   dict(audio_codec='mp3', audio_bitrate=192, entries=('file:///x',))):
            self.assertFalse(self.media.submit(c.AddMedia(url=self.url, folder=str(self.root), **kw)).ok, kw)

    def test_list_and_stream_rows_keep_what_their_tasks_need(self):
        lst = self.add(audio_codec='mp3', audio_bitrate=320, entries=('https://e.example.org/1', 'https://e.example.org/2'),
                       numbered=True, title='Albüm')
        options = MediaAdapter(self.db).records[lst].options['audio']
        self.assertEqual((options['entries'], options['numbered'], options['title']),
                         (['https://e.example.org/1', 'https://e.example.org/2'], True, 'Albüm'))
        self.assertEqual(next(v for v in self.media.snapshot() if v.download_id == lst).file_name, 'Albüm · 2 parça')
        self.assertEqual(type(self.media._task(self.media.records[lst])).__name__, 'AlbumDownloadTask')
        did = self.add(stream_kind='hls', page_url='https://p.example.org/watch')
        task = self.media._task(MediaAdapter(self.db).records[did])
        self.assertEqual((task.stream, task.http_headers['Referer']),
                         ({'kind': 'hls', 'page_url': 'https://p.example.org/watch'}, 'https://p.example.org/watch'))
        self.assertNotIn('Referer', str(self.db.get_download(did)['headers']))


if __name__ == '__main__':
    unittest.main()
