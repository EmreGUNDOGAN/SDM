"""2.0.0 PySide6 settings page: live controls, change counter, Geri al restores, Kaydet emits, live theme, grab()."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    w.show()
    w.rail.buttons['settings'].click()
    s = w.settings
    assert w.stack.currentWidget() is s
    assert not s.bar.isVisible()
    s.switches['clip'].click()  # N6: "bitince uyut" moved to Kuyruk › Kuyruk bitince
    s.limit_choice.buttons[5].click()
    s.conn.setValue(8)
    assert s.changes() == 3 and s.bar.isVisible() and s.changes_label.text().startswith('3 ')
    s.revert()
    assert s.changes() == 0 and not s.bar.isVisible() and s.cur['conn'] == 16 and s.switches['clip'].isChecked()
    assert not {'verify', 'disk'} & set(s.switches) and 'lang' not in s.segs  # always-on checks, Turkish only
    got = []
    s.saved.connect(got.append)
    s.show_section('look')
    s.look_buttons['light'].click()
    assert theme.C['bg'] == theme.LIGHT['bg']  # applied live before saving
    s.save()
    assert got and got[0]['look'] == 'light' and s.changes() == 0
    s.limit_choice.buttons[2].click()  # leave one unsaved change visible in the grab
    out = Path('build')
    out.mkdir(exist_ok=True)

    def finish():
        w.grab().save(str(out / 'qt-settings-light.png'))
        print('PySide6 settings: live controls, counter, revert, save, live theme, grab: OK', flush=True)
        app.quit()
    QTimer.singleShot(1200, finish)  # after page/pane fades, so colours are at full opacity
    QTimer.singleShot(15000, app.quit)
    app.exec()
    w.close()  # destroy widgets while the QApplication still exists (else a crash at exit)
    w.deleteLater()
    app.processEvents()
    del w


if __name__ == '__main__':
    main()
