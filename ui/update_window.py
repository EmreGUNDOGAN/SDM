"""E9 · Güncelleme (approved board Guncelleme.dc.html): 560 px card — old → new version with "kararlı" chip,
three steps İndir → Doğrula → Kur (mint line grows, current step glows), status + percent, bar, SHA-256 line,
running-downloads warning, release notes, Tüm notlar / Sonra / main action.
Phases: 0 hazır · 1 indiriliyor · 2 doğrulanıyor · 3 doğrulandı (kuruluma hazır)."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import motion, theme
from ui.widgets import ChevronBar, icon_pixmap

STEPS = ('İndir', 'Doğrula', 'Kur')
STATUS = ('Yükleme {size} · SHA-256 ile doğrulanacak', 'İndiriliyor…', 'SHA-256 karşılaştırılıyor…',
          'Doğrulandı · kuruluma hazır')
ACTION = ('İndir ve doğrula', 'Bekleniyor…', 'Bekleniyor…', 'Yeniden başlat ve kur')


class Steps(QWidget):
    """Board .steps: three 28 px circles on a track; done = mint fill + tick, current = accent ring + 5 px glow."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(54)
        self.cur, self.done_all, self.line = -1, False, 0.0

    def set_step(self, cur, done_all):
        start, end = self.line, (0.0 if cur <= 0 else 0.5 if cur == 1 else 1.0)
        self.cur, self.done_all = cur, done_all
        motion.animate(self, start, end, 500, self._line)
        self.update()

    def _line(self, v):
        self.line = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        xs = [w * (i + 0.5) / 3 for i in range(3)]
        y = 14
        p.setPen(QPen(QColor(theme.C['track']), 2))
        p.drawLine(QPointF(xs[0], y), QPointF(xs[2], y))
        p.setPen(QPen(QColor(theme.C['mint']), 2))
        p.drawLine(QPointF(xs[0], y), QPointF(xs[0] + (xs[2] - xs[0]) * self.line, y))
        for i, x in enumerate(xs):
            ok = i < self.cur or (self.done_all and i < 2)
            on = i == self.cur and not ok
            c = QRectF(x - 14, y - 14, 28, 28)
            if on:
                glow = QColor(theme.C['acc'])
                glow.setAlphaF(0.16)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(c.adjusted(-5, -5, 5, 5))
            p.setBrush(QColor(theme.C['mint'] if ok else theme.C['card']))
            p.setPen(QPen(QColor(theme.C['mint'] if ok else theme.C['acc'] if on else theme.C['track']), 2))
            p.drawEllipse(c.adjusted(1, 1, -1, -1))
            if ok:
                p.drawPixmap(int(x - 7), int(y - 7), icon_pixmap('check', '#ffffff', 14))
            else:
                p.setPen(QColor(theme.C['acc_tx'] if on else theme.C['tx3']))
                p.setFont(theme.mono(11, True))
                p.drawText(c, Qt.AlignmentFlag.AlignCenter, str(i + 1))
            p.setPen(QColor(theme.C['tx'] if on else theme.C['tx2'] if ok else theme.C['tx3']))
            f = theme.base_font()
            f.setPixelSize(12)
            f.setWeight(f.Weight.DemiBold)
            p.setFont(f)
            p.drawText(QRectF(x - 60, y + 18, 120, 18), Qt.AlignmentFlag.AlignCenter, STEPS[i])


class UpdateWindow(QFrame):
    start = Signal()
    later = Signal()
    install = Signal()
    notes = Signal()
    toggle_theme = Signal()

    def __init__(self, old, new, size_text, notes):
        super().__init__()
        self.setObjectName('doneWin')
        self.setFixedWidth(560)
        self.size_text = size_text
        self.phase = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(20, 18, 20, 0)
        col = QVBoxLayout()
        col.setSpacing(0)
        cap = QLabel('GÜNCELLEME HAZIR')
        cap.setProperty('role', 'lbl')
        title = QLabel('Stenwick Download Manager')
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        ver = QHBoxLayout()
        ver.setSpacing(10)
        o = QLabel(old)
        o.setFont(theme.mono(15, True))
        f = o.font()
        f.setStrikeOut(True)
        o.setFont(f)
        o.setStyleSheet(f"color: {theme.C['tx3']};")
        arrow = QLabel()
        arrow.setPixmap(self._arrow())
        n = QLabel(new)
        n.setFont(theme.mono(15, True))
        chip = QLabel('kararlı')
        chip.setStyleSheet(f"color: {theme.C['mint_tx']}; border: 1px solid {theme.C['mint_tx']}; border-radius: 10px;"
                           ' padding: 1px 8px; font-size: 10.5px; font-weight: 700;')
        for w in (o, arrow, n, chip):
            ver.addWidget(w)
        ver.addStretch(1)
        col.addWidget(cap)
        col.addSpacing(4)
        col.addWidget(title)
        col.addSpacing(8)
        col.addLayout(ver)
        head.addLayout(col, 1)
        from ui.main_window import icon_button
        self.theme_btn = icon_button('moon', 'Açık / koyu tema', 30, 15)
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        head.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)
        self.steps = Steps()
        self.steps.setContentsMargins(20, 0, 20, 0)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(20, 18, 20, 0)
        wrap.addWidget(self.steps)
        lay.addLayout(wrap)
        prog = QVBoxLayout()
        prog.setContentsMargins(20, 16, 20, 0)
        prog.setSpacing(6)
        row = QHBoxLayout()
        self.status = QLabel()
        self.status.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        self.pct = QLabel()
        self.pct.setFont(theme.mono(12))
        self.pct.setStyleSheet(f"color: {theme.C['tx2']};")
        row.addWidget(self.status, 1)
        row.addWidget(self.pct)
        self.bar = ChevronBar(8)
        self.sha = QLabel()
        self.sha.setTextFormat(Qt.TextFormat.RichText)
        self.sha.setFont(theme.mono(11))
        prog.addLayout(row)
        prog.addWidget(self.bar)
        prog.addWidget(self.sha)
        lay.addLayout(prog)
        self.warn = QFrame()
        self.warn.setObjectName('warnBox')
        wl = QHBoxLayout(self.warn)
        wl.setContentsMargins(12, 10, 12, 10)
        wl.setSpacing(10)
        wi = QLabel()
        wi.setPixmap(icon_pixmap('warn', theme.C['amber'], 16))
        self.warn_text = QLabel()
        self.warn_text.setWordWrap(True)
        self.warn_text.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12px;")
        wl.addWidget(wi, 0, Qt.AlignmentFlag.AlignTop)
        wl.addWidget(self.warn_text, 1)
        warn_wrap = QVBoxLayout()
        warn_wrap.setContentsMargins(20, 12, 20, 0)
        warn_wrap.addWidget(self.warn)
        lay.addLayout(warn_wrap)
        box = QFrame()
        box.setObjectName('previewCard')
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 12, 14, 6)
        bl.setSpacing(6)
        for line in notes:
            li = QLabel(f"<span style='color:{theme.C['acc']}'>•</span>&nbsp; {line}")
            li.setWordWrap(True)
            li.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px;")
            bl.addWidget(li)
        nwrap = QVBoxLayout()
        nwrap.setContentsMargins(20, 16, 20, 0)
        nwrap.addWidget(box)
        lay.addLayout(nwrap)
        foot = QFrame()
        foot.setObjectName('modalFoot')
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 14, 20, 14)
        fl.setSpacing(8)
        all_notes = QPushButton('Tüm notlar')
        all_notes.setObjectName('ghostBtn')
        all_notes.clicked.connect(self.notes.emit)
        later = QPushButton('Sonra')
        later.clicked.connect(self.later.emit)
        self.act = QPushButton()
        self.act.setProperty('primary', True)
        self.act.setObjectName('startBtn')
        self.act.clicked.connect(self._act)
        fl.addWidget(all_notes)
        fl.addStretch(1)
        fl.addWidget(later)
        fl.addWidget(self.act)
        lay.addSpacing(16)
        lay.addWidget(foot)
        self.set_phase(0)

    def _arrow(self):
        from PySide6.QtGui import QPixmap
        pm = QPixmap(32, 32)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.C['acc']), 2.4 * 16 / 24, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        k = 16 / 24
        p.drawLine(QPointF(5 * k, 12 * k), QPointF(19 * k, 12 * k))
        p.drawPolyline([QPointF(13 * k, 6 * k), QPointF(19 * k, 12 * k), QPointF(13 * k, 18 * k)])
        p.end()
        return pm

    def _act(self):
        if self.phase == 0:
            self.start.emit()
        elif self.phase == 3:
            self.install.emit()

    def set_phase(self, phase, fraction=0.0, sha='', busy=0):
        self.phase = phase
        cur = -1 if phase == 0 else phase - 1
        self.steps.set_step(cur, phase == 3)
        self.status.setText(STATUS[phase].format(size=self.size_text))
        self.pct.setText(f'{int(fraction * 100)}%' if phase in (1, 2) else '100%' if phase == 3 else '')
        self.bar.set_progress(1.0 if phase == 3 else fraction if phase else 0.0,
                              'done' if phase >= 2 else 'down', 8.0)
        self.sha.setVisible(phase == 3)
        self.sha.setText(f"<span style='color:{theme.C['tx3']}'>SHA-256 </span>"
                         f"<b style='color:{theme.C['mint_tx']}'>eşleşti</b>"
                         f"<span style='color:{theme.C['tx3']}'> · {sha}</span>")
        self.warn.setVisible(phase == 3 and busy > 0)
        self.warn_text.setText(f'{busy} indirme sürüyor. Kurulum bitmelerini bekler ya da onları duraklatıp '
                               'kaldığı yerden sürdürür.')
        self.act.setText(ACTION[phase])
        self.act.setEnabled(phase in (0, 3))
        if phase == 0:
            self.act.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        else:
            self.act.setIcon(QIcon())
