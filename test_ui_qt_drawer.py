"""Real Qt clicks on the shared detail drawer; disposable data, no engine or user profile."""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-drawer-test-'))
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from ui import theme
from ui.main_window import MainWindow


class DrawerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.USER_ANIMATIONS = False

    def setUp(self):
        theme.use('dark')
        self.app.setStyleSheet(theme.qss())
        self.window = MainWindow()
        self.window.resize(1440, 900)
        self.items = [dict(id=i, kind='file', name=f'Örnek {i}.zip', site='files.example.org', fmt='ZIP',
                           size=100, done=40, speed=2, state='down') for i in (1, 2)]
        self.window.queue.show_items(self.items, [], 0, 100)
        self.window.details = {it['id']: it for it in self.items}
        self.window.show()
        self.app.processEvents()
        QTest.mouseClick(self.window.queue.rows[1], Qt.MouseButton.LeftButton)
        self.assertTrue(self.window.drawer.isVisible())

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_inside_stays_open_outside_closes_and_click_is_not_swallowed(self):
        d = self.window.drawer
        QTest.mouseClick(d.pct, Qt.MouseButton.LeftButton)
        self.assertTrue(d.isVisible())
        clicked = []
        button = self.window.rail.buttons['settings']
        button.clicked.connect(lambda: clicked.append(True))
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertFalse(d.isVisible())
        self.assertEqual(clicked, [True])
        self.assertIs(self.window.stack.currentWidget(), self.window.settings)
        self.assertEqual(self.window.queue.layout().contentsMargins().right(), 16)

    def test_pin_keeps_open_unpin_restores_outside_close_in_both_themes(self):
        d = self.window.drawer
        for mode in ('dark', 'light'):
            with self.subTest(mode=mode):
                self.window.apply_look(mode)
                self.window.open_details(1)
                self.assertFalse(d.pin.isChecked())
                QTest.mouseClick(d.pin, Qt.MouseButton.LeftButton)
                self.assertTrue(d.pin.isChecked())
                self.assertIn('kaldır', d.pin.toolTip())
                QTest.mouseClick(self.window.queue.header, Qt.MouseButton.LeftButton)
                self.assertTrue(d.isVisible())
                self.app.sendEvent(self.window, QEvent(QEvent.Type.WindowDeactivate))
                self.assertTrue(d.isVisible())
                QTest.mouseClick(d.pin, Qt.MouseButton.LeftButton)
                QTest.mouseClick(self.window.queue.header, Qt.MouseButton.LeftButton)
                self.assertFalse(d.isVisible())

    def test_x_and_escape_close_even_pinned_and_reopen_is_unpinned(self):
        d = self.window.drawer
        QTest.mouseClick(d.pin, Qt.MouseButton.LeftButton)
        close = next(b for b in d.findChildren(QPushButton) if b.accessibleName() == 'Kapat')
        QTest.mouseClick(close, Qt.MouseButton.LeftButton)
        self.assertFalse(d.isVisible())
        self.window.open_details(1)
        self.assertFalse(d.pin.isChecked())
        QTest.mouseClick(d.pin, Qt.MouseButton.LeftButton)
        QTest.keyClick(d, Qt.Key.Key_Escape)
        self.assertFalse(d.isVisible())

    def test_different_row_replaces_detail_and_stays_open(self):
        for pinned in (False, True):
            with self.subTest(pinned=pinned):
                self.window.drawer.pin.setChecked(pinned)
                QTest.mouseClick(self.window.queue.rows[2], Qt.MouseButton.LeftButton)
                self.assertTrue(self.window.drawer.isVisible())
                self.assertEqual(self.window.drawer.item_id, 2)
                self.assertEqual(self.window.drawer.pin.isChecked(), pinned)
                self.window.open_details(1)

    def test_switching_rows_on_an_open_drawer_does_not_replay_the_slide(self):
        # 2.0.4: a pinned drawer flickered (slide-in replayed) when moving from row to row.
        drawer = self.window.drawer
        drawer.pin.setChecked(True)
        spot = drawer.pos()
        with patch('ui.detail_drawer.motion.animate') as animate:
            QTest.mouseClick(self.window.queue.rows[2], Qt.MouseButton.LeftButton)
        self.assertFalse([c for c in animate.call_args_list if c.args and c.args[0] is drawer], 'slide replayed')
        self.assertEqual((drawer.item_id, drawer.pos(), drawer.isVisible()), (2, spot, True))

    def test_deactivation_closes_unpinned_and_hidden_drawer_does_not_filter_clicks(self):
        self.app.sendEvent(self.window, QEvent(QEvent.Type.WindowDeactivate))
        self.assertFalse(self.window.drawer.isVisible())
        QTest.mouseClick(self.window.queue.rows[2], Qt.MouseButton.LeftButton)
        self.assertTrue(self.window.drawer.isVisible())
        self.assertEqual(self.window.drawer.item_id, 2)

    def test_torrent_row_opens_same_drawer_and_outside_click_closes(self):
        self.window.drawer.close_drawer()
        self.window.go('torrent')
        items = [dict(self.items[0], torrent=True, up=0, peers=2, peers_known=5)]
        self.window.torrent.show_items(items)
        self.app.processEvents()
        QTest.mouseClick(self.window.torrent.rows[1], Qt.MouseButton.LeftButton)
        self.assertTrue(self.window.drawer.isVisible())
        self.assertEqual(self.window.drawer.item_id, 1)
        QTest.mouseClick(self.window.torrent.header, Qt.MouseButton.LeftButton)
        self.assertFalse(self.window.drawer.isVisible())


if __name__ == '__main__':
    unittest.main()
