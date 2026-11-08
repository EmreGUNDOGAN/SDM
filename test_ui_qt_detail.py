"""2.0.0 PySide6 E2 detail drawer: row click opens it (selected row), board data, Esc closes; grab() after
the 260 ms slide so colours and position are final."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QEvent, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from test_ui_qt_main import ITEMS, SITES, WEEK  # noqa: E402
from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

# board E2 data for the first item (8 connections)
DETAIL = dict(ITEMS[0], fmt='MP4 · 2160p · VP9 + Opus', segs=[0.92, 0.71, 0.64, 0.58, 0.66, 0.49, 0.55, 0.40],
              hist=[6 + (i * 7 % 5) for i in range(30)],
              info=[('Kaynak', 'https://www.youtube.com/watch?v=…', True), ('Klasör', r'D:\İndirilenler\Video', True),
                    ('Biçim', 'MP4 · 2160p · VP9 + Opus', False), ('Eklendi', 'Bugün 14:02 · eklentiden', False),
                    ('Altyazı', 'Türkçe, İngilizce (SRT)', False)],
              log=[('14:02:11', 'kuyruğa eklendi', False), ('14:02:12', '8 bağlantı açıldı', False),
                   ('14:05:40', 'ses akışı birleştirmeye hazır', True)])


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    q = w.queue
    q.show_items(ITEMS, [10] * 20, 14.2, 182, yesterday_gb=10.3, disk_used_frac=0.82)
    q.show_stats(10.5, 18.6, WEEK)
    q.show_breakdown(SITES, [('Video', 214), ('Müzik', 1082), ('Dosya', 67)], 96.4, 6.8, 5800)
    q.show_footer(True, 8, 2, r'D:\İndirilenler', '1.1.0')
    w.details = {1: DETAIL}
    w.show()
    app.processEvents()
    q.rows[1].opened.emit(1)
    d = w.drawer
    assert d.isVisible() and q.rows[1].property('sel') is True
    assert d.pct.text() == '61%' and d.seg_title.text() == 'BAĞLANTILAR · 8' and d.kv.count() == 10
    assert d.toggle_btn.text() == 'Duraklat'
    out = Path('build')
    out.mkdir(exist_ok=True)
    failed = []

    def shoot():
        try:
            w.grab().save(str(out / 'qt-detail-dark.png'))
            app.sendEvent(d, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
            assert not d.isVisible() and q.rows[1].property('sel') is False
            print('PySide6 detail drawer: open, board data, selection, Esc, grab: OK', flush=True)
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
