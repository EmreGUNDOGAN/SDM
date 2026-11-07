"""Kargo Terminali building blocks: chevron progress bar, rail, KPI tile, sparkline."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ui import motion, theme

STATE_COLOR = {'down': 'acc', 'paused': 'amber', 'err': 'coral', 'done': 'mint', 'wait': 'tx3'}


class ChevronBar(QWidget):
    """Progress bar whose chevron stripes flow at a rate bound to the download speed (SDM signature).
    Flow stops when paused/finished/failed or when animations are off."""

    def __init__(self, height=6, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._value = 0.0
        self._shown = 0.0
        self._phase = 0.0
        self._state = 'wait'
        self._flow = motion.loop(self, 1000, self._step)

    def set_progress(self, fraction: float, state: str, speed_mibs: float = 0.0):
        target = max(0.0, min(1.0, fraction))
        motion.animate(self, self._shown, target, 450, self._set_shown)
        self._value = target
        self._state = state
        running = state == 'down' and theme.animations_enabled()
        if running:
            # faster download → faster flow; 0.16–2.4 s per stripe period (canvas rule)
            self._flow.setDuration(int(1000 * max(0.16, min(2.4, 2.4 / max(speed_mibs, 0.1)))))
            if self._flow.state() != self._flow.State.Running:
                self._flow.start()
        else:
            self._flow.stop()
        self.update()

    def _set_shown(self, v):
        self._shown = v
        self.update()

    def _step(self, v):
        self._phase = v
        self.update()

    def hideEvent(self, e):
        self._flow.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self._state == 'down' and theme.animations_enabled():
            self._flow.start()  # resume after a filter or page hid the row

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.C['track']))
        p.drawRoundedRect(r, rad, rad)
        w = r.width() * self._shown
        if w <= 0:
            return
        fill = QRectF(0, 0, w, r.height())
        clip = QPainterPath()
        clip.addRoundedRect(fill, rad, rad)
        p.setClipPath(clip)
        p.setBrush(QColor(theme.C[STATE_COLOR.get(self._state, 'acc')]))
        p.drawRect(fill)
        if self._state in ('down', 'paused'):
            stripe = QColor(255, 255, 255, 70)
            p.setBrush(stripe)
            step = 10.0
            h = r.height()
            x = -step + self._phase * step
            while x < w:
                chevron = QPainterPath(QPointF(x, 0))
                chevron.lineTo(x + step * 0.5, 0)
                chevron.lineTo(x + step * 0.5 + h / 2, h / 2)
                chevron.lineTo(x + step * 0.5, h)
                chevron.lineTo(x, h)
                chevron.lineTo(x + h / 2, h / 2)
                chevron.closeSubpath()
                p.drawPath(chevron)
                x += step


class Sparkline(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self.values: list[float] = []

    def set_values(self, values):
        self.values = list(values)[-20:]
        self.update()

    def paintEvent(self, _):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = max(self.values) or 1
        n = len(self.values)
        bw = self.width() / n
        acc = QColor(theme.C['acc'])
        for i, v in enumerate(self.values):
            h = max(2.0, self.height() * v / top)
            c = QColor(acc)
            c.setAlphaF(1.0 if i == n - 1 else 0.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(i * bw + 1, self.height() - h, bw - 2, h), 2, 2)


class Ring(QWidget):
    """Line-usage ring: fraction animates; value text in the middle (mono)."""

    def __init__(self, size=118, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._shown = 0.0
        self.text = ''

    def set_value(self, fraction: float, text: str):
        self.text = text
        motion.animate(self, self._shown, max(0.0, min(1.0, fraction)), 500, self._set)

    def _set(self, v):
        self._shown = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        p.setPen(QPen(QColor(theme.C['track']), 9))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(theme.C['acc']), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 90 * 16, int(-360 * 16 * self._shown))
        p.setPen(QColor(theme.C['tx']))
        p.setFont(theme.mono(20, True))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)


class WeekBars(QWidget):
    """Last-7-days bars; hover shows the value as tooltip; today is solid accent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(110)
        self.setMouseTracking(True)
        self.days: list[tuple[str, float]] = []

    def set_days(self, days):
        self.days = list(days)
        self.update()

    def _bar_rects(self):
        n = len(self.days) or 1
        top = max((v for _, v in self.days), default=1) or 1
        bw = self.width() / n
        for i, (_, v) in enumerate(self.days):
            h = max(6.0, 80 * v / top)
            yield i, QRectF(i * bw + 4, 86 - h, bw - 8, h)

    def mouseMoveEvent(self, e):
        for i, r in self._bar_rects():
            if r.adjusted(-4, -86, 4, 24).contains(e.position()):
                self.setToolTip(f'{self.days[i][0]}: {self.days[i][1]:.1f} GB')
                return
        self.setToolTip('')

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        acc = QColor(theme.C['acc'])
        for i, r in self._bar_rects():
            c = QColor(acc)
            c.setAlphaF(1.0 if i == len(self.days) - 1 else 0.45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor(theme.C['tx3']))
            p.setFont(theme.base_font())
            p.drawText(QRectF(r.x() - 6, 92, r.width() + 12, 16), Qt.AlignmentFlag.AlignCenter, self.days[i][0])


class StackBar(QWidget):
    """Share bar (sites): segments with 2 px gaps; colours are theme keys."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(10)
        self.parts: list[tuple[float, str]] = []

    def set_parts(self, parts):
        self.parts = list(parts)
        self.update()

    def paintEvent(self, _):
        total = sum(v for v, _ in self.parts) or 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 5, 5)
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        x = 0.0
        for v, key in self.parts:
            w = self.width() * v / total
            p.setBrush(QColor(theme.C[key]))
            p.drawRect(QRectF(x, 0, max(0.0, w - 2), self.height()))
            x += w


def tile(label: str) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setProperty('role', 'tile')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(4)
    lab = QLabel(label.upper())
    lab.setProperty('role', 'lbl')
    lay.addWidget(lab)
    return f, lay


class Logo(QWidget):
    """Vizör corners (Stenwick family) around the SDM chevrons."""

    def __init__(self, size=40, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        k = s * 0.2
        p.setPen(QPen(QColor(theme.C['mint']), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, y, dx, dy in ((1, 1, 1, 1), (s - 1, 1, -1, 1), (1, s - 1, 1, -1), (s - 1, s - 1, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))
        p.setPen(QPen(QColor(theme.C['acc']), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        u = s / 24
        for y0 in (6, 13):
            path = QPainterPath(QPointF(6 * u, y0 * u))
            path.lineTo(12 * u, (y0 + 5) * u)
            path.lineTo(18 * u, y0 * u)
            p.drawPath(path)


# Stroke icons from the approved canvas, 24x24 path data (M/L/H/V only, absolute).
ICONS = {
    'queue': 'M6 4 L12 9 L18 4 M6 11 L12 16 L18 11 M5 20 L19 20',
    'history': 'M12 7 L12 12 L15 14 M21 12 A9 9 0 1 1 12 3',
    'music': 'M9 18 L9 5 L21 3 L21 16',
    'scan': 'M16 16 L21 21',
    'stats': 'M4 20 L4 10 M10 20 L10 4 M16 20 L16 13 M22 20 L2 20',
    'settings': 'M4 12 L6 12 M18 12 L20 12 M12 4 L12 6 M12 18 L12 20',
    'pause': 'M8 5 L8 19 M16 5 L16 19',
    'play': 'M7 5 L19 12 L7 19 L7 5',
    'retry': 'M20 4 L20 11 L13 11',
    'folder': 'M3 7 L9 7 L11 9 L21 9 L21 19 L3 19 L3 7',
    'remove': 'M6 6 L18 18 M18 6 L6 18',
}
ICON_ARCS = {'retry': (4, 4, 16, 16, 30, 300)}
ICON_CIRCLES = {'music': [(6, 18, 3), (18, 16, 3)], 'scan': [(11, 11, 7)], 'settings': [(12, 12, 3)],
                'history': []}


def icon_pixmap(key: str, color: str, size: int = 19, dpr: float = 2.0):
    from PySide6.QtGui import QPixmap
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    tokens = ICONS.get(key, '').split()
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith('A'):  # arc (7 numbers) — only the history clock's 3/4 circle
            path.arcTo(QRectF(3, 3, 18, 18), 0, 270)
            i += 7
            continue
        cmd, x = t[0], float(t[1:])
        y = float(tokens[i + 1])
        (path.moveTo if cmd == 'M' else path.lineTo)(x, y)
        i += 2
    p.drawPath(path)
    for cx, cy, r in ICON_CIRCLES.get(key, []):
        p.drawEllipse(QPointF(cx, cy), r, r)
    if key in ICON_ARCS:
        x, y, w, h, start, span = ICON_ARCS[key]
        p.drawArc(QRectF(x, y, w, h), start * 16, span * 16)
    p.end()
    return pm


class Rail(QFrame):
    """68 px icon rail; emits the page key."""
    changed = Signal(str)

    def __init__(self, pages, parent=None):
        super().__init__(parent)
        self.setObjectName('rail')
        self.setFixedWidth(68)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 12, 6, 12)
        lay.setSpacing(4)
        lay.addWidget(Logo(), 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for key, label in pages:
            b = QToolButton()
            b.setObjectName('railItem')
            b.setText(label)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(19, 19))
            b.setCheckable(True)
            b.toggled.connect(lambda on, btn=b, k=key: self._paint_icon(btn, k, on))
            self._paint_icon(b, key, False)
            b.setFixedSize(QSize(56, 50))
            b.setAccessibleName(label)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        sig = QLabel('made with ♥\nby Stenwick')
        sig.setProperty('role', 'muted')
        sig.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sig.setStyleSheet('font-size: 9px;')
        lay.addWidget(sig)

    def select(self, key):
        self.buttons[key].setChecked(True)

    @staticmethod
    def _paint_icon(button, key, on):
        from PySide6.QtGui import QIcon
        button.setIcon(QIcon(icon_pixmap(key, theme.C['mint_tx'] if on else theme.C['tx3'])))
