"""N7 (approved 9 Nov, board YeniUyari.dc.html): when the queue really ends and settings ask for shutdown / sleep /
lock, a bottom-right card counts 60 s down (ring + seconds, amber in the last 10) with İptal et and Şimdi …;
it never takes focus. `queue_actions.Countdown` owns the timing and the OS call; a new download cancels it."""
from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from queue_actions import COUNTDOWN_SECONDS, Countdown
from ui import theme

TEXT = {  # action: (title, button, description)
    'shutdown': ('bilgisayar kapanacak', 'Şimdi kapat', 'Açık programlardaki kaydedilmemiş işler kaybolabilir. Süre '
                 'bitince Windows kapatılır; iptal edersen hiçbir şey olmaz.'),
    'sleep': ('bilgisayar uyuyacak', 'Şimdi uyut', 'Süre bitince bilgisayar uyku moduna geçer. Uyanınca SDM kaldığı '
              'yerden devam eder.'),
    'lock': ('oturum kilitlenecek', 'Şimdi kilitle', 'Süre bitince ekran kilitlenir; programlar açık kalır.')}
BUSY = ('down', 'wait')


class Ring(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(64, 64)
        self.left = COUNTDOWN_SECONDS

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(5, 5, 54, 54)
        p.setPen(QPen(QColor(theme.C['line']), 5))
        p.drawEllipse(r)
        pen = QPen(QColor(theme.C['amber'] if self.left <= 10 else theme.C['acc']), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, int(-360 * 16 * self.left / COUNTDOWN_SECONDS))
        p.setPen(QColor(theme.C['tx']))
        p.setFont(theme.mono(17, True))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(int(self.left)))


class QueueEndWindow(QFrame):
    def __init__(self, action, files):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(420)
        title, button, desc = TEXT[action]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(14)
        self.ring = Ring()
        self.ring.setAccessibleName('Kalan süre')
        words = QVBoxLayout()
        words.setSpacing(2)
        t = QLabel(f'Kuyruk bitti · {title}')
        t.setStyleSheet('font-size: 15px; font-weight: 700;')
        sub = QLabel(f'{files} dosya indirildi')
        sub.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        words.addWidget(t)
        words.addWidget(sub)
        head.addWidget(self.ring)
        head.addLayout(words, 1)
        body = QLabel(desc)
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 13px;")
        foot = QHBoxLayout()
        self.cancel_btn = QPushButton('İptal et')
        self.now_btn = QPushButton(button)
        self.now_btn.setProperty('primary', True)
        foot.addWidget(self.cancel_btn, 1)
        foot.addWidget(self.now_btn, 1)
        lay.addLayout(head)
        lay.addWidget(body)
        lay.addLayout(foot)

    def set_left(self, seconds):
        self.ring.left = seconds
        self.ring.setAccessibleDescription(f'{int(seconds)} saniye kaldı')
        self.ring.update()

    def present(self):
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 28, area.bottom() - self.height() - 28)
        self.show()


class QueueEndLink(QObject):
    """Busy (something downloading or waiting) -> idle with a finished file in between = the queue ended."""

    def __init__(self, window, link, settings, shell, countdown=None):
        super().__init__(window)
        self.link, self.settings, self.shell = link, settings, shell
        self.countdown = countdown or Countdown()
        self.card = None
        self.busy = False
        self.previous_states = {}
        self.completed = set()
        self.timer = QTimer(self, interval=250, timeout=self._tick)
        self.timer.start()

    def _tick(self):
        items = self.link.items
        states = {i['id']: i['state'] for i in items}
        busy = any(state in BUSY for state in states.values())
        if busy and not self.busy:
            self.completed.clear()
        self.completed.update(did for did,state in states.items()
                              if state == 'done' and self.previous_states.get(did) in BUSY)
        done = {did for did,state in states.items() if state == 'done'}
        if busy and self.card is not None:
            self.cancel()  # a new download: the end-of-queue action no longer applies
        elif self.busy and not busy and self.completed & done:
            self._arm(len(self.completed & done))
        self.busy = busy
        self.previous_states = states
        if self.card is not None:
            left = self.countdown.remaining()
            self.card.set_left(left or 0)
            result = self.countdown.tick()
            if result is not None:
                self._done(result)

    def _arm(self, files):
        action = self.settings.get('queue_end_action', 'none')
        if action not in TEXT:
            return
        self.countdown.arm(action)
        self.action = action
        self.card = QueueEndWindow(action, files)
        self.card.cancel_btn.clicked.connect(self.cancel)
        self.card.now_btn.clicked.connect(self.now)
        self.card.present()

    def cancel(self):
        self.countdown.cancel()
        self._close()

    def now(self):
        self.countdown.cancel()
        self._done(self.countdown.execute(self.action))

    def _done(self, result):
        accepted, message = result
        self._close()
        if not accepted:
            self.shell._say('Kuyruk bitti', message)

    def _close(self):
        if self.card is not None:
            self.card.close()
            self.card = None
