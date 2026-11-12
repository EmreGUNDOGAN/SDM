"""2.0.5 taslak sekme 4: one-step removal choice, and the Recycle Bin asks before destroying a too-big file."""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-remove-choice-test-'))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ui import remove_dialog, theme
from ui.remove_dialog import RemoveDialog


class RemoveChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.USER_ANIMATIONS = False
        theme.use('dark')
        cls.app.setStyleSheet(theme.qss())

    def test_permanent_delete_is_one_click_and_the_safe_choice_is_default(self):
        dialog = RemoveDialog('film.mkv', '8,4 GB', True)
        sent = []
        dialog.confirmed.connect(sent.append)
        self.assertEqual((dialog.choice, dialog.go.text()), ('keep', 'Listeden kaldır'))
        QTest.mouseClick(dialog.choices[2], Qt.MouseButton.LeftButton)   # the card itself, not a tick box first
        self.assertTrue(dialog.permanent)
        self.assertEqual((dialog.go.text(), dialog.go.objectName()), ('Kalıcı olarak sil', 'dangerFill'))
        dialog.go.click()
        self.assertEqual(sent, [True])

    def test_unfinished_download_cannot_choose_the_bin_and_arrows_skip_it(self):
        dialog = RemoveDialog('film.mkv · %42', '3,1 GB', False)
        self.assertFalse(dialog.choices[1].radio.isEnabled())
        QTest.mouseClick(dialog.choices[1], Qt.MouseButton.LeftButton)
        self.assertEqual(dialog.choice, 'keep')
        QTest.keyClick(dialog, Qt.Key.Key_Down)
        self.assertEqual(dialog.choice, 'delete')
        self.assertIn('Yarım parçalar', dialog.choices[2].text.text())

    def test_a_mixed_selection_may_still_use_the_bin(self):
        dialog = RemoveDialog('2 öğe seçildi', '1 GB', False, names=('a.zip', 'b.zip'), some_finished=True)
        self.assertTrue(dialog.choices[1].radio.isEnabled())
        self.assertIn('kalıcı silinir', dialog.choices[1].text.text())

    def test_recycle_bin_asks_before_destroying_a_file_too_big_for_it(self):
        flags = []

        def shell(op):
            flags.append(op._obj.fFlags)
            return 0

        with tempfile.TemporaryDirectory() as folder, \
                patch.object(remove_dialog.ctypes.windll.shell32, 'SHFileOperationW', side_effect=shell):
            remove_dialog.to_recycle_bin(os.path.join(folder, 'gone.bin'))
            remove_dialog.to_recycle_bin_many([os.path.join(folder, 'a.bin'), os.path.join(folder, 'b.bin')])
        self.assertEqual(len(flags), 2)
        for value in flags:
            self.assertTrue(value & remove_dialog.FOF_WANTNUKEWARNING)
            self.assertTrue(value & remove_dialog.FOF_ALLOWUNDO)


if __name__ == '__main__':
    unittest.main()
