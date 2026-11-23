"""2.0.6 speed limits (approved draft taslak-2.0.6 sekme 2): one list everywhere — Sınırsız, 10, 5, 2 MB/sn and Özel,
a value the user types (0,5–1000 MB/sn, Turkish decimal comma). `LimitChoice` is the segment (top bar, Ayarlar,
Kuyruklar); `ask_custom` opens the small Özel box at a screen point (tray and row menus)."""
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from ui import theme
from ui.widgets import PopupFrame

PRESETS = [(0, 'Sınırsız'), (10, '10 MB/sn'), (5, '5 MB/sn'), (2, '2 MB/sn')]  # MB/s
CUSTOM = -1
LOW, HIGH = 0.5, 1000.0  # MB/s; queue_rules accepts up to 1 000 000 KB/s


def fmt(mb) -> str:
    return f'{mb:g}'.replace('.', ',')


def label(mb) -> str:
    return 'Sınırsız' if not mb else f'{fmt(mb)} MB/sn'


def parse(text):
    """'3,5' → 3.5; None unless a number from LOW to HIGH (one decimal kept)."""
    try:
        mb = round(float(str(text).strip().replace(',', '.')), 1)
    except ValueError:
        return None
    return mb if LOW <= mb <= HIGH else None


def is_preset(mb) -> bool:
    return mb in dict(PRESETS)


class LimitPopup(PopupFrame):
    """The Özel box: a number, MB/sn and Uygula; Enter applies, Esc or a click outside closes it."""
    chosen = Signal(float)

    def __init__(self, current=None):
        super().__init__(edge='line')
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(300)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        title = QLabel('Özel hız sınırı')
        title.setStyleSheet('font-weight: 700;')
        row = QHBoxLayout()
        row.setSpacing(8)
        self.field = QLineEdit(fmt(current) if current else '')
        self.field.setPlaceholderText('ör. 3,5')
        self.field.setAccessibleName('Özel hız sınırı, MB/sn')
        self.field.returnPressed.connect(self._apply)
        self.field.textEdited.connect(lambda _: self.error.setText(''))
        unit = QLabel('MB/sn')
        unit.setStyleSheet(f"color: {theme.C['tx3']};")
        ok = QPushButton('Uygula')
        ok.setProperty('primary', True)
        ok.clicked.connect(self._apply)
        row.addWidget(self.field, 1)
        row.addWidget(unit)
        row.addWidget(ok)
        self.error = QLabel('')
        self.error.setStyleSheet(f"color: {theme.C['coral_tx']}; font-size: 12px;")
        hint = QLabel('Bütün indirmelerin toplamı. Enter uygular, Esc kapatır.')
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        lay.addWidget(title)
        lay.addLayout(row)
        lay.addWidget(self.error)
        lay.addWidget(hint)

    def open_at(self, point: QPoint):
        self.adjustSize()
        self.move(point)
        self.show()
        self.field.setFocus()
        self.field.selectAll()

    def _apply(self):
        mb = parse(self.field.text())
        if mb is None:
            self.error.setText(f'{fmt(LOW)} ile {fmt(HIGH)} arasında bir sayı yaz.')
            return
        self.chosen.emit(mb)
        self.close()


_open = None  # the one Özel box on screen; Python must hold it or a parentless window is collected


def ask_custom(point: QPoint, current, on_chosen):
    """Open the Özel box at `point`; `on_chosen(mb)` runs only when the user applies a valid value."""
    global _open
    _open = LimitPopup(current)
    _open.chosen.connect(on_chosen)
    _open.open_at(point)
    return _open


class LimitChoice(QObject):
    """Sınırsız · 10 · 5 · 2 MB/sn · Özel segment. `picked(mb)` only on the user's choice; `set(mb)` mirrors a value
    from elsewhere (a custom value shows as 'Özel · 3,5')."""
    picked = Signal(float)

    def __init__(self, custom=None):
        super().__init__()
        from ui.settings_page import segmented  # settings_page imports this module
        self.seg, self.buttons = segmented(PRESETS + [(CUSTOM, 'Özel…')], self._pick)
        self.current, self.custom = 0, custom
        self.buttons[0].setChecked(True)
        self.popup = None

    def set(self, mb):
        self.current = mb
        if is_preset(mb):
            self.buttons[mb].setChecked(True)
            self.buttons[CUSTOM].setText('Özel…')
        else:
            self.custom = mb
            self.buttons[CUSTOM].setText(f'Özel · {fmt(mb)}')
            self.buttons[CUSTOM].setChecked(True)

    def _pick(self, v):
        if v != CUSTOM:
            self.set(v)
            self.picked.emit(float(v))
            return
        self.set(self.current)  # stays on the real value until a custom one is applied
        btn = self.buttons[CUSTOM]
        self.popup = ask_custom(btn.mapToGlobal(QPoint(0, btn.height() + 6)), self.custom, self._chosen)

    def _chosen(self, mb):
        self.set(mb)
        self.picked.emit(mb)
