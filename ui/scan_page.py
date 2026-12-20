"""E6 · Sayfa tarayıcı (approved board Tarayici.dc.html): own header (title, name filter, theme), scan card with
radar + progress, type filters with counts, minimum-size segment, "select visible", auto-fill card grid
(220 px min, 96 px thumbnail, checkbox, type tag, name, meta + size) and a sticky selection bar."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.detail_drawer import Placeholder
from ui.settings_page import segmented
from ui.widgets import ChevronBar, ElideLabel, Radar, icon_pixmap

FOUND = [
    ('video', 'Açılış konuşması', 'MP4', 1080, 'video · 1080p · 18:20'),
    ('video', 'Panel 1 — Yapay zekâ', 'MP4', 1420, 'video · 1080p · 52:10'),
    ('video', 'Panel 2 — Güvenlik', 'WEBM', 980, 'video · 720p · 44:02'),
    ('stream', 'Canlı yayın kaydı', 'M3U8', 2600, 'akış · 1080p · HLS'),
    ('audio', 'Söyleşi — ses kaydı', 'MP3', 64, 'ses · 192 kb/sn'),
    ('audio', 'Kapanış müziği', 'OGG', 7, 'ses · 160 kb/sn'),
    ('doc', 'Sunum — Panel 1', 'PDF', 12, 'belge · 48 sayfa'),
    ('doc', 'Program kitapçığı', 'PDF', 3, 'belge · 16 sayfa'),
    ('img', 'Salon fotoğrafı 01', 'JPG', 4.2, 'resim · 4032×3024'),
    ('img', 'Salon fotoğrafı 02', 'JPG', 3.8, 'resim · 4032×3024'),
    ('img', 'Afiş', 'PNG', 1.1, 'resim · 1600×2263'),
    ('arc', 'Tüm sunumlar', 'ZIP', 186, 'arşiv · 14 dosya'),
    ('img', 'Logo', 'SVG', 0.02, 'resim · vektör'),
    ('img', 'favicon', 'ICO', 0.01, 'resim · 32×32'),
]
TYPES = [('all', 'Tümü'), ('video', 'Video'), ('stream', 'Akış'), ('audio', 'Ses'), ('img', 'Resim'),
         ('doc', 'Belge'), ('arc', 'Arşiv')]
MINS = [(0, 'Hepsi'), (1, '≥ 1 MB'), (50, '≥ 50 MB')]


def fmt_size(mb):
    if not mb:
        return '—'  # a scanned link: size unknown until download
    return f'{mb / 1000:.2f} GB' if mb >= 1000 else f'{mb:.0f} MB' if mb >= 1 else f'{max(1, round(mb * 1000))} KB'


class Card(QFrame):
    toggled_by_user = Signal(int)

    def __init__(self, idx, item):
        super().__init__()
        self.idx = idx
        kind, name, ext, mb, meta = item
        self.setObjectName('scanCard')
        self.setProperty('on', False)
        self.setMinimumSize(220, 150)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.thumb = QLabel(f"[{meta.split(' · ')[0]}]")
        self.thumb.setObjectName('scanThumb')
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setFixedHeight(96)
        lay.addWidget(self.thumb)
        inf = QVBoxLayout()
        inf.setContentsMargins(11, 9, 11, 9)
        inf.setSpacing(3)
        self.name = ElideLabel(name)
        self.name.setObjectName('scanName')
        row = QHBoxLayout()
        m = QLabel(meta)
        m.setObjectName('scanMeta')
        self.size_lbl = s = QLabel(fmt_size(mb))
        s.setFont(theme.mono(11))
        s.setStyleSheet(f"color: {theme.C['tx3']};")
        row.addWidget(m)
        row.addStretch(1)
        row.addWidget(s)
        inf.addWidget(self.name)
        inf.addLayout(row)
        lay.addLayout(inf)
        self.cb = QLabel(self)
        self.cb.setFixedSize(22, 22)
        self.cb.move(8, 8)
        self.tag = QLabel(ext, self)
        self.tag.setObjectName('scanTag')
        self.tag.setFont(theme.mono(10, True))
        self.tag.adjustSize()
        for c in (self.thumb, self.name, m, s, self.cb, self.tag):
            c.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.mb, self.kind = mb, kind
        self._paint_cb()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.tag.move(self.width() - self.tag.width() - 8, 8)

    def _paint_cb(self):
        on = bool(self.property('on'))
        self.cb.setStyleSheet(
            f"background: {theme.C['acc'] if on else theme.C['card']}; border-radius: 7px; "
            f"border: 1.5px solid {theme.C['acc'] if on else theme.C['tx3']};")
        self.cb.setPixmap(icon_pixmap('check', theme.C['on_acc'], 13) if on else icon_pixmap('check', 'transparent', 13))
        self.cb.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_on(self, on):
        self.setProperty('on', on)
        self.style().unpolish(self)
        self.style().polish(self)
        self._paint_cb()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.toggled_by_user.emit(self.idx)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.toggled_by_user.emit(self.idx)
        else:
            super().keyPressEvent(e)


class FlowGrid(QWidget):
    """Board .grid: repeat(auto-fill, minmax(220px, 1fr)), gap 10 — columns follow the width."""

    def __init__(self):
        super().__init__()
        self.cards = []

    def set_cards(self, cards):
        for c in self.cards:
            c.setParent(None)
        self.cards = cards
        for c in cards:
            c.setParent(self)
            c.show()
        self.relayout()

    def _cols(self, w):
        return max(1, int((w + 10) // (220 + 10)))

    def relayout(self):
        w = max(self.width(), 220)
        cols = self._cols(w)
        cw = (w - 10 * (cols - 1)) / cols
        for i, c in enumerate(self.cards):
            r, k = divmod(i, cols)
            c.setGeometry(int(k * (cw + 10)), r * (150 + 10), int(cw), 150)
        rows = (len(self.cards) + cols - 1) // cols
        self.setMinimumHeight(rows * 160)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()


class ScanPage(QWidget):
    add_selected = Signal(list)
    rescan = Signal()
    toggle_theme = Signal()

    def __init__(self):
        super().__init__()
        self.found, self.filter, self.min, self.selected, self.q = 0, 'all', 1, set(), ''
        self.quality = 'En iyi'
        self.folder = ''
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(16, 12, 16, 16)
        body.setSpacing(12)
        outer.addWidget(content, 1)
        body.addWidget(self._scan_card())
        row = QHBoxLayout()
        row.setSpacing(6)
        self.tab_group = QButtonGroup(self)
        self.tabs = {}
        for key, label in TYPES:
            b = QPushButton(label)
            b.setProperty('tab', True)
            b.setCheckable(True)
            b.setChecked(key == 'all')
            b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            self.tab_group.addButton(b)
            self.tabs[key] = b
            row.addWidget(b)
        row.addStretch(1)
        seg, self.min_buttons = segmented(MINS, self.set_min)
        seg.setAccessibleName('En az boyut')
        self.min_buttons[1].setChecked(True)
        row.addWidget(seg)
        self.sel_all = QPushButton('Görünenleri seç')
        self.sel_all.clicked.connect(self.select_visible)
        row.addWidget(self.sel_all)
        body.addLayout(row)
        self.grid = FlowGrid()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid)
        body.addWidget(scroll, 1)
        self.bar = self._sel_bar()
        body.addWidget(self.bar)
        self.bar.hide()
        self.items, self.urls = FOUND, []
        self.set_items(FOUND, reveal=False)  # the board's sample until a page scan arrives

    def set_items(self, items, urls=(), reveal=True):
        """Real links from the browser's page scan (F1b): `items` as FOUND rows, `urls` in the same order."""
        self.items, self.urls, self.selected = list(items), list(urls), set()
        for c in getattr(self, 'cards', []):
            c.setParent(None)
        self.cards = [Card(i, it) for i, it in enumerate(self.items)]
        for c in self.cards:
            c.toggled_by_user.connect(self.toggle)
        if urls:  # sizes are unknown until download; a size filter would hide every link
            self.min = 0
            self.min_buttons[0].setChecked(True)
        if reveal:
            self.set_found(len(self.items))
        else:
            self.relist()

    def _header(self):
        from ui.main_window import icon_button
        top = QFrame()
        top.setObjectName('top')
        top.setFixedHeight(62)
        lay = QHBoxLayout(top)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        title = QLabel('Sayfa tarayıcı')
        title.setObjectName('h1')
        lay.addWidget(title)
        lay.addStretch(1)
        box = QFrame()
        box.setObjectName('searchWrap')
        box.setFixedSize(240, 38)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(12, 0, 12, 0)
        bl.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(icon_pixmap('search', theme.C['tx3'], 15))
        self.search = QLineEdit()
        self.search.setObjectName('search')
        self.search.setPlaceholderText('Ada göre süz')
        self.search.setAccessibleName('Sonuçlarda ara')
        self.search.textChanged.connect(self._typed)
        bl.addWidget(icon)
        bl.addWidget(self.search, 1)
        lay.addWidget(box)
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        return top

    def _scan_card(self):
        f = QFrame()
        f.setProperty('role', 'tile')
        lay = QHBoxLayout(f)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        self.radar = Radar()
        lay.addWidget(self.radar, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        mid = QVBoxLayout()
        mid.setSpacing(2)
        cap = QLabel('TARANACAK SAYFA')
        cap.setProperty('role', 'lbl')
        self.source = url = QLineEdit()
        url.setObjectName('inp')
        url.setPlaceholderText('https://site.example/koleksiyon')
        url.setAccessibleName('Taranacak sayfanın adresi')
        url.returnPressed.connect(self.rescan.emit)
        self.status = QLabel()
        self.status.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        self.progress = ChevronBar(6)
        self.progress.setMaximumWidth(420)
        mid.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        mid.addWidget(cap)
        mid.addWidget(url)
        mid.addWidget(self.status)
        mid.addSpacing(6)
        mid.addWidget(self.progress)
        lay.addLayout(mid)
        lay.addStretch(1)
        self.again = again = QPushButton('Tara')
        again.clicked.connect(self.rescan.emit)
        again.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lay.addWidget(again, 0, Qt.AlignmentFlag.AlignVCenter)
        return f

    def _sel_bar(self):
        bar = QFrame()
        bar.setObjectName('savebar')
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(8)
        self.sel_text = QLabel()
        self.sel_text.setObjectName('saveText')
        lay.addWidget(self.sel_text, 1)
        qseg, self.qual_buttons = segmented(
            [('En iyi', 'En iyi'), ('1080p', '1080p'), ('720p', '720p'), ('MP3 320', 'MP3 320')], self._set_quality)
        qseg.setAccessibleName('Video kalitesi')
        self.qual_buttons['En iyi'].setChecked(True)
        lay.addWidget(qseg)
        self.folder_btn = QPushButton('Klasör…')
        self.folder_btn.setObjectName('saveGhost')
        self.folder_btn.clicked.connect(self._pick_folder)
        lay.addWidget(self.folder_btn)
        clear = QPushButton('Seçimi temizle')
        clear.setObjectName('saveGhost')
        clear.clicked.connect(self.clear_selection)
        add = QPushButton('Kuyruğa ekle')
        add.setProperty('primary', True)
        from PySide6.QtGui import QIcon
        add.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        add.clicked.connect(lambda: self.add_selected.emit(sorted(self.selected)))
        lay.addWidget(clear)
        lay.addWidget(add)
        return bar

    def _set_quality(self, val):
        self.quality = val

    def set_folder(self, folder):
        self.folder = folder or ''
        if hasattr(self, 'folder_btn'):
            import os
            leaf = os.path.basename(self.folder.rstrip('\\/')) if self.folder else ''
            self.folder_btn.setText(f'Klasör: {leaf[:16]}' if leaf else 'Klasör…')
            self.folder_btn.setToolTip(self.folder)

    def _pick_folder(self):
        picked = QFileDialog.getExistingDirectory(self, 'Klasör seç', self.folder or '')
        if picked:
            self.set_folder(picked)

    def update_size(self, idx, mb):
        """2.0.10 O: update a card's size once background HEAD probe resolves Content-Length."""
        if 0 <= idx < len(self.items) and mb > 0:
            kind, name, ext, _old, meta = self.items[idx]
            self.items[idx] = (kind, name, ext, mb, meta)
            if idx < len(self.cards):
                self.cards[idx].mb = mb
                self.cards[idx].size_lbl.setText(fmt_size(mb))
            if idx in self.selected:
                self._bar()

    # ---- data / state ----
    def set_found(self, n):
        self.found = n
        scanning = n < len(self.items)
        self.radar.set_scanning(scanning)
        hidden = sum(1 for it in self.items[:n] if it[3] < self.min)
        self.status.setText(f'Taranıyor… {n} dosya bulundu' if scanning
                            else f'{len(self.items)} dosya bulundu · {hidden} küçük dosya gizlendi')
        self.progress.set_progress(n / max(1, len(self.items)), 'down' if scanning else 'done', 6.0)
        self.relist()

    def _visible(self):
        q = self.q.lower()
        return [i for i in range(self.found)
                if (self.filter == 'all' or self.items[i][0] == self.filter) and self.items[i][3] >= self.min
                and q in self.items[i][1].lower()]

    def relist(self):
        vis = self._visible()
        for i, c in enumerate(self.cards):
            c.set_on(i in self.selected)
        self.grid.set_cards([self.cards[i] for i in vis])
        for key, b in self.tabs.items():
            n = sum(1 for i in range(self.found) if key == 'all' or self.items[i][0] == key)
            b.setText(f'{dict(TYPES)[key]}  {n}')
        all_on = bool(vis) and all(i in self.selected for i in vis)
        self.sel_all.setText('Görünenleri bırak' if all_on else 'Görünenleri seç')
        self._bar()

    def _bar(self):
        sel = [i for i in self.selected if i < self.found]
        self.bar.setVisible(bool(sel))
        if sel:
            self.sel_text.setText(f"{len(sel)} dosya seçildi · {fmt_size(sum(self.items[i][3] for i in sel))}")
            motion.rise_in([self.bar])

    def set_filter(self, key):
        self.filter = key
        self.relist()

    def set_min(self, v):
        self.min = v
        self.set_found(self.found)

    def _typed(self, text):
        self.q = text
        self.relist()

    def toggle(self, idx):
        self.selected ^= {idx}
        self.relist()

    def select_visible(self):
        vis = self._visible()
        if all(i in self.selected for i in vis):
            self.selected -= set(vis)
        else:
            self.selected |= set(vis)
        self.relist()

    def clear_selection(self):
        self.selected.clear()
        self.relist()
