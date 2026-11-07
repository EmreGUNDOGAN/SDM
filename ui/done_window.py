"""E7 · Tamamlandı penceresi (approved board Tamam.dc.html): 460 px window — vizör corners lock in, tick draws,
mint pulse; name, folder, three facts (boyut, süre, ort. hız); Aç / Klasörde göster; 10 s countdown ring with
"Açık kalsın". Frameless, always on top, takes no focus from the user's work when shown."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import motion, theme
from ui.widgets import icon_pixmap

SECS = 10


class Badge(QWidget):
    """Board .badge: 76 px; 4 mint corners fly in from 10 px outside (0.45 s), mint core pulses once (0.7 s),
    the tick draws itself (0.5 s, 0.25 s delay)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(76 + 40, 76 + 40)  # room for the 18 px pulse
        self.corners = 0.0
        self.tick = 0.0
        self.pulse = 1.0

    def play(self):
        self.corners = self.tick = 0.0
        self.pulse = 0.0
        motion.animate(self, 0.0, 1.0, 450, self._c)
        motion.animate(self, 0.0, 1.0, 700, self._p)
        QTimer.singleShot(250, lambda: motion.animate(self, 0.0, 1.0, 500, self._t))

    def _c(self, v):
        self.corners = v
        self.update()

    def _p(self, v):
        self.pulse = v
        self.update()

    def _t(self, v):
        self.tick = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        mint = QColor(theme.C['mint'])
        if self.pulse < 1.0:  # expanding ring: 0 → 18 px, fading
            ring = QColor(mint)
            ring.setAlphaF(0.55 * (1 - self.pulse))
            p.setPen(QPen(ring, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 28 + 18 * self.pulse
            p.drawEllipse(c, r, r)
        core = QColor(mint)
        core.setAlphaF(0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(core)
        p.drawEllipse(c, 28, 28)
        # corners
        p.setOpacity(self.corners)
        p.setPen(QPen(mint, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        half, k, off = 38, 16, 10 * (1 - self.corners)
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            x, y = c.x() + sx * (half + off), c.y() + sy * (half + off)
            p.drawLine(QPointF(x, y), QPointF(x - sx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y - sy * k))
        p.setOpacity(1.0)
        # tick
        pts = [QPointF(c.x() - 11, c.y() + 1), QPointF(c.x() - 3, c.y() + 9), QPointF(c.x() + 12, c.y() - 8)]
        total = 10.5 + 21.5
        draw = total * self.tick
        p.setPen(QPen(QColor(theme.C['mint_tx']), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath(pts[0])
        seg1 = 10.5
        if draw <= seg1:
            f = draw / seg1
            path.lineTo(pts[0] + (pts[1] - pts[0]) * f)
        else:
            path.lineTo(pts[1])
            f = (draw - seg1) / 21.5
            path.lineTo(pts[1] + (pts[2] - pts[1]) * f)
        if draw > 0:
            p.drawPath(path)


class Countdown(QWidget):
    """Board .cd: 26 px ring that empties over 10 s, seconds in the middle (mono 10 bold)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)
        self.left = SECS

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(3, 3, 20, 20)
        p.setPen(QPen(QColor(theme.C['track']), 3))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(theme.C['acc']), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 90 * 16, int(-360 * 16 * self.left / SECS))
        p.setPen(QColor(theme.C['tx2']))
        p.setFont(theme.mono(10, True))
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, str(int(self.left)))


class DoneWindow(QFrame):
    open_file = Signal()
    reveal = Signal()
    closed = Signal()

    def __init__(self, info: dict):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(460)
        self.kept = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        tb = QHBoxLayout()
        tb.setContentsMargins(16, 10, 10, 0)
        cap = QLabel('Stenwick Download Manager')
        cap.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        from ui.main_window import icon_button
        self.theme_btn = icon_button('moon', 'Açık / koyu tema', 30, 15)
        close = icon_button('remove', 'Kapat', 30, 15)
        close.clicked.connect(self.close_window)
        tb.addWidget(cap)
        tb.addStretch(1)
        tb.addWidget(self.theme_btn)
        tb.addWidget(close)
        lay.addLayout(tb)
        self.badge = Badge()
        lay.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(-24)
        title = QLabel('İndirme tamamlandı')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        self.name = QLabel(info['name'])
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name.setWordWrap(True)
        self.name.setStyleSheet('font-weight: 600;')
        self.folder = QLabel(info['folder'])
        self.folder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.folder.setFont(theme.mono(11.5))
        self.folder.setStyleSheet(f"color: {theme.C['tx3']};")
        lay.addWidget(title)
        lay.addSpacing(6)
        lay.addWidget(self.name)
        lay.addSpacing(4)
        lay.addWidget(self.folder)
        facts = QHBoxLayout()
        facts.setContentsMargins(18, 14, 18, 0)
        facts.setSpacing(8)
        from ui.widgets import tile
        for cap_text, val in (('Boyut', info['size']), ('Süre', info['time']), ('Ort. hız', info['speed'])):
            box = QFrame()
            box.setObjectName('typeBox')
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            bl.setSpacing(2)
            c = QLabel(cap_text.upper())
            c.setProperty('role', 'lbl')
            v = QLabel(val)
            v.setFont(theme.mono(14, True))
            bl.addWidget(c)
            bl.addWidget(v)
            facts.addWidget(box, 1)
        lay.addLayout(facts)
        lay.addSpacing(14)
        foot = QFrame()
        foot.setObjectName('modalFoot')
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(18, 14, 18, 14)
        fl.setSpacing(8)
        play = QPushButton('Aç')
        play.setProperty('primary', True)
        play.clicked.connect(self.open_file.emit)
        show = QPushButton('Klasörde göster')
        show.clicked.connect(self.reveal.emit)
        self.keep = QPushButton('Açık kalsın')
        self.keep.setObjectName('keepBtn')
        self.keep.clicked.connect(self.keep_open)
        self.cd = Countdown()
        self.cd.setParent(self.keep)
        self.cd.move(8, 3)
        self.keep.setMinimumWidth(128)
        self.keep.setStyleSheet('padding-left: 36px;')
        self.kept_label = QLabel('Açık kalacak')
        self.kept_label.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        self.kept_label.hide()
        fl.addWidget(play)
        fl.addWidget(show)
        fl.addStretch(1)
        fl.addWidget(self.keep)
        fl.addWidget(self.kept_label)
        lay.addWidget(foot)
        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._step)

    def present(self, countdown=True):
        self.show()
        self.badge.play()
        if countdown:
            self._tick.start()

    def _step(self):
        if self.kept:
            return
        self.cd.left = max(0.0, self.cd.left - 0.1)
        self.cd.update()
        if self.cd.left <= 0:
            self._tick.stop()
            self.close_window()

    def keep_open(self):
        self.kept = True
        self._tick.stop()
        self.keep.hide()
        self.kept_label.show()

    def close_window(self):
        self._tick.stop()
        self.hide()
        self.closed.emit()
