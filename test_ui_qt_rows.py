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
        self.assertFalse(win.card.isVisible())  # no scanner behind the button yet
        row = self.adapter.database.get_download(did)
        self.assertEqual(win.name.text(), row['filename'])
        self.assertEqual(win.path.text(), str(self.root))
        win.hide_next.setChecked(True)
        self.assertFalse(self.rows.settings['completion_popup'])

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
        with patch.object(self.link, 'add', return_value=c.Reply(True, 1)) as add:
            self.rows.dropped(['https://a.example.org/1.zip', 'https://a.example.org/2.zip'])
        self.assertEqual([call.args[1:] or call.kwargs for call in add.call_args_list], [{'start': False}] * 2)
        self.rows.new_download()
        self.assertTrue(dialog.isVisible())


if __name__ == '__main__':
    unittest.main()
