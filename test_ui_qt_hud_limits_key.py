"""2.0.6 (approved draft taslak-2.0.6): HUD only while downloading + 4 corners, the shared speed limit with Özel,
the update key row and the clear corners of the rounded popups."""
import os
import tempfile
import unittest

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-206-'))
from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import limits, page_data, theme  # noqa: E402
from ui.hud import Hud, hud_state  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


class Ui206Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')
        cls.app.setStyleSheet(theme.qss())
        theme.USER_ANIMATIONS = False  # jumps: the checks read end states

    def test_hud_corners_anchor_and_live_only(self):
        area = QRect(0, 0, 1920, 1040)
        hud = Hud()
        hud.place(area, 'br')
        g = hud.geometry()
        self.assertEqual((g.right(), g.bottom()), (area.right() - 20, area.bottom() - 20))
        hud.set_scale('large')  # grows away from the screen edge: the bottom-right corner stays
        self.assertEqual((hud.geometry().right(), hud.geometry().bottom()), (g.right(), g.bottom()))
        hud.place(area, 'tl')
        self.assertEqual(hud.pos(), QPoint(20, 20))
        hud.place(area, 'br', QPoint(1500, 100))  # a dropped spot keeps the corner it is nearest to
        self.assertEqual((hud.pos(), hud.anchor), (QPoint(1500, 100), 'tr'))
        self.assertFalse(hud.isVisible())
        hud.set_live(True)
        self.assertTrue(hud.isVisible())
        hud.set_live(False)
        self.app.processEvents()
        self.assertFalse(hud.isVisible())
        item = dict(state='paused', speed=0.0, size=10, done=5)
        state = hud_state([item, dict(item, state='done')])
        self.assertEqual(state[1] + state[2], 1)  # a paused download keeps the HUD up; finished ones do not
        self.assertEqual(sum(hud_state([dict(item, state='done')])[1:3]), 0)
        hud.close()

    def test_corner_picker_limit_choice_and_key_row(self):
        w = MainWindow()
        page = w.settings
        page.load(page_data.settings_values({'mini_hud': True, 'speed_limit_kbs': 3500}))
        page.show_section('look')
        self.assertTrue(page.corner_picker.buttons['br'].isChecked())
        page.corner_picker.buttons['tl'].click()
        self.assertEqual(page.cur['hud_corner'], 'tl')
        saved = page_data.settings_saved(page.cur, {'hud_corner': 'br', 'hud_position': [5, 5]})
        self.assertEqual((saved['hud_corner'], saved['hud_position']), ('tl', []))  # a corner undoes the drag
        page.load(page_data.settings_values({'mini_hud': True, 'hud_corner': ''}))
        self.assertFalse(any(b.isChecked() for b in page.corner_picker.buttons.values()))

        # speed limit: a custom value shows as Özel · 3,5 and the box only accepts 0,5–1000
        choice = w.top.limit
        choice.set(3.5)
        self.assertTrue(choice.buttons[limits.CUSTOM].isChecked())
        self.assertEqual(choice.buttons[limits.CUSTOM].text(), 'Özel · 3,5')
        got = []
        choice.picked.connect(got.append)
        choice.buttons[limits.CUSTOM].click()
        box = choice.popup
        self.assertTrue(box.isVisible() and box.field.text() == '3,5')
        box.field.setText('0')
        box._apply()
        self.assertTrue(box.isVisible() and box.error.text())
        box.field.setText('7,5')
        box._apply()
        self.assertEqual(got, [7.5])
        self.assertFalse(box.isVisible())
        choice.buttons[10].click()
        self.assertEqual((got[-1], choice.buttons[limits.CUSTOM].text()), (10.0, 'Özel…'))

        # update key row: the pasted key leaves the field at once; states read plainly
        page.show_section('update')
        keys = []
        page.key_test.connect(keys.append)
        page.show_key('none')
        self.assertTrue(page.key_rm.isHidden() and not page.key_help.isHidden() and 'AÇIK' in page.key_chip.text())
        page.key_in.setText('  github_pat_x ')
        page.key_btn.click()
        self.assertEqual((keys, page.key_in.text()), (['github_pat_x'], ''))
        page.show_key('ok', 341)
        self.assertIn('341 gün', page.key_state.text())
        self.assertTrue('GİZLİ' in page.key_chip.text() and not page.key_rm.isHidden())
        page.show_key('bad')
        self.assertIn('GEÇERSİZ', page.key_chip.text())
        w.close()

    def test_tray_custom_limit_and_clear_popup_corners(self):
        from ui.done_window import DoneWindow
        from ui.tray import Tray
        w = MainWindow()
        tray = Tray(w)
        tray.set_limit(3.5)
        self.assertTrue(tray.limit_acts[limits.CUSTOM].isChecked())
        self.assertIn('3,5 MB/sn', tray.limit_menu.title())
        tray.set_limit(5)
        self.assertEqual(tray.limit_acts[limits.CUSTOM].text(), 'Özel…')
        info = dict(name='a.mp4', folder='C:/x', ext='MP4', at='18:16', size='1 MB', time='0:01', speed='1 MB/sn')
        d = DoneWindow(info)
        d.present(countdown=False, auto_close=True)
        self.app.processEvents()
        img = d.grab().toImage()
        self.assertEqual(img.pixelColor(0, 0).alpha(), 0)  # outside the 16 px radius stays clear
        self.assertEqual(img.pixelColor(img.width() - 1, 0).alpha(), 0)
        self.assertEqual(img.pixelColor(img.width() // 2, img.height() // 2).alpha(), 255)
        d.close_window()
        tray.hide()
        w.close()


if __name__ == '__main__':
    unittest.main()
