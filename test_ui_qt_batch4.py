"""2.0.0 PySide6 E8 HUD, E9 Güncelleme, E10 Tepsi: board data/behaviour asserts, then grab() of each widget
(HUD over a board-like bright and dark backdrop; tray menu and legend icons rendered to a sheet)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QPoint, QRect, QTimer, Qt  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.hud import NARROW, WIDE, Hud  # noqa: E402
from ui.tray import Tray, tray_pixmap  # noqa: E402
from ui.update_window import UpdateWindow  # noqa: E402

out = Path('build')
out.mkdir(exist_ok=True)


def backdrop(w, h, bright):
    pm = QPixmap(w, h)
    p = QPainter(pm)
    g = QLinearGradient(0, 0, w, h)
    stops = (('#dfe9f2', '#f6efe2', '#e6d7bd') if bright else ('#0d1220', '#141a2c', '#1c1424'))
    for k, c in zip((0, .55, 1), stops):
        g.setColorAt(k, QColor(c))
    p.fillRect(0, 0, w, h, g)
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

    # ---- E8 ----
    hud = Hud()
    hud.show_state(10.5, 2, 1, 0.48, 108, False)
    hud.move(400, 120)
    hud.show()
    assert hud.width() == NARROW and hud.more.maximumHeight() == 0
    assert '10.5' in hud.speed.text() and hud.sub.text() == '2 indiriliyor · 1 sırada' and hud.pct.text() == '48%'
    assert hud.eta.text() == '1:48 kaldı'
    hud.show_state(10.5, 2, 1, 0.48, 108, True)
    assert '0.0' in hud.speed.text() and hud.sub.text() == 'Duraklatıldı · 3 dosya' and hud.pause_btn.text() == 'Devam et'
    assert hud.chev._anim.state() != hud.chev._anim.State.Running
    hud.show_state(10.5, 2, 1, 0.48, 108, False)
    hud.toggle_pin()
    assert hud.pinned and hud.pin_btn.text() == 'Sabitlemeyi kaldır'

    # ---- E9 ----
    up = UpdateWindow('1.1.0', '2.0.0', '42 MB', ['Yeni Kargo Terminali arayüzü (PySide6)',
                                                 'Site başına bağlantı sınırını öğrenir',
                                                 'Kopan bağlantıda ilerleme varsa vazgeçmez',
                                                 'Çökmeye dayanıklı kayıt'])
    assert up.act.text() == 'İndir ve doğrula' and up.status.text().startswith('Yükleme 42 MB')
    hits = []
    up.start.connect(lambda: hits.append('start'))
    up.install.connect(lambda: hits.append('install'))
    up.act.click()
    up.set_phase(1, 0.42)
    assert not up.act.isEnabled() and up.pct.text() == '42%'
    up.set_phase(3, 1.0, '3f9a…c21e', busy=2)
    up.act.click()
    assert hits == ['start', 'install'] and up.act.text() == 'Yeniden başlat ve kur'
    assert up.warn.isVisibleTo(up) and up.warn_text.text().startswith('2 indirme')
    up.show()

    # ---- E10 ----
    tray = Tray()
    tray.set_state('down', '2 indiriliyor · 10,5 MB/sn', 'SDM · 2 indiriliyor · 10,5 MB/sn')
    assert tray.toolTip() == 'SDM · 2 indiriliyor · 10,5 MB/sn' and tray.pause_act.text() == 'Hepsini duraklat'
    tray.set_state('paused', 'Duraklatıldı · 3 dosya bekliyor', 'SDM · duraklatıldı')
    assert tray.pause_act.text() == 'Hepsini sürdür'
    got = []
    tray.limit_changed.connect(got.append)
    tray.limit_acts[5].trigger()
    assert got == [5] and tray.limit_acts[5].isChecked() and '5 MB/sn' in tray.limit_menu.title()
    tray.set_state('down', '2 indiriliyor · 10,5 MB/sn', 'SDM · 2 indiriliyor · 10,5 MB/sn')

    def shoot():
        try:
            for bright in (True, False):
                sheet = backdrop(560, 220, bright)
                p = QPainter(sheet)
                p.drawPixmap(560 - 18 - hud.width(), 18, hud.grab())
                p.end()
                sheet.save(str(out / f"qt-hud-{'bright' if bright else 'dark'}.png"))
            up.grab().save(str(out / 'qt-update-dark.png'))
            tray.menu.popup(QPoint(500, 300))

            def menu_shot():
                menu = tray.menu.grab()
                sheet = QPixmap(760, 440)
                sheet.fill(QColor(theme.C['bg']))
                p = QPainter(sheet)
                y = 22
                for st in ('idle', 'down', 'paused', 'err'):
                    p.drawPixmap(22, y, tray_pixmap(st, 40, plate=True))
                    p.drawPixmap(74, y + 9, tray_pixmap(st, 22))
                    y += 56
                p.drawPixmap(760 - 22 - menu.width() // 1, 22, menu)
                p.end()
                sheet.save(str(out / 'qt-tray-dark.png'))
                tray.menu.hide()
                print('PySide6 hud/update/tray: board data, behaviour, grabs: OK', flush=True)
                app.quit()
            QTimer.singleShot(500, menu_shot)
        except Exception as e:
            failed.append(e)
            app.quit()
    QTimer.singleShot(1500, shoot)
    QTimer.singleShot(20000, app.quit)
    app.exec()
    for w in (hud, up):
        w.close()
        w.deleteLater()
    tray.hide()
    app.processEvents()
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()
