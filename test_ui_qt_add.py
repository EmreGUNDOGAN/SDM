"""2.0.0 PySide6 E4 add dialog: board qualities, sizes, mode switch, part toggle (sizes shrink to 105/348),
total, Esc/Enter/queue signals; grab() after the entry animation."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QEvent, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def key(app, widget, k):
    app.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier))


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    from test_ui_qt_main import ITEMS, SITES, WEEK
    q = w.queue
    q.show_items(ITEMS, [10] * 20, 14.2, 182, yesterday_gb=10.3, disk_used_frac=0.82)
    q.show_stats(10.5, 18.6, WEEK)
    q.show_breakdown(SITES, [('Video', 214), ('Müzik', 1082), ('Dosya', 67)], 96.4, 6.8, 5800)
    q.show_footer(True, 8, 2, r'D:\İndirilenler', '1.1.0')
    w.show()
    w.show_add_dialog()
    d = w.add_dialog
    assert d.isVisible() and len(d.cards) == 8 and d.cards[2].isChecked()
    assert d.cards[0].size.text() == '≈ 1.80 GB'
    assert [bool(c.findChild(type(d.total), 'bestTag')) for c in d.cards] == [True] + [False] * 7  # only the first
    assert 'Toplam' in d.total.text() and '410 MB' in d.total.text()
    d.mode_buttons['audio'].click()
    assert len(d.cards) == 6 and d.cards[0].isChecked() and '14 MB' in d.total.text()
    d.mode_buttons['video'].click()
    d.cut_switch.click()
    assert d.reveal.isVisibleTo(d) and d.cards[0].size.text() == '≈ 543 MB'
    assert d.choice()['cut'] and d.choice()['start'] == '01:20' and d.choice()['quality'] == '1080p'
    d.cut_switch.click()
    assert not d.reveal.isVisibleTo(d)
    got = []
    d.started.connect(got.append)
    d.queued.connect(got.append)
    d.now.click()
    key(app, d, Qt.Key.Key_Return)
    assert len(got) == 2 and got[0]['mode'] == 'video'
    out = Path('build')
    out.mkdir(exist_ok=True)
    failed = []

    def shoot():
        try:
            w.grab().save(str(out / 'qt-add-dark.png'))
            key(app, d, Qt.Key.Key_Escape)
            assert not d.isVisible()
            print('PySide6 add dialog: board qualities, toggles, total, signals, Esc, grab: OK', flush=True)
        except Exception as e:
            failed.append(e)
        finally:
            app.quit()
    QTimer.singleShot(1200, shoot)
    QTimer.singleShot(15000, app.quit)
    app.exec()
    w.close()
    w.deleteLater()
    app.processEvents()
    del w
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
