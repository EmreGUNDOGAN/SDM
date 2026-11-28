"""E7 · Tamamlandı — A "Teslim fişi" (approved 7 Nov, board Tamam2.dc.html). 540 px frameless window:
file tile whose vizör corners lock in + mint tick badge, "TESLİM EDİLDİ · time", name, clickable folder;
pin (Açık kalsın) + close; a mint stripe with one shine; Boyut / Süre / Ort. hız and a self-drawing speed
sparkline; the Kaspersky card (idle → scanning → clean / threat / unsure, colour + words; 2.0.6: risky types start
it by themselves); "Bir daha gösterme", Klasörde göster, Oynat/Aç. 2.0.6: when it closes by itself, a 2 minute
countdown fills a 3 px line along the bottom edge (it replaced the ring around the close button). Countdown holds
while hovered, pinned or scanning. Never takes focus from the user's work."""
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import motion, theme
from ui.widgets import ElideLabel, PopupFrame, icon_pixmap

SECS = 120  # 2.0.6: the user asked for 2 minutes
SCAN = {  # state: (head, detail)
    'idle': ('Henüz taranmadı', 'Kaspersky, yoksa Windows Defender ile; düğmeye basınca taranır.'),
    'scanning': ('Virüs taranıyor…', 'Pencere tarama bitene dek kapanmaz.'),
    'clean': ('Tehdit bulunmadı', 'Taranan nesnelerde tehdit yok.'),
    'threat': ('Tehdit veya şüpheli nesne bulundu', 'Dosyayı açma. Tarama raporunu incele.'),
    'unsure': ('Sonuç tam doğrulanamadı', 'Dosya temiz olarak işaretlenmedi; tarama raporuna bak.'),
}
TONE = {'clean': 'mint', 'threat': 'coral', 'unsure': 'amber', 'scanning': 'acc'}
TONE_TX = {'mint': 'mint_tx', 'coral': 'coral_tx', 'amber': 'amber', 'acc': 'acc_tx'}


def scan_state(result: str) -> str:
    """Map `antivirus.parse_report` text to a card state; anything unrecognised is never shown as clean."""
    if result.startswith('Taranan nesnelerde tehdit bulunmadı'):
        return 'clean'
    if result.startswith('Tehdit'):
        return 'threat'
    return 'unsure'


class Tile(QWidget):
    """64 px file tile: ext face, 4 mint corners fly in from 8 px (0.45 s), tick badge pops (0.3 s delay) and
    draws (0.5 s delay); while scanning a glowing accent line sweeps the face."""

    def __init__(self, ext):
        super().__init__()
        self.setFixedSize(64, 64)
        self.ext = ext.upper()[:4]
        self.c = self.pop = self.tick = 1.0
        self.sweep = None
        self._sweep = motion.loop(self, 1100, self._sw)

    def play(self):
        self.c = self.pop = self.tick = 0.0
        motion.animate(self, 0.0, 1.0, 450, lambda v: self._set('c', v))
        QTimer.singleShot(300, self, lambda: motion.animate(self, 0.0, 1.0, 320, lambda v: self._set('pop', v),
                                                      easing=QEasingCurve.Type.OutBack))
        QTimer.singleShot(500, self, lambda: motion.animate(self, 0.0, 1.0, 400, lambda v: self._set('tick', v)))

    def _set(self, k, v):
        setattr(self, k, v)
        self.update()

    def set_scanning(self, on):
        if on and theme.animations_enabled():
            self._sweep.start()
        else:
            self._sweep.stop()
            self.sweep = None
        self.update()

    def _sw(self, v):
        self.sweep = 1 - abs(2 * v - 1)  # alternate
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = QRectF(6.5, 6.5, 51, 51)
        p.setPen(QPen(QColor(theme.C['line']), 1))
        p.setBrush(QColor(theme.C['card2']))
        p.drawRoundedRect(face, 10, 10)
        p.setPen(QColor(theme.C['tx2']))
        p.setFont(theme.mono(12, True))
        p.drawText(face, Qt.AlignmentFlag.AlignCenter, self.ext)
        if self.sweep is not None:
            y = 8 + 46 * self.sweep
            glow = QColor(theme.C['acc'])
            glow.setAlphaF(0.35)
            p.setPen(QPen(glow, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(10, y), QPointF(54, y))
            p.setPen(QPen(QColor(theme.C['acc']), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(10, y), QPointF(54, y))
        p.setOpacity(self.c)
        p.setPen(QPen(QColor(theme.C['mint']), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        off, k = 8 * (1 - self.c), 12
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            x = 32 + sx * (31 + off)
            y = 32 + sy * (31 + off)
            p.drawLine(QPointF(x, y), QPointF(x - sx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y - sy * k))
        p.setOpacity(1.0)
        if self.pop > 0:  # badge: 22 px mint disc with a 3 px card ring, bottom-right, overshoot pop
            r = 11 * self.pop
            c = QPointF(55, 55)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.C['card']))
            p.drawEllipse(c, r + 3, r + 3)
            p.setBrush(QColor(theme.C['mint']))
            p.drawEllipse(c, r, r)
            if self.tick > 0:
                pts = [QPointF(50.5, 55.5), QPointF(53.5, 58.5), QPointF(59.5, 52)]
                d1, d2 = 4.2, 8.8
                left = (d1 + d2) * self.tick
                path = QPainterPath(pts[0])
                if left <= d1:
                    path.lineTo(pts[0] + (pts[1] - pts[0]) * (left / d1))
                else:
                    path.lineTo(pts[1])
                    path.lineTo(pts[1] + (pts[2] - pts[1]) * ((left - d1) / d2))
                p.setPen(QPen(QColor('#06150E'), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                              Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)


class Stripe(QWidget):
    """3 px mint line; one white shine crosses it after 0.35 s."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)
        self.x = None

    def play(self):
        QTimer.singleShot(350, self, lambda: motion.animate(self, -0.3, 1.2, 1100, self._x, lambda: self._x(None)))

    def _x(self, v):
        self.x = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.C['mint']))
        if self.x is not None:
            w = self.width() * 0.3
            x0 = self.width() * self.x
            g = QLinearGradient(x0, 0, x0 + w, 0)
            clear, white = QColor(255, 255, 255, 0), QColor(255, 255, 255, 140)
            g.setColorAt(0, clear)
            g.setColorAt(0.5, white)
            g.setColorAt(1, clear)
            p.fillRect(QRectF(x0, 0, w, 3), g)


class Spark(QWidget):
    """Board .spark: 126×26 speed curve; the line draws itself (0.9 s, 0.3 s delay), then the area fades in."""

    def __init__(self, values):
        super().__init__()
        self.setFixedSize(126, 26)
        self.values = values if len(values) > 1 else [0, 0]
        self.draw = self.area = 1.0

    def play(self):
        self.draw = self.area = 0.0
        QTimer.singleShot(300, self, lambda: motion.animate(self, 0.0, 1.0, 900, self._d))
        QTimer.singleShot(900, self, lambda: motion.animate(self, 0.0, 1.0, 400, self._a))

    def _d(self, v):
        self.draw = v
        self.update()

    def _a(self, v):
        self.area = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = max(self.values) or 1
        n = len(self.values) - 1
        pts = [QPointF(126 * i / n, 24 - 20 * v / top) for i, v in enumerate(self.values)]
        acc = QColor(theme.C['acc'])
        if self.area > 0:
            area = QPainterPath(QPointF(0, 26))
            for q in pts:
                area.lineTo(q)
            area.lineTo(126, 26)
            fill = QColor(acc)
            fill.setAlphaF(0.14 * self.area)
            p.fillPath(area, fill)
        p.setClipRect(QRectF(0, 0, 126 * self.draw, 26))
        line = QPainterPath(pts[0])
        for q in pts[1:]:
            line.lineTo(q)
        p.setPen(QPen(acc, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(line)


class Indet(QWidget):
    """2 px indeterminate bar along the scan card's bottom edge."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(2)
        self.v = 0.0
        self._a = motion.loop(self, 1100, self._step)

    def run(self, on):
        self.setVisible(on)
        if on and theme.animations_enabled():
            self._a.start()
        else:
            self._a.stop()

    def _step(self, v):
        self.v = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        w = self.width() * 0.35
        p.fillRect(QRectF(-w + (self.width() + w) * self.v, 0, w, 2), QColor(theme.C['acc']))


class DoneWindow(PopupFrame):
    moved = Signal(int, int)  # 2.0.4: dragged by the user; the caller remembers the spot
    open_file = Signal()
    reveal = Signal()
    open_extracted = Signal()
    scan_requested = Signal()
    report = Signal()
    hide_next_changed = Signal(bool)
    closed = Signal()

    def __init__(self, info: dict):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(540)
        self.pinned = self.hovered = False
        self.scan = 'idle'
        self.auto = True      # closes by itself after SECS; present(auto_close=False) when the user turned it off
        self.left = float(SECS)
        self._grab = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        # header
        hd = QHBoxLayout()
        hd.setContentsMargins(16, 16, 12, 14)
        hd.setSpacing(14)
        self.tile = Tile(info.get('ext', 'FILE'))
        hd.addWidget(self.tile)
        meta = QVBoxLayout()
        meta.setSpacing(3)
        cap = QHBoxLayout()
        cap.setSpacing(8)
        c1 = QLabel('TESLİM EDİLDİ')
        c1.setProperty('role', 'lbl')
        c1.setStyleSheet(f"color: {theme.C['mint_tx']};")
        when = QLabel(info.get('at', ''))
        when.setFont(theme.mono(11, True))
        when.setStyleSheet(f"color: {theme.C['tx3']};")
        cap.addWidget(c1)
        cap.addWidget(when)
        cap.addStretch(1)
        self.name = ElideLabel(info['name'])
        self.name.setStyleSheet('font-size: 15px; font-weight: 700;')
        self.name.setToolTip(info['name'])
        self.path = QPushButton(info['folder'])
        self.path.setObjectName('pathLink')
        self.path.setIcon(QIcon(icon_pixmap('folder', theme.C['tx3'], 13)))
        self.path.setFont(theme.mono(11.5))
        self.path.setToolTip('Klasörde göster')
        self.path.setCursor(Qt.CursorShape.PointingHandCursor)
        self.path.clicked.connect(self.reveal.emit)
        meta.addLayout(cap)
        meta.addWidget(self.name)
        meta.addWidget(self.path, 0, Qt.AlignmentFlag.AlignLeft)
        hd.addLayout(meta, 1)
        from ui.main_window import icon_button
        self.pin = icon_button('pin', 'Açık kalsın', 30, 15)
        self.pin.setCheckable(True)
        self.pin.toggled.connect(self._pin)
        self.close_btn = icon_button('remove', 'Kapat', 30, 14)
        self.close_btn.clicked.connect(self.close_window)
        tools = QHBoxLayout()
        tools.setSpacing(2)
        tools.addWidget(self.pin)
        tools.addWidget(self.close_btn)
        hd.addLayout(tools)
        hd.setAlignment(tools, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(hd)
        self.hold_hint = QLabel(self)
        self.hold_hint.setObjectName('holdHint')
        self.hold_hint.hide()
        self.stripe = Stripe()
        lay.addWidget(self.stripe)
        # facts
        facts = QFrame()
        facts.setObjectName('factsRow')
        fl = QHBoxLayout(facts)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        self.fact_cells = []
        for i, (k, v) in enumerate((('Boyut', info['size']), ('Süre', info['time']), ('Ort. hız', info['speed']))):
            cell = QFrame()
            cell.setObjectName('factCell' if i else 'factFirst')
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(16, 10, 16, 10)
            cl.setSpacing(3)
            a = QLabel(k.upper())
            a.setProperty('role', 'lbl')
            b = QLabel(v)
            b.setFont(theme.mono(14, True))
            cl.addWidget(a)
            cl.addWidget(b)
            fl.addWidget(cell, 1)
            self.fact_cells.append(cell)
        sp = QFrame()
        sp.setObjectName('factCell')
        sp.setFixedWidth(150)
        sl = QVBoxLayout(sp)
        sl.setContentsMargins(12, 8, 12, 6)
        sl.setSpacing(2)
        peak = QLabel(f"TEPE {info.get('peak', '')}")
        peak.setProperty('role', 'lbl')
        self.spark = Spark(info.get('history', []))
        sp.setToolTip(f"Hız eğrisi · tepe {info.get('peak', '')} MB/sn")
        sl.addWidget(peak)
        sl.addWidget(self.spark)
        fl.addWidget(sp)
        self.fact_cells.append(sp)
        lay.addWidget(facts)
        # scan card
        self.card = QFrame()
        self.card.setObjectName('scanCard2')
        self.card.setAccessibleName('Virüs taraması')
        kl = QHBoxLayout(self.card)
        kl.setContentsMargins(12, 10, 10, 10)
        kl.setSpacing(12)
        self.shield = QLabel()
        self.shield.setObjectName('shieldBox')
        self.shield.setFixedSize(34, 34)
        self.shield.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kl.addWidget(self.shield)
        st = QVBoxLayout()
        st.setSpacing(2)
        self.scan_head = QLabel()
        self.scan_head.setStyleSheet('font-size: 13px; font-weight: 600;')
        self.scan_detail = QLabel()
        self.scan_detail.setWordWrap(True)
        self.scan_detail.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        st.addWidget(self.scan_head)
        st.addWidget(self.scan_detail)
        kl.addLayout(st, 1)
        self.scan_btn = QPushButton('Virüs tara')
        self.scan_btn.clicked.connect(self.start_scan)
        self.report_btn = QPushButton('Raporu aç')
        self.report_btn.setObjectName('dangerBtn')
        self.report_btn.clicked.connect(self.report.emit)
        kl.addWidget(self.scan_btn)
        kl.addWidget(self.report_btn)
        self.indet = Indet(self.card)
        wrap = QVBoxLayout()
        wrap.setContentsMargins(16, 12, 16, 0)
        wrap.addWidget(self.card)
        if info.get('archive_note'):
            note = QLabel(info['archive_note'])
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.C['amber']}; font-size: 12px; font-weight: 600; "
                               f"padding: 7px 11px; margin-top: 8px; border-radius: 9px; "
                               f"background: {theme.faded(theme.C['amber'], 0.12)}; "
                               f"border: 1px solid {theme.faded(theme.C['amber'], 0.35)};")
            wrap.addWidget(note)
        lay.addLayout(wrap)
        # footer
        ft = QHBoxLayout()
        ft.setContentsMargins(16, 12, 16, 14)
        ft.setSpacing(8)
        self.hide_next = QCheckBox('Bir daha gösterme')
        self.hide_next.setObjectName('smallCheck')
        self.hide_next.toggled.connect(self.hide_next_changed.emit)
        show = QPushButton('Klasörde göster')
        show.clicked.connect(self.reveal.emit)
        self.extracted_btn = None
        if info.get('extracted_dir'):
            self.extracted_btn = QPushButton('Çıkarılan klasörü aç')
            self.extracted_btn.setObjectName('smallBtn')
            self.extracted_btn.clicked.connect(self.open_extracted.emit)
        media = info.get('media', False)
        self.play_btn = QPushButton('Oynat' if media else 'Aç')
        self.play_btn.setProperty('primary', True)
        self.play_btn.setIcon(QIcon(icon_pixmap('play' if media else 'file', theme.C['on_acc'], 13)))
        self.play_btn.clicked.connect(self.open_file.emit)
        ft.addWidget(self.hide_next)
        ft.addStretch(1)
        if self.extracted_btn is not None:
            ft.addWidget(self.extracted_btn)
        ft.addWidget(show)
        ft.addWidget(self.play_btn)
        lay.addLayout(ft)
        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._step)
        self.set_scan('idle')

    # ---- countdown ----
    def held(self):
        return not self.auto or self.pinned or self.hovered or self.scan == 'scanning'

    def _refresh_hold(self):
        h = self.held()
        self.close_btn.setToolTip('Kapat' if h else f'Kapat · {int(self.left + 0.99)} sn sonra kendiliğinden')
        self._update_bar()
        if h and self.isVisible() and self.auto:
            self.hold_hint.setText('Açık kalacak' if self.pinned else
                                   'Tarama bitene dek açık' if self.scan == 'scanning' else 'Duraklatıldı')
            self.hold_hint.adjustSize()
            self.hold_hint.move(self.width() - 84 - self.hold_hint.width(), 21)
            self.hold_hint.show()
            self.hold_hint.raise_()
        else:
            self.hold_hint.hide()

    def _step(self):
        if self.held():
            return
        self.left = max(0.0, self.left - 0.1)
        self._update_bar()
        if self.left <= 0:
            self.close_window()

    def _update_bar(self):
        self.update(0, self.height() - 6, self.width(), 6)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.auto:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        inner = QPainterPath()
        inner.addRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 14, 14)
        p.setClipPath(inner)  # the line follows the rounded bottom corners
        acc = QColor(theme.C['acc'])
        acc.setAlphaF(0.35 if self.held() else 1.0)
        width = (self.width() - 4) * (1 - self.left / SECS)
        p.fillRect(QRectF(2, self.height() - 5, width, 3), acc)

    def _pin(self, on):
        self.pinned = on
        self.pin.setToolTip('Açık kalsın (açık) — tıkla: otomatik kapansın' if on else 'Açık kalsın')
        self._refresh_hold()

    def enterEvent(self, e):
        self.hovered = True
        self._refresh_hold()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hovered = False
        self._refresh_hold()
        super().leaveEvent(e)

    # ---- scan ----
    def start_scan(self):
        """The user's click, or 2.0.6 auto scan right after present() for risky types."""
        self.set_scan('scanning')
        self.scan_requested.emit()

    def set_scan(self, state, detail=None):
        self.scan = state
        head, text = SCAN[state]
        self.scan_head.setText(head)
        self.scan_detail.setText(detail or text)
        tone = TONE.get(state, '')
        self.card.setProperty('tone', tone)
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)
        color = theme.C[TONE_TX[tone]] if tone else theme.C['tx2']
        self.shield.setPixmap(icon_pixmap({'clean': 'shield_ok', 'threat': 'shield_bad'}.get(state, 'shield'),
                                          color, 17))
        self.scan_btn.setVisible(state not in ('scanning', 'threat'))
        self.scan_btn.setText('Virüs tara' if state == 'idle' else 'Yeniden tara')
        self.report_btn.setVisible(state == 'threat')
        self.tile.set_scanning(state == 'scanning')
        self.indet.run(state == 'scanning')
        if state not in ('idle', 'scanning'):
            self.left = max(self.left, 6.0)  # time to read the verdict
            motion.rise_in([self.scan_head])
        self._refresh_hold()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.indet.setGeometry(0, self.card.height() - 2, self.card.width(), 2)

    # ---- show / hide ----
    def present(self, countdown=True, auto_close=True):
        self.auto = auto_close
        self.pin.setVisible(auto_close)   # "Açık kalsın" means nothing when it never closes by itself
        self._refresh_hold()
        self.show()
        self.tile.play()
        self.stripe.play()
        self.spark.play()
        motion.rise_in(self.fact_cells)
        self.indet.setGeometry(0, self.card.height() - 2, self.card.width(), 2)
        if countdown:
            self._tick.start()

    # ---- drag (2.0.4): grab any empty spot; buttons keep their own clicks ----
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._grab = e.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self.move(e.globalPosition().toPoint() - self._grab)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._grab is not None:
            self._grab = None
            self.moved.emit(self.x(), self.y())
        super().mouseReleaseEvent(e)

    def close_window(self):
        self._tick.stop()
        self.hide()
        self.closed.emit()
