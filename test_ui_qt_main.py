"""2.0.0 PySide6 main window smoke: builds with demo data in a temp profile, flows chevrons,
switches pages, and saves a grab() of the window only (never the whole screen)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

ITEMS = [
    dict(id=1, name='Interstellar — Docking Scene (4K)', site='youtube.com', fmt='MP4 · 2160p', size=1800, done=1116, speed=8.4, state='down'),
    dict(id=2, name='Lo-fi Beats — Albüm', site='music.youtube.com', fmt='MP3 · 320', size=230, done=94, speed=2.1, state='down'),
    dict(id=3, name='blender-4.3-windows-x64.msi', site='download.blender.org', fmt='MSI', size=312, done=243, speed=0, state='paused'),
    dict(id=4, name='Konferans kaydı', site='video.example.org', fmt='HLS · 1080p', size=640, done=147, speed=0, state='err'),
    dict(id=5, name='Kısa film — Final kurgu', site='vimeo.com', fmt='WEBM · 1080p', size=420, done=0, speed=0, state='wait'),
    dict(id=6, name='ubuntu-24.04-desktop-amd64.iso', site='releases.ubuntu.com', fmt='ISO', size=5800, done=5800, speed=0, state='done'),
]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'dark'
    app = QApplication(sys.argv)
    theme.use(mode)
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    w.queue.show_items(ITEMS, [7, 9, 8, 11, 10, 12, 9, 10.5], 14.2, 182, yesterday_gb=10.3, disk_used_frac=0.82)
    assert w.queue.count_labels['err'].text() == '1' and 'kaldı' in w.queue.kpi['eta'][1].text()
    assert '+38%' in w.queue.kpi['today'][1].text()
    w.queue.show_stats(10.5, 18.6, [('Pzt', 6.1), ('Sal', 9.4), ('Çar', 3.2), ('Per', 12.8), ('Cum', 7.5),
                                    ('Cmt', 10.3), ('Bugün', 14.2)])
    w.queue.show_breakdown([('youtube.com', 286), ('music.youtube.com', 137), ('vimeo.com', 52), ('Diğer', 82)],
                           [('Video', 214), ('Müzik', 1082), ('Dosya', 67)], 96.4)
    assert w.queue.site_rows.count() == 4 and w.queue.type_row.count() == 3
    w.show()
    assert w.rail.buttons['queue'].icon().isNull() is False
    clicked = []
    for row in w.queue.rows.values():
        row.action.connect(lambda i, k: clicked.append((i, k)))
    assert [b.toolTip() for b in w.queue.rows[3].acts.findChildren(QToolButton)] == ['Devam et', 'Listeden kaldır']
    w.queue.rows[4].acts.findChildren(QToolButton)[0].click()
    assert clicked == [(4, 'retry')]
    w.queue.set_filter('Hatalar')
    assert [r.isVisibleTo(w) for r in w.queue.rows.values()].count(True) == 1
    assert w.queue.tab_buttons['Sürenler'].text().endswith('4')  # 2 downloading + 1 waiting + 1 paused
    w.queue.set_filter('Tümü')
    assert len(w.queue.rows) == len(ITEMS)
    assert w.queue.rows[1].bar._flow.state() == w.queue.rows[1].bar._flow.State.Running or not theme.animations_enabled()
    assert w.queue.rows[3].bar._flow.state() != w.queue.rows[3].bar._flow.State.Running  # paused: no flow
    out = Path('build')
    out.mkdir(exist_ok=True)

    failed = []

    def finish():
        try:
            w.rail.buttons['stats'].click()
            assert w.stack.currentWidget() is w.placeholders['stats']
            w.rail.buttons['queue'].click()
            w.grab().save(str(out / f'qt-main-{mode}.png'))
            print(f'PySide6 main window ({mode}): rows, chevron flow, page switch, grab: OK', flush=True)
        except Exception as e:  # a failure inside the event loop must still end the test
            failed.append(e)
        finally:
            app.quit()
    QTimer.singleShot(900, finish)
    QTimer.singleShot(15000, app.quit)  # hard stop
    app.exec()
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
