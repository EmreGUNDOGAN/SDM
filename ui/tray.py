"""E10 · Tepsi simgesi ve menü (approved board Tepsi.dc.html). Icon states: boşta (grey), indiriyor (blue chevrons),
duraklatıldı (amber + amber dot), hata (coral dot). Colour never speaks alone: the tooltip and the menu header say the
state in words. Menu: header, SDM'yi aç, Panodaki bağlantıyı indir (Ctrl+Alt+V), Hepsini duraklat/sürdür,
Hız sınırı ›, Bitince bilgisayarı uyut, Çıkış. Double click opens the main window."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget, QWidgetAction

from ui import theme
from ui.widgets import icon_pixmap

COLORS = {'idle': '#8C9892', 'down': '#6AA8FF', 'paused': '#F2B84B', 'err': '#6AA8FF'}
DOTS = {'paused': '#F2B84B', 'err': '#E8614D'}
LIMITS = ((0, 'Sınırsız'), (10, '10 MB/sn'), (5, '5 MB/sn'), (2, '2 MB/sn'))


def tray_pixmap(state, size=32, plate=False, dpr=2.0):
    """The chevron mark in the state colour; a dot bottom-right for paused/error. `plate` = the 32 px legend tile."""
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if plate:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#1A1F1D'))
        p.drawRoundedRect(QRectF(0, 0, size, size), 6, 6)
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
    limit_changed = Signal(int)
    sleep_changed = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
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
        self.limit_menu = self.menu.addMenu(ic('bolt'), 'Hız sınırı')
        self.limit_menu.setObjectName('trayMenu')
        self.limit_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.limit_menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        group = QActionGroup(self.limit_menu)
        self.limit_acts = {}
        for value, label in LIMITS:
            a = QAction(label, self.limit_menu, checkable=True)
            a.setChecked(value == 0)
            a.triggered.connect(lambda _=False, v=value: self.set_limit(v, emit=True))
            group.addAction(a)
            self.limit_menu.addAction(a)
            self.limit_acts[value] = a
        self.sleep_act = self.menu.addAction(ic('moon'), 'Bitince bilgisayarı uyut')
        self.sleep_act.setCheckable(True)
        self.sleep_act.toggled.connect(self.sleep_changed.emit)
        self.menu.addSeparator()
        quit_act = self.menu.addAction(ic('remove'), 'Çıkış', self.quit_requested.emit)
        quit_act.setObjectName('danger')
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        self.set_limit(0)
        self.set_state('idle', 'Kuyruk boş', 'SDM · boşta')

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_main.emit()

    def set_state(self, state, head, tip):
        self.state = state
        self.setIcon(QIcon(tray_pixmap(state, 32)))
        self.setToolTip(tip)
        self.head_state.setText(head)
        self.head_icon.setPixmap(tray_pixmap(state, 34, plate=True))
        paused = state == 'paused'
        self.pause_act.setText('Hepsini sürdür' if paused else 'Hepsini duraklat')
        self.pause_act.setIcon(QIcon(icon_pixmap('play' if paused else 'pause', theme.C['tx3'], 16)))

    def set_limit(self, value, emit=False):
        self.limit_acts[value].setChecked(True)
        self.limit_menu.setTitle(f"Hız sınırı\t{'yok' if not value else f'{value} MB/sn'} ›")
        if emit:
            self.limit_changed.emit(value)
