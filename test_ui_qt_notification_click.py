"""Completion tray message clicks open the correct folder, not the main window."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-tray-test-'))
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from ui.tray import Tray


class NotificationClickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)/'İndirilen dosyalar'
        self.folder.mkdir()
        self.file = self.folder/'Örnek.mp4'
        self.file.write_bytes(b'example')
        self.tray = Tray()
        self.os_message = patch.object(QSystemTrayIcon, 'showMessage')
        self.native = self.os_message.start()
        self.addCleanup(self.os_message.stop)
        self.open = patch('os.startfile')
        self.opened = self.open.start()
        self.addCleanup(self.open.stop)

    def tearDown(self):
        self.tray.hide()
        self.tray.menu.close()
        self.tray.menu.deleteLater()
        self.tray.deleteLater()
        self.app.processEvents()

    def test_completion_click_opens_payload_parent(self):
        self.tray.show_completion(self.file.name, str(self.file))
        self.tray.messageClicked.emit()
        self.opened.assert_called_once_with(str(self.folder))

    def test_album_completion_opens_album_directory_itself(self):
        self.tray.show_completion('Örnek albüm', str(self.folder))
        self.tray.messageClicked.emit()
        self.opened.assert_called_once_with(str(self.folder))

    def test_other_message_replaces_completion_without_opening_stale_folder(self):
        self.tray.show_completion(self.file.name, str(self.file))
        self.tray.showMessage('Bilgi', 'Başka bir bildirim')
        self.tray.messageClicked.emit()
        self.opened.assert_not_called()

    def test_latest_completion_has_its_own_folder(self):
        other = self.folder/'Alt klasör'
        other.mkdir()
        self.tray.show_completion(self.file.name, str(self.file))
        self.tray.show_completion('Başka.zip', str(other/'Başka.zip'))
        self.tray.messageClicked.emit()
        self.opened.assert_called_once_with(str(other))

    def test_missing_folder_and_shell_failure_do_not_crash(self):
        self.tray.show_completion(self.file.name, str(self.file))
        self.file.unlink(); self.folder.rmdir()
        self.tray.messageClicked.emit()
        self.opened.assert_not_called()
        self.assertEqual(self.native.call_args.args[0], 'Klasör bulunamadı')
        self.folder.mkdir()
        self.tray.show_completion(self.file.name, str(self.file))
        self.opened.side_effect = OSError('shell unavailable')
        self.tray.messageClicked.emit()


if __name__ == '__main__':
    unittest.main()
