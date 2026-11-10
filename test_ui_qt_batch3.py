"""2.0.0 PySide6 E5 Müzik, E6 Sayfa tarayıcı, E7 Tamamlandı: board data/behaviour asserts, then one grab()
per screen after the entry animations (colours at full opacity)."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QEvent, QObject, QPointF, QTimer  # noqa: E402
from PySide6.QtGui import QEnterEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.done_window import DoneWindow, scan_state  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.music_page import board_demo  # noqa: E402
from ui.scan_page import FOUND  # noqa: E402

out = Path('build')
out.mkdir(exist_ok=True)


class IgnoreDesktopEnter(QObject):
    """Keep desktop and offscreen cursor events out of this scripted scenario."""

    def eventFilter(self, watched, event):
        return event.type() == QEvent.Type.Enter


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    w.resize(1440, 900)
    w.show()
    failed = []
    completed = []
    old_hook = sys.excepthook
    sys.excepthook = lambda kind, error, tb: (failed.append(error), app.quit())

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

    # ---- E7 A · Teslim fişi ----
    info = dict(name='Interstellar — Docking Scene (4K).mp4', folder=r'D:\İndirilenler\Video', ext='mp4', at='14:32',
                size='1,80 GB', time='3:34', speed='8,4 MB/sn', peak='14,2',
                history=[2, 4, 10, 13, 11, 16, 18, 15, 17, 13, 14, 10, 12, 8], media=True)
    assert scan_state('Taranan nesnelerde tehdit bulunmadı. Arşiv…') == 'clean'
    assert scan_state('Tehdit veya şüpheli nesne bulundu. Kaspersky…') == 'threat'
    assert scan_state('Tarama sonucu tam doğrulanamadı. Kaspersky…') == 'unsure'
    assert scan_state('Kaspersky bulunamadı.') == 'unsure'           # errors never read as clean
    d = DoneWindow(info)
    cursor_filter = IgnoreDesktopEnter(d)
    d.installEventFilter(cursor_filter)
    got = []
    d.closed.connect(lambda: got.append('closed'))
    d.scan_requested.connect(lambda: got.append('scan'))
    d.present(countdown=False)
    assert d.play_btn.text() == 'Oynat' and d.scan_btn.text() == 'Virüs tara' and not d.report_btn.isVisibleTo(d)
    d.scan_btn.click()
    assert got == ['scan'] and d.scan == 'scanning' and d.held() and not d.scan_btn.isVisibleTo(d)
    d.set_scan('threat')
    assert d.report_btn.isVisibleTo(d) and not d.scan_btn.isVisibleTo(d) and d.card.property('tone') == 'coral'
    d.set_scan('clean')
    assert d.scan_btn.text() == 'Yeniden tara' and not d.held()
    d.pin.setChecked(True)
    assert d.held()
    d.pin.setChecked(False)
    d.close_btn.left = 0.15
    # Exercise the real hover handlers without moving the desktop cursor.
    point = QPointF()
    d.enterEvent(QEnterEvent(point, point, point))
    assert d.hovered and d.held()

    def away():
        app.sendEvent(d, QEvent(QEvent.Type.Leave))
        assert not d.hovered and not d.held()
        d._tick.start()

    QTimer.singleShot(50, away)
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
                # The card closes from its own timer; a busy machine must not decide the
                # result, so wait for it (the assertion still requires the close).
                deadline = time.monotonic() + 5
                while d.isVisible() and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(.01)
                app.processEvents()
                state = (f'held={d.held()} hovered={d.hovered} pinned={d.pinned} scan={d.scan} '
                         f'tick={d._tick.isActive()} left={d.close_btn.left:.2f} '
                         f'visible={d.isVisible()}')
                got.append('auto-closed' if not d.isVisible() else f'closed? ({state})')
                assert got[-2:] == ['closed', 'auto-closed'], got
                d2 = DoneWindow(info)
                d2.move(60, 60)
                d2.present(countdown=False)
                d2.close_btn.left = 7
                d2.set_scan('clean')
                QTimer.singleShot(1300, lambda: g3(d2))

            def g3(d2):
                d2.grab().save(str(out / 'qt-done-dark.png'))
                d2.close_window()
                completed.append(True)
                print('PySide6 music/scan/done: board data, behaviour, grabs: OK', flush=True)
                app.quit()
            QTimer.singleShot(1300, g1)
        except Exception as e:
            failed.append(e)
            app.quit()
    QTimer.singleShot(0, shoot)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    sys.excepthook = old_hook
    d.hide()
    w.close()
    w.deleteLater()
    app.processEvents()
    del w
    if failed:
        raise failed[0]
    assert completed, "Qt batch3 did not reach its final behaviour/preview check"


if __name__ == '__main__':
    main()
