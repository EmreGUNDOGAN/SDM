"""E14 · İlk açılış (approved board Karsilama.dc.html): 760×520 window, 250 px step column (numbered dots: current =
accent ring + glow, done = mint check) and five panes — welcome (vizör mark locks in), download folder (+ per-type
sub-folders), browser extension (Chrome / Edge + connect state), look (Koyu / Açık / Sisteme uy, previewed live),
ready (confetti burst). Footer: Geri · Atla (steps 2–4) · primary. `finished` carries the choices."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.brand import HeroMark, chevrons
from ui.widgets import icon_pixmap

STEPS = ['Hoş geldin', 'İndirme klasörü', 'Tarayıcı eklentisi', 'Görünüm', 'Hazır']
DIRS = [('C:\\Kullanıcılar\\…\\İndirilenler', 'Windows varsayılanı'),
        ('D:\\İndirilenler', 'En çok boş yer olan sürücü · 182 GB'), ('Başka bir klasör…', 'Kendin seç')]
BROWSERS = [('chrome', 'Google Chrome', 'SDM klasöründen eklenir'),
            ('edge', 'Microsoft Edge', 'SDM klasöründen eklenir')]  # the extension is not in a web store
LOOKS = [('dark', 'Koyu', 'Stenwick ailesinin varsayılanı'), ('light', 'Açık', 'Aydınlık ortamlar için'),
         ('system', 'Sisteme uy', 'Windows temasını izler')]


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


class StepItem(QWidget):
    """Board .sp: 22 px numbered ring; 'on' eases in (accent ring, 4 px glow, card background), 'ok' = mint check."""

    def __init__(self, no, label):
        super().__init__()
        self.no, self.label, self.state = no, label, ''
        self.on = 0.0
        self.setFixedHeight(38)
        self.setAccessibleName(label)

    def set_state(self, st):
        if st == self.state:
            return
        was_on, self.state = self.state == 'on', st
        if (st == 'on') != was_on:
            motion.retarget(self, 'on', self.on, 1.0 if st == 'on' else 0.0, 220, self._set)
        self.update()

    def _set(self, v):
        self.on = v
        self.update()

    def paintEvent(self, _):
        c = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.on > 0:
            bg = QColor(c['card'])
            bg.setAlphaF(self.on)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 10, 10)
        ctr = QPointF(21, self.height() / 2)
        if self.state == 'ok':
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c['mint']))
            p.drawEllipse(ctr, 11, 11)
            p.drawPixmap(QRectF(ctr.x() - 7, ctr.y() - 7, 14, 14).toRect(), icon_pixmap('check', '#FFFFFF', 14))
        else:
            if self.on > 0:
                glow = QColor(c['acc'])
                glow.setAlphaF(0.16 * self.on)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(ctr, 11 + 4 * self.on, 11 + 4 * self.on)
                p.setBrush(QColor(c['rail']) if self.on < 1 else QColor(c['card']))
                p.drawEllipse(ctr, 10, 10)
            p.setPen(QPen(mix(c['track'], c['acc'], self.on), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(ctr, 10, 10)
            p.setPen(mix(c['tx3'], c['acc_tx'], self.on))
            p.setFont(theme.mono(10, True))
            p.drawText(QRectF(ctr.x() - 11, ctr.y() - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, str(self.no))
        f = QFont(theme.base_font())
        f.setPixelSize(13)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(c['tx2'] if self.state == 'ok' else mix(c['tx3'], c['tx'], self.on)))
        p.drawText(QRectF(42, 0, self.width() - 42, self.height()), Qt.AlignmentFlag.AlignVCenter, self.label)


class Option(QAbstractButton):
    """Board .opt: card2 row, radio dot that pops in (spring), lifts 1 px on hover, accent border + glow when on."""

    def __init__(self, title, note, mono=False):
        super().__init__()
        self.title, self.note, self.mono = title, note, mono
        self.setCheckable(True)
        self.setFixedHeight(58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f'{title} · {note}')
        self.lift = self.dot = 0.0
        self.toggled.connect(lambda on: motion.retarget(self, 'dot', self.dot, 1.0 if on else 0.0, 200, self._d,
                                                        easing=motion.QEasingCurve.Type.OutBack))

    def _d(self, v):
        self.dot = v
        self.update()

    def _l(self, v):
        self.lift = v
        self.update()

    def enterEvent(self, e):
        motion.retarget(self, 'lift', self.lift, 1.0, 180, self._l)

    def leaveEvent(self, e):
        motion.retarget(self, 'lift', self.lift, 0.0, 180, self._l)

    def paintEvent(self, _):
        c = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(0, -self.lift)
        r = QRectF(3.5, 3.5, self.width() - 7, self.height() - 8)
        if self.isChecked():
            glow = QColor(c['acc'])
            glow.setAlphaF(0.16)
            p.setPen(QPen(glow, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), 13, 13)
        p.setPen(QPen(QColor(c['acc'] if self.isChecked() else mix(c['line'], c['tx3'], self.lift)), 1))
        p.setBrush(QColor(c['card2']))
        p.drawRoundedRect(r, 12, 12)
        ctr = QPointF(r.x() + 14 + 9, r.center().y())
        p.setPen(QPen(QColor(c['acc'] if self.isChecked() else c['tx3']), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(ctr, 8, 8)
        if self.dot > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c['acc']))
            p.drawEllipse(ctr, 4 * self.dot, 4 * self.dot)
        x = ctr.x() + 9 + 12
        f = theme.mono(12.5, True) if self.mono else QFont(theme.base_font())
        if not self.mono:
            f.setPixelSize(13)
            f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c['tx']))
        p.drawText(QRectF(x, r.y() + 9, r.right() - x - 10, 18), Qt.AlignmentFlag.AlignVCenter, self.title)
        f = QFont(theme.base_font())
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(c['tx3']))
        p.drawText(QRectF(x, r.y() + 27, r.right() - x - 10, 16), Qt.AlignmentFlag.AlignVCenter, self.note)


def choice_group(items, mono=False):
    group = QButtonGroup()
    box = QVBoxLayout()
    box.setSpacing(4)
    opts = {}
    for key, title, note in items:
        o = Option(title, note, mono)
        group.addButton(o)
        box.addWidget(o)
        opts[key] = o
    return box, group, opts


class Confetti(QWidget):
    """Board .conf: 14 pieces (accent / mint / amber) fly out 70–114 px, spin and fade in 1.1 s, 12 ms stagger."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(260, 260)
        self.t = 1.0

    def burst(self):
        if motion.animate(self, 0.0, 1.0, 1260, self._t):
            self.show()
            self.raise_()

    def _t(self, v):
        self.t = v
        self.setVisible(v < 1)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        cx = cy = 130
        for i in range(14):
            k = min(1.0, max(0.0, (self.t * 1260 - i * 12) / 1100))
            k = 1 - (1 - k) ** 3
            a, d = i / 14 * math.tau, 70 + (i % 3) * 22
            col = QColor(theme.C[('acc', 'mint', 'amber')[i % 3]])
            col.setAlphaF(1 - k)
            p.save()
            p.translate(cx + math.cos(a) * d * k, cy + math.sin(a) * d * k)
            p.rotate(i * 47 * k)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(-3, -5, 6, 10), 2, 2)
            p.restore()


class OkCircle(QWidget):
    """Board .okc 56 px: mint 20 % disc, check draws itself (0.45 s, 0.1 s delay)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(56, 56)
        self.draw = 1.0

    def play(self):
        self.draw = 0.0
        motion.retarget(self, 'draw', 0.0, 1.0, 550, self._d)

    def _d(self, v):
        self.draw = max(0.0, (v * 550 - 100) / 450)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(theme.C['mint'])
        bg.setAlphaF(0.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawEllipse(self.rect())
        pts = [QPointF(17.5, 29), QPointF(24.5, 36), QPointF(39, 21.5)]
        l1 = 9.9
        total = l1 + 20.5
        done = total * self.draw
        p.setPen(QPen(QColor(theme.C['mint_tx']), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        if done > 0:
            t = min(1.0, done / l1)
            p.drawLine(pts[0], pts[0] + (pts[1] - pts[0]) * t)
        if done > l1:
            t = (done - l1) / (total - l1)
            p.drawLine(pts[1], pts[1] + (pts[2] - pts[1]) * t)


class WelcomeWindow(QFrame):
    finished = Signal(dict)
    connect_requested = Signal(str)
    look_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName('welcomeWin')
        self.setWindowTitle('SDM kurulumu')
        self.setFixedSize(760, 520)
        self.step, self.conn = 0, 0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._left())
        right = QVBoxLayout()
        right.setContentsMargins(30, 28, 30, 20)
        right.setSpacing(0)
        self.panes = QStackedWidget()
        for build in (self._p_welcome, self._p_dir, self._p_browser, self._p_look, self._p_ready):
            self.panes.addWidget(build())
        right.addWidget(self.panes, 1)
        right.addWidget(self._foot())
        lay.addLayout(right, 1)
        self.confetti = Confetti(self)
        self.confetti.hide()
        self.go(0)

    def _left(self):
        left = QFrame()
        left.setObjectName('welcomeLeft')
        left.setFixedWidth(250)
        l = QVBoxLayout(left)
        l.setContentsMargins(20, 24, 20, 20)
        l.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(self._chev_pixmap())
        t = QLabel('SDM kurulumu')
        t.setStyleSheet('font-size: 13px; font-weight: 700;')
        head.addWidget(mark)
        head.addWidget(t)
        head.addStretch(1)
        l.addLayout(head)
        l.addSpacing(14)
        self.items = [StepItem(i + 1, s) for i, s in enumerate(STEPS)]
        for it in self.items:
            l.addWidget(it)
        l.addStretch(1)
        sig = QLabel('made with ❤ by Stenwick')
        sig.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 8.5px;")
        l.addWidget(sig)
        return left

    def _chev_pixmap(self):
        from PySide6.QtGui import QPixmap
        pm = QPixmap(40, 40)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        chevrons(p, QRectF(0, 0, 20, 20), theme.C['acc'], 2.8)
        p.end()
        return pm

    def _pane(self, title=None):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        if title:
            h = QLabel(title)
            h.setObjectName('paneTitle')
            v.addWidget(h)
        return w, v

    def _text(self, s, muted=False):
        t = QLabel(s)
        t.setWordWrap(True)
        t.setStyleSheet(f"color: {theme.C['tx3' if muted else 'tx2']}; font-size: {12 if muted else 13}px;"
                        ' line-height: 155%;')
        return t

    def _p_welcome(self):
        w, v = self._pane()
        self.hero = HeroMark(96)
        v.addWidget(self.hero)
        h = QLabel("Stenwick Download Manager'a hoş geldin")
        h.setObjectName('paneTitle')
        v.addWidget(h)
        v.addWidget(self._text('Video, müzik ve dosyaları tek kuyrukta toplar; tarayıcıdan tek tıkla gönderirsin. '
                               'Üç kısa adımda hazırlayalım.'))
        v.addWidget(self._text('Ayarları sonra istediğin zaman değiştirebilirsin.', True))
        v.addStretch(1)
        return w

    def _p_dir(self):
        w, v = self._pane('Dosyalar nereye insin?')
        box, self.dir_group, self.dirs = choice_group([(i, p, n) for i, (p, n) in enumerate(DIRS)], mono=True)
        self.dirs[1].setChecked(True)
        v.addLayout(box)
        from ui.add_dialog import option_row
        from ui.settings_page import Switch
        self.sub_sw = Switch()
        self.sub_sw.setChecked(True)
        self.sub_sw.setAccessibleName('Türe göre alt klasör')
        row = option_row('Türe göre alt klasör', 'Video, Müzik, Belgeler… ayrı klasörlere.', self.sub_sw)
        row.setObjectName('plainRow')
        v.addWidget(row)
        v.addStretch(1)
        return w

    def _p_browser(self):
        w, v = self._pane('Tarayıcıyı bağla')
        v.addWidget(self._text('Eklenti sayfadaki videoları ve dosyaları görür, köşede "SDM ile indir" düğmesi '
                               'çıkarır.'))
        box, self.br_group, self.browsers = choice_group(BROWSERS)
        self.browsers['chrome'].setChecked(True)
        v.addLayout(box)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.conn_btn = QPushButton('Eklentiyi kur ve bağlan')
        self.conn_btn.clicked.connect(self._connect)
        self.conn_chip = QLabel()
        self.conn_chip.setAccessibleName('Eklenti durumu')
        row.addWidget(self.conn_btn)
        row.addWidget(self.conn_chip)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        self.set_connection(0)
        return w

    def _p_look(self):
        w, v = self._pane('Görünümü seç')
        box, self.look_group, self.looks = choice_group(LOOKS)
        self.looks['dark'].setChecked(True)
        for key, o in self.looks.items():
            o.clicked.connect(lambda _=False, k=key: self.look_changed.emit(k))
        v.addLayout(box)
        v.addStretch(1)
        return w

    def _p_ready(self):
        w, v = self._pane()
        self.ok = OkCircle()
        v.addWidget(self.ok)
        h = QLabel('Hazır!')
        h.setObjectName('paneTitle')
        v.addWidget(h)
        t = self._text(f"İlk indirmeyi başlatmak için bir bağlantı yapıştır <span style=\"font-family:'{theme.MONO}';"
                       ' font-size:12px">Ctrl+V</span> ya da tarayıcıdaki SDM düğmesine bas.')
        t.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(t)
        v.addStretch(1)
        return w

    def _foot(self):
        foot = QFrame()
        foot.setObjectName('modalFoot')
        l = QHBoxLayout(foot)
        l.setContentsMargins(0, 14, 0, 0)
        l.setSpacing(8)
        self.back_btn = QPushButton('Geri')
        self.back_btn.setObjectName('ghostBtn')
        self.back_btn.clicked.connect(lambda: self.go(self.step - 1))
        self.skip_btn = QPushButton('Atla')
        self.skip_btn.setObjectName('ghostBtn')
        self.skip_btn.clicked.connect(lambda: self.go(self.step + 1))
        self.next_btn = QPushButton()
        self.next_btn.setObjectName('startBtn')
        self.next_btn.setProperty('primary', True)
        self.next_btn.clicked.connect(self._next)
        l.addWidget(self.back_btn)
        l.addStretch(1)
        l.addWidget(self.skip_btn)
        l.addWidget(self.next_btn)
        return foot

    def set_connection(self, state):
        """0 = not connected, 1 = waiting for the extension, 2 = connected (engine reports it)."""
        self.conn = state
        txt, key = [('Bağlı değil', 'tx3'), ('Eklenti bekleniyor', 'acc_tx'), ('Bağlı', 'mint_tx')][state]
        self.conn_chip.setText(txt)
        self.conn_chip.setStyleSheet(f"color: {theme.C[key]}; border: 1px solid {theme.C[key]}; border-radius: 10px;"
                                     ' padding: 1px 8px; font-size: 10.5px; font-weight: 700;')
        self.conn_btn.setText(['Eklentiyi kur ve bağlan', 'Bekleniyor…', 'Bağlandı'][state])
        self.conn_btn.setEnabled(state == 0)

    def _connect(self):
        if self.conn == 0:
            self.set_connection(1)
            self.connect_requested.emit('chrome' if self.browsers['chrome'].isChecked() else 'edge')

    def choices(self):
        return dict(dir=next(i for i, o in self.dirs.items() if o.isChecked()), sub=self.sub_sw.isChecked(),
                    browser='chrome' if self.browsers['chrome'].isChecked() else 'edge',
                    look=next(k for k, o in self.looks.items() if o.isChecked()))

    def _next(self):
        if self.step == 4:
            self.finished.emit(self.choices())
            self.close()
        else:
            self.go(self.step + 1)

    def go(self, n):
        n = max(0, min(4, n))
        self.step = n
        for i, it in enumerate(self.items):
            it.set_state('ok' if i < n else 'on' if i == n else '')
        pane = self.panes.widget(n)
        self.panes.setCurrentWidget(pane)
        motion.slide_in(pane)
        self.back_btn.setVisible(0 < n < 4)
        self.skip_btn.setVisible(0 < n < 4)
        self.next_btn.setText(['Başlayalım', 'İleri', 'İleri', 'Bitir', "SDM'yi aç"][n])
        if n == 0:
            self.hero.play()
        if n == 4:
            self.ok.play()
            g = self.panes.mapTo(self, self.ok.geometry().center())
            self.confetti.move(g.x() - 130, g.y() - 130)
            self.confetti.burst()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._next()
        elif e.key() == Qt.Key.Key_Escape and 0 < self.step < 4:
            self.go(self.step - 1)
        else:
            super().keyPressEvent(e)
