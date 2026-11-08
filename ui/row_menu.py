"""N1 (approved 8 Nov, board YeniSatir.dc.html): queue row menu (⋯ or right click: restart, priority top/up/down,
hash, remove), header column chooser, and the hash card (SHA-256, re-verify, copy). Menus are QMenu, so arrow keys,
Enter and Esc work natively."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout

from ui import motion, theme

ROW_ACTIONS = [('restart', 'Yeniden başlat', 'R'), None, ('top', 'En üste al', 'Ctrl+↑'), ('up', 'Bir yukarı', '↑'),
               ('down', 'Bir aşağı', '↓'), None, ('hash', 'Hash göster ve doğrula', 'H'), None,
               ('remove', 'Kuyruktan kaldır', 'Del')]
COLUMNS = ['İlerleme', 'Boyut', 'Hız', 'Kalan', 'Durum']  # grid cells 2..6; Dosya and actions always shown


def row_menu(parent, on_pick) -> QMenu:
    menu = QMenu(parent)
    menu.setObjectName('trayMenu')
    for entry in ROW_ACTIONS:
        if entry is None:
            menu.addSeparator()
            continue
        key, text, keys = entry
        act = QAction(f'{text}\t{keys}', menu)
        act.triggered.connect(lambda _=False, k=key: on_pick(k))
        menu.addAction(act)
    return menu


def column_menu(parent, visible: set, on_toggle) -> QMenu:
    menu = QMenu(parent)
    menu.setObjectName('trayMenu')
    title = menu.addAction('GÖRÜNEN SÜTUNLAR')
    title.setEnabled(False)
    for name in COLUMNS:
        act = QAction(name, menu, checkable=True, checked=name in visible)
        act.toggled.connect(lambda on, n=name: on_toggle(n, on))
        menu.addAction(act)
    return menu


class HashCard(QFrame):
    """Board N1 side tile: SHA-256 in mono, 'Yeniden doğrula' (busy → ✓ Eşleşti / ✕ Eşleşmedi), 'Kopyala'."""
    verify = Signal()

    def __init__(self, name: str, digest: str):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(380)
        self.digest = digest
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        cap = QLabel(f'HASH · {name[:30]}')
        cap.setProperty('role', 'lbl')
        box = QLabel(f'SHA-256 · {digest}')
        box.setObjectName('whyLine')
        box.setWordWrap(True)
        box.setFont(theme.mono(12))
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.verify_btn = QPushButton('Yeniden doğrula')
        self.verify_btn.clicked.connect(self._verify)
        copy = QPushButton('Kopyala')
        copy.setObjectName('ghostBtn')
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.digest))
        self.result = QLabel()
        self.result.setAccessibleName('Doğrulama sonucu')
        close = QPushButton('Kapat')
        close.setObjectName('ghostBtn')
        close.clicked.connect(self.close)
        for w in (self.verify_btn, copy):
            row.addWidget(w)
        row.addWidget(self.result, 1)
        row.addWidget(close)
        lay.addWidget(cap)
        lay.addWidget(box)
        lay.addLayout(row)

    def _verify(self):
        self.verify_btn.setEnabled(False)
        self.verify_btn.setText('Doğrulanıyor…')
        self.result.clear()
        self.verify.emit()

    def set_result(self, ok: bool):
        self.verify_btn.setEnabled(True)
        self.verify_btn.setText('Yeniden doğrula')
        key = 'mint_tx' if ok else 'coral_tx'
        self.result.setText('✓ Eşleşti' if ok else '✕ Eşleşmedi')
        self.result.setStyleSheet(f"color: {theme.C[key]}; font-weight: 700; font-size: 12.5px;")

    def open_over(self, anchor):
        self.adjustSize()
        g = anchor.mapToGlobal(anchor.rect().center())
        self.move(g.x() - self.width() // 2, g.y() - self.height() // 2)
        self.show()
        self.raise_()
        # top-level window: fade only, never moved per frame
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 200, self.setWindowOpacity)
