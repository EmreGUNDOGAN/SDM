"""F1b: row menu actions, detail drawer, hash card, completion window, drops and shortcuts on the real adapter
(local HTTP, temp database)."""
import hashlib
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-rows-'))
from PySide6.QtCore import QMimeData, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_adapter as a  # noqa: E402
import engine_contract as c  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from media_adapter import MediaAdapter, shared_ids  # noqa: E402
from origin_budget import OriginBudget  # noqa: E402
from test_engine_adapter import BODY, Server  # noqa: E402
from ui import row_link, theme  # noqa: E402
from ui.engine_link import EngineLink  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


class RowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.budget = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'origins.db'))
        self.budget.start()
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
        self.rows = row_link.RowLink(self.window, self.link, {'notifications_enabled': False, 'completion_popup': True})
        self.window.show()

    def tearDown(self):
        if self.rows.done:
            self.rows.done.close_window()
        self.rows.live.stop()
        self.link.timer.stop()
        self.media.close()
        self.adapter.close()
        self.window.close()
        self.window.deleteLater()
        self.budget.stop()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def spin(self, until, limit=30):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.02)
        self.fail('condition never met')

    def finished(self):
        reply = self.link.add({'url': self.url}, start=True)
        self.spin(lambda: self.window.queue.rows.get(reply.download_id) is not None
                  and self.window.queue.rows[reply.download_id].state == 'done')
        return reply.download_id

    def test_finished_download_opens_the_completion_window_with_real_numbers(self):
        did = self.finished()
        self.spin(lambda: self.rows.done is not None)
        win = self.rows.done
        self.assertFalse(win.card.isHidden())
        scanned = []
        with patch('ui.row_link.antivirus.scan', lambda path: scanned.append(path) or ('threat', 'Tehdit bulundu.')):
            win.scan_btn.click()
            self.assertEqual(win.scan, 'scanning')
            self.spin(lambda: win.scan == 'threat')
        self.assertEqual(Path(scanned[0]).name, self.adapter.database.get_download(did)['filename'])
        self.assertEqual(win.scan_detail.text(), 'Tehdit bulundu.')
        self.assertFalse(win.report_btn.isHidden())
        row = self.adapter.database.get_download(did)
        self.assertEqual(win.name.text(), row['filename'])
        self.assertEqual(win.path.text(), str(self.root))
        # 2.0.4 taslak C: centred, remembers where it was dragged. 2.0.6: closes by itself after 2 minutes (setting
        # done_auto_close, on by default) unless pinned, hovered or scanning.
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.assertLessEqual(abs(win.geometry().center().x() - screen.center().x()), 2)
        self.assertTrue(win.auto and win.pin.isVisibleTo(win) and win._tick.isActive())
        win.pin.setChecked(True)
        win.left = 0.05
        win._step()
        self.assertTrue(win.isVisible())
        win.moved.emit(120, 140)
        self.assertEqual(self.rows.settings['done_position'], [120, 140])
        win.hide_next.setChecked(True)
        self.assertFalse(self.rows.settings['completion_popup'])

    def test_risky_types_scan_by_themselves_and_both_new_settings_turn_off(self):
        """2.0.6: programs/archives/documents are scanned as the window opens (auto_scan); done_auto_close off keeps
        the old never-closing window."""
        import sqlite3
        from contextlib import closing
        from types import SimpleNamespace
        did = self.finished()
        self.spin(lambda: self.rows.done is not None)
        self.assertEqual(self.rows.done.scan, 'idle')  # 'file' has no risky extension: the button waits
        self.rows.done.close_window()
        with closing(sqlite3.connect(self.adapter.database.db_path)) as conn, conn:
            conn.execute("UPDATE downloads SET filename='setup.zip' WHERE id=?", (did,))
        event = SimpleNamespace(env=SimpleNamespace(download_id=did), path=str(self.root / 'setup.zip'), size=10,
                                seconds=1)
        scanned = []
        with patch('ui.row_link.antivirus.scan', lambda path: scanned.append(path) or ('clean', 'Temiz.')):
            self.rows.on_finished(event)
            self.spin(lambda: scanned and self.rows.done.scan != 'scanning')
            self.assertEqual(Path(scanned[0]).name, 'setup.zip')
            self.rows.settings.update(auto_scan=False, done_auto_close=False)
            self.rows.on_finished(event)
            win = self.rows.done
            self.assertEqual((win.scan, len(scanned)), ('idle', 1))
            self.assertTrue(not win.auto and not win.pin.isVisibleTo(win) and not win._tick.isActive())
            win.left = 0.05
            win._step()
            self.assertTrue(win.isVisible())

    def test_real_download_notification_click_opens_download_folder(self):
        from types import SimpleNamespace
        from PySide6.QtWidgets import QSystemTrayIcon
        from ui.tray import Tray
        tray = Tray(self.window)
        self.rows.shell = SimpleNamespace(tray=tray)
        self.rows.settings['notifications_enabled'] = True
        with patch.object(QSystemTrayIcon, 'showMessage') as message, patch('os.startfile') as opened:
            did = self.finished()
            self.assertTrue(message.called)
            path = Path(self.adapter.database.get_download(did)['filepath'])
            self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(BODY).digest())
            tray.messageClicked.emit()
            opened.assert_called_once_with(str(path.parent))
        tray.hide()
        tray.menu.close()
        tray.menu.deleteLater()
        tray.deleteLater()

    def test_detail_drawer_reads_real_progress_and_log(self):
        did = self.finished()
        self.window.queue.opened.emit(did)
        drawer = self.window.drawer
        self.assertTrue(drawer.isVisible())
        self.assertEqual(drawer.name.text(), self.adapter.database.get_download(did)['filename'])
        it = self.rows.details(did)
        self.assertIn('tamamlandı', [m for _, m, _ in it['log']])
        self.assertIn(('Klasör', str(self.root), True), it['info'])
        with patch.object(row_link.QGuiApplication, 'clipboard') as board:
            drawer.copy_link.emit(did)
        board.return_value.setText.assert_called_once_with(self.adapter.database.get_download(did)['url'])

    def test_hash_card_shows_the_real_digest_and_reverifies(self):
        did = self.finished()
        self.window.queue.row_action.emit(did, 'hash')
        self.spin(lambda: did in self.rows.hash_cards)
        card, digest = self.rows.hash_cards[did]
        self.assertEqual(digest, hashlib.sha256(BODY).hexdigest())
        card.verify_btn.click()
        self.spin(lambda: card.result.text() == '✓ Eşleşti')
        path = Path(self.adapter.database.get_download(did)['filepath'])
        path.write_bytes(b'changed')
        card.verify_btn.click()
        self.spin(lambda: card.result.text() == '✕ Eşleşmedi')

    def test_restart_adds_a_new_row_and_priority_is_stored_in_list_order(self):
        first = self.finished()
        self.window.queue.row_action.emit(first, 'restart')
        self.spin(lambda: len(self.window.queue.rows) == 2)
        second = next(i for i in self.window.queue.rows if i != first)
        self.spin(lambda: self.window.queue.rows[second].state == 'done')
        self.assertNotEqual(self.adapter.database.get_download(first)['filepath'],
                            self.adapter.database.get_download(second)['filepath'])
        self.window.queue._picked(second, 'top')
        self.assertEqual((self.adapter.database.get_download(second)['priority'],
                          self.adapter.database.get_download(first)['priority']), (2, 1))

    def test_restart_of_a_stream_download_keeps_its_page_title_name(self):
        """2.0.9: "Sıfırdan indir" must not fall back to yt-dlp's "master [master]"."""
        import json
        from types import SimpleNamespace
        row = dict(url='https://cdn.example.org/master.m3u8', filepath=str(self.root / 'Dizi 8. Bölüm.mp4'),
                   options_json=json.dumps({'output_name': 'Dizi 8. Bölüm.mp4',
                                            'stream': {'kind': 'hls', 'page_url': 'https://site.example.org/watch'}}))
        media = SimpleNamespace(submit=lambda command: None)
        link = SimpleNamespace(media=media, owner=lambda did: media, add_command=lambda command, start: sent.append(command))
        sent = []
        stub = SimpleNamespace(db=SimpleNamespace(get_download=lambda did: row), link=link)
        row_link.RowLink.restart(stub, 5)
        self.assertEqual(sent[0].file_name, 'Dizi 8. Bölüm.mp4')

    def test_drops_and_shortcuts(self):
        dialog = self.window.add_dialog
        mime = QMimeData()
        mime.setUrls([QUrl('https://files.example.org/a.zip')])
        self.assertEqual(row_link.dropped_links(mime), ['https://files.example.org/a.zip'])
        listing = self.root / 'liste.txt'
        listing.write_text('https://a.example.org/1.zip\nhttps://a.example.org/2.zip\nmetin\n', encoding='utf-8')
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(listing))])
        self.assertEqual(len(row_link.dropped_links(mime)), 2)
        self.rows.dropped(['https://files.example.org/a.zip'])
        self.assertEqual(dialog.url.text(), 'https://files.example.org/a.zip')
        dialog.close_dialog()
        self.rows.dropped(['https://a.example.org/1.zip', 'https://a.example.org/2.zip'])  # N9 shows them first
        multi = self.rows.multi
        multi.box.appendPlainText('https://a.example.org/1.zip\nmetin')
        self.assertEqual(multi.chosen(), ['https://a.example.org/1.zip', 'https://a.example.org/2.zip'])
        self.assertIn('2 bağlantı eklenecek · 2 atlandı', multi.sum.text())
        with patch.object(self.link, 'add', return_value=c.Reply(True, 1)) as add:
            multi.queue_btn.click()
        self.assertEqual([(call.args[0]['url'], call.args[0]['queue'], call.kwargs) for call in add.call_args_list],
                         [('https://a.example.org/1.zip', 'Ana kuyruk', {'start': False}),
                          ('https://a.example.org/2.zip', 'Ana kuyruk', {'start': False})])
        self.rows.new_download()
        self.assertTrue(dialog.isVisible())

    def test_remove_asks_and_only_a_ticked_box_touches_the_file(self):
        gone = lambda did: self.adapter.database.get_download(did) is None and did not in self.window.queue.rows  # noqa: E731
        did = self.finished()
        path = Path(self.adapter.database.get_download(did)['filepath'])
        self.window.queue.row_action.emit(did, 'remove')
        d = self.rows.remove_dialog
        self.assertFalse(gone(did))  # only the question so far
        self.assertEqual(d.choice, 'keep')
        self.assertIn('geri alabilirsin', d.choices[1].text.text())   # a finished file can be restored from the bin
        d.go.click()  # default choice: the record goes, the file stays
        self.spin(lambda: gone(did))
        self.assertTrue(path.is_file())
        path.unlink()  # the next download of the same address may take the name again

        did = self.finished()
        path = Path(self.adapter.database.get_download(did)['filepath'])
        with patch('ui.row_link.to_recycle_bin', return_value=False) as recycle:
            self.window.queue.row_action.emit(did, 'remove')
            self.rows.remove_dialog.pick('bin')
            self.assertEqual(self.rows.remove_dialog.go.text(), 'Çöp kutusuna gönder')
            self.rows.remove_dialog.go.click()
            self.spin(lambda: recycle.called)
        recycle.assert_called_once_with(str(path))
        self.app.processEvents()
        self.assertFalse(gone(did))  # the bin refused: nothing removed
        with patch('ui.row_link.to_recycle_bin', return_value=True) as recycle:
            self.window.queue.row_action.emit(did, 'remove')
            self.rows.remove_dialog.pick('bin')
            self.rows.remove_dialog.go.click()
            self.spin(lambda: gone(did))
        self.spin(lambda: gone(did))


if __name__ == '__main__':
    unittest.main()
