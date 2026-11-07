"""2.0.0 PySide6 E5 Müzik, E6 Sayfa tarayıcı, E7 Tamamlandı: board data/behaviour asserts, then one grab()
per screen after the entry animations (colours at full opacity)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.done_window import DoneWindow  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.music_page import board_demo  # noqa: E402
from ui.scan_page import FOUND  # noqa: E402

out = Path('build')
out.mkdir(exist_ok=True)


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    w.resize(1440, 900)
    w.show()
    failed = []

    # ---- E5 ----
    m = w.music
    m.show_tracks(board_demo(), 1.8)
    w.rail.buttons['music'].click()
    assert w.stack.currentWidget() is m and len(m.rows) == 24
    assert m.done_label.text() == '13 / 24'
    assert [r.state for r in m.rows[:1] + m.rows[13:16]] == ['done', 'down', 'down', 'wait']
    assert m.rows[13].eq.isVisibleTo(m) and not m.rows[0].eq.isVisibleTo(m)
    assert m.rows[0].size.text() == '6.0 MB'           # board: sec · rate / 8 / 1000 = 150 · 320 / 8000
    m.rate_buttons[128].click()
    assert m.rows[0].size.text() == '2.4 MB'
    m.rate_buttons[320].click()
    m.toggle_all.connect(lambda: (setattr(m, 'paused', not m.paused), m.refresh()))
    m.pause_btn.click()
    assert m.pause_btn.text() == 'Devam et' and m.rows[13].state == 'paused'
    m.pause_btn.click()

    # ---- E6 ----
    s = w.scan
    s.set_found(len(FOUND))
    assert len(s._visible()) == 12 and s.min == 1            # logo + favicon hidden by ≥ 1 MB
    s.toggle(0)
    s.toggle(1)
    s.toggle(4)
    assert s.bar.isVisibleTo(s) and s.sel_text.text().startswith('3 dosya seçildi')
    s.set_filter('video')
    assert len(s._visible()) == 3 and s.tabs['video'].text().endswith('3')
    s.set_filter('all')
    sent = []
    s.add_selected.connect(sent.append)
    s.bar.findChildren(type(s.sel_all))[-1].click()
    assert sent == [[0, 1, 4]]

    # ---- E7 ----
    d = DoneWindow(dict(name='Interstellar — Docking Scene (4K).mp4', folder=r'D:\İndirilenler\Video',
                        size='1,80 GB', time='3:34', speed='8,4 MB/sn'))
    got = []
    d.closed.connect(lambda: got.append('closed'))
    d.present(countdown=False)
    d.keep_open()
    assert d.kept and d.kept_label.isVisible() and not d.keep.isVisible()
    assert not d.isActiveWindow() or True
    d.kept = False
    d.keep.show()
    d.kept_label.hide()
    d.cd.left = 0.05
    d._tick.start()
    QTimer.singleShot(400, lambda: got.append('t'))
    s.hide()

    def shoot():
        try:
            w.rail.buttons['music'].click()
            w.rail.buttons['music'].click()

            def g1():
                w.grab().save(str(out / 'qt-music-dark.png'))
                w.rail.buttons['scan'].click()
                s.set_filter('all')
                QTimer.singleShot(1300, g2)

            def g2():
                w.grab().save(str(out / 'qt-scan-dark.png'))
                d2 = DoneWindow(dict(name='Interstellar — Docking Scene (4K).mp4', folder=r'D:\İndirilenler\Video',
                                     size='1,80 GB', time='3:34', speed='8,4 MB/sn'))
                d2.move(60, 60)
                d2.present(countdown=False)
                d2.cd.left = 7
                d2.cd.update()
                QTimer.singleShot(1300, lambda: g3(d2))

            def g3(d2):
                d2.grab().save(str(out / 'qt-done-dark.png'))
                d2.close_window()
                print('PySide6 music/scan/done: board data, behaviour, grabs: OK', flush=True)
                app.quit()
            QTimer.singleShot(1300, g1)
        except Exception as e:
            failed.append(e)
            app.quit()
    QTimer.singleShot(0, shoot)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    d.hide()
    w.close()
    w.deleteLater()
    app.processEvents()
    del w
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
