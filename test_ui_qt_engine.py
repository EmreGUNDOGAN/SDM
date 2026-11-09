"""F1b: the Qt window drives the real engine adapter and the yt-dlp media adapter. Add from the add dialog, real
HTTP download with SHA, pause/resume and remove from row actions; temp profile and database only."""
import hashlib
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-engine-'))
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_adapter as a  # noqa: E402
import engine_contract as c  # noqa: E402
from media_adapter import MediaAdapter, shared_ids  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from origin_budget import OriginBudget  # noqa: E402
from test_engine_adapter import BODY, Server  # noqa: E402
from ui import theme  # noqa: E402
from ui.engine_link import EngineLink, item, media_command  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


class EngineLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.budget_patch = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'origins.db'))
        self.budget_patch.start()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Server)
        self.server.requests = []
        self.server.probe_entered, self.server.probe_release = threading.Event(), threading.Event()
        self.server.failed_once = threading.Event()
        self.server.probe_release.set()
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/file'
        self.adapter = a.EngineAdapter(IsolatedDatabase(self.root / 'test.db'))
        self.media = MediaAdapter(self.adapter.database, shared_ids(self.adapter))
        self.window = MainWindow()
        self.link = EngineLink(self.window, self.adapter, str(self.root), interval_ms=20, media=self.media)

    def tearDown(self):
        self.link.timer.stop()
        self.media.close()
        self.adapter.close()
        self.window.deleteLater()
        self.budget_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def wait_state(self, did, state, limit=30):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            row = self.window.queue.rows.get(did)
            if row is not None and row.state == state:
                return row
            time.sleep(0.02)
        self.fail(f'row {did} never reached {state}')

    def test_slow_disk_usage_never_runs_on_gui_thread_or_blocks_refresh(self):
        end=time.monotonic()+2
        while self.link.disk_running and time.monotonic()<end:
            self.app.processEvents();time.sleep(.01)
        entered,release=threading.Event(),threading.Event();threads=[]
        def slow(path):
            threads.append(threading.current_thread());entered.set();release.wait(3)
            return type('Usage',(),dict(free=1_000_000,total=2_000_000,used=1_000_000))()
        try:
            with patch('ui.engine_link.shutil.disk_usage',side_effect=slow):
                self.link.disk_checked=0
                start=time.monotonic();self.link.refresh();elapsed=time.monotonic()-start
                self.assertLess(elapsed,.2)
                self.assertTrue(entered.wait(1))
                self.assertTrue(all(t is not threading.main_thread() for t in threads))
                release.set()
                end=time.monotonic()+2
                while time.monotonic()<end:
                    self.app.processEvents()
                    if getattr(self.link,'disk_cache',None) is not None:break
                    time.sleep(.01)
                self.assertIsNotNone(self.link.disk_cache)
                calls=len(threads)
                for _ in range(5):self.link.refresh()
                self.app.processEvents()
                self.assertEqual(len(threads),calls,'refresh must reuse the five-second disk cache')
        finally:release.set()

    def test_add_download_finishes_with_right_bytes(self):
        reply = self.link.add({'url': self.url}, start=True)
        self.assertTrue(reply.ok, reply)
        row = self.wait_state(reply.download_id, 'done')
        self.assertEqual(row.pct.text(), '100%')
        view = next(v for v in self.adapter.snapshot() if v.download_id == reply.download_id)
        data = (Path(view.folder) / view.file_name).read_bytes()
        self.assertEqual(hashlib.sha256(data).digest(), hashlib.sha256(BODY).digest())

    def test_queued_add_waits_then_row_actions_start_and_remove(self):
        reply = self.link.add({'url': self.url}, start=False)
        did = reply.download_id
        self.wait_state(did, 'wait')
        self.window.queue.row_action.emit(did, 'play')
        self.wait_state(did, 'done')
        self.window.queue.row_action.emit(did, 'remove')
        end = time.monotonic() + 10
        while did in self.window.queue.rows and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertNotIn(did, self.window.queue.rows)
        self.assertFalse(any(v.download_id == did for v in self.adapter.snapshot()))

    def test_video_site_goes_to_yt_dlp_and_ids_do_not_collide(self):
        direct = self.link.add({'url': self.url}, start=False)
        choice = {'url': self.url, 'mode': 'video', 'quality': '720p', 'cut': False}
        # The local file has no heights; until the dialog lists real formats, ask for the best one.
        best = lambda ch, folder: c.AddMedia(url=ch['url'], folder=folder)  # noqa: E731
        with patch('ui.engine_link.is_video_site', return_value=True), patch('ui.engine_link.media_command', best):
            reply = self.link.add(choice, start=True)
        self.assertTrue(reply.ok, reply)
        self.assertNotEqual(reply.download_id, direct.download_id)
        self.wait_state(reply.download_id, 'done')
        view = next(v for v in self.media.snapshot() if v.download_id == reply.download_id)
        self.assertEqual((Path(view.folder) / view.file_name).read_bytes(), BODY)
        self.assertEqual(item(view, media=True)['kind'], 'video')
        self.window.queue.row_action.emit(reply.download_id, 'remove')
        end = time.monotonic() + 10
        while reply.download_id in self.window.queue.rows and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertNotIn(reply.download_id, self.window.queue.rows)
        self.assertIn(direct.download_id, self.window.queue.rows)

    def test_dialog_choices_map_to_media_commands(self):
        audio = media_command({'url': ' https://e.example/v ', 'mode': 'audio', 'quality': 'MP3 192',
                               'cut': True, 'start': '1:05', 'end': '1:02:03'}, 'D')
        self.assertEqual((audio.url, audio.audio_codec, audio.audio_bitrate, audio.height, audio.start_s, audio.end_s),
                         ('https://e.example/v', 'mp3', 192, None, 65.0, 3723.0))
        opus = media_command({'url': 'u', 'mode': 'audio', 'quality': 'OPUS'}, 'D')
        self.assertEqual((opus.audio_codec, opus.audio_bitrate), ('opus', None))
        self.assertEqual(media_command({'url': 'u', 'mode': 'video', 'quality': '1080p'}, 'D').height, 1080)
        for bad in ({'mode': 'audio', 'quality': 'FLAC'}, {'mode': 'audio', 'quality': 'M4A 160'}, {'mode': 'video', 'quality': '720p', 'cut': True,
                                                           'start': 'x', 'end': '2'}):
            with self.assertRaises(ValueError):
                media_command(dict(url='u', **bad), 'D')
        self.assertEqual(c.AddMedia('u', 'D').connections, 8)

    def test_dialog_waits_on_skeletons_then_shows_the_sites_formats(self):
        dialog = self.window.add_dialog
        found = dict(kind='video', title='Gerçek video', duration=120, thumbnail=None, audio=True,
                     qualities=[dict(height=1080, label='1080p', filesize=300e6, extension='mp4', estimated=True),
                                dict(height=360, label='360p', filesize=40e6, extension='webm', estimated=True)])
        release = threading.Event()

        def inspect(url, force_video=False):
            release.wait(5)
            return dict(found, thumbnail='https://i.example.org/t.jpg')
        from PySide6.QtCore import QBuffer
        from PySide6.QtGui import QImage
        image, buffer = QImage(64, 36, QImage.Format.Format_RGB32), QBuffer()
        image.fill(0x3366AA)
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        image.save(buffer, 'JPG')
        jpeg = bytes(buffer.data())
        dialog.url.setText('https://www.youtube.com/watch?v=x')
        with patch('dialog_inspection.inspect_url', inspect), patch('music.fetch_cover', return_value=jpeg):
            self.link.probe('https://www.youtube.com/watch?v=x')
            self.assertTrue(dialog.loading)
            self.assertFalse(dialog.now.isEnabled() or dialog.queue.isEnabled())
            self.assertEqual(dialog.preview.currentIndex(), 1)
            release.set()
            end = time.monotonic() + 5
            while dialog.loading and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertFalse(dialog.loading)
        self.assertEqual([c.title.text() for c in dialog.cards], ['1080p', '360p'])
        self.assertEqual(dialog.cards[1].size.text(), '≈ 40 MB')
        self.assertEqual(dialog.vtitle.text(), 'Gerçek video')
        self.assertEqual(dialog.cover.image.size().width(), 64)  # the site's thumbnail replaced the placeholder
        self.assertTrue(dialog.now.isEnabled())
        dialog._pick(1)
        self.assertEqual(media_command(dialog.choice(), 'D').height, 360)
        dialog.set_mode('audio')
        self.assertEqual(dialog.cards[0].size.text(), '≈ 5 MB')  # 120 s at 320 kb/s
        # a stale answer for an older link is dropped; a failed lookup still offers "En iyi"
        dialog.set_formats('https://old.example/v', dict(found, title='Eski'))
        self.assertEqual(dialog.vtitle.text(), 'Gerçek video')
        dialog.set_mode('video')
        dialog.set_failed(dialog.url.text().strip(), 'Site yanıt vermedi ya da oturum istiyor.')
        self.assertEqual([c.title.text() for c in dialog.cards], ['En iyi'])
        self.assertIsNone(media_command(dialog.choice(), 'D').height)


if __name__ == '__main__':
    unittest.main()
