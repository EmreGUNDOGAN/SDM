"""E13 · Hata ve boş durumlar (approved board Hatalar.dc.html). Every state says what happened and what to do:
`StateCard` (err / warn / info / ok: tinted 40 px icon, title, text or numbered steps, mono "why" line, actions,
optional countdown chip), `OfflineBanner` (amber, auto-retry countdown), `EmptyQueue` (paste / install + a dashed
drop zone whose chevrons flow on hover; dropped links or .txt lists are emitted). `gallery()` = the board."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from ui import motion, theme
from ui.widgets import icon_pixmap

TINT = {'err': ('coral', 'coral_tx'), 'warn': ('amber', 'amber'), 'info': ('acc', 'acc_tx'), 'ok': ('mint', 'mint_tx')}


def rgba(key, alpha):
    c = QColor(theme.C[key])
    return f'rgba({c.red()},{c.green()},{c.blue()},{alpha})'


class SpinButton(QPushButton):
    """Primary action that shows a turning arc while `busy` (board .spin, 0.8 s per turn)."""

    def __init__(self, text, busy_text):
        super().__init__(text)
        self.idle_text, self.busy_text = text, busy_text
        self.setProperty('primary', True)
        self.angle = 0.0
        self._a = motion.loop(self, 800, self._turn)

    def set_busy(self, on):
        self.setText(self.busy_text if on else self.idle_text)
        if on:
            self._turn(0.0)
            if theme.animations_enabled():
                self._a.start()
        else:
            self._a.stop()
            self.setIcon(QIcon())

    def _turn(self, v):
        pm = icon_pixmap('spin', theme.C['on_acc'], 14)
        self.setIcon(QIcon(pm.transformed(QTransform().rotate(360 * v), Qt.TransformationMode.SmoothTransformation)))


class StateCard(QFrame):
    def __init__(self, kind, icon, title, text=None, steps=None, why=None, actions=(), chip=None, extra=None):
        super().__init__()
        self.setProperty('role', 'tile')
        self.kind = kind
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(10)
        bg, fg = TINT[kind]
        ico = QLabel()
        ico.setFixedSize(40, 40)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icon_pixmap(icon, theme.C[fg], 20))
        ico.setStyleSheet(f'background: {rgba(bg, 0.16)}; border-radius: 12px;')
        lay.addWidget(ico)
        self.title = QLabel(title)
        self.title.setStyleSheet('font-size: 14.5px; font-weight: 700; background: transparent;')
        lay.addWidget(self.title)
        if text:
            self.text = QLabel(text)
            self.text.setWordWrap(True)
            self.text.setTextFormat(Qt.TextFormat.RichText)
            self.text.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px; background: transparent;")
            lay.addWidget(self.text)
        if steps:
            box = QVBoxLayout()
            box.setSpacing(2)
            for i, s in enumerate(steps, 1):
                li = QLabel(f"<span style='color:{theme.C['acc_tx']}; font-weight:700'>{i}.</span>&nbsp; {s}")
                li.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px; background: transparent;")
                box.addWidget(li)
            lay.addLayout(box)
        if extra is not None:
            lay.addWidget(extra)
        if why:
            w = QLabel(why)
            w.setObjectName('whyLine')
            w.setFont(theme.mono(11))
            lay.addWidget(w)
        lay.addStretch(1)
        acts = QHBoxLayout()
        acts.setSpacing(8)
        self.buttons = []
        for spec in actions:
            if isinstance(spec, QPushButton):
                b = spec
            else:
                label, style = spec
                b = QPushButton(label)
                if style == 'primary':
                    b.setProperty('primary', True)
                elif style == 'ghost':
                    b.setObjectName('ghostBtn')
            acts.addWidget(b)
            self.buttons.append(b)
        acts.addStretch(1)
        self.chip = None
        if chip is not None:
            self.chip = QLabel(chip)
            self.chip.setFont(theme.mono(12, True))
            self.chip.setStyleSheet(f"color: {theme.C['tx3']}; background: transparent;")
            acts.addWidget(self.chip)
        lay.addLayout(acts)


class OfflineBanner(QFrame):
    def __init__(self, waiting):
        super().__init__()
        self.setObjectName('offBanner')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(icon_pixmap('wifi_off', theme.C['amber'], 18))
        self.text = QLabel(f'<b>İnternet bağlantısı yok.</b> {waiting} indirme bekletiliyor; bağlantı gelince '
                           'kendiliğinden sürer.')
        self.text.setStyleSheet('font-size: 13px; background: transparent;')
        self.cd = QLabel()
        self.cd.setFont(theme.mono(12, True))
        self.cd.setStyleSheet(f"color: {theme.C['tx3']}; background: transparent;")
        lay.addWidget(ico)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.cd)

    def set_countdown(self, secs):
        self.cd.setText(f'yeniden deneme {secs} sn')


class DropZone(QFrame):
    """Board .drop: 2 px dashed, min 150 px; hover = accent border, 5 % accent fill, chevrons flow."""
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName('dropZone')
        self.setMinimumHeight(150)
        self.setAcceptDrops(True)
        self.hot = False
        self.t = 0.0
        self._a = motion.loop(self, 800, self._step)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.addStretch(1)
        lay.addSpacing(36)
        a = QLabel('Bağlantıyı ya da bağlantı listesini (.txt) buraya bırak')
        a.setAlignment(Qt.AlignmentFlag.AlignCenter)
        a.setStyleSheet('font-size: 13px; font-weight: 700; background: transparent;')
        b = QLabel('.txt içindeki her satır ayrı indirme olur')
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b.setStyleSheet('font-size: 11.5px; background: transparent;')
        self.labels = (a, b)
        lay.addWidget(a)
        lay.addWidget(b)
        lay.addStretch(1)
        self._paint_labels()

    def _paint_labels(self):
        c = theme.C['tx2'] if self.hot else theme.C['tx3']
        for w in self.labels:
            w.setStyleSheet(w.styleSheet().split(' color:')[0] + f' color: {c};')

    def _hot(self, on):
        self.hot = on
        if on and theme.animations_enabled():
            self._a.start()
        else:
            self._a.stop()
            self.t = 0.0
        self._paint_labels()
        self.update()

    def _step(self, v):
        self.t = v
        self.update()

    def enterEvent(self, e):
        self._hot(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hot(False)
        super().leaveEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()
            self._hot(True)

    def dragLeaveEvent(self, e):
        self._hot(False)

    def dropEvent(self, e):
        md = e.mimeData()
        items = [u.toString() for u in md.urls()] if md.hasUrls() else md.text().split()
        self._hot(False)
        self.dropped.emit([i for i in items if i.strip()])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.hot:
            p.setPen(Qt.PenStyle.NoPen)
            fill = QColor(theme.C['acc'])
            fill.setAlphaF(0.05)
            p.setBrush(fill)
            p.drawRoundedRect(r, 14, 14)
        pen = QPen(QColor(theme.C['acc'] if self.hot else theme.C['line']), 2, Qt.PenStyle.DashLine)
        pen.setDashPattern([3, 3])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)
        # chevrons above the text (board svg 30 px, accent)
        k = 30 / 24
        ox, oy = self.width() / 2 - 15, self.height() / 2 - 44
        for i, y0 in enumerate((6, 13)):
            phase = (self.t - 0.15 * i) % 1.0 if self._a.state() == self._a.State.Running else 0.0
            c = QColor(theme.C['acc'])
            c.setAlphaF(1 - 0.55 * phase)
            p.setPen(QPen(c, 2.6 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            dy = 3 * phase
            path = QPainterPath(QPointF(ox + 6 * k, oy + (y0 + dy) * k))
            path.lineTo(ox + 12 * k, oy + (y0 + 5 + dy) * k)
            path.lineTo(ox + 18 * k, oy + (y0 + dy) * k)
            p.drawPath(path)


class EmptyQueue(QFrame):
    paste = Signal()
    install = Signal()

    def __init__(self):
        super().__init__()
        self.setProperty('role', 'tile')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 22, 22, 22)
        lay.setSpacing(22)
        left = QWidget()
        left.setMaximumWidth(340)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        cap = QLabel('BOŞ KUYRUK')
        cap.setProperty('role', 'lbl')
        h = QLabel('Kuyruk boş, rampa hazır.')
        h.setStyleSheet('font-size: 18px; font-weight: 700;')
        t = QLabel('Bir bağlantı yapıştır, dosyayı buraya sürükle ya da tarayıcıdaki SDM düğmesini kullan.')
        t.setWordWrap(True)
        t.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 13px;")
        row = QHBoxLayout()
        row.setSpacing(8)
        paste = QPushButton('Bağlantı yapıştır   Ctrl+V')
        paste.setProperty('primary', True)
        paste.clicked.connect(self.paste.emit)
        inst = QPushButton('Eklentiyi kur')
        inst.clicked.connect(self.install.emit)
        row.addWidget(paste)
        row.addWidget(inst)
        row.addStretch(1)
        ll.addWidget(cap)
        ll.addSpacing(6)
        ll.addWidget(h)
        ll.addSpacing(6)
        ll.addWidget(t)
        ll.addSpacing(12)
        ll.addLayout(row)
        lay.addWidget(left, 0, Qt.AlignmentFlag.AlignVCenter)
        self.drop = DropZone()
        lay.addWidget(self.drop, 1)


def gallery():
    """Board E13 as one scrollable page: header, offline banner, six cards (3 columns), empty queue."""
    from ui.main_window import icon_button
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    top = QFrame()
    top.setObjectName('top')
    top.setFixedHeight(62)
    tl = QHBoxLayout(top)
    tl.setContentsMargins(16, 10, 16, 10)
    tl.setSpacing(10)
    h1 = QLabel('Hata ve boş durumlar')
    h1.setObjectName('h1')
    sub = QLabel('Her durum ne olduğunu ve ne yapılacağını söyler.')
    sub.setStyleSheet(f"color: {theme.C['tx3']};")
    page.off_btn = QPushButton('Çevrimiçi yap')
    tl.addWidget(h1)
    tl.addWidget(sub)
    tl.addStretch(1)
    tl.addWidget(page.off_btn)
    tl.addWidget(icon_button('moon', 'Açık / koyu tema'))
    outer.addWidget(top)
    body = QVBoxLayout()
    body.setContentsMargins(16, 12, 16, 16)
    body.setSpacing(12)
    outer.addLayout(body, 1)
    page.banner = OfflineBanner(3)
    page.banner.set_countdown(12)
    body.addWidget(page.banner)
    page.off_btn.clicked.connect(lambda: (page.banner.setVisible(not page.banner.isVisible()),
                                          page.off_btn.setText('Çevrimiçi yap' if page.banner.isVisible()
                                                               else 'Çevrimdışı göster')))
    page.retry = SpinButton('Tekrar dene', 'Deneniyor…')
    disk = QFrame()
    disk.setObjectName('diskBar')
    disk.setFixedHeight(8)
    fill = QFrame(disk)
    fill.setObjectName('diskFill')
    disk.resizeEvent = lambda e: fill.setGeometry(0, 0, int(disk.width() * 0.96), 8)
    cards = [
        StateCard('err', 'unlink', 'Bağlantı koptu', "Konferans kaydı %23'te durdu. İndirilen kısım saklandı; "
                  'tekrar denersen kaldığı yerden sürer.', why='HTTP 503 · sunucu geçici olarak yanıt vermiyor',
                  actions=[page.retry, ('Ayrıntı', 'ghost')], chip='oto: 30 sn'),
        StateCard('warn', 'drive', 'D: sürücüsü dolmak üzere', '1,4 GB boş yer kaldı; kuyruktaki dosyalar 3,2 GB '
                  'tutuyor. Büyük olanlar bekletildi.', extra=disk,
                  actions=[('Klasörü değiştir', 'primary'), ('Disk temizliğini aç', '')]),
        StateCard('info', 'plug', 'Tarayıcı eklentisi bağlı değil',
                  steps=["Chrome veya Edge'de eklentiyi kur.", 'Eklentinin <b>Bağlan</b> düğmesine bas.',
                         'Burada bağlantı anahtarını onayla.'],
                  actions=[('Kurulum sayfasını aç', 'primary'), ('Bağlantıyı kontrol et', '')]),
        StateCard('err', 'lock', 'Bu içerik korumalı', 'Site, içeriği DRM ile şifreliyor. SDM korumalı içeriği '
                  'indirmez; bu bir hata değil, bilinçli bir sınır.', why='Widevine · open.spotify.com',
                  actions=[('Anladım', '')]),
        StateCard('warn', 'history', 'Bağlantının süresi doldu', 'Akış adresi geçici bir imza taşıyordu. Sayfayı '
                  'tarayıcıda yenile; eklenti yeni adresi otomatik gönderir.',
                  actions=[('Sayfayı aç', 'primary'), ('Listeden kaldır', 'ghost')]),
        StateCard('ok', 'search', 'Aramayla eşleşen yok', f"\"<span style='font-family:\"{theme.MONO}\"'>"
                  'tatil-2019</span>" için sonuç bulunamadı. Süzgeç "Bitenler"de; tümünde aramayı dene.',
                  actions=[('Tümünde ara', ''), ('Aramayı temizle', 'ghost')]),
    ]
    grid = QGridLayout()
    grid.setSpacing(12)
    for i, c in enumerate(cards):
        c.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        grid.addWidget(c, i // 3, i % 3)
    for col in range(3):
        grid.setColumnStretch(col, 1)
    body.addLayout(grid)
    page.empty = EmptyQueue()
    body.addWidget(page.empty)
    body.addStretch(1)
    page.cards = cards
    motion.rise_in(cards + [page.empty])
    return page
