"""2.0.0 PySide6 E11 Logo, E13 Hata ve boş durumlar, E14 İlk açılış, E15 Geçmiş: board data/behaviour asserts,
then grab() of each widget only (never the whole screen)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import brand, motion, states, theme  # noqa: E402
from ui.history_page import HistoryPage, board_demo  # noqa: E402
from ui.welcome import WelcomeWindow  # noqa: E402

out = Path('build')
out.mkdir(exist_ok=True)


def sheet(pixmaps, gap=24, bg='bg'):
    w = sum(p.width() / p.devicePixelRatio() for p in pixmaps) + gap * (len(pixmaps) + 1)
    h = max(p.height() / p.devicePixelRatio() for p in pixmaps) + gap * 2
    pm = QPixmap(int(w), int(h))
    pm.fill(QColor(theme.C[bg]))
    p = QPainter(pm)
    x = gap
    for one in pixmaps:
        p.drawPixmap(int(x), gap, one)
        x += one.width() / one.devicePixelRatio() + gap
    p.end()
    return pm


def main():
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    failed = []

    # ---- E11 ----
    for n in brand.SIZES:
        img = brand.mark_image(n)
        assert img.width() == n and img.height() == n
    hero = brand.HeroMark()
    hero.setObjectName('root')
    hero.show()
    hero.play()

    # ---- E13 ----
    g = states.gallery()
    g.setObjectName('root')
    g.resize(1440, 900)
    g.show()

    # ---- E14 ----
    wel = WelcomeWindow()
    picked = []
    wel.finished.connect(picked.append)
    wel.show()
    assert wel.next_btn.text() == 'Başlayalım' and not wel.back_btn.isVisibleTo(wel)
    assert [i.state for i in wel.items] == ['on', '', '', '', '']
    wel.next_btn.click()
    assert wel.step == 1 and wel.back_btn.isVisibleTo(wel) and wel.skip_btn.isVisibleTo(wel)
    assert wel.dirs[1].isChecked() and wel.sub_sw.isChecked()
    wel.skip_btn.click()
    wel.conn_btn.click()
    assert wel.conn_chip.text() == 'Eklenti bekleniyor' and not wel.conn_btn.isEnabled()
    wel.set_connection(2)
    assert wel.conn_chip.text() == 'Bağlı'
    wel.next_btn.click()
    wel.looks['light'].click()
    assert wel.next_btn.text() == 'Bitir'
    wel.next_btn.click()
    assert wel.step == 4 and wel.next_btn.text() == "SDM'yi aç" and not wel.skip_btn.isVisibleTo(wel)
    assert [i.state for i in wel.items] == ['ok', 'ok', 'ok', 'ok', 'on']
    wel.go(2)

    # ---- E15 ----
    h = HistoryPage()
    h.setObjectName('root')
    h.resize(1440 - 84, 900)
    h.show_data(*board_demo())
    assert len(h.visible_items()) == 9
    h.search.setText('youtube')
    assert {it['site'] for it in h.visible_items()} == {'youtube.com', 'music.youtube.com'}
    h.search.setText('')
    h.type_buttons['music'].click()
    assert [it['kind'] for it in h.visible_items()] == ['music', 'music']
    h.type_buttons['all'].click()
    gone = []
    h.deleted.connect(gone.append)
    h.remove(4)
    assert gone == [4] and len(h.visible_items()) == 8 and h.toast.undo_btn.isVisibleTo(h.toast)
    h.toast.undo_btn.click()
    assert len(h.visible_items()) == 9
    h.search.setText('zzz')
    assert h.visible_items() == []
    h.search.setText('')
    h.show()

    def shoot():
        try:
            g.grab().save(str(out / 'qt-states-dark.png'))
            # the real files from tools/make_brand.py (run it first): every icon size, the variants, wizard BMPs
            files = Path('assets/brand')
            row = sheet([QPixmap(str(files / f'mark-main-{n}.png')) for n in (16, 24, 32, 48, 64, 128, 256)]
                        + [QPixmap(str(files / f'mark-{v}-128.png')) for v in ('light', 'mono')])
            wiz = sheet([QPixmap(str(files / 'wizard.bmp')), QPixmap(str(files / 'wizard-small.bmp')), hero.grab()],
                        bg='card2')
            both = QPixmap(max(row.width(), wiz.width()), row.height() + wiz.height())
            both.fill(QColor(theme.C['bg']))
            p = QPainter(both)
            p.drawPixmap(0, 0, row)
            p.drawPixmap(0, row.height(), wiz)
            p.end()
            both.save(str(out / 'qt-brand-dark.png'))
            wel.grab().save(str(out / 'qt-welcome-2-dark.png'))
            wel.go(0)
            QTimer.singleShot(1300, lambda: wel.grab().save(str(out / 'qt-welcome-1-dark.png')))
            QTimer.singleShot(1400, lambda: (wel.go(4), QTimer.singleShot(380, lambda: wel.grab().save(
                str(out / 'qt-welcome-5-dark.png')))))
            h.grab().save(str(out / 'qt-history-dark.png'))

            def done():
                try:
                    wel.next_btn.click()
                    assert picked and picked[0]['look'] == 'light' and picked[0]['browser'] == 'chrome'
                    print('PySide6 logo/states/welcome/history: board data, behaviour, grabs: OK', flush=True)
                except Exception as e:
                    failed.append(e)
                app.quit()
            QTimer.singleShot(2300, done)
        except Exception as e:
            failed.append(e)
            app.quit()
    QTimer.singleShot(1500, shoot)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    for w in (hero, g, wel, h):
        w.close()
        w.deleteLater()
    app.processEvents()
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
