"""Shared Queue/Torrent design, numeric sorting and real selected-file removal."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-list-test-'))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ui import theme
from ui.main_window import MainWindow
import test_ui_qt_rows as row_tests
import engine_contract as c
import hashlib
from unittest.mock import patch
from test_engine_adapter import BODY


class ListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.USER_ANIMATIONS = False

    def setUp(self):
        self.w = MainWindow()
        self.w.resize(1800, 1000)
        self.items = [dict(id=i, kind='file', name=f'Dosya {i}.zip', site='files.example.org', fmt='ZIP',
                           size=size, done=0, speed=0, state='paused', torrent=True, peers=i, peers_known=10)
                      for i, size in ((1, 1000), (2, 20), (3, 200), (4, 0))]
        for page in (self.w.queue, self.w.torrent):
            page.show_items(self.items)
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def order(self, page):
        layout = page.rows_layout
        return [layout.itemAt(i).widget().id for i in range(layout.count())
                if getattr(layout.itemAt(i).widget(), 'id', None) is not None]

    def test_shared_layout_sort_selection_and_refresh_in_both_themes(self):
        for mode in ('dark', 'light'):
            self.w.apply_look(mode)
            for key, page in (('queue', self.w.queue), ('torrent', self.w.torrent)):
                with self.subTest(mode=mode, page=key):
                    self.w.go(key)
                    self.app.processEvents()
                    controls = page.controls
                    self.assertEqual(page.header.height(), 32)
                    self.assertEqual(page.rows[1].minimumHeight(), 52 if key == "torrent" else 82)
                    self.assertEqual(page.layout().contentsMargins().left(), 16)
                    controls.sort_key = None
                    controls.sort('size')
                    self.assertEqual(self.order(page), [2, 3, 1, 4])
                    controls.sort('size')
                    self.assertEqual(self.order(page), [1, 3, 2, 4])
                    self.assertEqual(list(page.rows), [1, 2, 3, 4])
                    controls.set_selecting(True)
                    QTest.mouseClick(controls.checks[1], Qt.MouseButton.LeftButton)
                    QTest.mouseClick(controls.checks[3], Qt.MouseButton.LeftButton)
                    self.assertEqual(controls.selected, {1, 3})
                    self.assertEqual(controls.count.text(), '2 öğe seçildi')
                    page.show_items(self.items)
                    self.assertEqual(controls.selected, {1, 3})
                    self.assertFalse(self.w.drawer.isVisible())
                    page.search.setText('Dosya 2')
                    self.app.processEvents()
                    controls.select_visible(True)
                    self.assertEqual(controls.selected, {1, 2, 3})
                    controls.clear()
                    page.search.clear()
                    controls.set_selecting(False)
                    self.assertTrue(all(not row.property('sel') for row in page.rows.values()))
        self.assertEqual(self.w.torrent.rows[1].peers.text(), '1 / 10')

    def test_completion_preference_moved_once_and_remains_independent(self):
        from ui.settings_page import GENERAL, TOGGLES
        self.assertNotIn('donewin', [k for k, *_ in GENERAL])
        keys = [k for k, *_ in TOGGLES]
        self.assertEqual(keys[keys.index('done_toast')+1], 'donewin')
        s = self.w.settings
        was_toast = s.cur['done_toast']
        s.switches['donewin'].click()
        self.assertEqual(s.cur['done_toast'], was_toast)
        s.revert()
        self.assertEqual(s.cur['donewin'], s.saved_values['donewin'])

    def test_small_real_files_do_not_display_zero_megabytes(self):
        from ui.queue_page import fmt_size
        self.assertEqual(fmt_size(225/1048576), '225 B')
        self.assertEqual(fmt_size(8192/1048576), '8 KB')
        self.assertEqual(fmt_size(2), '2 MB')


class RealBulkRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
    setUp = row_tests.RowTests.setUp
    tearDown = row_tests.RowTests.tearDown
    spin = row_tests.RowTests.spin
    finished = row_tests.RowTests.finished

    def test_popup_hide_then_reenable_in_settings_preserves_other_edits(self):
        from ui.page_link import PageLink
        from utils import DEFAULT_SETTINGS, load_settings
        settings = dict(DEFAULT_SETTINGS, download_dir=str(self.root), notifications_enabled=False,
                        completion_popup=True, welcome_done=True)
        self.rows.settings = settings
        with patch('file_association.available', return_value=False):
            pages = PageLink(self.window, self.link, settings)
        try:
            self.finished()
            self.spin(lambda: self.rows.done is not None)
            page = self.window.settings
            page.conn.setValue(8)
            self.rows.done.hide_next.setChecked(True)
            self.assertFalse(settings['completion_popup'])
            self.assertFalse(page.switches['donewin'].isChecked())
            self.assertEqual(page.cur['conn'], 8)
            page.switches['donewin'].click()
            page.save()
            self.assertTrue(settings['completion_popup'])
            self.assertTrue(load_settings()['completion_popup'])
        finally:
            pages.timer.stop()
            pages.scan_link.close()

    def test_five_of_ten_real_downloads_only_selected_records_removed(self):
        self.rows.settings['completion_popup'] = False
        ids = []
        for index in range(10):
            reply = self.link.add({'url': self.url+f'?item={index}', 'name': f'file-{index}.bin'}, start=True)
            self.assertTrue(reply.ok)
            self.spin(lambda: self.window.queue.rows.get(reply.download_id) is not None
                      and self.window.queue.rows[reply.download_id].state == 'done')
            ids.append(reply.download_id)
        paths = {did: Path(self.adapter.database.get_download(did)['filepath']) for did in ids}
        selected = set(ids[::2])
        controls = self.window.queue.controls
        controls.set_selecting(True)
        for did in selected:
            QTest.mouseClick(controls.checks[did], Qt.MouseButton.LeftButton)
        QTest.mouseClick(controls.remove_button, Qt.MouseButton.LeftButton)
        dialog = self.rows.remove_dialog
        self.assertEqual(dialog.count, 5)
        self.assertEqual(dialog.choice, 'keep')   # 2.0.5: the safe default
        dialog.go.click()
        self.spin(lambda: not selected.intersection(self.window.queue.rows))
        self.assertEqual(set(self.window.queue.rows), set(ids)-selected)
        self.assertFalse(controls.selecting)
        self.assertTrue(all(path.is_file() for path in paths.values()))

    def test_explicit_permanent_delete_removes_payload_not_parent_or_other_file(self):
        self.rows.settings['completion_popup'] = False
        did = self.finished()
        path = Path(self.adapter.database.get_download(did)['filepath'])
        other = self.root/'keep.txt'
        other.write_bytes(b'keep')
        self.rows.ask_remove(did)
        dialog = self.rows.remove_dialog
        self.assertEqual(dialog.choice, 'keep')
        dialog.pick('delete')   # 2.0.5: one step, no "with the file" tick first
        self.assertEqual(dialog.go.text(), 'Kalıcı olarak sil')
        dialog.go.click()
        self.spin(lambda: self.adapter.database.get_download(did) is None)
        self.assertFalse(path.exists())
        self.assertEqual(other.read_bytes(), b'keep')
        self.assertTrue(self.root.is_dir())

    def test_stop_keeps_partial_data_and_http_can_resume(self):
        self.rows.settings['completion_popup'] = False
        self.link.connections = 1
        self.adapter.submit(c.SetSpeedLimit(None, 128*1024))
        reply = self.link.add({'url': self.url.replace('/file', '/shared'), 'name': 'resume.bin'}, start=True)
        self.assertTrue(reply.ok)
        did = reply.download_id
        self.spin(lambda: did in self.window.queue.rows and self.window.queue.rows[did].item['done'] > 0
                  and self.window.queue.rows[did].state == 'down')
        self.link.act(did, 'stop')
        self.spin(lambda: self.adapter.snapshot()[0].state == c.State.CANCELLED)
        self.link.poll()
        self.assertEqual(self.window.queue.rows[did].chip.text(), 'Durduruldu')
        self.assertTrue(any(path.exists() for path in self.adapter.removal_paths(did)))
        self.link.act(did, 'play')
        self.spin(lambda: self.window.queue.rows[did].state == 'done')
        path = Path(self.adapter.database.get_download(did)['filepath'])
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(BODY).digest())


if __name__ == '__main__':
    unittest.main()
