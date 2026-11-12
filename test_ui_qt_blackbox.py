"""2.0.5 Kara kutu with a real local download: locked until the (fake) antivirus says clean, deleted for good on a
threat, an abort or a missed 6 h deadline. Real NTFS lock and Mark of the Web are checked on the real file."""
import os
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-blackbox-test-'))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import blackbox as bb
import test_ui_qt_rows as row_tests
from ui import theme


def denied(path):
    return '(DENY)' in subprocess.run(['icacls', str(path)], capture_output=True, text=True).stdout


class BlackBoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.USER_ANIMATIONS = False

    spin = row_tests.RowTests.spin

    def setUp(self):
        self.store = tempfile.TemporaryDirectory()
        self.config = patch('blackbox.ensure_config_dir', return_value=Path(self.store.name))
        self.config.start()
        self.gate, self.answer, self.asked = threading.Event(), ('clean', 'Tehdit yok.'), []

        def scan(path):
            self.asked.append(path)
            self.gate.wait(20)
            return self.answer
        self.scan = patch('ui.blackbox_link.antivirus.scan', side_effect=scan)
        self.scan.start()
        row_tests.RowTests.setUp(self)
        self.rows.settings['completion_popup'] = True

    def tearDown(self):
        self.gate.set()
        for win in list(self.rows.blackbox.windows.values()):
            win.state = 'gone'
            win.close()
        row_tests.RowTests.tearDown(self)
        self.scan.stop()
        self.config.stop()
        self.store.cleanup()

    def locked_download(self):
        reply = self.link.add(dict(url=self.url, mode='file', name='kurulum.exe', blackbox=True), start=True)
        self.assertTrue(reply.ok)
        did = reply.download_id
        self.spin(lambda: did in self.rows.blackbox.windows)
        record = self.link.locked[did]
        return did, Path(record['path']), self.rows.blackbox.windows[did]

    def test_clean_scan_releases_the_real_name_and_until_then_it_stays_shut(self):
        did, path, win = self.locked_download()
        self.assertEqual(path.name, 'kurulum.exe.karakutu')
        self.assertFalse((path.parent / 'kurulum.exe').exists())
        self.assertTrue(denied(path))                                    # lock 2
        self.assertIn('ZoneId=3', Path(f'{path}:Zone.Identifier').read_text())   # lock 3
        self.assertIsNone(self.rows.done)                                # no ordinary completion window
        self.assertEqual(win.state, 'scanning')
        win.close()
        QTest.keyClick(win, Qt.Key.Key_Escape)
        self.assertTrue(win.isVisible() and win.close_btn.isHidden())    # cannot be closed while scanning
        self.spin(lambda: self.window.queue.rows[did].chip.text() == 'Taranıyor')
        row = self.window.queue.rows[did]
        self.assertEqual(row.name.text(), 'kurulum.exe')
        self.assertFalse(row.lock.isHidden())
        self.assertRegex(row.eta.text(), r'^5 sa 5\d dk$')                # Kalan: time until it is deleted
        self.gate.set()
        self.spin(lambda: win.state == 'clean')
        real = path.parent / 'kurulum.exe'
        self.assertTrue(real.is_file() and not path.exists())
        self.assertFalse(denied(real))
        self.assertIn('ZoneId=3', Path(f'{real}:Zone.Identifier').read_text())   # Windows still warns once
        self.assertNotIn(did, self.link.locked)
        self.assertEqual(self.adapter.database.get_download(did)['filepath'], str(real))
        self.spin(lambda: self.window.queue.rows[did].chip.text() == 'Tamamlandı')
        self.assertTrue(self.window.queue.rows[did].lock.isHidden())
        win.close()
        self.assertFalse(win.isVisible())

    def test_threat_deletes_the_file_for_good_and_removes_the_row(self):
        self.answer = ('threat', 'Tehdit bulundu.')
        did, path, win = self.locked_download()
        self.gate.set()
        self.spin(lambda: win.state == 'threat')
        self.assertFalse(path.exists())
        self.spin(lambda: did not in self.window.queue.rows)
        self.assertNotIn(did, bb.load())

    def test_unsure_stays_locked_and_the_deadline_deletes_it(self):
        self.answer = ('unsure', 'Tarama tamamlanamadı.')
        did, path, win = self.locked_download()
        self.gate.set()
        self.spin(lambda: win.state == 'unsure')
        self.assertTrue(path.is_file() and denied(path))
        self.assertFalse(win.timer_row.isHidden())
        self.rows.blackbox.sweep(datetime.now(timezone.utc) + timedelta(hours=5))
        self.assertTrue(path.is_file())                                  # not yet
        self.rows.blackbox.sweep(datetime.now(timezone.utc) + timedelta(hours=6, minutes=1))
        self.assertFalse(path.exists())
        self.spin(lambda: did not in self.window.queue.rows)

    def test_abort_asks_once_more_then_deletes_for_good(self):
        did, path, win = self.locked_download()
        win.buttons['abort'].click()
        self.assertTrue(win.isVisible() and path.exists())               # only the question so far
        self.assertFalse(win.buttons['confirm'].isHidden())
        win.buttons['back'].click()
        self.assertEqual(win.state, 'scanning')
        win.buttons['abort'].click()
        win.buttons['confirm'].click()
        self.assertEqual(win.state, 'gone')
        self.assertFalse(path.exists())
        self.gate.set()                                                  # the late scan answer is ignored
        self.spin(lambda: did not in self.window.queue.rows)
        self.assertNotIn(did, self.link.locked)

    def test_option_is_offered_for_files_only_and_carried_in_the_choice(self):
        dialog = self.window.add_dialog
        url = 'https://files.example.org/kurulum.exe'
        dialog.open_with(self.window, url, False, probe=False)
        dialog.set_file(url, dict(filename='kurulum.exe', filesize=10))
        self.assertTrue(dialog.box_row.isVisibleTo(dialog))
        dialog.box_switch.click()
        self.assertEqual((dialog.choice()['blackbox'], dialog.now.text()), (True, 'Kara kutuya indir'))
        dialog.set_loading()                                              # a video link: no Kara kutu
        self.assertFalse(dialog.box_row.isVisibleTo(dialog))
        self.assertFalse(dialog.blackbox)
        dialog.close_dialog()


if __name__ == '__main__':
    unittest.main()
