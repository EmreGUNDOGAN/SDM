"""F1b · E14 on real choices: only a new user sees it, real folder options, the choices land in settings and the
engine, the look is applied live, the extension step reports "Bağlı" once the bridge hears a browser."""
import os
import tempfile
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-welcome-'))
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from ui import theme  # noqa: E402
from ui import welcome_link as w  # noqa: E402

Usage = namedtuple('Usage', 'free')


class WelcomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.window = QWidget()
        from ui.add_dialog import AddDialog
        self.window.add_dialog = AddDialog(self.window)
        self.window.link = MagicMock(folder='')
        self.window.link.adapter.database.get_all_downloads.return_value = []
        self.window.apply_look = MagicMock()
        self.bridge = MagicMock()
        self.bridge.client_snapshot.return_value = {}
        self.settings = {'download_dir': 'C:/eski', 'category_folders': {}}

    def test_who_sees_it_and_which_drive_is_offered(self):
        self.assertTrue(w.should_welcome({}, []))
        self.assertFalse(w.should_welcome({'welcome_done': True}, []))
        self.assertFalse(w.should_welcome({}, [{'id': 1}]))  # a Tk user with history is not asked again
        sizes = {'C:\\': 900e9, 'D:\\': 182e9, 'E:\\': 1200e9}

        def usage(root):
            if root not in sizes:
                raise OSError
            return Usage(sizes[root])
        with patch.dict(os.environ, {'SystemDrive': 'C:'}):
            self.assertEqual(w.roomiest_drive('CDEF', usage), ('E:\\İndirilenler', 1200e9))
            self.assertIsNone(w.roomiest_drive('CD', usage))  # the system drive is already option 1

    def test_choices_land_in_settings_and_the_engine(self):
        with patch('ui.welcome_link.roomiest_drive', return_value=('E:\\İndirilenler', 1200e9)), \
                patch('ui.welcome_link.save_settings') as saved:
            link = w.WelcomeLink(self.window, self.settings, self.bridge)
            d = link.dialog
            self.assertIsNotNone(d)
            self.assertEqual(d.dirs[1].title, 'E:\\İndirilenler')
            self.assertIn('1200 GB', d.dirs[1].note)
            d.looks['light'].click()
            self.window.apply_look.assert_called_with('light')
            with patch('ui.welcome_link.subprocess.Popen'):
                d.conn_btn.click()
            self.assertEqual(d.conn, 1)
            self.bridge.client_snapshot.return_value = {'Chrome': {'version': '1.2.0'}}
            end = time.monotonic() + 3
            while d.conn != 2 and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.02)
            self.assertEqual(d.conn, 2)
            d.go(4)
            d.next_btn.click()
        s = self.settings
        self.assertEqual((s['download_dir'], s['qt_look'], s['welcome_done']), ('E:\\İndirilenler', 'light', True))
        self.assertEqual(Path(s['category_folders']['Video']), Path('E:\\İndirilenler') / 'Video')
        saved.assert_called_once_with(s)
        self.window.link.adapter.apply_settings.assert_called_once_with(s)
        self.assertEqual(self.window.link.folder, 'E:\\İndirilenler')
        self.assertEqual(self.window.add_dialog.folder,self.window.link.folder)

    def test_not_shown_when_done(self):
        self.settings['welcome_done'] = True
        self.assertIsNone(w.WelcomeLink(self.window, self.settings, self.bridge).dialog)


if __name__ == '__main__':
    unittest.main()
