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
            b.setCheckable(True)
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
