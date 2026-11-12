"""2.0.4 taslak B: Tarih sütunu (eklenme zamanı) ve tıklayınca yeniden eskiye / eskiden yeniye sıralama."""
import datetime as dt
import os
import tempfile
import unittest

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-date-column-test-'))
from PySide6.QtWidgets import QApplication
from ui import theme
from ui.main_window import MainWindow
from ui.queue_page import fmt_added


class DateColumnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.USER_ANIMATIONS = False

    def setUp(self):
        theme.use('dark')
        self.app.setStyleSheet(theme.qss())
        self.window = MainWindow()
        self.window.resize(1440, 900)
        now = dt.datetime.now()
        stamps = {1: now - dt.timedelta(days=9), 2: now, 3: now - dt.timedelta(days=1)}
        self.items = [dict(id=i, kind='file', name=f'Örnek {i}.zip', site='files.example.org', fmt='ZIP',
                           size=100, done=100, speed=0, state='done', added=stamps[i].strftime('%Y-%m-%d %H:%M:%S'))
                      for i in (1, 2, 3)]
        self.window.queue.show_items(self.items, [], 0, 100)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def order(self):
        layout = self.window.queue.rows_layout
        rows = {row: did for did, row in self.window.queue.rows.items()}
        return [rows[layout.itemAt(i).widget()] for i in range(layout.count()) if layout.itemAt(i).widget() in rows]

    def test_date_text_and_header_sorts_newest_first_then_oldest(self):
        page = self.window.queue
        self.assertTrue(page.rows[2].date.text().startswith('Bugün '))
        self.assertTrue(page.rows[3].date.text().startswith('Dün '))
        self.assertEqual(fmt_added('2025-03-08 10:00:00'), '8 Mar 2025')
        self.assertEqual(fmt_added(None), '—')
        button = page.controls.buttons['date']
        self.assertEqual(page.controls.titles['date'], 'TARİH')
        button.click()
        self.assertEqual(self.order(), [2, 3, 1])
        self.assertTrue(button.text().endswith('↓'))
        button.click()
        self.assertEqual(self.order(), [1, 3, 2])

    def test_torrent_list_has_the_same_date_column(self):
        # 2.0.5: the Torrent page had no Tarih column.
        page = self.window.torrent
        items = [dict(it, kind='torrent', torrent=True, up=0, peers=0, peers_known=0) for it in self.items]
        page.show_items(items)
        self.assertTrue(page.rows[2].date.text().startswith('Bugün '))
        self.assertEqual(page.controls.titles['date'], 'TARİH')
        page.controls.buttons['date'].click()
        layout = page.rows_layout
        rows = {row: did for did, row in page.rows.items()}
        order = [rows[layout.itemAt(i).widget()] for i in range(layout.count()) if layout.itemAt(i).widget() in rows]
        self.assertEqual(order, [2, 3, 1])
        page._toggle_column('Tarih', False)
        self.assertTrue(page.rows[1].date.isHidden())
        self.assertFalse(page.rows[1].upload.isHidden())

    def test_date_column_can_be_hidden_from_the_column_menu(self):
        page = self.window.queue
        page._toggle_column('Tarih', False)
        self.assertTrue(page.rows[1].date.isHidden())
        self.assertFalse(page.rows[1].size.isHidden())


if __name__ == '__main__':
    unittest.main()
