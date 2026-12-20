"""F1b: the Qt shell around the window: closing hides to the tray, clipboard links open the add dialog, bridge
requests get one decision each, tray state follows the queue. Temp database, no network (lookups patched)."""
import os
import queue
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-shell-'))
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_adapter as a  # noqa: E402
import engine_contract as c  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from media_adapter import MediaAdapter, shared_ids  # noqa: E402
from origin_budget import OriginBudget  # noqa: E402
from ui import theme  # noqa: E402
from ui.app_shell import Shell  # noqa: E402
from ui.hud import NARROW, hud_state  # noqa: E402
from ui.engine_link import EngineLink  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


class FakeBridge:
    def __init__(self):
        self.pending, self.decisions = queue.Queue(), []

    def put(self, **request):
        request['ticket'] = f't{self.pending.qsize() + len(self.decisions)}'
        self.pending.put(request)
        return request['ticket']

    def decide(self, ticket, action):
        self.decisions.append((ticket, action))


class ShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.budget = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(root / 'origins.db'))
        self.budget.start()
        self.lookup = patch('dialog_inspection.inspect_url', side_effect=OSError('offline'))
        self.lookup.start()
        self.adapter = a.EngineAdapter(IsolatedDatabase(root / 'test.db'))
        self.media = MediaAdapter(self.adapter.database, shared_ids(self.adapter))
        self.window = MainWindow()
        self.link = EngineLink(self.window, self.adapter, str(root), interval_ms=20, media=self.media)
        self.bridge = FakeBridge()
        self.settings = {'clipboard_monitoring': True, 'monitored_extensions': ['.zip']}
        self.shell = Shell(self.app, self.window, self.link, self.settings, self.bridge)
        self.window.show()

    def test_video_playlist_selection_and_queue(self):
        from PySide6.QtCore import Qt
        d = self.window.add_dialog
        url = 'https://www.youtube.com/playlist?list=demo'
        entries = [('https://www.youtube.com/watch?v=' + str(i), f'Video {i}') for i in range(3)]
        d.open_with(self.window, url, probe=False)
        self.link._found(url, dict(kind='playlist', entries=entries))
        self.assertTrue(d.playlist.isVisible())
        d.select_all.click()
        self.assertFalse(d.now.isEnabled())
        d.select_all.click()
        d.videos.item(1).setCheckState(Qt.CheckState.Unchecked)
        d.resolution.setCurrentText('720p')
        with patch.object(self.link, 'notice'):
            d.queue.click()
        views = self.media.snapshot()
        self.assertEqual([v.file_name for v in views], ['Video 0.mp4', 'Video 2.mp4'])
        self.assertTrue(all(v.state == c.State.QUEUED for v in views))
        rows = [self.adapter.database.get_download(v.download_id) for v in views]
        self.assertEqual([row['url'] for row in rows], [entries[0][0], entries[2][0]])
        import json
        self.assertTrue(all(json.loads(row['options_json'])['height'] == 720 for row in rows))
        d.open_with(self.window, '')
        self.link._found(url, dict(kind='playlist', entries=entries))
        self.assertTrue(d.playlist.isHidden())
        self.assertFalse(d.now.isEnabled())

    def tearDown(self):
        self.shell.timer.stop()
        self.shell.tray.hide()
        self.link.timer.stop()
        self.media.close()
        self.adapter.close()
        self.window.removeEventFilter(self.shell)
        self.window.close()
        self.window.deleteLater()
        self.lookup.stop()
        self.budget.stop()
        self.temp.cleanup()

    def test_torrent_native_setup_is_off_gui_thread_and_closes_on_shutdown(self):
        import threading
        from unittest.mock import MagicMock
        entered,release=threading.Event(),threading.Event();threads=[]
        native=MagicMock();native.native.port=51000;native.snapshot.return_value=[]
        native.submit.return_value=c.Reply(True,999)
        def slow(engine):
            threads.append(threading.current_thread());entered.set();release.wait(3);return native
        with patch('torrent_adapter.TorrentAdapter',side_effect=slow):
            try:
                start=time.monotonic()
                self.assertTrue(self.link.torrents.probe('magnet:?xt=urn:btih:'+'0'*40))
                self.assertLess(time.monotonic()-start,.2)
                self.assertTrue(entered.wait(1))
                self.assertTrue(all(t is not threading.main_thread() for t in threads))
                release.set();self.spin(lambda:self.link.torrents.adapter is native)
            finally:
                release.set();self.link.torrents.close()
        native.close.assert_called_once()

    def test_destroying_unaccepted_torrent_dialog_removes_selection_job(self):
        from unittest.mock import MagicMock
        from PySide6.QtCore import QCoreApplication,QEvent
        native=MagicMock();self.link.torrents.adapter=native
        self.link.torrents.files(c.TorrentFiles(c.Envelope(99,1,1),((0,'file.bin',1),)))
        dialog=self.link.torrents.dialogs[99]
        dialog.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.assertNotIn(99,self.link.torrents.dialogs)
        self.assertTrue(any(isinstance(call.args[0],c.Remove) and call.args[0].download_id==99
                            for call in native.submit.call_args_list))
        self.link.torrents.adapter=None

    def test_top_bar_opens_add_dialog_pauses_jobs_and_sets_limit(self):
        url='https://example.invalid/file.zip'
        self.window.top.paste.setText(url);self.window.top.go.click()
        self.assertTrue(self.window.add_dialog.isVisible())
        self.assertEqual(self.window.add_dialog.url.text(),url)
        self.window.add_dialog.close_dialog()
        import threading
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        entered,release=threading.Event(),threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                entered.set();release.wait(3)
                self.send_response(200);self.send_header('Content-Length','1');self.end_headers()
                try:self.wfile.write(b'x')
                except OSError:pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            reply=self.adapter.submit(c.Add(f'http://127.0.0.1:{server.server_port}/file',self.link.folder,'queued.zip'))
            self.assertTrue(reply.ok);self.adapter.submit(c.Start(reply.download_id))
            self.assertTrue(entered.wait(3))
            self.window.top.pause_btn.click();release.set()
            self.spin(lambda:any(v.download_id==reply.download_id and v.state==c.State.PAUSED for v in self.adapter.snapshot()))
            self.link.poll();self.shell._tick()
            self.assertEqual(self.window.top.pause_btn.accessibleName(),'Hepsini sürdür')
        finally:release.set();server.shutdown();server.server_close()
        self.window.top.limit.buttons[2].click()
        from transfer_control import GLOBAL_LIMITER
        self.assertEqual(GLOBAL_LIMITER.rate,2_000_000)

    def spin(self, until, limit=5):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.02)
        self.fail('condition never met')

    def test_close_hides_to_the_tray_and_quit_really_quits(self):
        self.window.close()
        self.assertFalse(self.window.isVisible())
        self.shell.tray.open_main.emit()
        self.assertTrue(self.window.isVisible())
        with patch.object(self.app, 'quit') as quit_app:
            self.shell.tray.quit_requested.emit()
        quit_app.assert_called_once()

    def test_clipboard_link_opens_the_dialog_once_and_plain_text_does_not(self):
        dialog = self.window.add_dialog
        QGuiApplication.clipboard().setText('merhaba')
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())
        QGuiApplication.clipboard().setText('https://files.example.org/a.zip')
        self.spin(dialog.isVisible)
        self.assertEqual(dialog.url.text(), 'https://files.example.org/a.zip')
        self.assertFalse(dialog.chip.isVisible())
        self.settings['clipboard_monitoring'] = False
        dialog.close_dialog()
        QGuiApplication.clipboard().setText('https://files.example.org/b.zip')
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())

    def test_copy_image_is_not_a_download_request(self):
        # 2.0.4: right-click "Copy image" puts the picture and its address on the clipboard.
        from types import SimpleNamespace
        dialog = self.window.add_dialog
        def board(image):
            return SimpleNamespace(mimeData=lambda: SimpleNamespace(hasImage=lambda: image),
                                   text=lambda: 'https://cdn.example.org/photo.jpg')
        with patch('ui.app_shell.QGuiApplication.clipboard', lambda: board(True)):
            self.shell._clipboard()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())
        self.settings['monitored_extensions'] = ['jpg']
        with patch('ui.app_shell.QGuiApplication.clipboard', lambda: board(False)):
            self.shell._clipboard()   # the same address copied as text is still a link
        self.spin(dialog.isVisible)
        dialog.close_dialog()

    def test_browser_video_waits_on_the_dialog_and_gets_one_decision(self):
        dialog = self.window.add_dialog
        first = self.bridge.put(kind='video', url='https://www.youtube.com/watch?v=a', height=720, audio=False)
        second = self.bridge.put(kind='video', url='https://www.youtube.com/watch?v=b', height=720, audio=False)
        self.spin(dialog.isVisible)
        self.assertTrue(dialog.chip.isVisible())
        self.spin(lambda: not dialog.loading)  # lookup fails offline -> "En iyi" card
        with patch.object(self.media, 'submit', return_value=c.Reply(True, 99)) as submit:
            dialog.now.click()
        self.assertIsInstance(submit.call_args_list[0].args[0], c.AddMedia)
        self.assertEqual(self.bridge.decisions, [(first, 'start')])
        self.spin(lambda: dialog.isVisible() and dialog.url.text().endswith('v=b'))
        dialog.close_dialog()
        self.assertEqual(self.bridge.decisions, [(first, 'start'), (second, 'cancel')])

    def test_browser_audio_choice_and_height_carry_into_the_dialog(self):
        # 2.0.5: "Yalnız ses" picked on the page used to open the dialog on the Video tab.
        dialog = self.window.add_dialog
        audio = self.bridge.put(kind='video', url='https://www.youtube.com/watch?v=s', height=None, audio=True)
        self.spin(dialog.isVisible)
        self.assertEqual(dialog.mode, 'audio')
        self.assertTrue(dialog.mode_buttons['audio'].isChecked())
        self.spin(lambda: not dialog.loading)
        dialog.close_dialog()
        url = 'https://www.youtube.com/watch?v=h'
        video = self.bridge.put(kind='video', url=url, height=720, audio=False)
        self.spin(lambda: dialog.isVisible() and dialog.url.text() == url)
        self.assertEqual(dialog.mode, 'video')
        self.spin(lambda: not dialog.loading)
        dialog.set_formats(url, dict(title='t', duration=60, qualities=[
            dict(label=f'{h}p', height=h, extension='mp4', filesize=h * 1000) for h in (1080, 720, 480)]))
        self.assertEqual(dialog.pick['video'], 1)
        self.assertTrue(dialog.cards[1].isChecked())
        dialog.close_dialog()
        self.assertEqual(self.bridge.decisions, [(audio, 'cancel'), (video, 'cancel')])

    def test_music_goes_straight_to_the_queue(self):
        with patch.object(self.media, 'submit', return_value=c.Reply(True, 7)) as submit:
            self.bridge.put(kind='music', url='https://music.youtube.com/watch?v=s', bitrate=256, list=False)
            self.spin(self.bridge.pending.empty)
        command = submit.call_args_list[0].args[0]
        self.assertEqual((command.audio_codec, command.audio_bitrate), ('mp3', 256))
        self.assertIsInstance(submit.call_args_list[1].args[0], c.Start)
        self.assertEqual(self.bridge.decisions, [])

    def test_browser_file_opens_n5_and_carries_its_cookie_handle_to_add(self):
        dialog = self.window.add_dialog
        first = self.bridge.put(kind='file', url='https://files.example.org/big.iso', filename='big.iso',
                                filesize=2_410_000_000, supports_ranges=True, headers_ref='ref-1')
        self.spin(dialog.isVisible)
        self.assertEqual((dialog.mode, dialog.preview.currentIndex()), ('file', 2))
        self.assertTrue(dialog.browser_btn.isVisible() and dialog.file_box.isVisible())
        self.assertFalse(dialog.media_box.isVisible())
        self.assertEqual((dialog.name_edit.text(), dialog.tile_ext.text()), ('big.iso', 'ISO'))
        self.assertEqual((dialog.facts['size'].text(), dialog.facts['resume'].text()), ('2.41 GB', 'Destekleniyor'))
        dialog.name_edit.setText('yeni ad.iso')
        with patch.object(self.adapter, 'submit', return_value=c.Reply(True, 5)) as submit:
            dialog.queue.click()
        add = submit.call_args_list[0].args[0]
        self.assertEqual((type(add), add.file_name, add.headers_ref), (c.Add, 'yeni ad.iso', 'ref-1'))
        self.assertEqual(len(submit.call_args_list), 1)  # queued, not started
        second = self.bridge.put(kind='file', url='https://files.example.org/b.zip', filename='b.zip')
        self.spin(lambda: dialog.isVisible() and dialog.name_edit.text() == 'b.zip')
        self.assertEqual(dialog.facts['size'].text(), 'Bilinmiyor')
        dialog.browser_btn.click()
        self.assertEqual(self.bridge.decisions, [(first, 'queue'), (second, 'browser')])
        # a typed video link afterwards brings the media part back
        dialog.open_with(self.window, 'https://www.youtube.com/watch?v=z')
        self.spin(lambda: not dialog.loading)
        self.assertTrue(dialog.media_box.isVisible() and not dialog.file_box.isVisible())
        self.assertFalse(dialog.browser_btn.isVisible())

    def test_page_stream_uses_its_page_and_goes_to_yt_dlp(self):
        dialog = self.window.add_dialog
        formats = dict(title='Akış', qualities=[dict(height=720, label='720p', filesize=50e6, extension='mp4')],
                       subtitles=[dict(lang='tr', name='Türkçe'), dict(lang='en', name='English'),
                                  dict(lang='de', name='Deutsch')])
        with patch('stream_media.fetch_stream_formats', return_value=formats) as fetch:
            ticket = self.bridge.put(kind='video', url='https://cdn.example.org/v/master.m3u8',
                                     stream={'kind': 'hls', 'page_url': 'https://site.example.org/watch'},
                                     headers={'Referer': 'https://site.example.org/watch'},
                                     filename='The Walking Dead 3. Sezon 8. Bölüm izle', subtitle='en',
                                     subtitle_tracks=[{'url': 'https://cdn.example.org/tr.vtt', 'label': ''}])
            self.spin(lambda: dialog.isVisible() and not dialog.loading)
        self.assertEqual(fetch.call_args.args[1:3], ('https://site.example.org/watch', 'hls'))
        self.assertEqual([card.title.text() for card in dialog.cards], ['720p'])
        with patch.object(self.media, 'submit', return_value=c.Reply(True, 3)) as submit:
            dialog.now.click()
        add = submit.call_args_list[0].args[0]
        self.assertEqual((add.stream_kind, add.page_url, add.height), ('hls', 'https://site.example.org/watch', 720))
        # 2.0.7: named after the page (not "master"), the browser's subtitle pick embedded
        self.assertEqual((add.file_name, add.subtitles), ('The Walking Dead 3. Sezon 8. Bölüm izle.mp4', ('en',)))
        # 2.0.8: the player's own subtitle files reach the lookup and the download
        self.assertEqual(fetch.call_args.args[4], [{'url': 'https://cdn.example.org/tr.vtt', 'label': ''}])
        self.assertEqual(add.subtitle_tracks, (('https://cdn.example.org/tr.vtt', ''),))
        self.assertEqual(self.bridge.decisions, [(ticket, 'start')])
        dialog.prefer_subtitle('')   # Altyazısız in the browser: the switch goes off, nothing is embedded
        self.assertFalse(dialog.sub_switch.isChecked())
        self.assertEqual(dialog.choice()['subtitles'], ())
        dialog.sub_switch.click()    # the switch on its own: the site's Turkish and English tracks
        self.assertEqual(dialog.choice()['subtitles'], ('tr', 'en'))
        # 2.0.10: opening a fresh link resets Altyazı back to on, and stream picks preserve quality/audio
        dialog.prefer_subtitle('')
        dialog.open_with(self.window, 'https://www.youtube.com/watch?v=fresh', probe=False)
        self.assertTrue(dialog.sub_switch.isChecked())
        dialog.close_dialog()
        formats2 = dict(title='Akış 2', qualities=[
            dict(height=1080, label='1080p', filesize=100e6, extension='mp4'),
            dict(height=720, label='720p', filesize=50e6, extension='mp4'),
        ], subtitles=[])
        with patch('stream_media.fetch_stream_formats', return_value=formats2):
            self.bridge.put(kind='video', url='https://cdn.example.org/v2/master.m3u8',
                            stream={'kind': 'hls', 'page_url': 'https://site.example.org/watch2'},
                            headers={'Referer': 'https://site.example.org/watch2'},
                            filename='Bölüm 2', height=720, audio=False)
            self.spin(lambda: dialog.isVisible() and not dialog.loading)
        self.assertEqual(dialog.choice()['quality'], '720p')
        dialog.close_dialog()

    def test_music_list_becomes_one_numbered_row_for_an_album(self):
        playlist = dict(kind='playlist', title='Albüm', entries=[('https://music.youtube.com/watch?v=1', 'a'),
                                                                 ('https://music.youtube.com/watch?v=2', 'b')])
        self.lookup.stop()
        with patch('dialog_inspection.inspect_url', return_value=playlist),                 patch.object(self.media, 'submit', return_value=c.Reply(True, 4)) as submit:
            self.bridge.put(kind='music', url='https://music.youtube.com/playlist?list=OLAK5uy_x', bitrate=320, list=True)
            self.spin(lambda: submit.call_count >= 2)
        self.lookup.start()
        add = submit.call_args_list[0].args[0]
        self.assertEqual((len(add.entries), add.numbered, add.title, add.audio_bitrate), (2, True, 'Albüm', 320))

    def test_page_scan_fills_the_scan_page_and_adds_the_chosen_links(self):
        urls = ['https://files.example.org/a/rapor%20son.pdf', 'https://files.example.org/klip.mp4',
                'https://www.youtube.com/watch?v=q']
        self.bridge.put(kind='batch', urls=urls)
        scan = self.window.scan
        self.spin(lambda: scan.urls == urls)
        self.assertEqual([i[:3] for i in scan.items], [('doc', 'rapor son', 'PDF'), ('video', 'klip', 'MP4'),
                                                      ('video', 'youtube.com', 'VIDE')])
        self.assertEqual(scan.found, 3)
        with patch.object(self.link, 'add', return_value=c.Reply(True, 1)) as add:
            scan.add_selected.emit([0, 2])
        self.assertEqual([call.args[0]['url'] for call in add.call_args_list], [urls[0], urls[2]])

    def test_tray_state_follows_the_queue(self):
        self.link.items = [dict(state='down', speed=2.5), dict(state='wait', speed=0)]
        self.assertEqual(self.link.summary()[0:2], ('down', '1 indiriliyor · 2.5 MB/sn'))
        self.link.items = [dict(state='paused', speed=0)]
        self.assertEqual(self.link.summary()[0], 'paused')
        self.link.items = [dict(state='err', speed=0), dict(state='down', speed=1)]
        self.assertEqual(self.link.summary()[0], 'err')
        self.link.items = [dict(state='err', speed=0, size=0, done=0, name='Hata'), dict(state='paused', speed=0, size=0, done=0, name='Duraklatıldı')]
        self.shell._tick()
        self.assertEqual(self.shell.tray.pause_act.text(), 'Hepsini sürdür')
        self.link.items = []
        self.assertEqual(self.link.summary()[1], 'Kuyruk boş')

    def test_auto_start_and_hud_text_size_follow_the_settings(self):
        self.link.adapter.settings['auto_start_downloads'] = False
        self.window.rail.select('scan')
        self.window.scan.urls = ['https://files.example.org/a.zip']
        with patch.object(self.link, 'add', return_value=c.Reply(True, 1)) as add:
            self.shell._scan_selected([0])
        self.assertEqual(add.call_args.kwargs, {'start': False})
        self.assertTrue(self.window.rail.buttons['queue'].isChecked())
        self.settings['hud_text_size'] = 'large'
        self.shell.show_hud()
        self.assertEqual((self.shell.hud.k, self.shell.hud.width()), (1.2, round(NARROW * 1.2)))
        self.shell.hud.close()

    def test_hud_follows_the_queue_and_remembers_where_it_was_dragged(self):
        rows = [dict(state='down', speed=2.0, size=10.0, done=4.0), dict(state='wait', speed=0, size=0, done=0),
                dict(state='done', speed=0, size=50.0, done=50.0)]
        speed, active, waiting, fraction, eta, paused = hud_state(rows)
        self.assertEqual((speed, active, waiting, paused), (2.0, 1, 1, False))
        self.assertAlmostEqual(fraction, 0.4)
        self.assertAlmostEqual(eta, 6 * 1024 * 1024 / 2e6)
        self.assertEqual(hud_state([dict(state='paused', speed=0, size=5.0, done=1.0)])[5], True)
        self.assertEqual(hud_state([])[3:5], (0.0, None))

        self.assertIsNone(self.shell.hud)  # off unless the setting asks for it
        spot = QGuiApplication.primaryScreen().availableGeometry().topLeft() + QPoint(40, 30)
        self.settings['hud_position'] = [spot.x(), spot.y()]
        self.shell.show_hud()
        hud = self.shell.hud
        self.assertFalse(hud.isVisible())  # 2.0.6: nothing downloads, so no HUD
        self.assertEqual((hud.x(), hud.y()), (spot.x(), spot.y()))
        with patch.object(self.link, 'items', [dict(state='paused', speed=0.0, size=10.0, done=2.0)]):
            self.shell._tick()
            self.assertTrue(hud.isVisible())  # a paused download keeps it up
            self.assertEqual(hud.sub.text(), 'Duraklatıldı · 1 dosya')
        self.shell._tick()
        self.app.processEvents()
        self.spin(lambda: not hud.isVisible())  # the last one is gone: it fades out
        hud.set_live(True)
        with patch('ui.app_shell.save_settings') as saved:
            hud.move(spot + QPoint(25, 15))
            hud.moved.emit(hud.x(), hud.y())
        self.assertEqual(self.settings['hud_position'], [spot.x() + 25, spot.y() + 15])
        saved.assert_called_once_with(self.settings)
        with patch.object(self.app, 'quit'):
            self.shell.quit()
        self.assertFalse(hud.isVisible())

    def test_dark_surfaces_are_opaque_and_add_dialog_never_clips(self):
        import re
        from ui import theme

        theme.use('dark')
        sheet = theme.qss()
        # Every qlineargradient in QSS must use opaque hex stops (never rgba alpha < 1 that bleeds behind!)
        for grad in re.findall(r'qlineargradient\([^)]+\)', sheet):
            self.assertNotIn('rgba(', grad, f'Translucent gradient leaks background: {grad}')
        self.window.resize(1280, 740)
        self.window.add_dialog.open_with(self.window, url='https://www.youtube.com/watch?v=test', from_browser=True, probe=False)
        self.app.processEvents()
        self.assertLessEqual(self.window.add_dialog.modal.height(), self.window.height() - 20)
        self.window.add_dialog.close_dialog()


if __name__ == '__main__':
    unittest.main()
