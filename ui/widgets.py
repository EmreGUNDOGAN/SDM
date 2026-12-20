"""Kargo Terminali building blocks: chevron progress bar, rail, KPI tile, sparkline."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QButtonGroup, QFrame, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from ui import motion, theme

STATE_COLOR = {'down': 'acc', 'paused': 'amber', 'err': 'coral', 'done': 'mint', 'wait': 'tx3'}


class PopupFrame(QFrame):
    """Frameless rounded popup (`doneWin`: completion, Kara kutu, queue end). 2.0.6: a translucent window that paints
    its own antialiased card, so the corners outside the 16 px radius stay clear (the style sheet cannot paint a
    translucent top-level window, and an opaque one shows square corners). `tone` amber / coral tints the border;
    `edge` (a theme key, 1 px) is for neutral popups such as the Özel speed box."""

    def __init__(self, edge=None):
        super().__init__()
        self.setObjectName('doneWin')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.edge = edge

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tone = self.property('tone')
        key = self.edge or (tone if tone in ('amber', 'coral') else 'mint')
        p.setPen(QPen(QColor(theme.C[key]), 1 if self.edge else 2))
        p.setBrush(QColor(theme.C['pop']))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 15, 15)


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


class Eq(QWidget):
    """Board .eq: three 3 px bars bouncing 3→14 px (0.8 s alternate, 0.2 s offsets); stops when hidden."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._p = 0.0
        self._anim = motion.loop(self, 800, self._step)
        self._anim.setLoopCount(-1)

    def start(self):
        if theme.animations_enabled() and self._anim.state() != self._anim.State.Running:
            self._anim.start()
        self.update()

    def stop(self):
        self._anim.stop()

    def _step(self, v):
        self._p = v
        self.update()

    def hideEvent(self, e):
        self._anim.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        self.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.C['acc']))
        for i in range(3):
            t = (self._p + i * 0.25) % 1.0
            tri = 1 - abs(2 * t - 1)  # 0→1→0 = alternate
            h = 3 + 11 * tri if self._anim.state() == self._anim.State.Running else 14
            p.drawRoundedRect(QRectF(i * 5, 14 - h, 3, h), 1, 1)


class Radar(QWidget):
    """Board .radar: 56 px ring with two faint inner rings, a conic sweep turning once per 1.4 s while scanning."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(56, 56)
        self.scanning = False
        self._angle = 0.0
        self._anim = motion.loop(self, 1400, self._step)

    def set_scanning(self, on):
        self.scanning = on
        if on and theme.animations_enabled():
            self._anim.start()
        else:
            self._anim.stop()
        self.update()

    def _step(self, v):
        self._angle = v * 360
        self.update()

    def hideEvent(self, e):
        self._anim.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self.scanning and theme.animations_enabled():
            self._anim.start()

    def paintEvent(self, _):
        from PySide6.QtGui import QConicalGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addEllipse(r)
        p.setClipPath(clip)
        acc = QColor(theme.C['acc'])
        if self.scanning:
            g = QConicalGradient(r.center(), -self._angle + 90)
            a = QColor(acc)
            a.setAlphaF(0.45)
            z = QColor(acc)
            z.setAlphaF(0.0)
            g.setColorAt(0.0, a)
            g.setColorAt(0.25, z)
            g.setColorAt(1.0, z)
            p.fillPath(clip, g)
        ring = QColor(acc)
        ring.setAlphaF(0.12)
        p.setClipping(False)
        p.setPen(QPen(ring, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = r.center()
        for k in (0.30, 0.60):
            p.drawEllipse(c, r.width() / 2 * k * 2 / 2 * 1.0, r.height() / 2 * k * 2 / 2 * 1.0)
        p.setPen(QPen(QColor(theme.C['line']), 1))
        p.drawEllipse(r)
        p.setPen(QPen(acc, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        u = self.width() / 24 * 0.75
        ox, oy = c.x() - 9 * u, c.y() - 9 * u
        for y0 in (6, 13):
            path = QPainterPath(QPointF(ox + 6 * u, oy + y0 * u))
            path.lineTo(ox + 12 * u, oy + (y0 + 5) * u)
            path.lineTo(ox + 18 * u, oy + y0 * u)
            p.drawPath(path)


class ElideLabel(QLabel):
    """One-line label that ends with '…' when narrower than its text (board: text-overflow: ellipsis);
    the full text stays in the tooltip."""

    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._full = ''
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full = text
        self.setToolTip(text)
        self._apply()

    def text(self):
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def _apply(self):
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.width()))
        QLabel.setText(self, shown)


class Sparkline(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self.values: list[float] = []

    def set_values(self, values):
        self.values = list(values)[-60:]
        self.update()

    def paintEvent(self, _):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = max(self.values) or 1
        n = len(self.values)
        if self.height() > 30:
            from PySide6.QtGui import QLinearGradient
            color = QColor(theme.C['acc'])
            curve = QPainterPath()
            for index, value in enumerate(self.values):
                x = index * self.width() / max(n - 1, 1)
                y = self.height() - 2 - (self.height() - 4) * value / top
                (curve.moveTo if not index else curve.lineTo)(x, y)
            p.setPen(QPen(color, 2))
            p.drawPath(curve)
            curve.lineTo(self.width(), self.height())
            curve.lineTo(0, self.height())
            gradient = QLinearGradient(0, 0, 0, self.height())
            color.setAlpha(80)
            gradient.setColorAt(0, color)
            color.setAlpha(0)
            gradient.setColorAt(1, color)
            p.fillPath(curve, gradient)
            return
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
    """Board 3b ring: 118 px, r 48, stroke 9, round cap; centre = total speed + 'MB/SN' label."""

    def __init__(self, size=118, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._shown = 0.0
        self.text = ''

    def set_value(self, fraction: float, text: str):
        self.text = text
        motion.animate(self, self._shown, max(0.0, min(1.0, fraction)), 500, self._set)
        self.update()

    def _set(self, v):
        self._shown = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.width() / 2
        r = QRectF(c - 48, c - 48, 96, 96)
        p.setPen(QPen(QColor(theme.C['track']), 9))
        p.drawEllipse(r)
        if self._shown > 0:
            p.setPen(QPen(QColor(theme.C['acc']), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, int(-360 * 16 * self._shown))
        p.setPen(QColor(theme.C['tx']))
        p.setFont(theme.mono(22, True))
        p.drawText(QRectF(0, c - 20, self.width(), 26), Qt.AlignmentFlag.AlignCenter, self.text)
        f = theme.base_font()
        f.setPixelSize(9)
        f.setBold(True)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 1)
        p.setFont(f)
        p.setPen(QColor(theme.C['tx3']))
        p.drawText(QRectF(0, c + 8, self.width(), 14), Qt.AlignmentFlag.AlignCenter, 'MB/SN')


class WeekBars(QWidget):
    """Board 3b week: 96 px tall, gap 7, bars max 78 px, radius 5/5/2/2, 45% accent (today solid);
    hover highlights the bar and shows its value in a dark pill above it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(106)  # 10 px top margin + 96 px area
        self.setMouseTracking(True)
        self.days: list[tuple[str, float]] = []
        self.hover = -1

    def set_days(self, days):
        self.days = list(days)
        self.update()

    def _bar_rects(self):
        n = len(self.days) or 1
        top = max((v for _, v in self.days), default=1) or 1
        bw = (self.width() - 7 * (n - 1)) / n
        base = self.height() - 17  # label row (10 px text + 5 px gap)
        for i, (_, v) in enumerate(self.days):
            h = max(6.0, 78 * v / top)
            yield i, QRectF(i * (bw + 7), base - h, bw, h)

    def mouseMoveEvent(self, e):
        hit = -1
        for i, r in self._bar_rects():
            if r.x() <= e.position().x() <= r.right():
                hit = i
        if hit != self.hover:
            self.hover = hit
            self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        acc = QColor(theme.C['acc'])
        small = theme.base_font()
        small.setPixelSize(10)
        small.setBold(True)
        for i, r in self._bar_rects():
            c = QColor(acc)
            c.setAlphaF(1.0 if i in (len(self.days) - 1, self.hover) else 0.45)
            path = QPainterPath()
            path.addRoundedRect(r, 5, 5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawPath(path)
            p.setPen(QColor(theme.C['tx3']))
            p.setFont(small)
            p.drawText(QRectF(r.x() - 8, self.height() - 12, r.width() + 16, 12), Qt.AlignmentFlag.AlignCenter,
                       self.days[i][0])
            if i == self.hover:
                tip = f'{self.days[i][1]:.1f} GB'
                p.setFont(theme.mono(10, True))
                w = p.fontMetrics().horizontalAdvance(tip) + 12
                box = QRectF(r.center().x() - w / 2, r.y() - 24, w, 19)
                p.setBrush(QColor(theme.C['tx']))
                p.drawRoundedRect(box, 6, 6)
                p.setPen(QColor(theme.C['bg']))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, tip)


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
        clip.addRoundedRect(QRectF(self.rect()), 5, 5)  # pill ends (radius 99 → half height)
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        gaps = 2 * (len(self.parts) - 1)
        x = 0.0
        for v, key in self.parts:
            w = (self.width() - gaps) * v / total
            p.setBrush(QColor(theme.C[key]))
            p.drawRect(QRectF(x, 0, w, self.height()))
            x += w + 2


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
    """The rail logo: the app mark (2.0.6 Stenwick family tile, option B)."""

    def __init__(self, size=40, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        from ui.brand import paint_mark
        paint_mark(QPainter(self), self.width(), 'light' if theme.C.get('bg') == theme.LIGHT.get('bg') else 'main')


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
    'video': 'M4 6 L15 6 L17 8 L17 16 L15 18 L4 18 L2 16 L2 8 L4 6 M17 10 L22 7 L22 17 L17 14',
    'note': 'M9 18 L9 5 L21 3 L21 16',
    'file': 'M14 3 L6 3 L4 5 L4 19 L6 21 L18 21 L20 19 L20 9 L14 3 M14 3 L14 9 L20 9',
    'stream': 'M2 12 L5 12 L8 5 L12 19 L15 10 L17 12 L22 12',
    'link': 'M10 14 L14 10 M8 12 L5 15 L5 18 L6 19 L9 19 L12 16 M16 12 L19 9 L19 6 L18 5 L15 5 L12 8',
    'chev': 'M6 9 L12 15 L18 9',
    'moon': 'M21 12.8 L18 16 L13 18 L8 16 L5 12 L5 7 L8 4 L11 3 L10 8 L12 12 L16 13 L21 12.8',
    'check': 'M5 12.5 L9.5 17 L19 7.5',
    'wifi_off': 'M2 8.5 A15 15 0 0 1 22 8.5 M5 12 A10 10 0 0 1 19 12 M8.5 15.5 A5 5 0 0 1 15.5 15.5 M12 19 L12 19.01 M3 3 L21 21',
    'unlink': 'M9 15 L15 9 M10 6 L11 5 A5 5 0 0 1 18 12 L17 13 M14 18 L13 19 A5 5 0 0 1 6 12 L7 11',
    'drive': 'M4 7 L20 7 L20 17 L4 17 L4 7 M8 11 L8 11.01 M12 11 L16 11',
    'plug': 'M10 3 L14 3 L14 7 L18 7 L18 11 L14 11 L14 15 L10 15 L10 11 L6 11 L6 7 L10 7 L10 3',
    'lock': 'M6 11 L6 8 A6 6 0 0 1 18 8 L18 11 M5 11 L19 11 L19 21 L5 21 L5 11',
    'spin': 'M21 12 A9 9 0 1 1 14.8 3.4',
    'pin': 'M12 17 L12 22 M9 3 L15 3 L14 9 L17 12 L17 14 L7 14 L7 12 L10 9 L9 3',
    'shield': 'M12 3 L19 6 L19 12 L17.5 16.5 L12 21 L6.5 16.5 L5 12 L5 6 L12 3',
    'shield_ok': 'M12 3 L19 6 L19 12 L17.5 16.5 L12 21 L6.5 16.5 L5 12 L5 6 L12 3 M8.5 12.5 L11 15 L15.5 10',
    'shield_bad': 'M12 3 L19 6 L19 12 L17.5 16.5 L12 21 L6.5 16.5 L5 12 L5 6 L12 3 M12 8 L12 13 M12 16.4 L12 16.6',
    'warn': 'M12 3 L22 21 L2 21 L12 3 M12 10 L12 15 M12 18 L12 18.2',
    'doc': 'M14 3 L6 3 L4 5 L4 19 L6 21 L18 21 L20 19 L20 9 L14 3 M14 3 L14 9 L20 9',
    'bolt': 'M13 2 L4 14 L11 14 L10 22 L19 10 L12 10 L13 2',
    'torrent': 'M6 3 L6 12 L9 18 L15 18 L18 12 L18 3 L14 3 L14 12 L12 14 L10 12 L10 3 L6 3',   # 2.0.2 magnet
    'arrow_down': 'M12 4 L12 20 M6 14 L12 20 L18 14',   # 2.0.2 İndirme hızı
    'arrow_up': 'M12 20 L12 4 M6 10 L12 4 L18 10',      # 2.0.2 Gönderme hızı
    'search': 'M16 16 L21 21',
    'sun': 'M12 2 L12 4 M12 20 L12 22 M2 12 L4 12 M20 12 L22 12 M5 5 L6.5 6.5 M17.5 17.5 L19 19 M5 19 L6.5 17.5 M17.5 6.5 L19 5',
    'more': 'M5 12 L5.01 12 M12 12 L12.01 12 M19 12 L19.01 12',
    'columns': 'M4 5 L20 5 M4 12 L20 12 M4 19 L20 19 M9 5 L9 19 M15 5 L15 19',
    'clock': 'M12 7 L12 12 L15 14 M21 12 A9 9 0 1 1 12 3 A9 9 0 0 1 21 12',
    'tools': 'M14 7 L17 4 L20 7 L17 10 L14 7 M15.5 8.5 L5 19 M4 15 L9 20',
}
ICON_ARCS = {'retry': (4, 4, 16, 16, 30, 300)}
ICON_CIRCLES = {'music': [(6, 18, 3), (18, 16, 3)], 'scan': [(11, 11, 7)], 'settings': [(12, 12, 3)],
                'history': [], 'note': [(6, 18, 3), (18, 16, 3)], 'sun': [(12, 12, 4.5)], 'search': [(11, 11, 7)]}


def stroke_width(key):
    if key == 'more':
        return 3.4  # three round dots
    return 2.6 if key in ('chev', 'queue') else 2.2 if key in ('pause', 'play', 'retry', 'folder', 'remove') else 2.0


def _svg_arc(path, r, large, sweep, x1, y1):
    """SVG endpoint arc (rx = ry, no rotation) appended to `path` (SVG 1.1 F.6.5, y axis down)."""
    import math
    p0 = path.currentPosition()
    x0, y0 = p0.x(), p0.y()
    hx, hy = (x0 - x1) / 2, (y0 - y1) / 2
    d2 = hx * hx + hy * hy
    if d2 == 0:
        return
    r = max(r, math.sqrt(d2))
    k = math.sqrt(max(0.0, (r * r - d2) / d2)) * (-1 if large == sweep else 1)
    cx, cy = k * hy + (x0 + x1) / 2, -k * hx + (y0 + y1) / 2
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    delta = a1 - a0
    if sweep and delta < 0:
        delta += 2 * math.pi
    elif not sweep and delta > 0:
        delta -= 2 * math.pi
    path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), -math.degrees(a0), -math.degrees(delta))


def icon_pixmap(key: str, color: str, size: int = 19, dpr: float = 2.0):
    from PySide6.QtGui import QPixmap
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(color), stroke_width(key), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    tokens = ICONS.get(key, '').split()
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith('A'):  # circular SVG arc: A r r rot large sweep x y
            r = float(t[1:])
            large, sweep = tokens[i + 3] == '1', tokens[i + 4] == '1'
            _svg_arc(path, r, large, sweep, float(tokens[i + 5]), float(tokens[i + 6]))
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
        brand = QHBoxLayout()
        brand.addWidget(Logo())
        self.wordmark = QLabel('SDM')
        self.wordmark.setStyleSheet('font-size: 21px; font-weight: 700;')
        self.wordmark.hide()
        brand.addWidget(self.wordmark)
        lay.addLayout(brand)
        lay.addSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        self.badges = {}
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
            badge = QLabel('', b)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFont(theme.mono(9, True))
            badge.setFixedHeight(16)
            badge.setMinimumWidth(16)
            badge.setStyleSheet(f"background: {theme.C['acc']}; color: {theme.C['on_acc']};"
                                " border-radius: 8px; padding: 0 4px;")
            badge.move(36, 3)
            badge.hide()
            self.badges[key] = badge
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        sig = QLabel('made with ♥\nby Stenwick')
        sig.setProperty('role', 'muted')
        sig.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sig.setStyleSheet('font-size: 9px;')
        lay.addWidget(sig)

    def set_wide(self, wide):
        if wide == (self.width() == 176):
            return
        self.setFixedWidth(176 if wide else 68)
        self.wordmark.setVisible(wide)
        for button in self.buttons.values():
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if wide else
                                      Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setFixedSize(152 if wide else 56, 43 if wide else 50)
            button.setStyleSheet('text-align: left; padding-left: 12px; font-size: 14px;' if wide else '')

    def select(self, key):
        self.buttons[key].setChecked(True)

    def set_badge(self, key, count: int):
        badge = self.badges.get(key)
        if badge is None:
            return
        if count > 0:
            badge.setText(str(count) if count < 100 else '99+')
            badge.adjustSize()
            badge.move(max(24, 54 - badge.width()), 3)
            badge.show()
        else:
            badge.hide()

    @staticmethod
    def _paint_icon(button, key, on):
        from PySide6.QtGui import QIcon
        button.setIcon(QIcon(icon_pixmap(key, theme.C['mint_tx'] if on else theme.C['tx3'])))
