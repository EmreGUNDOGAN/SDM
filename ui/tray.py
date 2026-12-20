"""E10 · Tepsi simgesi ve menü (approved board Tepsi.dc.html). Icon states: boşta (grey), indiriyor (blue chevrons),
duraklatıldı (amber + amber dot), hata (coral dot). Colour never speaks alone: the tooltip and the menu header say the
state in words. Menu: header, SDM'yi aç, Panodaki bağlantıyı indir (Ctrl+Alt+V), Hepsini duraklat/sürdür,
Hız sınırı ›, Bitince bilgisayarı uyut, Çıkış. Double click opens the main window."""
import os
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget, QWidgetAction

from ui import theme
from ui.limits import CUSTOM, PRESETS, ask_custom, fmt, is_preset
from ui.widgets import icon_pixmap

COLORS = {'idle': '#5FC395', 'down': '#6AA8FF', 'paused': '#F2B84B', 'err': '#6AA8FF'}  # 2.0.6: idle = the mark's mint
DOTS = {'paused': '#F2B84B', 'err': '#E8614D'}
LIMITS = tuple(PRESETS)  # MB/s; 2.0.6: the shared list + Özel… (the old 1 MB/sn is a custom value now)
# 2.0.2 (approved board YME2HiqJyEZjYBK1nSHurE): torrent upload, KB/s; 0 = unlimited (default).
UPLOADS = ((0, 'Sınırsız'), (5000, '5 MB/sn'), (1000, '1 MB/sn'), (512, '512 KB/sn'), (128, '128 KB/sn'))


def tray_pixmap(state, size=32, plate=False, dpr=2.0):
    """The chevron mark in the state colour; a dot bottom-right for paused/error. `plate` = the family tile
    (2.0.6: the tray icon uses it too, like the app icon)."""
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if plate:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#1A1F1D'))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 56 / 256, size * 56 / 256)
    glyph = size * (0.55 if plate else 0.68)
    k = glyph / 24
    ox, oy = (size - glyph) / 2, (size - glyph) / 2
    p.setPen(QPen(QColor(COLORS[state]), (2.8 if plate else 3.2) * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    for y0 in (6, 13):
        path = QPainterPath(QPointF(ox + 6 * k, oy + y0 * k))
        path.lineTo(ox + 12 * k, oy + (y0 + 5) * k)
        path.lineTo(ox + 18 * k, oy + y0 * k)
        p.drawPath(path)
    if state in DOTS:
        d = size * (0.28 if plate else 0.36)
        p.setPen(QPen(QColor('#1A1F1D'), max(1.5, size / 16)))
        p.setBrush(QColor(DOTS[state]))
        p.drawEllipse(QRectF(size - d - 1, size - d - 1, d, d))
    p.end()
    return pm


class Tray(QSystemTrayIcon):
    open_main = Signal()
    paste_link = Signal()
    toggle_pause = Signal()
    limit_changed = Signal(float)  # MB/s
    upload_changed = Signal(int)    # KB/s, torrents only
    sleep_changed = Signal(bool)
    quit_requested = Signal()

    def showMessage(self, *args, **kwargs):
        self._message_folder = None  # an unrelated notice must not retain a completed download's target
        return super().showMessage(*args, **kwargs)

    def show_completion(self, name, path):
        self.showMessage('İndirme tamamlandı', f'{name} başarıyla indirildi. Klasörü açmak için tıkla.', self.icon(), 4000)
        target = Path(path)
        self._message_folder = str(target if target.is_dir() else target.parent)

    def _open_message_folder(self):
        folder, self._message_folder = self._message_folder, None
        if folder and not os.path.isdir(folder):
            self.showMessage('Klasör bulunamadı', 'İndirme klasörü artık bu konumda değil.', self.icon(), 3000)
        elif folder:
            try:
                os.startfile(folder)
            except OSError:
                self.showMessage('Klasör açılamadı', 'İndirme klasörü şu anda açılamıyor.', self.icon(), 3000)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._message_folder = None
        self.messageClicked.connect(self._open_message_folder)
        self.state = 'idle'
        self.menu = QMenu()
        self.menu.setObjectName('trayMenu')
        self.menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.menu.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
        head = QWidget()
        head.setObjectName('trayHead')
        hl = QHBoxLayout(head)
        hl.setContentsMargins(10, 10, 10, 12)
        hl.setSpacing(10)
        self.head_icon = QLabel()
        col = QVBoxLayout()
        col.setSpacing(0)
        name = QLabel('Stenwick Download Manager')
        name.setStyleSheet('font-size: 13px; font-weight: 700; background: transparent;')
        self.head_state = QLabel()
        self.head_state.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px; background: transparent;")
        col.addWidget(name)
        col.addWidget(self.head_state)
        hl.addWidget(self.head_icon)
        hl.addLayout(col, 1)
        wa = QWidgetAction(self.menu)
        wa.setDefaultWidget(head)
        self.menu.addAction(wa)
        self.menu.addSeparator()
        def ic(key):
            return QIcon(icon_pixmap(key, theme.C['tx3'], 16))
        self.menu.addAction(ic('queue'), 'SDM\'yi aç', self.open_main.emit)
        paste = self.menu.addAction(ic('link'), 'Panodaki bağlantıyı indir', self.paste_link.emit)
        paste.setShortcut('Ctrl+Alt+V')
        paste.setShortcutVisibleInContextMenu(True)
        self.menu.addSeparator()
        self.pause_act = self.menu.addAction(ic('pause'), 'Hepsini duraklat', self.toggle_pause.emit)
        self.limit, self.custom_limit = 0, None
        self.limit_menu, self.limit_acts = self._choices(ic('arrow_down'), LIMITS + ((CUSTOM, 'Özel…'),),
                                                         self._pick_limit)
        self.upload_menu, self.upload_acts = self._choices(ic('arrow_up'), UPLOADS, lambda v: self.set_upload(v, emit=True))
        self.sleep_act = self.menu.addAction(ic('moon'), 'Bitince bilgisayarı uyut')
        self.sleep_act.setCheckable(True)
        self.sleep_act.toggled.connect(self.sleep_changed.emit)
        self.menu.addSeparator()
        quit_act = self.menu.addAction(ic('remove'), 'Çıkış', self.quit_requested.emit)
        quit_act.setObjectName('danger')
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        self.set_limit(0)
        self.set_upload(0)
        self.set_state('idle', 'Kuyruk boş', 'SDM · boşta')

    def _choices(self, icon, values, pick):
        menu = self.menu.addMenu(icon, '')
        menu.setObjectName('trayMenu')
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        group, acts = QActionGroup(menu), {}
        for value, label in values:
            a = QAction(label, menu, checkable=True)
            a.setChecked(value == 0)
            a.triggered.connect(lambda _=False, v=value: pick(v))
            group.addAction(a)
            menu.addAction(a)
            acts[value] = a
        return menu, acts

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_main.emit()

    def set_state(self, state, head, tip, paused=None):
        self.state = state
        self.setIcon(QIcon(tray_pixmap(state, 32, plate=True)))
        self.setToolTip(tip)
        self.head_state.setText(head)
        self.head_icon.setPixmap(tray_pixmap(state, 34, plate=True))
        if paused is None:
            paused = state == 'paused'
        self.pause_act.setText('Hepsini sürdür' if paused else 'Hepsini duraklat')
        self.pause_act.setIcon(QIcon(icon_pixmap('play' if paused else 'pause', theme.C['tx3'], 16)))

    def _pick_limit(self, value):
        if value != CUSTOM:
            return self.set_limit(value, emit=True)
        self.set_limit(self.limit)  # stays on the real value until a custom one is applied
        ask_custom(QCursor.pos(), self.custom_limit, lambda mb: self.set_limit(mb, emit=True))

    def set_limit(self, value, emit=False):
        self.limit = value
        if is_preset(value):
            self.limit_acts[value].setChecked(True)
            self.limit_acts[CUSTOM].setText('Özel…')
            title = dict(LIMITS)[value]
        else:
            self.custom_limit = value
            self.limit_acts[CUSTOM].setChecked(True)
            self.limit_acts[CUSTOM].setText(f'Özel · {fmt(value)} MB/sn')
            title = f'{fmt(value)} MB/sn'
        self.limit_menu.setTitle(f"İndirme hızı\t{title} ›")
        if emit:
            self.limit_changed.emit(value)

    def set_upload(self, value, emit=False):
        """Tray › Gönderme hızı (KB/s, torrents only); an unknown saved value shows as Sınırsız."""
        value = value if value in self.upload_acts else 0
        self.upload_acts[value].setChecked(True)
        self.upload_menu.setTitle(f"Gönderme hızı\t{dict(UPLOADS)[value]} ›")
        if emit:
            self.upload_changed.emit(value)
