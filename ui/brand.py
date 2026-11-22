"""E11 · Logo. 2.0.6 (approved draft taslak-2.0.6 sekme 5, option B "Büyük çift ok"): the Stenwick family tile —
dark rounded square (radius 56/256), one bold mint sign, a coral dot top right (as HUD, Vault, Alerts) — with SDM's
double chevron as the sign. `paint_mark` is the one drawing used everywhere: app/tray icon sizes, variants, installer
wizard images, extension icons, the rail logo and the animated hero mark (tile settles, chevrons draw, dot lands)."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ui import motion

SIZES = (16, 24, 32, 48, 64, 128, 256)  # icon px written by tools/make_brand.py
VARIANTS = {  # tile, chevrons, dot, inset outline
    'main': ('#1A201D', '#5FC395', '#E8614D', None),
    'light': ('#FFFFFF', '#1F8A5B', '#E8614D', '#DAE2DF'),
    'mono': ('#1A201D', '#EEF2EF', None, None),
}
# Option B in a 256 box (the draft's SVG): two chevrons, 28 wide, and the dot.
B_CHEVRONS = (((66, 76), (128, 128), (190, 76)), ((66, 140), (128, 192), (190, 140)))
B_STROKE, B_DOT = 28, (204, 52, 20)


def b_chevrons(p, n, color, draw=1.0, stroke=None):
    """The mark's two chevrons on an n px tile; `draw` 0→1 reveals each along its length."""
    k = n / 256
    p.setPen(QPen(QColor(color), (stroke or B_STROKE) * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for a, b, c in B_CHEVRONS:
        a, b, c = (QPointF(x * k, y * k) for x, y in (a, b, c))
        path = QPainterPath(a)
        if draw >= 0.5:
            path.lineTo(b)
            path.lineTo(b + (c - b) * ((draw - 0.5) * 2))
        else:
            path.lineTo(a + (b - a) * (draw * 2))
        if draw > 0:
            p.drawPath(path)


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


def paint_mark(p, n, variant='main', plate=True):
    """n px family tile (radius 56/256), the two mint chevrons, the coral dot. At 24 px and below the strokes and the
    dot grow a little so the tray and the 16 px icon stay readable."""
    bg, chev, dot, outline = VARIANTS[variant]
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(0, 0, n, n)
    if plate:
        p.setPen(QPen(QColor(outline), 1) if outline else Qt.PenStyle.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5) if outline else rect, n * 56 / 256, n * 56 / 256)
    small = n <= 24
    b_chevrons(p, n, chev, stroke=B_STROKE * (1.25 if small else 1))
    if dot:
        x, y, r = B_DOT
        r *= 1.3 if small else 1
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dot))
        p.drawEllipse(QPointF(x * n / 256, y * n / 256), r * n / 256, r * n / 256)


def mark_image(n, variant='main', scale=1):
    img = QImage(n * scale, n * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(scale, scale)
    paint_mark(p, n, variant)
    p.end()
    return img


def _stripe(p, y, w, h, alpha):
    """Board .wl .stripe: right-pointing triangles every h px at 35 % (× alpha); 2.0.6 mint like the mark."""
    c = QColor('#5FC395')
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
    p.save()
    p.translate(w / 2 - 42, h * 0.44 - 42)
    paint_mark(p, 84)
    p.restore()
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
    p.translate(5, 5)
    paint_mark(p, n - 10)
    p.end()
    return img


class HeroMark(QWidget):
    """The first-run mark: the tile settles in (0.6 s), then the chevrons draw (0.85 s) and the dot lands at the end.
    Animations off → shown whole."""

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
        grow = 0.9 + 0.1 * self.lock
        p.translate(s * (1 - grow) / 2, s * (1 - grow) / 2)
        p.scale(grow, grow)
        p.setOpacity(self.lock)
        tile, chev, dot, _ = VARIANTS['main']
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(tile))
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 56 / 256, s * 56 / 256)
        p.setOpacity(1.0)
        b_chevrons(p, s, chev, self.draw)
        land = max(0.0, self.draw * 4 - 3)  # the last quarter of the drawing
        if land > 0:
            x, y, r = B_DOT
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(dot))
            p.drawEllipse(QPointF(x * s / 256, y * s / 256), r * s / 256 * land, r * s / 256 * land)
