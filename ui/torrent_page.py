"""2.0.2 · Torrent page (approved board G7cyVSFsuymkdgMWLypFWn): torrents live here, Kuyruk keeps ordinary downloads.
Torrent-specific columns (↓/↑ rate, connected / known peers), a summary line, the same row menu as Kuyruk."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ui import theme
from ui.row_menu import row_menu

COLUMNS = ['Torrent', 'İlerleme', 'Boyut', '↓ İndirme', '↑ Gönderme', 'Eşler', 'Kalan', 'Durum']
FILTERS = {'Tümü': None, 'Sürenler': {'down', 'wait'}, 'Bitenler': {'done'}, 'Duraklatılanlar': {'paused'}}
STATE_TEXT = {'down': 'İndiriliyor', 'wait': 'Sırada', 'paused': 'Duraklatıldı', 'done': 'Tamamlandı', 'err': 'Hata'}
STATE_COLOR = {'down': 'acc_tx', 'wait': 'amber', 'paused': 'tx3', 'done': 'mint_tx', 'err': 'coral_tx'}
META = 'Torrent · bilgiler alınıyor'  # name given while the magnet's file list is still being fetched
FRACTION = Qt.ItemDataRole.UserRole


def size_text(mib):
    return f'{mib / 1024:.1f} GB' if mib >= 1024 else f'{mib:.0f} MB'


def rate_text(bps):
    if bps <= 0:
        return '—'
    return f'{bps / 1e6:.1f} MB/sn' if bps >= 1e6 else f'{bps / 1000:.0f} KB/sn'


def eta_text(seconds):
    if seconds is None or seconds <= 0:
        return '—'
    seconds = int(seconds)
    return f'{seconds} sn' if seconds < 60 else f'{seconds // 60} dk' if seconds < 3600 else f'{seconds // 3600} sa'


class BarDelegate(QStyledItemDelegate):
    """Thin progress bar + percent, drawn from the item's FRACTION."""

    def paint(self, painter, option, index):
        frac = index.data(FRACTION) or 0.0
        state = index.data(Qt.ItemDataRole.UserRole + 1) or 'down'
        r = option.rect.adjusted(8, 0, -8, 0)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(r.left(), r.center().y() - 6, r.width(), 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.C['track']))
        painter.drawRoundedRect(track, 2.5, 2.5)
        color = theme.C['mint'] if state == 'done' else theme.C['tx3'] if state == 'paused' else \
            theme.C['amber'] if state == 'wait' else theme.C['acc']
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * max(0.0, min(1.0, frac)), 5), 2.5, 2.5)
        painter.setPen(QColor(theme.C['tx3']))
        painter.drawText(QRectF(r.left(), track.bottom() + 1, r.width(), 14), Qt.AlignmentFlag.AlignLeft, f'%{int(frac * 100)}')
        painter.restore()

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        hint.setHeight(46)
        return hint


class TorrentPage(QWidget):
    row_action = Signal(int, str)
    toggle_theme = Signal()
    add_magnet = Signal()
    open_file = Signal(str)

    def __init__(self):
        super().__init__()
        self.filter, self.items, self.row_limits = 'Tümü', [], {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(12)
        top = QHBoxLayout()
        title = QLabel('Torrent')
        title.setStyleSheet('font-size: 18px; font-weight: 600;')
        self.summary = QLabel()
        self.summary.setFont(theme.mono(12))
        self.summary.setProperty('role', 'muted')
        top.addWidget(title)
        top.addSpacing(12)
        top.addWidget(self.summary)
        top.addStretch(1)
        file_btn = QPushButton('.torrent dosyası aç')
        file_btn.clicked.connect(self._pick_file)
        magnet = QPushButton('＋ Magnet ekle')
        magnet.setObjectName('primary')
        magnet.clicked.connect(self.add_magnet.emit)
        top.addWidget(file_btn)
        top.addWidget(magnet)
        lay.addLayout(top)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chips = {}
        for name in FILTERS:
            b = QPushButton(name)
            b.setCheckable(True)
            b.setChecked(name == self.filter)
            b.setAccessibleName(f'Torrent filtresi: {name}')
            b.clicked.connect(lambda _=False, n=name: self.set_filter(n))
            chips.addWidget(b)
            self.chips[name] = b
        chips.addStretch(1)
        lay.addLayout(chips)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setItemDelegateForColumn(1, BarDelegate(self.table))
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(COLUMNS)):
            head.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        head.setMinimumSectionSize(110)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.table, 1)
        self.empty = QLabel('Henüz torrent yok. Magnet bağlantısını yapıştır ya da bir .torrent dosyası aç.')
        self.empty.setProperty('role', 'muted')
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.empty)

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '.torrent dosyası seç', '', 'Torrent (*.torrent)')
        if path:
            self.open_file.emit(path)

    def set_filter(self, name):
        self.filter = name
        for n, b in self.chips.items():
            b.setChecked(n == name)
        self.show_items(self.items)

    def show_items(self, items):
        """`items`: queue item dicts with torrent=True (ui.engine_link.item)."""
        self.items = list(items)
        self._restyle()
        down = [i for i in items if i['state'] == 'down']
        self.summary.setText(f"↓ {rate_text(sum(i.get('speed', 0) * 1e6 for i in down))}   "
                             f"↑ {rate_text(sum(i.get('up', 0) for i in items))}   "
                             f"eş {sum(i.get('peers', 0) for i in items)}")
        allowed = FILTERS[self.filter]
        shown = [i for i in items if allowed is None or i['state'] in allowed]
        selected = self._selected_id()
        self.table.setRowCount(len(shown))
        for row, it in enumerate(shown):
            meta = it['name'] == META
            frac = it['done'] / it['size'] if it['size'] else 0.0
            speed = it.get('speed', 0) * 1e6
            eta = (it['size'] - it['done']) * 1048576 / speed if it['state'] == 'down' and speed else None
            cells = [it['name'] if not meta else 'Magnet · dosya listesi bekleniyor', '',
                     '—' if meta else (size_text(it['size']) if it['state'] == 'done'
                                       else f"{size_text(it['done'])} / {size_text(it['size'])}"),
                     rate_text(speed) if it['state'] == 'down' else '—',
                     rate_text(it.get('up', 0)) if it['state'] == 'down' else '—',
                     f"{it.get('peers', 0)} / {it.get('peers_known', 0)}" if it['state'] == 'down' else '—',
                     eta_text(eta), 'Bilgi alınıyor' if meta else it.get('chip') or STATE_TEXT[it['state']]]
            for col, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.ItemDataRole.UserRole + 2, it['id'])
                if col == 1:
                    cell.setData(FRACTION, frac)
                    cell.setData(Qt.ItemDataRole.UserRole + 1, 'wait' if meta else it['state'])
                if col in (2, 3, 4, 5, 6):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    cell.setFont(theme.mono(12))
                if col == 3:
                    cell.setForeground(QColor(theme.C['acc_tx']))
                elif col == 4:
                    cell.setForeground(QColor(theme.C['mint_tx']))
                elif col == 7:
                    cell.setForeground(QColor(theme.C['amber' if meta else STATE_COLOR[it['state']]]))
                self.table.setItem(row, col, cell)
            if it['id'] == selected:
                self.table.selectRow(row)
        self.empty.setVisible(not shown)
        self.table.setVisible(bool(shown))

    def _restyle(self):
        """Colours come from the live theme, so a light/dark flip is picked up on the next refresh."""
        c = theme.C
        self.table.setStyleSheet(
            f"QTableWidget {{ background: transparent; border: 0; color: {c['tx']}; outline: 0; }}"
            f"QHeaderView::section {{ background: transparent; color: {c['tx3']}; border: 0; border-bottom: 1px solid {c['line']};"
            f" padding: 8px 10px; font-size: 10.5px; font-weight: 700; }}"
            f"QTableWidget::item {{ border-bottom: 1px solid {c['line']}; padding: 0 8px; }}"
            f"QTableWidget::item:selected {{ background: {c['card2']}; }}")

    def _selected_id(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        item = self.table.item(rows[0].row(), 0) if rows else None
        return item.data(Qt.ItemDataRole.UserRole + 2) if item else None

    def _menu(self, pos):
        cell = self.table.itemAt(pos)
        if cell is None:
            return
        did = cell.data(Qt.ItemDataRole.UserRole + 2)
        it = next((i for i in self.items if i['id'] == did), None)
        if it is not None:
            self.table.selectRow(cell.row())
            row_menu(self, lambda k: self.row_action.emit(did, k), item=it, limits=self.row_limits).popup(QCursor.pos())
