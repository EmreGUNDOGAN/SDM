"""E8 · Küçük HUD (approved board Hud.dc.html): 250 px always-on-top glass card, dark on every desktop.
Two chevrons drop at a speed-bound rate (amber and still when paused), speed + summary + percent, a 3 px bar.
Hover or "Açık tut" widens it to 300 px and slides the action row open. No file list; never takes focus.
2.0.6: shown only while a download is live (fades in / out) and pinned to a screen corner (Ayarlar › HUD konumu,
default bottom right); a card dragged elsewhere stays pinned to the corner it is nearest to while it grows."""
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import motion, theme
from ui.widgets import ElideLabel

BG, BG_TOP, LINE, TX, TX2, TX3 = (QColor(12, 16, 15, 236), QColor(24, 32, 29, 240), QColor(95, 195, 149, 68),
                                  '#EEF2EF', '#C2CBC6', '#8C9892')
ACC, MINT, AMBER = '#6AA8FF', '#5FC395', '#F2B84B'
NARROW, WIDE = 264, 316
SCALES = {'normal': 1.0, 'large': 1.2, 'xlarge': 1.4}  # settings hud_text_size
MIB = 1024 * 1024


def hud_state(items):
    """Queue rows (`engine_link.item`) -> `Hud.show_state` arguments; finished and failed rows stay out."""
    live = [i for i in items if i['state'] in ('down', 'wait', 'paused')]
    active = sum(i['state'] == 'down' for i in live)
    speed = sum(i['speed'] for i in live)  # MB/sn
    sized = [i for i in live if i['size'] > 0]
    total = sum(i['size'] for i in sized)
    left_mib = sum(max(0.0, i['size'] - i['done']) for i in sized)
    eta = left_mib * MIB / (speed * 1e6) if speed > 0 and sized else None
    paused = not active and any(i['state'] == 'paused' for i in live)
    return speed, active, len(live) - active, (total - left_mib) / total if total else 0.0, eta, paused


def hud_title(items):
    """Active (or paused/waiting) download filename for the HUD footer line."""
    for st in ('down', 'paused', 'wait'):
        hit = next((i.get('name', '') for i in items if i.get('state') == st and i.get('name')), '')
        if hit:
            return hit
    return ''


class Chevrons(QWidget):
    """Board .chev: two stacked chevrons, each dropping and fading in turn; period follows speed (8 / MB/sn,
    0.35–1.6 s). Paused = amber and still."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)
        self.paused = False
        self.t = 0.0
        self._anim = motion.loop(self, 800, self._step)

    def set_speed(self, mibs, paused):
        self.paused = paused
        period = int(1000 * max(0.35, min(1.6, 8 / mibs))) if mibs > 0 else 1000
        if self._anim.duration() != period:
            self._anim.setDuration(period)
        if paused or not theme.animations_enabled():
            self._anim.stop()
            self.t = 0.0
        elif self._anim.state() != self._anim.State.Running:
            self._anim.start()
        self.update()

    def _step(self, v):
        self.t = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(AMBER if self.paused else ACC)
        u = 20 / 24
        ox, oy = 3, 3
        for i, y0 in enumerate((6, 13)):
            phase = (self.t - 0.2 * i) % 1.0 if self._anim.state() == self._anim.State.Running else 0.0
            dy = 3 * phase  # drop a little, then snap back
            c = QColor(color)
            c.setAlphaF(1.0 - 0.55 * phase)
            p.setPen(QPen(c, 2.8 * u, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            path = QPainterPath(QPointF(ox + 6 * u, oy + (y0 + dy) * u))
            path.lineTo(ox + 12 * u, oy + (y0 + 5 + dy) * u)
            path.lineTo(ox + 18 * u, oy + (y0 + dy) * u)
            p.drawPath(path)


class Hud(QWidget):
    toggle_pause = Signal()
    open_main = Signal()
    moved = Signal(int, int)  # top-left after the user drags the card

    def __init__(self):
        super().__init__()
        self.anchor = 'br'  # which corner stays put while the card grows: t/b + l/r
        self._fade = None
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.k = 1.0  # N6 "HUD yazı boyutu" (set_scale): text and card width grow together
        self.setFixedWidth(NARROW)
        self.pinned = self.hovered = False
        self.fraction, self.paused = 0.0, False
        self._grab = None  # cursor offset while dragging
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(13, 11, 13, 8)
        row.setSpacing(10)
        self.chev = Chevrons()
        row.addWidget(self.chev)
        mid = QVBoxLayout()
        mid.setSpacing(1)
        self.speed = QLabel()
        self.speed.setTextFormat(Qt.TextFormat.RichText)
        self.sub = QLabel()
        self.sub.setStyleSheet(f'color: {TX2}; font-size: 11px; background: transparent;')
        self.file_label = ElideLabel('')
        self.file_label.setStyleSheet(f'color: {TX3}; font-size: 10.5px; background: transparent;')
        self.file_label.hide()
        mid.addWidget(self.speed)
        mid.addWidget(self.sub)
        mid.addWidget(self.file_label)
        row.addLayout(mid, 1)
        self.pct = QLabel()
        self.pct.setFont(theme.mono(13, True))
        self.pct.setStyleSheet(f'color: {MINT}; background: transparent;')
        row.addWidget(self.pct)
        lay.addLayout(row)
        self.more = QWidget()
        acts = QHBoxLayout(self.more)
        acts.setContentsMargins(13, 0, 13, 10)
        acts.setSpacing(6)
        self.pause_btn = self._hb('Duraklat', self.toggle_pause.emit)
        self.pin_btn = self._hb('Açık tut', self.toggle_pin)
        self.open_btn = self._hb('Aç', self.open_main.emit)
        self.eta = QLabel()
        self.eta.setFont(theme.mono(11))
        self.eta.setStyleSheet(f'color: {TX2}; background: transparent;')
        acts.addWidget(self.pause_btn)
        acts.addWidget(self.pin_btn)
        acts.addWidget(self.open_btn)
        acts.addStretch(1)
        acts.addWidget(self.eta)
        self.more.setMaximumHeight(0)
        lay.addWidget(self.more)
        lay.addSpacing(4)  # the bar is painted into these 4 px

    @staticmethod
    def _hb(text, slot):
        b = QPushButton(text)
        b.setObjectName('hudBtn')
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setStyleSheet(
            'QPushButton#hudBtn { border: 1px solid rgba(255,255,255,0.10); background: rgba(255,255,255,0.04);'
            f' color: {TX}; border-radius: 14px; min-height: 28px; padding: 0 10px; font-size: 11.5px;'
            ' font-weight: 600; }'
            ' QPushButton#hudBtn:hover { background: rgba(255,255,255,0.10); border-color: rgba(255,255,255,0.22); }'
            f' QPushButton#hudBtn:focus {{ outline: none; border: 2px solid {ACC}; }}')
        b.clicked.connect(slot)
        return b

    # ---- data ----
    def show_state(self, mibs, active, waiting, fraction, eta_s, paused, title=''):
        self.paused, self.fraction = paused, fraction
        self.chev.set_speed(mibs, paused)
        shown = 0.0 if paused else mibs
        k = self.k
        self.speed.setText(f"<span style='font-family:\"{theme.MONO}\"; font-size:{18 * k:.0f}px; font-weight:700;"
                           f" color:{TX}'>{shown:.1f}</span><span style='font-size:{10.5 * k:.1f}px; font-weight:600;"
                           f" color:{TX3}'>"
                           f"&nbsp;MB/sn</span>")
        self.sub.setText(f'Duraklatıldı · {active + waiting} dosya' if paused
                         else f'{active} indiriliyor · {waiting} sırada')
        if title:
            self.file_label.setText(title)
            self.file_label.show()
        else:
            self.file_label.hide()
        self.pct.setText(f'{int(fraction * 100)}%')
        self.pct.setStyleSheet(f'color: {AMBER if paused else MINT}; background: transparent;')
        self.eta.setText('—' if paused or eta_s is None else f'{int(eta_s) // 60}:{int(eta_s) % 60:02d} kaldı')
        self.pause_btn.setText('Devam et' if paused else 'Duraklat')
        self.update()

    def set_scale(self, size):
        self.k = SCALES.get(size, 1.0)
        self.sub.setStyleSheet(f'color: {TX2}; font-size: {11 * self.k:.0f}px; background: transparent;')
        self.file_label.setStyleSheet(f'color: {TX3}; font-size: {10.5 * self.k:.0f}px; background: transparent;')
        self.pct.setFont(theme.mono(13 * self.k, True))
        self.eta.setFont(theme.mono(11 * self.k))
        corner = self._corner()
        self.setFixedWidth(round((WIDE if self.pinned or self.hovered else NARROW) * self.k))
        self.adjustSize()
        self._keep(corner)

    # ---- place / show (2.0.6) ----
    def _corner(self):
        g = self.geometry()
        return QPoint(g.right() if 'r' in self.anchor else g.left(), g.bottom() if 'b' in self.anchor else g.top())

    def _keep(self, corner):
        """Move so the anchored corner stays at `corner` (the card grows away from the screen edge)."""
        self.move(corner.x() - self.width() + 1 if 'r' in self.anchor else corner.x(),
                  corner.y() - self.height() + 1 if 'b' in self.anchor else corner.y())

    def place(self, area, corner='br', spot=None, margin=20):
        """Into `corner` of the screen `area`, or at a dragged `spot` anchored to its nearest corner."""
        self.adjustSize()
        if spot is not None:
            self.move(spot)
            mid = self.geometry().center()
            corner = ('b' if mid.y() > area.center().y() else 't') + ('r' if mid.x() > area.center().x() else 'l')
            self.anchor = corner
            return
        self.anchor = corner
        self.move(area.right() - self.width() - margin + 1 if 'r' in corner else area.left() + margin,
                  area.bottom() - self.height() - margin + 1 if 'b' in corner else area.top() + margin)

    def set_live(self, on):
        """Shown only while a download is live; fades (jumps when animations are off)."""
        if on == (self.isVisible() and self._fade != 'out'):
            return
        start = self.windowOpacity() if self.isVisible() else 0.0
        self._fade = 'in' if on else 'out'
        if on:
            self.setWindowOpacity(start)
            self.show()
        motion.retarget(self, 'fade', start, 1.0 if on else 0.0, 180 if on else 140, self.setWindowOpacity)
        if not on:
            QTimer.singleShot(150 if theme.animations_enabled() else 0, self, self._hide_if_out)

    def _hide_if_out(self):
        if self._fade == 'out':
            self.hide()
            self._fade = None

    # ---- expand / collapse ----
    def _expand(self, on):
        start_w, start_h = self.width(), self.more.maximumHeight()
        end_w, end_h = (round(WIDE * self.k), self.more.sizeHint().height()) if on else (round(NARROW * self.k), 0)
        corner = self._corner()

        def step(v):
            self.setFixedWidth(round(start_w + (end_w - start_w) * v))
            self.more.setMaximumHeight(round(start_h + (end_h - start_h) * v))
            self.adjustSize()
            self._keep(corner)  # grow away from the screen edge, the anchored corner stays put
        motion.animate(self, 0.0, 1.0, 260, step)

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.pin_btn.setText('Sabitlemeyi kaldır' if self.pinned else 'Açık tut')
        if not self.hovered:
            self._expand(self.pinned)

    def enterEvent(self, e):
        self.hovered = True
        if not self.pinned:
            self._expand(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hovered = False
        if not self.pinned:
            self._expand(False)
        super().leaveEvent(e)

    # ---- drag ----
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._grab = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self.move(e.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, e):
        if self._grab is not None:
            self._grab = None
            self.moved.emit(self.x(), self.y())

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._grab = None
            self.open_main.emit()
        super().mouseDoubleClickEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 15, 15)
        bg = QLinearGradient(0, 0, 0, self.height())
        bg.setColorAt(0.0, BG_TOP)
        bg.setColorAt(0.35, BG)
        bg.setColorAt(1.0, BG)
        p.fillPath(clip, bg)
        p.setClipPath(clip)
        bar = QRectF(0, self.height() - 4, self.width(), 4)
        p.fillRect(bar, QColor(255, 255, 255, 22))
        fill_w = self.width() * self.fraction
        if fill_w > 0:
            fg = QLinearGradient(0, 0, max(1.0, fill_w), 0)
            if self.paused:
                fg.setColorAt(0.0, QColor(AMBER))
                fg.setColorAt(1.0, QColor('#F7CB74'))
            else:
                fg.setColorAt(0.0, QColor(MINT))
                fg.setColorAt(1.0, QColor(ACC))
            p.fillRect(QRectF(0, bar.y(), fill_w, 4), fg)
        p.setClipping(False)
        p.setPen(QPen(QColor(AMBER if self.paused else MINT), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        # Subtle Stenwick vizör corners (top-left & bottom-right)
        p.drawLine(QPointF(6, 6), QPointF(14, 6))
        p.drawLine(QPointF(6, 6), QPointF(6, 14))
        p.drawLine(QPointF(self.width() - 6, self.height() - 8), QPointF(self.width() - 14, self.height() - 8))
        p.drawLine(QPointF(self.width() - 6, self.height() - 8), QPointF(self.width() - 6, self.height() - 16))
        p.setPen(QPen(QColor(AMBER if self.paused else LINE), 1))
        p.drawPath(clip)
