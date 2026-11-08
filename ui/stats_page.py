"""E3 · İstatistik (approved board Istatistik.dc.html), ported 1:1: own header (title, range segment, CSV, theme),
12-column grid: 4 KPI (span 3), daily line chart (span 8), types donut (span 4), hour×day heat map (span 7),
top sites (span 5), records (span 12). Data comes in as plain values; `board_demo()` reproduces the board's numbers."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from ui import motion, theme
from ui.widgets import icon_pixmap

RANGES = [('d7', 'Son 7 gün'), ('d30', 'Son 30 gün'), ('y1', 'Son 12 ay')]
DAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']


def _seeded(n):
    x = [n * 9301 + 49297]

    def r():
        x[0] = (x[0] * 9301 + 49297) % 233280
        return x[0] / 233280
    return r


def board_demo(rng='d30'):
    """The board's own sample numbers (same seeded generator), so screenshots compare 1:1."""
    length, seed = {'d7': (7, 1), 'd30': (30, 2), 'y1': (52, 3)}[rng]
    r = _seeded(seed)
    mult = 7 if rng == 'y1' else 1
    data = [max(0.4, 6 + math.sin(i / 3.2) * 3.5 + r() * 5 + (4 if i % 7 == 5 else 0)) * mult for i in range(length)]
    r = _seeded(7)
    heat = []
    for di in range(7):
        row = []
        for h in range(24):
            base = (0.75 if 19 <= h <= 23 else 0.4 if 9 <= h <= 18 else 0.08) + (0.15 if di >= 5 else 0)
            row.append(min(1.0, base * (0.5 + r())))
        heat.append(row)
    k = 0.25 if rng == 'd7' else 11 if rng == 'y1' else 1
    files = f'{round(1363 * k):,}'.replace(',', '.')
    return dict(series=data, unit='hafta' if rng == 'y1' else 'gün', heat=heat,
                kpis=[('Toplam veri', f'{sum(data):.0f}', 'GB', '+18%', True), ('Dosya', files, '', '+6%', True),
                      ('Ortalama hız', '6,8', 'MB/sn', '+0,9', True), ('Başarı oranı', '%96,4', '', '−0,8', False)],
                types=[('Müzik', 1082, 'mint'), ('Video', 214, 'acc'), ('Dosya', 67, 'amber')],
                sites=[(n, round(gb * k)) for n, gb in (('youtube.com', 286), ('music.youtube.com', 137),
                                                         ('releases.ubuntu.com', 64), ('vimeo.com', 52),
                                                         ('Diğer 18 site', 82))],
                records=[('file', 'En büyük dosya', 'ubuntu-24.04-desktop.iso', '5,80 GB'),
                         ('bolt', 'En yüksek hız', '24,1 MB/sn', '· 3 Kasım'),
                         ('note', 'En uzun albüm', 'Lo-fi Beats', '24 parça')])


def tile(span_label=None):
    f = QFrame()
    f.setProperty('role', 'tile')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(0)
    return f, lay


def lbl(text):
    w = QLabel(text.upper())
    w.setProperty('role', 'lbl')
    return w


class LineChart(QWidget):
    """Board .chart: 220 px, three grid lines, accent area 18%, 2.2 px line that draws itself in 1.1 s;
    hover shows a vertical guide and a dark value pill."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(220)
        self.setMouseTracking(True)
        self.data, self.unit = [], 'gün'
        self.drawn = 1.0
        self.hover = -1

    def set_data(self, data, unit):
        self.data, self.unit = list(data), unit
        self.drawn = 0.0
        motion.animate(self, 0.0, 1.0, 1100, self._set)

    def _set(self, v):
        self.drawn = v
        self.update()

    def _points(self):
        n = len(self.data)
        top = (max(self.data) * 1.1 if self.data else 0) or 1
        return [QPointF(i / max(1, n - 1) * self.width(), self.height() - v / top * self.height())
                for i, v in enumerate(self.data)]

    def mouseMoveEvent(self, e):
        n = len(self.data)
        i = min(n - 1, int(e.position().x() / max(1, self.width()) * n)) if n else -1
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def paintEvent(self, _):
        if not self.data:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.C['line']), 1))
        for f in (0.25, 0.5, 0.75):
            p.drawLine(QPointF(0, self.height() * f), QPointF(self.width(), self.height() * f))
        pts = self._points()
        line = QPainterPath(pts[0])
        for q in pts[1:]:
            line.lineTo(q)
        area = QPainterPath(line)
        area.lineTo(self.width(), self.height())
        area.lineTo(0, self.height())
        area.closeSubpath()
        fill = QColor(theme.C['acc'])
        fill.setAlphaF(0.18)
        p.fillPath(area, fill)
        p.save()
        p.setClipRect(QRectF(0, 0, self.width() * self.drawn, self.height() + 4))  # draw-in from the left
        p.setPen(QPen(QColor(theme.C['acc']), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(line)
        p.restore()
        if 0 <= self.hover < len(pts):
            x = (self.hover + 0.5) / len(pts) * self.width()
            p.setPen(QPen(QColor(theme.C['tx3']), 1))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            n = len(self.data)
            when = 'Bugün' if self.hover == n - 1 else f'{n - 1 - self.hover} {self.unit} önce'
            tip = f'{when} · {self.data[self.hover]:.1f} GB'
            p.setFont(theme.mono(11, True))
            w = p.fontMetrics().horizontalAdvance(tip) + 14
            box = QRectF(min(max(0, x - w / 2), self.width() - w), -30, w, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.C['tx']))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor(theme.C['bg']))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, tip)


class Donut(QWidget):
    """Board .donut: 150 px, r 56, stroke 18, 3 px gaps; hovering a slice thickens it (22) and dims others."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(150, 150)
        self.setMouseTracking(True)
        self.parts = []
        self.hover = -1
        self.total_text = ''

    def set_parts(self, parts):
        self.parts = list(parts)
        self.total_text = f'{sum(n for _, n, _ in parts):,}'.replace(',', '.')
        self.update()

    def mouseMoveEvent(self, e):
        c = QPointF(75, 75)
        d = e.position() - c
        dist = math.hypot(d.x(), d.y())
        hit = -1
        if 45 <= dist <= 67 and self.parts:
            ang = (math.degrees(math.atan2(d.x(), -d.y())) + 360) % 360  # clockwise from 12 o'clock
            tot = sum(n for _, n, _ in self.parts)
            acc = 0.0
            for i, (_, n, _) in enumerate(self.parts):
                acc += n / tot * 360
                if ang <= acc:
                    hit = i
                    break
        if hit != self.hover:
            self.hover = hit
            self.setToolTip(f'{self.parts[hit][0]}: {self.parts[hit][1]}' if hit >= 0 else '')
            self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def paintEvent(self, _):
        if not self.parts:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tot = sum(n for _, n, _ in self.parts)
        circ = 2 * math.pi * 56
        start = 90.0
        for i, (_, n, key) in enumerate(self.parts):
            span = n / tot * 360
            gap = 3 / circ * 360
            c = QColor(theme.C[key])
            if self.hover >= 0 and i != self.hover:
                c.setAlphaF(0.45)
            width = 22 if i == self.hover else 18
            p.setPen(QPen(c, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(QRectF(19, 19, 112, 112), int(start * 16), int(-max(0.0, span - gap) * 16))
            start -= span
        p.setPen(QColor(theme.C['tx']))
        p.setFont(theme.mono(22, True))
        p.drawText(QRectF(0, 52, 150, 30), Qt.AlignmentFlag.AlignCenter, self.total_text)
        f = theme.base_font()
        f.setPixelSize(9)
        f.setBold(True)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 1.5)
        p.setFont(f)
        p.setPen(QColor(theme.C['tx3']))
        p.drawText(QRectF(0, 82, 150, 14), Qt.AlignmentFlag.AlignCenter, 'DOSYA')


class HeatMap(QWidget):
    """Board .heat: 30 px day column + 24 square cells (gap 3, radius 3), accent with opacity 0.08 + v·0.92;
    hours labelled every 3; hovered cell grows 1.35× and shows its value."""

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.rows = []
        self.hover = (-1, -1)

    def set_rows(self, rows):
        self.rows = rows
        self.updateGeometry()
        self.update()

    def _cell(self):
        return (self.width() - 30 - 3 * 24) / 24

    def heightForWidth(self, w):
        return int(16 + 7 * ((w - 30 - 72) / 24 + 3))

    def hasHeightForWidth(self):
        return True

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(600, self.heightForWidth(600))

    def mouseMoveEvent(self, e):
        s = self._cell()
        x, y = e.position().x() - 33, e.position().y() - 16
        h, d = int(x // (s + 3)), int(y // (s + 3))
        hit = (d, h) if 0 <= h < 24 and 0 <= d < 7 and x >= 0 and y >= 0 else (-1, -1)
        if hit != self.hover:
            self.hover = hit
            self.update()

    def leaveEvent(self, _):
        self.hover = (-1, -1)
        self.update()

    def paintEvent(self, _):
        if not self.rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self._cell()
        f = theme.base_font()
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(QColor(theme.C['tx3']))
        for h in range(0, 24, 3):
            p.drawText(QRectF(33 + h * (s + 3), 0, s, 12), Qt.AlignmentFlag.AlignCenter, f'{h:02d}')
        acc = QColor(theme.C['acc'])
        hovered = None
        for d, row in enumerate(self.rows):
            y = 16 + d * (s + 3)
            p.setPen(QColor(theme.C['tx3']))
            p.setFont(f)
            p.drawText(QRectF(0, y, 30, s), Qt.AlignmentFlag.AlignVCenter, DAYS[d])
            for h, v in enumerate(row):
                r = QRectF(33 + h * (s + 3), y, s, s)
                if (d, h) == self.hover:
                    hovered = (r, v, d, h)
                    continue
                c = QColor(acc)
                c.setAlphaF(0.08 + v * 0.92)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawRoundedRect(r, 3, 3)
        if hovered:
            r, v, d, h = hovered
            big = QRectF(r.center().x() - r.width() * 0.675, r.center().y() - r.height() * 0.675,
                         r.width() * 1.35, r.height() * 1.35)
            c = QColor(acc)
            c.setAlphaF(0.08 + v * 0.92)
            p.setPen(QPen(QColor(theme.C['card']), 2))
            p.setBrush(c)
            p.drawRoundedRect(big, 3, 3)
            tip = f'{DAYS[d]} {h:02d}:00 · {v * 3.2:.1f} GB'
            p.setFont(theme.mono(10, True))
            w = p.fontMetrics().horizontalAdvance(tip) + 12
            box = QRectF(min(max(0, big.center().x() - w / 2), self.width() - w), big.top() - 24, w, 19)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.C['tx']))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor(theme.C['bg']))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, tip)


class GrowBar(QWidget):
    """Board .site .bar: 5 px pill that grows to its width in 0.8 s."""

    def __init__(self, frac):
        super().__init__()
        self.setFixedHeight(5)
        self.frac = frac
        self.shown = 0.0
        motion.animate(self, 0.0, frac, 800, self._set)

    def _set(self, v):
        self.shown = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.C['track']))
        p.drawRoundedRect(QRectF(self.rect()), 2.5, 2.5)
        p.setBrush(QColor(theme.C['acc']))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self.shown, self.height()), 2.5, 2.5)


class StatsPage(QWidget):
    range_changed = Signal(str)
    export_csv = Signal()
    toggle_theme = Signal()

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        body = QWidget()
        g = QGridLayout(body)
        g.setContentsMargins(16, 12, 16, 16)
        g.setSpacing(12)
        for c in range(12):
            g.setColumnStretch(c, 1)
        self.kpi_widgets = []
        for i in range(4):
            f, l = tile()
            cap, val, delta = lbl(''), QLabel(), QLabel()
            delta.setObjectName('ks')
            l.addWidget(cap)
            l.addSpacing(6)
            l.addWidget(val)
            l.addSpacing(4)
            l.addWidget(delta)
            self.kpi_widgets.append((cap, val, delta))
            g.addWidget(f, 0, i * 3, 1, 3)
        f, l = tile()
        head = QHBoxLayout()
        head.addWidget(lbl('İndirilen veri · günlük'))
        head.addStretch(1)
        self.sum_label = QLabel()
        self.sum_label.setFont(theme.mono(12))
        self.sum_label.setStyleSheet(f"color: {theme.C['tx3']};")
        head.addWidget(self.sum_label)
        l.addLayout(head)
        l.addSpacing(12)
        self.chart = LineChart()
        l.addWidget(self.chart)
        l.addSpacing(6)
        ax = QHBoxLayout()
        self.ax = [QLabel(), QLabel(), QLabel('Bugün')]
        for i, a in enumerate(self.ax):
            a.setObjectName('axis')
            ax.addWidget(a)
            if i < 2:
                ax.addStretch(1)
        l.addLayout(ax)
        g.addWidget(f, 1, 0, 1, 8)
        f, l = tile()
        l.addWidget(lbl('Türler'))
        l.addSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.donut = Donut()
        row.addWidget(self.donut)
        self.legend = QVBoxLayout()
        self.legend.setSpacing(8)
        row.addLayout(self.legend, 1)
        l.addLayout(row)
        l.addStretch(1)
        g.addWidget(f, 1, 8, 1, 4)
        f, l = tile()
        head = QHBoxLayout()
        head.addWidget(lbl('Ne zaman indiriyorsun · saat × gün'))
        head.addStretch(1)
        hint = QLabel('koyu = daha çok')
        hint.setObjectName('ks')
        head.addWidget(hint)
        l.addLayout(head)
        l.addSpacing(12)
        self.heat = HeatMap()
        l.addWidget(self.heat)
        g.addWidget(f, 2, 0, 1, 7)
        f, l = tile()
        l.addWidget(lbl('En çok indirilen siteler'))
        l.addSpacing(8)
        self.sites = QVBoxLayout()
        self.sites.setSpacing(0)
        l.addLayout(self.sites)
        l.addStretch(1)
        g.addWidget(f, 2, 7, 1, 5)
        f, l = tile()
        l.addWidget(lbl('Rekorlar'))
        l.addSpacing(6)
        self.records = QHBoxLayout()
        self.records.setSpacing(24)
        l.addLayout(self.records)
        g.addWidget(f, 3, 0, 1, 12)
        g.setRowStretch(4, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def _header(self):
        from ui.settings_page import segmented
        top = QFrame()
        top.setObjectName('top')
        lay = QHBoxLayout(top)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        title = QLabel('İstatistik')
        title.setObjectName('h1')
        lay.addWidget(title)
        lay.addStretch(1)
        seg, self.range_buttons = segmented(RANGES, self.range_changed.emit)
        self.range_buttons['d30'].setChecked(True)
        lay.addWidget(seg)
        csv = QPushButton('CSV olarak dışa aktar')
        csv.clicked.connect(self.export_csv.emit)
        lay.addWidget(csv)
        from ui.main_window import icon_button
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        top.setFixedHeight(62)
        return top

    @staticmethod
    def _value(number, unit=''):
        u = (f"<span style='font-family:\"Segoe UI\"; font-size:11px; font-weight:600; color:{theme.C['tx3']}'>"
             f"&nbsp;{unit}</span>") if unit else ''
        return (f"<span style='font-family:\"{theme.MONO}\"; font-size:24px; font-weight:700; color:{theme.C['tx']}'>"
                f"{number}</span>{u}")

    def show_data(self, d):
        for (cap, val, delta), (label, v, unit, change, up) in zip(self.kpi_widgets, d['kpis']):
            cap.setText(label.upper())
            val.setText(self._value(v, unit))
            col = theme.C['mint_tx' if up else 'coral_tx']
            delta.setText(f"<b style='color:{col}'>{change}</b> önceki döneme göre")
        n = len(d['series'])
        self.sum_label.setText(f"toplam {sum(d['series']):.1f} GB")
        self.chart.set_data(d['series'], d['unit'])
        self.ax[0].setText(f"{n - 1} {d['unit']} önce")
        self.ax[1].setText(f"{round((n - 1) / 2)} {d['unit']} önce")
        self.donut.set_parts(d['types'])
        self._clear(self.legend)
        self.legend.addStretch(1)  # board .lg: compact rows (gap 8) centred beside the donut
        for name, count, key in d['types']:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {theme.C[key]}; border-radius: 3px;")
            t = QLabel(name)
            t.setStyleSheet('font-size: 12.5px;')
            v = QLabel(f'{count:,}'.replace(',', '.'))
            v.setFont(theme.mono(13, True))
            row.addWidget(dot)
            row.addWidget(t, 1)
            row.addWidget(v)
            box = QWidget()
            row.setContentsMargins(0, 0, 0, 0)
            box.setLayout(row)
            self.legend.addWidget(box)
        self.legend.addStretch(1)
        self.heat.set_rows(d['heat'])
        self._clear(self.sites)
        top = max((gb for _, gb in d['sites']), default=0) or 1  # no downloads yet: empty list
        for name, gb in d['sites']:
            box = QFrame()
            box.setObjectName('siteRow')
            bl = QGridLayout(box)
            bl.setContentsMargins(6, 7, 6, 7)
            bl.setHorizontalSpacing(10)
            bl.setVerticalSpacing(4)
            t = QLabel(name)
            t.setStyleSheet('font-size: 13px;')
            v = QLabel(f'{gb} GB')
            v.setFont(theme.mono(12))
            v.setStyleSheet(f"color: {theme.C['tx3']};")
            bl.addWidget(t, 0, 0)
            bl.addWidget(v, 0, 1, Qt.AlignmentFlag.AlignRight)
            bl.addWidget(GrowBar(gb / top), 1, 0, 1, 2)
            self.sites.addWidget(box)
        self._clear(self.records)
        for icon, caption, main, extra in d['records']:
            box = QFrame()
            box.setObjectName('rec')
            rl = QHBoxLayout(box)
            rl.setContentsMargins(0, 8, 0, 8)
            rl.setSpacing(12)
            k = QLabel()
            k.setObjectName('kind')
            k.setFixedSize(32, 32)
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            k.setPixmap(icon_pixmap(icon, theme.C['tx2'], 16))
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(lbl(caption))
            m = QLabel(f"<b>{main}</b> <span style='font-family:\"{theme.MONO}\"; color:{theme.C['tx3']}'>{extra}</span>")
            col.addWidget(m)
            rl.addWidget(k)
            rl.addLayout(col, 1)
            box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.records.addWidget(box, 1)

    @staticmethod
    def _clear(lay):
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
