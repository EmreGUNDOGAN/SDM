"""E2 · İndirme ayrıntısı (approved board Ayrinti.dc.html): 440 px drawer that slides in from the right
over the main window (26 ms·10 = 260 ms, 32 px + fade). Sections and sizes follow the board 1:1."""
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QToolButton, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.widgets import ChevronBar, icon_pixmap

DRAWER_W = 440
CHIP = {'down': 'İndiriliyor', 'paused': 'Duraklatıldı', 'err': 'Bağlantı koptu', 'done': 'Tamamlandı',
        'wait': 'Sırada'}
CHIP_COLOR = {'down': 'acc_tx', 'paused': 'amber', 'err': 'coral_tx', 'done': 'mint_tx', 'wait': 'tx3'}


def fmt_size(mib):
    return f'{mib / 1000:.2f} GB' if mib >= 1000 else f'{mib:.0f} MB'


class Placeholder(QWidget):
    """Board .ph: striped box with a label (until the real thumbnail arrives)."""

    def __init__(self, text, w, h):
        super().__init__()
        self.setFixedSize(w, h)
        self.text = text
        self.image = None  # QImage: the real thumbnail, centre-cropped into the same rounded box

    def set_image(self, image):
        self.image = image if image is not None and not image.isNull() else None
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        if self.image is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setClipPath(path)
            img = self.image.scaled(self.size() * self.devicePixelRatioF(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                    Qt.TransformationMode.SmoothTransformation)
            img.setDevicePixelRatio(self.devicePixelRatioF())
            w, h = img.width() / img.devicePixelRatio(), img.height() / img.devicePixelRatio()
            p.drawImage(QPointF((self.width() - w) / 2, (self.height() - h) / 2), img)
            p.setClipping(False)
            p.setPen(QColor(theme.C['line']))
            p.drawPath(path)
            return
        p.fillPath(path, QColor(theme.C['card2']))
        p.setClipPath(path)
        stripe = QColor(theme.C['tx3'])
        stripe.setAlphaF(0.10)
        p.setPen(stripe)
        for x in range(-self.height(), self.width(), 11):
            p.drawLine(QPointF(x, self.height()), QPointF(x + self.height(), 0))
        p.setClipping(False)
        p.setPen(QColor(theme.C['line']))
        p.drawPath(path)
        p.setPen(QColor(theme.C['tx3']))
        f = theme.base_font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)


class SegmentBars(QWidget):
    """Board .segs: one 34 px column per connection, fill rises from the bottom with flowing stripes;
    finished parts turn mint; part number in the middle (mono 9.5 bold)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(34)
        self.parts = []  # fractions 0..1
        self._phase = 0.0
        self._flow = motion.loop(self, 500, self._step)
        self.running = False

    def set_parts(self, parts, running):
        self.parts = list(parts)
        self.running = running and theme.animations_enabled()
        if self.running and self._flow.state() != self._flow.State.Running:
            self._flow.start()
        elif not self.running:
            self._flow.stop()
        self.update()

    def _step(self, v):
        self._phase = v
        self.update()

    def hideEvent(self, e):
        self._flow.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        if not self.parts:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.parts)
        w = (self.width() - 4 * (n - 1)) / n
        f = theme.mono(10, True)
        for i, frac in enumerate(self.parts):
            box = QRectF(i * (w + 4), 0, w, self.height())
            path = QPainterPath()
            path.addRoundedRect(box, 6, 6)
            p.fillPath(path, QColor(theme.C['track']))
            h = box.height() * max(0.0, min(1.0, frac))
            fill = QRectF(box.x(), box.bottom() - h, w, h)
            p.save()
            p.setClipPath(path)
            done = frac >= 1.0
            p.fillRect(fill, QColor(theme.C['mint' if done else 'acc']))
            if not done and h > 0:
                p.setClipRect(fill, Qt.ClipOperation.IntersectClip)  # stripes only inside the filled part
                stripe = QColor(255, 255, 255, 64)
                y = fill.bottom() + 8 - self._phase * 8 * (1 if self.running else 0)
                while y > fill.top():
                    p.fillRect(QRectF(box.x(), y - 2, w, 2), stripe)
                    y -= 8
            p.restore()
            p.setPen(QColor(theme.C['tx']))
            p.setFont(f)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, str(i + 1))


class SpeedBars(QWidget):
    """Board .sp: last 30 s, 46 px, gap 2, accent 50% (latest solid)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(46)
        self.values = []

    def set_values(self, values):
        self.values = list(values)[-30:]
        self.update()

    def paintEvent(self, _):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.values)
        top = max(self.values) or 1
        w = (self.width() - 2 * (n - 1)) / n
        for i, v in enumerate(self.values):
            h = max(self.height() * 0.04, self.height() * v / top)
            c = QColor(theme.C['acc'])
            c.setAlphaF(1.0 if i == n - 1 else 0.5)
            path = QPainterPath()
            path.addRoundedRect(QRectF(i * (w + 2), self.height() - h, w, h + 2), 2, 2)
            p.fillPath(path, c)


def section(title=None, right=None):
    box = QFrame()
    box.setObjectName('dsec')
    lay = QVBoxLayout(box)
    lay.setContentsMargins(18, 14, 18, 14)
    lay.setSpacing(0)
    if title:
        head = QHBoxLayout()
        t = QLabel(title.upper())
        t.setProperty('role', 'lbl')
        head.addWidget(t)
        head.addStretch(1)
        if right:
            r = QLabel(right)
            r.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px;")
            head.addWidget(r)
        lay.addLayout(head)
    return box, lay


class DetailDrawer(QFrame):
    closed = Signal()
    toggle = Signal(int)
    cancel = Signal(int)
    copy_link = Signal(int)
    open_folder = Signal(int)
    limit_changed = Signal(int, int)  # download_id, bytes/s (0 = unlimited)
    refresh_url = Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('drawer')
        self.setFixedWidth(DRAWER_W)
        self.item_id = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # header
        head = QHBoxLayout()
        head.setContentsMargins(18, 16, 18, 16)
        head.setSpacing(12)
        head.addWidget(Placeholder('[Önizleme]', 112, 64), 0, Qt.AlignmentFlag.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(3)
        self.name = QLabel()
        self.name.setWordWrap(True)
        self.name.setStyleSheet('font-size: 14.5px; font-weight: 600;')
        self.site = QLabel()
        self.site.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        self.chip = QLabel()
        self.chip.setFixedHeight(20)
        info.addWidget(self.name)
        info.addWidget(self.site)
        info.addSpacing(4)
        info.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignLeft)
        info.addStretch(1)
        head.addLayout(info, 1)
        self.pin = QToolButton()
        self.pin.setObjectName('drawerPin')
        self.pin.setFixedSize(30, 30)
        self.pin.setCheckable(True)
        self.pin.toggled.connect(self.refresh_pin)
        self.refresh_pin()
        head.addWidget(self.pin, 0, Qt.AlignmentFlag.AlignTop)
        close = QPushButton()
        close.setObjectName('ibPush')
        close.setFixedSize(30, 30)
        close.setIcon(icon_pixmap('remove', theme.C['tx2'], 16))
        close.setToolTip('Kapat (Esc)')
        close.setAccessibleName('Kapat')
        close.clicked.connect(self.close_drawer)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(head)
        # body
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        s, l = section()
        row = QHBoxLayout()
        row.setSpacing(8)
        self.pct = QLabel()
        self.pct.setFont(theme.mono(30, True))
        self.size = QLabel()
        self.size.setFont(theme.mono(13))
        self.size.setStyleSheet(f"color: {theme.C['tx3']};")
        self.speed = QLabel()
        self.speed.setFont(theme.mono(13, True))
        self.speed.setStyleSheet(f"color: {theme.C['acc_tx']};")
        row.addWidget(self.pct, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addWidget(self.size, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addStretch(1)
        row.addWidget(self.speed, 0, Qt.AlignmentFlag.AlignBaseline)
        l.addLayout(row)
        l.addSpacing(8)
        self.bar = ChevronBar(8)
        l.addWidget(self.bar)
        l.addSpacing(6)
        self.eta = QLabel()
        self.eta.setFont(theme.mono(11))
        self.eta.setStyleSheet(f"color: {theme.C['tx3']};")
        l.addWidget(self.eta)
        self.frag_label = QLabel()
        self.frag_label.setFont(theme.mono(11))
        self.frag_label.setStyleSheet(f"color: {theme.C['acc_tx']};")
        self.frag_label.hide()
        l.addWidget(self.frag_label)
        bl.addWidget(s)
        s, l = section('Bağlantılar', 'her parça ayrı bağlantı')
        self.seg_title = s.findChildren(QLabel)[0]
        l.addSpacing(10)
        self.segs = SegmentBars()
        l.addWidget(self.segs)
        bl.addWidget(s)
        s, l = section('Hız · son 30 sn')
        l.addSpacing(10)
        self.spark = SpeedBars()
        l.addWidget(self.spark)
        bl.addWidget(s)
        s, l = section('Bilgi')
        l.addSpacing(10)
        self.kv = QGridLayout()
        self.kv.setHorizontalSpacing(12)
        self.kv.setVerticalSpacing(8)
        self.kv.setColumnMinimumWidth(0, 110)
        self.kv.setColumnStretch(1, 1)
        l.addLayout(self.kv)
        bl.addWidget(s)
        s, l = section('Olaylar')
        l.addSpacing(8)
        self.log = QLabel()
        self.log.setFont(theme.mono(11))
        self.log.setStyleSheet(f"color: {theme.C['tx3']}; line-height: 160%;")
        self.log.setTextFormat(Qt.TextFormat.RichText)
        l.addWidget(self.log)
        bl.addWidget(s)
        bl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        # footer (2.1.0 L: per-download speed limit + Klasörü aç + Bağlantıyı yenile)
        foot = QFrame()
        foot.setObjectName('drawerFoot')
        fv = QVBoxLayout(foot)
        fv.setContentsMargins(16, 10, 16, 12)
        fv.setSpacing(8)
        lim_row = QHBoxLayout()
        lim_row.setSpacing(6)
        lim_lbl = QLabel('Dosya hız sınırı')
        lim_lbl.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px; font-weight: 600;")
        lim_row.addWidget(lim_lbl)
        lim_row.addStretch(1)
        self.limit_btns = {}
        for mb, text in ((0, 'Sınırsız'), (2, '2'), (5, '5'), (10, '10 MB/s')):
            b = QPushButton(text)
            b.setObjectName('smallBtn')
            b.setCheckable(True)
            b.setChecked(mb == 0)
            b.clicked.connect(lambda _=False, v=mb: self._pick_limit(v))
            self.limit_btns[mb] = b
            lim_row.addWidget(b)
        fv.addLayout(lim_row)
        fl = QHBoxLayout()
        fl.setSpacing(6)
        self.toggle_btn = QPushButton()
        self.toggle_btn.setProperty('primary', True)
        self.toggle_btn.clicked.connect(lambda: self.toggle.emit(self.item_id))
        self.folder_btn = QPushButton('Klasör')
        self.folder_btn.setToolTip('İndirme klasörünü aç')
        self.folder_btn.clicked.connect(lambda: self.open_folder.emit(self.item_id))
        self.refresh_btn = QPushButton('Bağlantıyı yenile')
        self.refresh_btn.clicked.connect(lambda: self.refresh_url.emit(self.item_id))
        self.refresh_btn.hide()
        copy = QPushButton('Kopyala')
        copy.setToolTip('Bağlantıyı kopyala')
        copy.clicked.connect(lambda: self.copy_link.emit(self.item_id))
        cancel = QPushButton('İptal')
        cancel.setObjectName('dangerBtn')
        cancel.setProperty('danger', True)
        cancel.clicked.connect(lambda: self.cancel.emit(self.item_id))
        fl.addWidget(self.toggle_btn)
        fl.addWidget(self.folder_btn)
        fl.addWidget(self.refresh_btn)
        fl.addWidget(copy)
        fl.addStretch(1)
        fl.addWidget(cancel)
        fv.addLayout(fl)
        outer.addWidget(foot)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(60)
        shadow.setOffset(-24, 0)
        shadow.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(shadow)
        self.hide()

    def refresh_pin(self, _=False):
        pinned = self.pin.isChecked()
        text = 'Sabitlemeyi kaldır · dışarı tıklayınca kapanır' if pinned else 'Sabitle · dışarı tıklayınca açık kalsın'
        self.pin.setToolTip(text)
        self.pin.setAccessibleName('Sabitlemeyi kaldır' if pinned else 'Paneli sabitle')
        self.pin.setIcon(QIcon(icon_pixmap('pin', theme.C['acc_tx' if pinned else 'tx2'], 15)))
        self.pin.setStyleSheet(
            f"QToolButton#drawerPin {{background: transparent; border: 1px solid transparent; border-radius: 8px;}}"
            f"QToolButton#drawerPin:hover {{background: {theme.C['track']};}}"
            f"QToolButton#drawerPin:checked {{background: {theme.C['track']}; border: 1px solid {theme.C['acc']};}}")

    def showEvent(self, event):
        super().showEvent(event)
        # Queue rows open on mouse press. The same press can still bubble through
        # their ancestors; only subsequent clicks count as outside clicks.
        self._opening_press = QApplication.mouseButtons() != Qt.MouseButton.NoButton
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonRelease:
            self._opening_press = False
        if self.isVisible() and not self.pin.isChecked():
            if event.type() == QEvent.Type.MouseButtonPress and not self._opening_press:
                if not self.rect().contains(self.mapFromGlobal(event.globalPosition().toPoint())):
                    self.close_drawer()
            elif watched is self.window() and event.type() == QEvent.Type.WindowDeactivate:
                self.close_drawer()
        return super().eventFilter(watched, event)

    def show_item(self, it: dict):
        self.item_id = it['id']
        st = it['state']
        self.name.setText(it['name'])
        self.site.setText(f"{it['site']} · {it.get('fmt', '')}")
        col = theme.C[CHIP_COLOR[st]]
        self.chip.setText(CHIP[st])
        self.chip.setStyleSheet(f'color: {col}; border: 1px solid {col}; border-radius: 10px; padding: 1px 8px;'
                                'font-size: 10.5px; font-weight: 700;')
        segs = it.get('segs') or [it['done'] / it['size'] if it['size'] else 0]
        frac = sum(segs) / len(segs)
        self.pct.setText(f'{int(frac * 100)}%')
        self.size.setText(f"{fmt_size(it['size'] * frac)} / {fmt_size(it['size'])}")
        speed = it.get('speed', 0)
        self.speed.setText(f'{speed:.1f} MB/sn' if st == 'down' else '')
        self.bar.set_progress(frac, st, speed)
        left = it['size'] * (1 - frac)
        self.eta.setText(f'Yaklaşık {int(left / speed / 60) + 1} dk kaldı' if st == 'down' and speed
                         else 'Bitti · bütünlük kontrolü geçti' if st == 'done'
                         else 'Duraklatıldı · kaldığı yerden sürer')
        frags = it.get('fragments')
        if frags and frags[1]:
            self.frag_label.setText(f'Parça ilerlemesi: {frags[0]} / {frags[1]} parça')
            self.frag_label.show()
        else:
            self.frag_label.hide()
        self.refresh_btn.setVisible(st == 'err' and not it.get('torrent'))
        cur_mb = round((it.get('limit_bps') or 0) / 1_000_000)
        for mb, btn in self.limit_btns.items():
            btn.setChecked(mb == cur_mb)
        self.seg_title.setText(f'BAĞLANTILAR · {len(segs)}')
        self.segs.set_parts(segs, st == 'down')
        self.spark.set_values(it.get('hist', []))
        while self.kv.count():
            self.kv.takeAt(0).widget().deleteLater()
        for r, (k, v, mono) in enumerate(it.get('info', [])):
            a = QLabel(k)
            a.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
            b = QLabel(v)
            b.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12px;")
            if mono:
                b.setFont(theme.mono(12))
            b.setToolTip(v)
            self.kv.addWidget(a, r, 0)
            self.kv.addWidget(b, r, 1)
        self.log.setText('<br>'.join(
            f"{t} <b style='color:{theme.C['mint_tx']}'>{m}</b>" if strong else f'{t} {m}'
            for t, m, strong in it.get('log', [])))
        self.toggle_btn.setText({'paused': 'Devam et', 'done': 'Klasörde göster'}.get(st, 'Duraklat'))

    def open_over(self, host: QWidget, it: dict):
        self.show_item(it)
        if self.isVisible():   # 2.0.4: switching rows must not replay the slide-in (looked like close + open)
            self.raise_()
            return
        self.setGeometry(host.width() - DRAWER_W, 0, DRAWER_W, host.height())
        self.show()
        self.raise_()
        end = self.pos()

        def step(v):
            self.move(end.x() + round(32 * (1 - v)), end.y())
        motion.animate(self, 0.0, 1.0, 260, step, lambda: self.move(end))

    def close_drawer(self):
        self.hide()
        self.pin.setChecked(False)
        self.closed.emit()

    def _pick_limit(self, mb):
        for k, btn in self.limit_btns.items():
            btn.setChecked(k == mb)
        if self.item_id is not None:
            self.limit_changed.emit(self.item_id, mb * 1_000_000)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_drawer()
        else:
            super().keyPressEvent(e)
