"""2.0.0 PySide6 main window (board 3b) smoke: board demo data in a temp profile, chevron flow, row actions,
filters, top bar, side panel; saves a grab() of the window only (never the whole screen)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

# same items as board 3b (Kompakt.dc.html), sizes in MB
ITEMS = [
    dict(id=1, kind='video', name='Interstellar — Docking Scene (4K)', site='youtube.com', fmt='MP4 · 2160p', size=1800, done=1116, speed=8.4, state='down'),
    dict(id=2, kind='music', name='Lo-fi Beats — Albüm', site='music.youtube.com', fmt='MP3 · 320 kb/sn · 14/24', size=230, done=94, speed=2.1, state='down'),
    dict(id=3, kind='file', name='blender-4.3-windows-x64.msi', site='download.blender.org', fmt='MSI', size=312, done=243, speed=0, state='paused'),
    dict(id=4, kind='stream', name='Konferans kaydı', site='video.example.org', fmt='HLS · 1080p', size=640, done=147, speed=0, state='err'),
    dict(id=7, kind='video', name='Kısa film — Final kurgu', site='vimeo.com', fmt='WEBM · 1080p', size=420, done=0, speed=0, state='wait'),
    dict(id=8, kind='music', name='Podcast #112 — Söyleşi', site='soundcloud.com', fmt='M4A · 256 kb/sn', size=88, done=0, speed=0, state='wait'),
    dict(id=5, kind='file', name='ubuntu-24.04-desktop-amd64.iso', site='releases.ubuntu.com', fmt='ISO', size=5800, done=5800, speed=0, state='done'),
    dict(id=6, kind='video', name='Tarif — Ev yapımı makarna', site='youtube.com', fmt='MP4 · 1080p', size=210, done=210, speed=0, state='done'),
]
WEEK = [('Pzt', 6.1), ('Sal', 9.4), ('Çar', 3.2), ('Per', 12.8), ('Cum', 7.5), ('Cmt', 10.3), ('Bugün', 14.2)]
SITES = [('youtube.com', 65, 46), ('music.youtube.com', 31, 22), ('vimeo.com', 13, 9), ('Diğer siteler', 33, 23)]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'dark'
    app = QApplication(sys.argv)
    theme.use(mode)
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    w.top.repaint_icons(mode == 'light')
    q = w.queue
    q.show_items(ITEMS, [7, 9, 8, 11, 10, 12, 9, 10.5, 11, 9, 10, 12, 11, 9, 10, 11, 12, 10, 9, 10.5],
                 14.2, 182, yesterday_gb=10.3, disk_used_frac=0.82)
    q.show_stats(10.5, 18.6, WEEK)
    q.show_breakdown(SITES, [('Video', 214), ('Müzik', 1082), ('Dosya', 67)], 96.4, 6.8, 5800)
    q.show_footer(True, 8, 2, r'D:\İndirilenler', '1.1.0')
    w.show()
    assert len(q.rows) == len(ITEMS)
    assert q.count_labels['err'].text() == '1' and 'kaldı' in q.kpi['eta'][1].text()
    assert '+38%' in q.kpi['today'][1].text()
    assert q.line_pct.text() == '42%' and q.week_total.text() == '63.5 GB'
    assert q.site_rows.count() == 4 and q.type_row.count() == 3 and q.facts_rows.count() == 3
    assert set(w.top.limit.buttons) == {0, 10, 5, 2, -1} and w.top.go.text() == 'İndirme ekle'  # 2.0.6: + Özel
    assert w.rail.buttons['queue'].icon().isNull() is False
    flow = q.rows[1].bar._flow
    assert flow.state() == flow.State.Running or not theme.animations_enabled()
    assert q.rows[3].bar._flow.state() != flow.State.Running  # paused: no flow
    clicked = []
    for row in q.rows.values():
        row.action.connect(lambda i, k: clicked.append((i, k)))
    assert [b.toolTip() for b in q.rows[3].acts.findChildren(QToolButton)] == ['Devam et', 'Listeden kaldır',
                                                                                   'Satır menüsü']  # N1 row menu
    q.rows[4].acts.findChildren(QToolButton)[0].click()
    assert clicked == [(4, 'retry')]
    q.set_filter('Hatalar')
    assert [r.isVisibleTo(w) for r in q.rows.values()].count(True) == 1
    for label, expected in [('İndiriliyor', 2), ('Sırada', 2), ('Duraklatıldı', 1)]:
        assert q.tab_buttons[label].text().endswith(str(expected))
    q.set_filter('Duraklatıldı')
    assert [r.id for r in q.rows.values() if r.isVisibleTo(w)] == [3]
    assert not q.side.isVisibleTo(w)
    q.expanded.click()
    assert q.side.isVisibleTo(w)
    q.expanded.click()
    q.set_filter('Tümü')
    added = []
    w.top.add.connect(added.append)
    w.top.paste.setText('https://example.org/a.zip')
    w.top.go.click()
    assert added == ['https://example.org/a.zip'] and w.top.paste.text() == ''
    out = Path('build')
    out.mkdir(exist_ok=True)
    failed = []

    def finish():
        try:
            w.rail.buttons['stats'].click()
            assert w.stack.currentWidget() is w.stats
            w.rail.buttons['queue'].click()
        except Exception as e:  # a failure inside the event loop must still end the test
            failed.append(e)
            app.quit()

    def shoot():
        # after the 160 ms page fade: a grab mid-fade shows every colour at ~85% opacity
        try:
            w.grab().save(str(out / f'qt-main-{mode}.png'))
            print(f'PySide6 main window ({mode}): board 3b layout, rows, flow, actions, filters, grab: OK', flush=True)
        except Exception as e:
            failed.append(e)
        finally:
            app.quit()
    QTimer.singleShot(900, finish)
    QTimer.singleShot(1500, shoot)
    QTimer.singleShot(15000, app.quit)
    app.exec()
    # destroy widgets (and their running animations) while the QApplication still exists
    w.close()
    w.deleteLater()
    app.processEvents()
    del w
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
