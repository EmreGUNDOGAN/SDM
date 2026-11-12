"""2.0.0 PySide6 N1 row menu / columns / hash, N2 queue schedule, N3 tools: board data/behaviour asserts, then grab()
of each window only (never the whole screen)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import QueuePage  # noqa: E402
from ui.row_menu import ROW_ACTIONS, HashCard, row_menu  # noqa: E402
from ui.schedule_dialog import ScheduleDialog, summary  # noqa: E402
from ui.tools_window import ToolsWindow  # noqa: E402

out = Path('build')
out.mkdir(exist_ok=True)


def item(i, name, state):
    return dict(id=i, name=name, site='example.org', fmt='MP4', kind='file', state=state, done=40, size=100, speed=2.0)


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    failed = []

    # ---- N1 ----
    q = QueuePage()
    q.resize(1100, 600)
    q.show_items([item(1, 'a.iso', 'down'), item(2, 'b.zip', 'wait'), item(3, 'c.pdf', 'paused')], [0] * 7, 1.0, 100)
    got = []
    q.row_action.connect(lambda i, k: got.append((i, k)))
    menu = row_menu(q, lambda k: None)
    assert [a.text().split('\t')[0] for a in menu.actions() if not a.isSeparator()] == \
        [e[1] for e in ROW_ACTIONS if e]
    order = lambda: [q.rows_layout.itemAt(i).widget().id for i in range(1, q.rows_layout.count() - 1)]  # noqa: E731
    q._picked(3, 'top')
    assert order() == [3, 1, 2] and got[-1] == (3, 'top')
    q._picked(3, 'down')
    assert order() == [1, 3, 2]
    q._toggle_column('Hız', False)
    # 2.0.4: Tarih sits after Dosya, so Hız is grid cell 5.
    assert not q.header.cells[5].isVisibleTo(q.header) and not q.rows[1].cells[5].isVisibleTo(q.rows[1])
    q._toggle_column('Hız', True)
    q.show()
    digest = '9f2c4e1a7b03d85c6e2f1a9b4c7d0e3f5a8b2c6d9e1f4a7b0c3d6e9f2a5b8c1d'
    card = HashCard('ubuntu-24.04-desktop-amd64.iso', digest)
    card.verify_btn.click()
    assert not card.verify_btn.isEnabled()
    card.set_result(True)
    assert card.result.text() == '✓ Eşleşti' and card.verify_btn.isEnabled()
    card.show()

    # ---- N2 ----
    plan = dict(on=True, start='01:00', stop='07:00', days=[1, 1, 1, 1, 1, 0, 0], after='none')
    assert summary(plan) == 'Hafta içi 01:00–07:00 · ilk başlama: Pazartesi 01:00'
    assert summary(dict(plan, on=False)) == 'Zamanlama kapalı'
    sd = ScheduleDialog(files=3)
    saved = []
    sd.saved.connect(saved.append)
    sd._quick(dict(start='01:00', stop='07:00', days=[1] * 7))
    assert sd.sum.text().endswith('Her gün 01:00–07:00 · ilk başlama: Pazartesi 01:00')
    sd.after_buttons['sleep'].click()
    sd.show()

    # ---- N3 ----
    tw = ToolsWindow('Konferans 2024 — Panel 1.mp4 · 1,42 GB · 48:20')
    runs = []
    tw.run.connect(lambda t, p: runs.append((t, p)))
    tw.fmt_buttons['MKV'].click()
    tw.action.click()
    assert runs[-1] == ('convert', {'format': 'MKV'}) and not tw.action.isEnabled()
    tw.set_progress(0.42, 'İşleniyor')
    tw.pick('links')
    tw.links.setPlainText('https://a.example/x.zip\n\nhttps://b.example/y.iso')
    assert tw.params() == {'urls': ['https://a.example/x.zip', 'https://b.example/y.iso']}
    tw.pick('convert')
    tw.set_done('Panel 1.mkv hazır · 1,40 GB')
    assert tw.action.isEnabled() and tw.status.text().startswith('✓')
    tw.show()

    def shoot():
        try:
            menu.popup(q.mapToGlobal(q.rect().center()))

            def grabs():
                try:
                    q.grab().save(str(out / 'qt-n1-queue-dark.png'))
                    menu.grab().save(str(out / 'qt-n1-menu-dark.png'))
                    card.grab().save(str(out / 'qt-n1-hash-dark.png'))
                    sd.grab().save(str(out / 'qt-n2-schedule-dark.png'))
                    tw.grab().save(str(out / 'qt-n3-tools-dark.png'))
                    menu.hide()
                    assert saved == [] and sd.plan['after'] == 'sleep'
                    print('PySide6 row menu/columns/hash, schedule, tools: board data, behaviour, grabs: OK',
                          flush=True)
                except Exception as e:
                    failed.append(e)
                app.quit()
            QTimer.singleShot(400, grabs)
        except Exception as e:
            failed.append(e)
            app.quit()
    QTimer.singleShot(1200, shoot)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    for w in (q, card, sd, tw):
        w.close()
        w.deleteLater()
    app.processEvents()
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
