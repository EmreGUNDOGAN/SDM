"""2.0.5 Kara kutu penceresi (taslak sekme 2, approved 12 Nov 2026).

Opens centred when a Kara kutu download finishes and scans at once. While scanning it cannot be closed (no close
button, Esc and Alt+F4 ignored); the only way out is "Vazgeç ve kalıcı sil", which asks once more. The frame
colour tells the state: amber locked, mint clean, coral threat. A 6 h countdown shows how long until an unscanned
file is deleted for good."""
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import motion, theme
from ui.widgets import ElideLabel, PopupFrame, icon_pixmap

TONE = {'scanning': 'amber', 'unsure': 'amber', 'clean': 'mint', 'threat': 'coral', 'gone': 'coral'}
TONE_TX = {'amber': 'amber', 'mint': 'mint_tx', 'coral': 'coral_tx'}
ICON = {'scanning': 'lock', 'unsure': 'shield', 'clean': 'shield_ok', 'threat': 'shield_bad', 'gone': 'remove'}
CAPTION = {'scanning': 'KARA KUTU · KİLİTLİ', 'unsure': 'KARA KUTU · KİLİTLİ', 'clean': 'KARA KUTU · TEMİZ',
           'threat': 'KARA KUTU · TEHDİT', 'gone': 'KARA KUTU · SİLİNDİ'}
TEXT = {
    'scanning': ('Virüs taranıyor…', 'Tarama bitmeden dosya açılamaz ve bu pencere kapanmaz.'),
    'clean': ('Tehdit bulunmadı', 'Kilit kalktı; dosya gerçek adına döndü ve açılabilir.'),
    'threat': ('Tehdit bulundu — dosya kalıcı silindi', 'Ayrıntı virüs programının raporunda.'),
    'unsure': ('Tarama sonucu doğrulanamadı', 'Dosya temiz sayılmadı, kilitli kalıyor. Virüs programı açık mı '
               'kontrol edip tekrar tara.'),
    'gone': ('Dosya kalıcı silindi', 'Kara kutudaki dosya bilgisayarından kaldırıldı.'),
}


def countdown(seconds):
    h, rest = divmod(max(0, int(seconds)), 3600)
    return f'{h}:{rest // 60:02d}:{rest % 60:02d}'


class Sweep(QWidget):
    """Indeterminate bar: a soft accent light runs across while the scan has no percentage to give."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self.phase = 0.0
        self._loop = motion.loop(self, 1300, self._step)

    def run(self, on):
        if on and theme.animations_enabled():
            self._loop.start()
        else:
            self._loop.stop()
            self.phase = 0.7   # Windows animations off: a still light, still clearly "busy"
        self.setVisible(on)

    def _step(self, v):
        self.phase = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.C['track']))
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        w = self.width() * 0.4
        x = -w + (self.width() + w) * self.phase
        g = QLinearGradient(x, 0, x + w, 0)
        clear = QColor(theme.C['acc'])
        clear.setAlpha(0)
        g.setColorAt(0, clear)
        g.setColorAt(0.5, QColor(theme.C['acc']))
        g.setColorAt(1, clear)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(x, 0, w, self.height()), 3, 3)


class BlackBoxWindow(PopupFrame):
    abort = Signal()        # "Vazgeç ve kalıcı sil" confirmed while scanning
    rescan = Signal()
    delete_now = Signal()
    open_file = Signal()
    reveal = Signal()
    moved = Signal(int, int)
    closed = Signal()

    def __init__(self, name, folder):
        super().__init__()
        self.setWindowTitle('Kara kutu')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedWidth(500)
        self.state = None
        self.left = None
        self._grab = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        hd = QHBoxLayout()
        hd.setSpacing(12)
        self.tile = QLabel()
        self.tile.setFixedSize(46, 46)
        self.tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        meta = QVBoxLayout()
        meta.setSpacing(2)
        self.caption = QLabel()
        self.caption.setProperty('role', 'lbl')
        self.name = ElideLabel(name)
        self.name.setStyleSheet('font-size: 16px; font-weight: 700;')
        self.path = QLabel(folder)
        self.path.setFont(theme.mono(11.5))
        self.path.setStyleSheet(f"color: {theme.C['tx3']};")
        for w in (self.caption, self.name, self.path):
            meta.addWidget(w)
        from ui.main_window import icon_button
        self.close_btn = icon_button('remove', 'Kapat', 30, 15)
        self.close_btn.clicked.connect(self.close)
        hd.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop)
        hd.addLayout(meta, 1)
        hd.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(hd)
        self.box = QFrame()
        self.box.setObjectName('bbBox')
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(14, 12, 14, 12)
        bl.setSpacing(3)
        self.head = QLabel()
        self.head.setStyleSheet('font-weight: 700;')
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px;")
        self.sweep = Sweep()
        bl.addWidget(self.head)
        bl.addWidget(self.detail)
        bl.addSpacing(6)
        bl.addWidget(self.sweep)
        lay.addWidget(self.box)
        self.timer_row = QFrame()
        self.timer_row.setObjectName('bbTimer')
        tl = QHBoxLayout(self.timer_row)
        tl.setContentsMargins(12, 8, 12, 8)
        tl.setSpacing(10)
        clock = QLabel()
        clock.setPixmap(icon_pixmap('clock', theme.C['amber'], 16))
        self.timer = QLabel()
        tl.addWidget(clock)
        tl.addWidget(self.timer, 1)
        lay.addWidget(self.timer_row)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(8)
        self.foot.addStretch(1)
        self.buttons = {}
        for key, text, icon, signal in (('abort', 'Vazgeç ve kalıcı sil', 'remove', self._ask_abort),
                                        ('back', 'Taramaya dön', None, self._back),
                                        ('confirm', 'Kalıcı sil', None, self.abort.emit),
                                        ('delete', 'Şimdi sil', 'remove', self.delete_now.emit),
                                        ('rescan', 'Tekrar tara', 'retry', self.rescan.emit),
                                        ('reveal', 'Klasörde göster', 'folder', self.reveal.emit),
                                        ('open', 'Aç', None, self.open_file.emit),
                                        ('close', 'Kapat', None, self.close)):
            b = QPushButton(text)
            if icon:
                b.setIcon(QIcon(icon_pixmap(icon, theme.C['tx2'], 14)))
            b.clicked.connect(signal)
            self.foot.addWidget(b)
            self.buttons[key] = b
        self.buttons['abort'].setObjectName('ghostBtn')
        self.buttons['back'].setObjectName('ghostBtn')
        self.buttons['confirm'].setObjectName('dangerFill')
        self.buttons['delete'].setObjectName('ghostBtn')
        self.buttons['reveal'].setObjectName('ghostBtn')
        for key in ('rescan', 'open'):
            self.buttons[key].setProperty('primary', True)
        lay.addLayout(self.foot)
        self.hint = QLabel('Kapat düğmesi tarama bitince gelir')
        self.hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignRight)
        lay.addWidget(self.hint)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._count)
        self.set_state('scanning')

    # ---- state ----
    def set_state(self, state, detail=None):
        self.state = state
        tone = TONE[state]
        color = theme.C[TONE_TX[tone]]
        self.setProperty('tone', tone)
        self.box.setProperty('tone', tone)
        for w in (self, self.box):
            w.style().unpolish(w)
            w.style().polish(w)
        self.update()  # PopupFrame paints the toned border itself
        self.tile.setPixmap(icon_pixmap(ICON[state], color, 22))
        self.tile.setStyleSheet(f"background: {theme.faded(theme.C[tone], 0.12)}; border: 1px solid "
                                f"{theme.faded(theme.C[tone], 0.45)}; border-radius: 11px;")
        self.caption.setText(CAPTION[state])
        self.caption.setStyleSheet(f'color: {color};')
        head, text = TEXT[state]
        self.head.setText(head)
        self.detail.setText(detail or text)
        scanning = state == 'scanning'
        self.sweep.run(scanning)
        self.close_btn.setVisible(not scanning)
        self.hint.setVisible(scanning)
        self.timer_row.setVisible(state in ('scanning', 'unsure') and self.left is not None)
        shown = {'scanning': ('abort',), 'clean': ('reveal', 'open'), 'threat': ('close',), 'gone': ('close',),
                 'unsure': ('delete', 'rescan')}[state]
        for key, b in self.buttons.items():
            b.setVisible(key in shown)
        if state in ('clean', 'threat', 'gone'):
            self._tick.stop()
        self.adjustSize()

    def set_left(self, seconds):
        """Seconds until the unscanned file is deleted for good (None: not finished yet)."""
        self.left = seconds
        self._count(step=0)
        if seconds is not None and self.state in ('scanning', 'unsure'):
            self.timer_row.show()
            self._tick.start()

    def _count(self, step=1):
        if self.left is None:
            return
        self.left = max(0, self.left - step)
        self.timer.setText(f"Taranmazsa kalıcı silinir: <b style='font-family:\"{theme.MONO}\"'>"
                           f"{countdown(self.left)}</b>")

    def set_path(self, path):
        from pathlib import Path
        self.name.setText(Path(path).name)
        self.name.setToolTip(Path(path).name)
        self.path.setText(str(Path(path).parent))

    # ---- abort confirmation ----
    def _ask_abort(self):
        self.head.setText('Tarama durdurulsun ve dosya silinsin mi?')
        self.detail.setText('Dosya çöp kutusuna gitmez, geri alınamaz.')
        for key, b in self.buttons.items():
            b.setVisible(key in ('back', 'confirm'))
        self.buttons['back'].setFocus()

    def _back(self):
        self.set_state('scanning')

    # ---- window ----
    def present(self, host_center=None):
        self.adjustSize()
        if host_center is not None:
            self.move(host_center.x() - self.width() // 2, host_center.y() - self.height() // 2)
        self.show()
        self.raise_()
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 220, self.setWindowOpacity)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            return None if self.state == 'scanning' else self.close()
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.state == 'scanning':   # Alt+F4 too: the scan decides first
            e.ignore()
            return
        self._tick.stop()
        self.closed.emit()
        super().closeEvent(e)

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
