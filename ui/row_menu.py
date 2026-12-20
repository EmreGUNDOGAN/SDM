"""N1 (approved 8 Nov, board YeniSatir.dc.html): queue row menu (⋯ or right click: restart, priority top/up/down,
hash, remove), header column chooser, and the hash card (SHA-256, re-verify, copy). Menus are QMenu, so arrow keys,
Enter and Esc work natively."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QCursor, QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout

from ui import motion, theme
from ui.limits import ask_custom, fmt

ROW_ACTIONS = [('restart', 'Yeniden başlat', 'R'), None, ('top', 'En üste al', 'Ctrl+↑'), ('up', 'Bir yukarı', '↑'),
               ('down', 'Bir aşağı', '↓'), None, ('hash', 'Hash göster ve doğrula', 'H'), None,
               ('remove', 'Kuyruktan kaldır', 'Del')]
COLUMNS = ['Tarih', 'İlerleme', 'Boyut', 'Hız', 'Kalan', 'Durum']  # grid cells 2..6; Dosya and actions always shown


def _speed_submenu(menu, title, values, scale, current, record, pick, custom=False):
    """'İndirme hızı ›' / 'Gönderme hızı ›': one checked radio per value; `scale` turns the label unit into bytes/s.
    `custom` (2.0.6, download speed): + Özel…, the shared box for a value the user types (MB/s)."""
    preset = any(value * scale == current for value, _ in values)
    shown = dict(values).get(current // scale, 'Özel') if preset else f'Özel · {fmt(current / scale)}' if custom else 'Özel'
    sub = menu.addMenu(f"{title}	{shown} ›")
    sub.setObjectName('trayMenu')
    group = QActionGroup(sub)
    for value, label in values:
        act = QAction(label, sub, checkable=True, checked=value * scale == current)
        act.triggered.connect(lambda _=False, v=value * scale: (record(v), pick(v)))
        group.addAction(act)
        sub.addAction(act)
    if custom:
        act = QAction('Özel…' if preset else f'Özel · {fmt(current / scale)} MB/sn', sub, checkable=True,
                      checked=not preset)
        group.addAction(act)
        sub.addAction(act)

        def chosen(mb):
            v = round(mb * scale)
            record(v)
            pick(v)
        act.triggered.connect(lambda: ask_custom(QCursor.pos(), None if preset else current / scale, chosen))


def row_menu(parent, on_pick, item=None, limits=None) -> QMenu:
    """`item` given (2.0.2): the full menu for that row: Başlat/Durdur, Klasörü aç, İndirme hızı ›, Gönderme hızı › (torrents),
    Kaldır… . `limits` is a shared {id: {'dl': bytes/s, 'ul': bytes/s}} so the checked option survives re-opening."""
    menu = QMenu(parent)
    menu.setObjectName('trayMenu')
    if item is not None:
        from ui.tray import LIMITS, UPLOADS
        did, state = item['id'], item.get('state')
        mine = (limits if limits is not None else {}).setdefault(did, {'dl': 0, 'ul': 0})
        def plain(key, text, keys=''):
            act = menu.addAction(f'{text}	{keys}' if keys else text)
            from ui.widgets import icon_pixmap
            from PySide6.QtGui import QIcon
            icon = {'copy_link': 'link', 'play': 'play', 'pause': 'pause', 'folder': 'folder', 'remove': 'remove'}.get(key)
            if icon:
                act.setIcon(QIcon(icon_pixmap(icon, theme.C['coral_tx' if key == 'remove' else 'tx2'], 16)))
            act.triggered.connect(lambda _=False, k=key: on_pick(k))
            return act
        if state in ('paused', 'err'):
            plain('play', 'Başlat' if item.get('stopped') else 'Devam et')
        if state == 'err' and not item.get('torrent'):
            plain('refresh_url', 'Bağlantıyı yenile…')
        if state in ('down', 'wait'):
            plain('pause', 'Duraklat')
        if state in ('down', 'wait', 'paused'):
            stop = plain('stop', 'Durdur')
            stop.setEnabled(state in ('down', 'wait'))
            stop.setToolTip('İşlemi sonlandırır; indirilen dosyalar korunur.' if stop.isEnabled() else
                            'Bu indirme zaten durmuş. Devam etmek için Devam et seç.')
        menu.setToolTipsVisible(True)
        if not item.get('torrent'):
            plain('restart', 'Yeniden başlat', 'R')
        plain('folder', 'Klasörü aç' if item.get('torrent') else 'Klasörde göster')
        if not item.get('torrent'):
            plain('copy_link', 'Bağlantıyı kopyala')
        menu.addSeparator()
        _speed_submenu(menu, 'İndirme hızı', LIMITS, 1_000_000, mine['dl'], lambda v: mine.update(dl=v),
                       lambda v: on_pick(f'dl:{v}'), custom=True)
        if item.get('torrent'):
            _speed_submenu(menu, 'Gönderme hızı', UPLOADS, 1024, mine['ul'], lambda v: mine.update(ul=v),
                           lambda v: on_pick(f'ul:{v}'))
        menu.addSeparator()
        for key, text, keys in (() if item.get('torrent') else
                                (('top', 'En üste al', 'Ctrl+↑'), ('up', 'Bir yukarı', '↑'), ('down', 'Bir aşağı', '↓'))):
            plain(key, text, keys)
        plain('hash', 'Hash göster ve doğrula', 'H')
        menu.addSeparator()
        plain('remove', 'Kaldır…', 'Del')
        return menu
    for entry in ROW_ACTIONS:
        if entry is None:
            menu.addSeparator()
            continue
        key, text, keys = entry
        act = QAction(f'{text}\t{keys}', menu)
        act.triggered.connect(lambda _=False, k=key: on_pick(k))
        menu.addAction(act)
    return menu


def column_menu(parent, visible: set, on_toggle, columns=COLUMNS) -> QMenu:
    menu = QMenu(parent)
    menu.setObjectName('trayMenu')
    title = menu.addAction('GÖRÜNEN SÜTUNLAR')
    title.setEnabled(False)
    for name in columns:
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
