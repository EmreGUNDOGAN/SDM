"""E11 · Logo (approved board Logo.dc.html): vizör corners (Stenwick family) + two strip chevrons (SDM mark).
`paint_mark` is the one drawing used everywhere: app/tray icon sizes, variants, installer wizard images,
extension icons and the animated hero mark (corners lock in from 60 px, chevrons draw themselves)."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ui import motion, theme

# Board SZ: icon px → (glyph px, stroke in 24-unit glyph space, corner px, corner border px); radius = n / 5.
SIZES = {16: (13, 3.4, 3, 1.5), 24: (18, 3.2, 5, 2), 32: (22, 3.0, 7, 2), 48: (32, 2.8, 10, 3),
         64: (40, 2.8, 13, 3), 128: (76, 2.6, 26, 5), 256: (152, 2.6, 52, 10)}
VARIANTS = {  # bg, chevrons, corners, inset outline
    'main': ('#0B0E0D', '#6AA8FF', '#5FC395', None),
    'light': ('#FFFFFF', '#1F63D6', '#1F8A5B', '#DAE2DF'),
    'mono': ('#0B0E0D', '#EEF2EF', '#EEF2EF', None),
}


def chevrons(p, rect, color, stroke, draw=1.0):
    """The two chevrons (M6 6 l6 5 6-5 / M6 13 l6 5 6-5) in a 24-unit box mapped onto `rect`;
    `draw` 0→1 reveals each stroke along its length."""
    k = rect.width() / 24
    p.setPen(QPen(QColor(color), stroke * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for y0 in (6, 13):
        a = QPointF(rect.x() + 6 * k, rect.y() + y0 * k)
        b = QPointF(rect.x() + 12 * k, rect.y() + (y0 + 5) * k)
        c = QPointF(rect.x() + 18 * k, rect.y() + y0 * k)
        path = QPainterPath(a)
        if draw >= 0.5:
            path.lineTo(b)
            path.lineTo(b + (c - b) * ((draw - 0.5) * 2))
        else:
            path.lineTo(a + (b - a) * (draw * 2))
        if draw > 0:
            p.drawPath(path)


def corners(p, rect, color, length, width, radius, off=0.0):
    """Four L-shaped vizör corners with rounded outer bends; `off` pushes them outwards (lock-in animation)."""
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    h = width / 2
    r = max(0.0, min(radius, length - h))
    x0, y0, x1, y1 = rect.left() + h, rect.top() + h, rect.right() - h, rect.bottom() - h
    for sx, sy, cx, cy in ((-1, -1, x0, y0), (1, -1, x1, y1 - (y1 - y0)), (-1, 1, x0, y1), (1, 1, x1, y1)):
        cx, cy = cx + sx * off, cy + sy * off
        path = QPainterPath(QPointF(cx - sx * (length - h), cy))
        path.lineTo(cx - sx * r, cy)
        path.quadTo(QPointF(cx, cy), QPointF(cx, cy - sy * r))
        path.lineTo(cx, cy - sy * (length - h))
        p.drawPath(path)


def paint_mark(p, n, variant='main', plate=True):
    """Board .ic: n px rounded tile (radius n/5), corners at the tile edge, glyph centred."""
    g, sw, c, b = SIZES[n] if n in SIZES else (n * 0.6, 2.6, n * 0.2, max(1.5, n / 26))
    bg, chev, corner, outline = VARIANTS[variant]
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(0, 0, n, n)
    if plate:
        p.setPen(QPen(QColor(outline), 1) if outline else Qt.PenStyle.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5) if outline else rect, n / 5, n / 5)
    corners(p, rect, corner, c, b, b * 1.6)
    chevrons(p, QRectF((n - g) / 2, (n - g) / 2, g, g), chev, sw)


def mark_image(n, variant='main', scale=1):
    img = QImage(n * scale, n * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(scale, scale)
    paint_mark(p, n, variant)
    p.end()
    return img


def _stripe(p, y, w, h, alpha):
    """Board .wl .stripe: right-pointing triangles every h px in accent at 35 % (× alpha)."""
    c = QColor('#6AA8FF')
    c.setAlphaF(0.35 * alpha)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    x = 0.0
    while x < w:
        p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + h / 2, y + h / 2), QPointF(x, y + h)]))
        x += h


def wizard_image(scale=1):
    """Inno Setup WizardImageFile: 164×314 (×scale) dark panel, top + bottom strips, mark, word mark."""
    w, h = 164, 314
    img = QImage(w * scale, h * scale, QImage.Format.Format_RGB32)
    img.fill(QColor('#0B0E0D'))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(scale, scale)
    _stripe(p, 30, w, 22, 1.0)
    _stripe(p, h - 22, w, 22, 0.5)
    m = QRectF(w / 2 - 42, h * 0.44 - 42, 84, 84)
    corners(p, m, '#5FC395', 18, 2, 3)
    chevrons(p, m.adjusted(14, 14, -14, -14), '#6AA8FF', 2.8)
    f = QFont('Segoe UI')  # installer art is fixed; the board uses Segoe UI ExtraBold
    f.setPixelSize(14)
    f.setWeight(QFont.Weight.ExtraBold)
    p.setFont(f)
    p.setPen(QColor('#EEF2EF'))
    p.drawText(QRectF(0, h - 22 - 34, w, 18), Qt.AlignmentFlag.AlignCenter, 'Download Manager')
    f.setPixelSize(8)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.5)
    p.setFont(f)
    p.setPen(QColor('#8C9892'))
    p.drawText(QRectF(0, h - 22 - 14, w, 10), Qt.AlignmentFlag.AlignCenter, 'STENWICK')
    p.end()
    return img


def wizard_small(scale=1):
    """Inno Setup WizardSmallImageFile: 55×55 (×scale), 10 px corners, 34 px chevrons."""
    n = 55
    img = QImage(n * scale, n * scale, QImage.Format.Format_RGB32)
    img.fill(QColor('#0B0E0D'))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    corners(p, QRectF(6, 6, n - 12, n - 12), '#5FC395', 10, 2, 3)
    chevrons(p, QRectF((n - 34) / 2, (n - 34) / 2, 34, 34), '#6AA8FF', 2.8)
    p.end()
    return img


class HeroMark(QWidget):
    """Board .mark: 220 px; corners (44 px, 6 px) lock in from 60 px out (0.6 s), chevrons draw (0.7 s, 0.35 s and
    0.5 s delays). Used by the first-run screen."""

    def __init__(self, size=220):
        super().__init__()
        self.setFixedSize(size, size)
        self.lock = self.draw = 1.0

    def play(self):
        self.lock = self.draw = 0.0
        motion.animate(self, 0.0, 1.0, 600, self._l)
        QTimer.singleShot(350, lambda: motion.animate(self, 0.0, 1.0, 850, self._d))

    def _l(self, v):
        self.lock = v
        self.update()

    def _d(self, v):
        self.draw = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        k = s / 220
        p.setOpacity(self.lock)
        corners(p, QRectF(0, 0, s, s), theme.C['mint'], 44 * k, 6 * k, 14 * k, off=60 * k * (1 - self.lock))
        p.setOpacity(1.0)
        chevrons(p, QRectF(s / 2 - 55 * k, s / 2 - 55 * k, 110 * k, 110 * k), theme.C['acc'], 2.6, self.draw)
