"""Shared download list: the Queue and Torrent pages use the same widgets and layout."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)
from ui import motion, theme
from ui.row_menu import COLUMNS, column_menu, row_menu
from ui.widgets import ChevronBar, ElideLabel, Ring, Sparkline, StackBar, WeekBars, icon_pixmap, tile

CHIP = {'down': 'İndiriliyor', 'paused': 'Duraklatıldı', 'err': 'Bağlantı koptu', 'done': 'Tamamlandı',
        'wait': 'Sırada'}
CHIP_COLOR = {'down': 'acc_tx', 'paused': 'amber', 'err': 'coral_tx', 'done': 'mint_tx', 'wait': 'tx3'}
KIND_ICON = {'video': 'video', 'music': 'note', 'file': 'file', 'stream': 'stream'}
FILTERS = {'Tümü': None, 'Sürenler': {'down', 'wait', 'paused'}, 'Bitenler': {'done'}, 'Hatalar': {'err'}, 'Duraklatıldı': {'paused'}, 'İndiriliyor': {'down'}, 'Sırada': {'wait'}}
TYPES = ['Tümü', 'Video', 'Müzik', 'Belge', 'Arşiv', 'Program', 'Diğer']  # N8; item['cat'] from the file name
ALL_QUEUES = 'Tüm kuyruklar'
from ui.limits import PRESETS as LIMITS  # 2.0.6: one list everywhere, every choice with its unit
# board 3b grid; None = flexible name column. Size is 124 not 112: the browser lets "1.12 GB / 1.80 GB"
# overflow into the 12 px gap, Qt clips it, so the column carries that overflow itself.
COLS = (28, None, 104, 150, 124, 74, 58, 92, 72)  # 2.0.4: Tarih after Dosya
TORRENT_COLS = (28, None, 104, 150, 124, 92, 92, 62, 58, 92, 72)  # 2.0.5: Tarih here too
LINE_MIBS = 25.0  # board 3b: ring = total / 25 MB/s (line capacity; a setting later)
DEFAULT_SETTINGS = dict(par=2, conn=16, limit=0, clip=True, done_toast=True, verify=True,
                        look='dark', anim=True, minimized=False, autostart=True, details=True, donewin=True, done_close=True,
                        auto_scan=True, dup=True, prevent_sleep=True, quick_video=False, default_quality='best',
                        separate_srt=False, torrent_up=0,
                        disk=True, lang='tr', dir='', cats=False, cat_dirs={}, idle_limit=False, idle_min=2, end='none',
                        cap=True, bypass='alt', pause='none', pause_saved='none', exts=[], skip_exts=[], sites=[], hud=False, hud_corner='br', hud_size='normal', sound=False, sound_name='droplet',
                        auto_update=False, sponsorblock='off', chapters=True, server_date=False, extract=False, extract_dir='')  # N6 page keys; page_data.settings_values gives the real ones
ACTION_TIPS = {'pause': 'Duraklat', 'play': 'Devam et', 'retry': 'Tekrar dene', 'folder': 'Klasörde göster',
               'remove': 'Listeden kaldır'}


def fmt_size(mib: float) -> str:
    if mib >= 1000:
        return f'{mib / 1000:.2f} GB'
    if mib >= 1:
        return f'{mib:.0f} MB'
    if mib >= 1/1024:
        return f'{mib*1024:.0f} KB'
    return f'{max(0, int(mib*1024*1024))} B'


def fmt_time(sec: float) -> str:
    if not sec or sec <= 0:
        return '—'
    m, r = int(sec // 60), int(round(sec % 60))
    return f'{m // 60}s {m % 60}dk' if m >= 60 else f'{m}:{r:02d}'


def row_actions(state: str) -> list:
    first = {'down': ['pause'], 'wait': ['pause'], 'paused': ['play'], 'err': ['retry'], 'done': ['folder']}
    return first.get(state, []) + ['remove']


def fmt_added(stamp) -> str:
    """'2026-11-12 14:20:05' -> 'Bugün 14:20' / 'Dün 22:41' / '8 Kas' (2.0.4 Tarih sütunu)."""
    import datetime as dt
    try:
        when = dt.datetime.strptime(str(stamp)[:19], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return '—'
    days = (dt.date.today() - when.date()).days
    if days == 0:
        return f'Bugün {when:%H:%M}'
    if days == 1:
        return f'Dün {when:%H:%M}'
    month = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')[when.month - 1]
    return f'{when.day} {month}' + ('' if when.year == dt.date.today().year else f' {when.year}')


def lbl(text: str) -> QLabel:
    w = QLabel(text.replace('i', 'İ').upper())   # Turkish capitals: Tarih -> TARİH, İndirme -> İNDİRME
    w.setProperty('role', 'lbl')
    return w


def mono_label(px, bold=False, color='tx') -> QLabel:
    w = QLabel()
    w.setFont(theme.mono(px, bold))
    w.setStyleSheet(f"color: {theme.C[color]};")
    return w


def icon_button(key, tip, size=30, icon=16, danger=False) -> QToolButton:
    b = QToolButton()
    b.setObjectName('ib')
    b.setFixedSize(size, size)
    b.setIconSize(QSize(icon, icon))
    b.setIcon(QIcon(icon_pixmap(key, theme.C['tx2'], icon)))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    if danger:
        b.setProperty('danger', True)
    return b


def grid_row(widgets, parent: QWidget, widths=COLS) -> QHBoxLayout:
    """Lay cells out on the COLS grid (gap 12, padding 0 12)."""
    lay = QHBoxLayout(parent)
    lay.setContentsMargins(12, 0, 12, 0)
    lay.setSpacing(12)
    for width, w in zip(widths, widgets):
        if width:
            w.setFixedWidth(width)
            lay.addWidget(w)
        else:
            w.setMinimumWidth(0)
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lay.addWidget(w, 1)
    return lay


class QueueRow(QFrame):
    action = Signal(int, str)  # download id, action key
    opened = Signal(int)       # row clicked → detail drawer (E2)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(self.id)
        super().mousePressEvent(e)

    def set_selected(self, on: bool):
        self.setProperty('sel', on)
        self.style().unpolish(self)
        self.style().polish(self)

    def __init__(self, item: dict, torrent=False):
        super().__init__()
        self.torrent = torrent
        self.setObjectName('qrow')
        self.setMinimumHeight(52 if torrent else 82)
        self.id = item['id']
        self.kind = QLabel()
        self.kind.setObjectName('kind')
        self.kind.setFixedSize(28, 28 if torrent else 42)
        self.kind.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lock = QLabel(self.kind)   # 2.0.5 Kara kutu badge (taslak sekme 3)
        self.lock.setStyleSheet(f"background: {theme.C['amber']}; border-radius: 7px;")
        self.lock.setPixmap(icon_pixmap('lock', '#1A1405', 9))
        self.lock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lock.setGeometry(14, 14, 14, 14)
        self.lock.hide()
        name_box = QWidget()
        nb = QVBoxLayout(name_box)
        nb.setContentsMargins(0, 0, 0, 0)
        nb.setSpacing(1)
        self.name = ElideLabel()
        self.name.setObjectName('nm')
        self.site = ElideLabel()
        self.site.setObjectName('site')
        if not torrent:
            self.name.setStyleSheet('font-size: 15px; font-weight: 600;')
            self.site.setStyleSheet('font-size: 12px;')
            nb.setSpacing(3)
        nb.addStretch(1)  # name + site sit together in the middle (board .nm/.site, no gap)
        nb.addWidget(self.name)
        nb.addWidget(self.site)
        nb.addStretch(1)
        prog = QWidget()
        pl = QVBoxLayout(prog)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(4)
        self.bar = ChevronBar()
        self.pct = mono_label(11, color='tx2')
        pl.addStretch(1)
        pl.addWidget(self.pct)
        pl.addWidget(self.bar)
        pl.addStretch(1)
        self.date = mono_label(12, color='tx2')   # 2.0.4 taslak B: when it was added
        self.size = mono_label(12, color='tx2')
        self.speed = mono_label(12, color='tx2')
        self.eta = mono_label(12, color='tx2')
        chip_box = QWidget()
        cb = QHBoxLayout(chip_box)
        cb.setContentsMargins(0, 0, 0, 0)
        self.chip = QLabel()
        self.chip.setFixedHeight(24)
        cb.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        cb.addStretch(1)
        self.acts = QWidget()
        self.acts_layout = QHBoxLayout(self.acts)
        self.acts_layout.setContentsMargins(0, 0, 0, 0)
        self.acts_layout.setSpacing(1)
        self.cells = [self.kind, name_box, prog, self.size, self.speed, self.eta, chip_box, self.acts]
        if torrent:
            self.upload, self.peers = mono_label(12, color='tx2'), mono_label(12, color='tx2')
            self.cells[5:5] = [self.upload, self.peers]
        self.cells[2:2] = [self.date]
        grid_row(self.cells, self, TORRENT_COLS if torrent else COLS)
        self._shown_actions = None
        self.state = None
        self.update_item(item)

    def _build_actions(self, state):
        keys = row_actions(state)
        if keys == self._shown_actions:
            return
        self._shown_actions = keys
        while self.acts_layout.count():
            w = self.acts_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.acts_layout.addStretch(1)
        for key in keys:
            b = icon_button(key, ACTION_TIPS[key], 30, 14, danger=key == 'remove')
            b.setObjectName('rowAct')
            b.clicked.connect(lambda _=False, k=key: self.action.emit(self.id, k))
            self.acts_layout.addWidget(b)
        more = icon_button('more', 'Satır menüsü', 30, 14)
        more.setObjectName('rowAct')
        more.clicked.connect(lambda: self.action.emit(self.id, 'menu'))
        self.acts_layout.addWidget(more)

    def contextMenuEvent(self, e):
        self.action.emit(self.id, 'menu')

    def update_item(self, it: dict):
        self.item = it  # N8 filters read queue / cat / name / site
        st = it['state']
        self.kind.setPixmap(icon_pixmap(KIND_ICON.get(it.get('kind', 'file'), 'file'), theme.C['tx2'], 15))
        self.name.setText(it['name'])
        self.site.setText(' · '.join(filter(None, (it['site'], it.get('fmt')))))
        frac = it['done'] / it['size'] if it['size'] else 0
        self.bar.set_progress(frac, st, it.get('speed', 0))
        self.pct.setText(f'{int(frac * 100)}%')
        self.size.setText(fmt_size(it['size']) if st == 'done' else f"{fmt_size(it['done'])} / {fmt_size(it['size'])}")
        speed = it.get('speed', 0)
        self.speed.setText(f'{speed:.1f} MB/sn' if st == 'down' else '—')
        if self.torrent:
            upload = it.get('up', 0)
            self.upload.setText(f'{upload/1e6:.1f} MB/sn' if upload >= 1e6 else f'{upload/1000:.0f} KB/sn' if upload else '—')
            self.peers.setText(f"{it.get('peers', 0)} / {it.get('peers_known', 0)}")
        self.eta.setText(fmt_time((it['size'] - it['done']) / speed) if st == 'down' and speed else '—')
        self.date.setText(fmt_added(it.get('added')))
        self.date.setToolTip(it.get('added') or '')
        col = theme.C[CHIP_COLOR[st]]
        meta = self.torrent and it['name'].startswith('Torrent ·')
        self.chip.setText('Durduruldu' if it.get('stopped') else 'Bilgi alınıyor' if meta else it.get('chip') or CHIP[st])
        self.chip.setToolTip(it.get('msg', ''))
        locked = st == 'done' and 'blackbox' in it
        self.lock.setVisible(locked)
        self.eta.setToolTip('')
        if locked:   # 2.0.5 Kara kutu: shut until scanned clean; the time left before it is deleted for good
            left = it['blackbox'] or 0
            col = theme.C['amber']
            self.chip.setText('Taranıyor' if it.get('blackbox_scan') else 'Kara kutu')
            self.chip.setToolTip('Taranana kadar açılamaz; taranmazsa süre bitince kalıcı silinir.')
            self.eta.setText(f'{left // 3600} sa {left % 3600 // 60} dk')   # Kalan: time until it is deleted
            self.eta.setToolTip('Taranmazsa bu süre bitince kalıcı silinir.')
        self.chip.setStyleSheet(f'color: {col}; border: none; padding: 0;'
                                'font-size: 10.5px; font-weight: 700;')
        if st != self.state:
            self.state = st
            self.setProperty('err', st == 'err')
            self.style().unpolish(self)
            self.style().polish(self)
        self._build_actions(st)


class HeaderRow(QFrame):
    def __init__(self, torrent=False):
        super().__init__()
        self.setObjectName('hrow')
        self.setFixedHeight(32)
        tail = QWidget()
        tl = QHBoxLayout(tail)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addStretch(1)
        self.columns_btn = icon_button('columns', 'Sütunları seç', 28, 14)  # N1 column chooser
        tl.addWidget(self.columns_btn)
        titles = ('Torrent', 'Tarih', 'İlerleme', 'Boyut', '↓ İndirme', '↑ Gönderme', 'Eşler', 'Kalan', 'Durum') if torrent else (
            'Dosya', 'Tarih', 'İlerleme', 'Boyut', 'Hız', 'Kalan', 'Durum')
        self.cells = [QWidget()] + [lbl(t) for t in titles] + [tail]
        grid_row(self.cells, self, TORRENT_COLS if torrent else COLS)


class QueuePage(QWidget):
    clear_done = Signal()
    retry_failed = Signal()
    opened = Signal(int)
    remove_selected = Signal(tuple)
    pick_torrent = Signal()
    row_action = Signal(int, str)  # restart / top / up / down / hash / remove / pause / play / retry / folder / refresh_url
    manage_queues = Signal()       # N8 queue menu → N10
    move_to_queue = Signal(str)    # N8: the selected row goes to the queue shown

    def __init__(self, torrent=False):
        super().__init__()
        self.torrent_mode = torrent
        self.column_names = ['Tarih', 'İlerleme', 'Boyut', '↓ İndirme', '↑ Gönderme', 'Eşler', 'Kalan', 'Durum'] if torrent else COLUMNS
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 16)
        outer.setSpacing(12)
        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        outer.addWidget(left, 999)
        self.side = self._side()
        outer.addWidget(self.side, 1, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(self._kpis())
        if not torrent:
            heading = QHBoxLayout()
            title = QLabel('İndirmeler')
            title.setStyleSheet('font-size: 25px; font-weight: 700;')
            heading.addWidget(title)
            heading.addStretch()
            self.expanded = QPushButton('Ayrıntılı istatistikler')
            self.expanded.setCheckable(True)
            self.expanded.toggled.connect(self.side.setVisible)
            for widget in self.tiles[2:]:
                self.expanded.toggled.connect(widget.setVisible)
                widget.hide()
            self.side.hide()
            heading.addWidget(self.expanded)
            lay.insertLayout(0, heading)
        self.filter_bar = self._qhead()
        lay.addLayout(self.filter_bar)
        lay.addLayout(self._qfilter())
        table = QFrame()
        table.setObjectName('table')
        self.rows_layout = QVBoxLayout(table)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(0)
        self.header = HeaderRow(torrent)
        self.header.columns_btn.clicked.connect(self._column_menu)
        self.rows_layout.addWidget(self.header)
        self.rows_layout.addStretch(1)
        self.visible_columns = set(self.column_names)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(table)
        lay.addWidget(scroll, 1)
        lay.addLayout(self._foot())
        self.rows = {}
        from ui.list_controls import ListControls
        self.controls = ListControls(self, lay)

    # ---- KPI tiles (board .kpis: 5 equal columns, gap 10) ----
    def _kpis(self):
        kpis = QGridLayout()
        kpis.setSpacing(10)
        self.tiles = []
        f, l = tile('Toplam hız')
        self.total = QLabel()
        self.spark = Sparkline()
        if self.torrent_mode:
            l.addWidget(self.total)
            l.addWidget(self.spark)
        else:
            speed = QHBoxLayout()
            speed.addWidget(self.total)
            self.spark.setFixedHeight(46)
            self.spark.setToolTip('Toplam indirme hızı · Son 60 saniye')
            speed.addWidget(self.spark, 1)
            l.addLayout(speed)
        self.tiles.append(f)
        f, l = tile('Kuyruk' if self.torrent_mode else 'Etkin indirme')
        counts = QHBoxLayout()
        counts.setSpacing(12)
        self.count_labels = {}
        for key, caption, color in (('down', 'süren', 'acc_tx'), ('wait', 'sırada', 'tx2'), ('err', 'hata', 'coral_tx')):
            col = QVBoxLayout()
            col.setSpacing(1)
            n = mono_label(20, True, color)
            c = QLabel(caption)
            c.setObjectName('countCap')
            col.addWidget(n)
            col.addWidget(c)
            counts.addLayout(col)
            self.count_labels[key] = n
        if not self.torrent_mode:
            for key, caption in (('paused', 'duraklatıldı'), ('done', 'tamamlandı')):
                col = QVBoxLayout()
                n = mono_label(20, True, 'mint_tx' if key == 'done' else 'amber')
                col.addWidget(n)
                col.addWidget(QLabel(caption))
                counts.addLayout(col)
                self.count_labels[key] = n
        if self.torrent_mode:
            counts.addStretch(1)
        l.addLayout(counts)
        self.tiles.append(f)
        self.kpi = {}
        for key, label in (('eta', 'Kalan süre'), ('today', 'Bugün'), ('disk', 'Disk · D:')):
            f, l = tile(label)
            v = QLabel()
            sub = QLabel()
            sub.setObjectName('ks')
            l.addWidget(v)
            if key == 'disk':
                self.disk_bar = ChevronBar(5)
                l.addSpacing(4)
                l.addWidget(self.disk_bar)
            else:
                l.addWidget(sub)
            l.addStretch(1)
            self.kpi[key] = (v, sub)
            self.tiles.append(f)
        for i, t in enumerate(self.tiles):
            if self.torrent_mode:
                kpis.addWidget(t, 0, i)
                kpis.setColumnStretch(i, 1)
            elif i < 2:
                kpis.addWidget(t, 0, i * 3, 1, 3)
            else:
                kpis.addWidget(t, 1, (i - 2) * 2, 1, 2)
        for t in self.tiles:
            t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return kpis

    def _qhead(self):
        head = QHBoxLayout()
        head.setSpacing(8)
        self.tab_group = QButtonGroup(self)
        self.tab_buttons = {}
        self.filter = 'Tümü'
        labels = (('Tümü', 'Sürenler', 'Bitenler', 'Hatalar') if self.torrent_mode else
                  ('Tümü', 'İndiriliyor', 'Duraklatıldı', 'Sırada', 'Bitenler', 'Hatalar'))
        for i, label in enumerate(labels):
            b = QPushButton(label)
            b.setProperty('tab', True)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, k=label: self.set_filter(k))
            self.tab_group.addButton(b)
            self.tab_buttons[label] = b
            head.addWidget(b)
        head.addStretch(1)
        self.retry_all_btn = QPushButton('Hatalıları yeniden dene')
        self.retry_all_btn.setObjectName('retryAllBtn')
        self.retry_all_btn.clicked.connect(self.retry_failed.emit)
        self.retry_all_btn.hide()
        head.addWidget(self.retry_all_btn)
        self.schedule_btn = icon_button('clock', 'Kuyruğu zamanla')  # N2
        self.tools_btn = icon_button('tools', 'Araçlar')  # N3
        head.addWidget(self.schedule_btn)
        head.addWidget(self.tools_btn)
        if self.torrent_mode:
            pick = icon_button('file', 'Torrent dosyası aç')
            pick.clicked.connect(self.pick_torrent.emit)
            head.addWidget(pick)
        clear = QPushButton('Bitenleri temizle')
        clear.clicked.connect(self.clear_done.emit)
        head.addWidget(clear)
        return head

    def _qfilter(self):
        """N8 (approved 9 Nov): queue picker (with Kuyrukları yönet / Seçiliyi taşı), search, type chips."""
        row = QHBoxLayout()
        row.setSpacing(8)
        self.queue_names, self.queue = ['Ana kuyruk'], ALL_QUEUES
        self.row_limits = {}  # 2.0.2 row menu: id -> {'dl': bytes/s, 'ul': bytes/s}, shared with the Torrent page
        self.queue_btn = QPushButton(ALL_QUEUES)
        self.queue_btn.setObjectName('smallBtn')
        self.queue_btn.setAccessibleName('Kuyruk seç')
        self.queue_btn.clicked.connect(self._queue_menu)
        row.addWidget(self.queue_btn)
        self.search = QLineEdit()
        self.search.setObjectName('searchBox')
        self.search.setPlaceholderText('Dosya veya site ara')
        self.search.setAccessibleName('Kuyrukta ara')
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(230)
        self.search.textChanged.connect(lambda _: self.set_filter(self.filter))
        row.addWidget(self.search, 1)
        self.type = 'Tümü'
        self.type_group = QButtonGroup(self)
        self.type_buttons = {}
        for label in TYPES:
            b = QPushButton(label)
            b.setObjectName('dayPill')
            b.setCheckable(True)
            b.setChecked(label == 'Tümü')
            b.clicked.connect(lambda _=False, k=label: self._set_type(k))
            self.type_group.addButton(b)
            self.type_buttons[label] = b
            row.addWidget(b)
        row.addStretch(1)
        return row

    def set_queues(self, names):
        self.queue_names = list(names)
        if self.queue not in self.queue_names:
            self.pick_queue(ALL_QUEUES)

    def pick_queue(self, name):
        self.queue = name
        self.queue_btn.setText(name)
        self.set_filter(self.filter)

    def _queue_menu(self):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setObjectName('trayMenu')
        for name in [ALL_QUEUES] + self.queue_names:
            n = sum(1 for r in self.rows.values() if name == ALL_QUEUES or r.item.get('queue') == name)
            act = menu.addAction(f'{name}\t{n}')
            act.setCheckable(True)
            act.setChecked(name == self.queue)
            act.triggered.connect(lambda _=False, k=name: self.pick_queue(k))
        menu.addSeparator()
        menu.addAction('Kuyrukları yönet…').triggered.connect(self.manage_queues.emit)
        move = menu.addAction('Seçiliyi bu kuyruğa taşı')
        move.setEnabled(self.queue != ALL_QUEUES)
        move.triggered.connect(lambda: self.move_to_queue.emit(self.queue))
        self.queue_menu = menu
        menu.popup(self.queue_btn.mapToGlobal(self.queue_btn.rect().bottomLeft()))

    def _set_type(self, key):
        self.type = key
        self.set_filter(self.filter)

    def _matches(self, row, state=True, kind=True):
        it = getattr(row, 'item', {})
        text = self.search.text().strip().lower()
        return ((not state or FILTERS[self.filter] is None or row.state in FILTERS[self.filter])
                and (not kind or self.type == 'Tümü' or it.get('cat') == self.type)
                and (self.queue == ALL_QUEUES or it.get('queue') == self.queue)
                and (not text or text in f"{it.get('name', '')} {it.get('site', '')}".lower()))

    def _foot(self):
        foot = QHBoxLayout()
        foot.setContentsMargins(4, 2, 4, 0)
        foot.setSpacing(14)
        self.foot_labels = {}
        for key, caption in (('ext', 'Eklenti'), ('conn', 'Bağlantı/dosya'), ('par', 'Aynı anda'), ('dir', 'Klasör')):
            w = QLabel()
            w.setObjectName('foot')
            self.foot_labels[key] = (w, caption)
            foot.addWidget(w)
        self.sleep_pill = QLabel('Uyku koruması açık')
        self.sleep_pill.setObjectName('sleepPill')
        self.sleep_pill.setToolTip('İndirme sürerken bilgisayar uyku moduna geçmez.')
        self.sleep_pill.hide()
        foot.addWidget(self.sleep_pill)
        foot.addStretch(1)
        self.version = QLabel()
        self.version.setObjectName('foot')
        self.version.setFont(theme.mono(11))
        foot.addWidget(self.version)
        return foot

    # ---- side panel (board aside.side: 300–360 px, gap 12) ----
    def _side(self):
        side = QWidget()
        side.setMinimumWidth(300)
        side.setMaximumWidth(360)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        # ring tile: ring left, three stacked facts right (no tile title — as the board)
        f = QFrame()
        f.setProperty('role', 'tile')
        row = QHBoxLayout(f)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(14)
        self.ring = Ring()
        row.addWidget(self.ring)
        facts = QVBoxLayout()
        facts.setSpacing(8)
        self.line_pct = mono_label(18, True)
        self.peak = mono_label(13, color='tx2')
        self.limit = mono_label(13, color='tx2')
        for caption, value in (('Hat kullanımı', self.line_pct), ('Bugünkü tepe', self.peak), ('Sınır', self.limit)):
            box = QVBoxLayout()
            box.setSpacing(0)
            box.addWidget(lbl(caption))
            box.addWidget(value)
            facts.addLayout(box)
        row.addLayout(facts, 1)
        s.addWidget(f)
        # week tile: title left, total right; bars below
        f = QFrame()
        f.setProperty('role', 'tile')
        wl = QVBoxLayout(f)
        wl.setContentsMargins(14, 12, 14, 12)
        wl.setSpacing(0)
        head = QHBoxLayout()
        head.addWidget(lbl('Son 7 gün'))
        head.addStretch(1)
        self.week_total = mono_label(12, color='tx2')
        head.addWidget(self.week_total)
        wl.addLayout(head)
        self.week = WeekBars()
        wl.addWidget(self.week)
        s.addWidget(f)
        # sites tile
        f, l = tile('Kaynak siteler · 30 gün')
        l.addSpacing(6)
        self.site_bar = StackBar()
        l.addWidget(self.site_bar)
        l.addSpacing(6)
        self.site_rows = QVBoxLayout()
        self.site_rows.setSpacing(6)
        l.addLayout(self.site_rows)
        s.addWidget(f)
        # types tile
        f, l = tile('Türler · 30 gün')
        l.addSpacing(6)
        self.type_row = QHBoxLayout()
        self.type_row.setSpacing(8)
        l.addLayout(self.type_row)
        l.addSpacing(10)
        self.facts_rows = QVBoxLayout()
        self.facts_rows.setSpacing(0)
        l.addLayout(self.facts_rows)
        s.addWidget(f)
        s.addStretch(1)
        return side

    # ---- data in ----
    def set_filter(self, key):
        self.filter = key
        for row in self.rows.values():
            row.setVisible(self._matches(row))
        for k, b in self.tab_buttons.items():  # each count keeps the other filters (queue, search, type)
            n = sum(1 for r in self.rows.values() if self._matches(r, state=False)
                    and (FILTERS[k] is None or r.state in FILTERS[k]))
            caption = 'Tamamlandı' if k == 'Bitenler' and not self.torrent_mode else k
            b.setText(f'{caption}  {n}')
            if not self.torrent_mode and k in ('Sırada', 'Hatalar'):
                b.setVisible(bool(n) or key == k)
        if hasattr(self, 'controls'):
            self.controls.refresh()
        for k, b in self.type_buttons.items():
            n = sum(1 for r in self.rows.values() if self._matches(r, kind=False)
                    and (k == 'Tümü' or getattr(r, 'item', {}).get('cat') == k))
            b.setText(f'{k}  {n}')

    def show_stats(self, total_mibs, peak_mibs, week, limit_mibs=0):
        frac = min(1.0, total_mibs / LINE_MIBS)
        self.ring.set_value(frac, f'{total_mibs:.1f}')
        self.line_pct.setText(f'{round(frac * 100)}%')
        self.peak.setText(f'{peak_mibs:.1f} MB/sn')
        self.limit.setText(f'{limit_mibs} MB/sn' if limit_mibs else 'Yok')
        self.week.set_days(week)
        self.week_total.setText(f'{sum(v for _, v in week):.1f} GB')

    def show_breakdown(self, sites, types, success_pct, avg_mibs=None, biggest_mib=None):
        """sites: [(name, gb, pct)]; types: [(label, count)]."""
        keys = ['acc', 'mint', 'amber', 'tx3']
        self.site_bar.set_parts([(pct, keys[i % 4]) for i, (_, _, pct) in enumerate(sites)])
        for lay in (self.site_rows, self.type_row, self.facts_rows):
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        for i, (name, gb, pct) in enumerate(sites):
            row = QFrame()
            row.setObjectName('legendRow')
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 3, 4, 3)
            rl.setSpacing(8)
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {theme.C[keys[i % 4]]}; border-radius: 3px;")
            n = QLabel(name)
            n.setObjectName('legendName')
            g = mono_label(11, color='tx3')
            g.setText(f'{gb:.0f} GB')
            p = mono_label(12, True)
            p.setText(f'{pct}%')
            rl.addWidget(dot)
            rl.addWidget(n, 1)
            rl.addWidget(g)
            rl.addWidget(p)
            self.site_rows.addWidget(row)
        for label, count in types:
            box = QFrame()
            box.setObjectName('typeBox')
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            bl.setSpacing(2)
            bl.addWidget(lbl(label))
            v = mono_label(17, True)
            v.setText(f'{count:,}'.replace(',', '.'))
            bl.addWidget(v)
            self.type_row.addWidget(box, 1)
        facts = [('Başarı oranı', f'%{success_pct:.1f}'.replace('.', ','), True)]
        if avg_mibs is not None:
            facts.append(('Ortalama hız', f'{avg_mibs:.1f} MB/sn'.replace('.', ','), False))
        if biggest_mib is not None:
            facts.append(('En büyük dosya', fmt_size(biggest_mib).replace('.', ','), False))
        for i, (caption, value, pill) in enumerate(facts):
            row = QFrame()
            row.setObjectName('okRowFirst' if i == 0 else 'okRow')
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 5, 0, 5)
            c = QLabel(caption)
            c.setStyleSheet('font-size: 12px;')
            v = mono_label(12, pill, 'mint_tx' if pill else 'tx2')
            v.setText(value)
            if pill:
                v.setObjectName('pillOk')
            rl.addWidget(c)
            rl.addStretch(1)
            rl.addWidget(v)
            self.facts_rows.addWidget(row)

    @staticmethod
    def _value(number: str, unit: str = '') -> str:
        u = (f"<span style='font-family:\"Segoe UI\"; font-size:11px; font-weight:600; color:{theme.C['tx3']}'>"
             f"&nbsp;{unit}</span>") if unit else ''
        return (f"<span style='font-family:\"{theme.MONO}\"; font-size:22px; font-weight:700; color:{theme.C['tx']}'>"
                f"{number}</span>{u}")

    def show_items(self, items, history=(), today_gb=0, disk_free_gb=0, yesterday_gb=None, disk_used_frac=None):
        live = {it['id'] for it in items}
        for did in set(self.rows)-live:
            row = self.rows.pop(did)
            self.rows_layout.removeWidget(row)
            self.controls.drop(did)
            row.deleteLater()
        down = [i for i in items if i['state'] == 'down']
        total = sum(i['speed'] for i in down)
        self.total.setText(self._value(f'{total:.1f}'.replace('.', ','), 'MB/sn'))
        self.spark.set_values(history)
        self.count_labels['down'].setText(str(len(down)))
        if self.torrent_mode:
            self.count_labels['wait'].setText(str(sum(i['state'] in ('wait', 'paused') for i in items)))
        self.count_labels['err'].setText(str(sum(i['state'] == 'err' for i in items)))
        if not self.torrent_mode:
            for state in ('paused', 'wait', 'done'):
                self.count_labels[state].setText(str(sum(i['state'] == state for i in items)))
        self.retry_all_btn.setVisible(any(i['state'] == 'err' for i in items))
        left = sum(i['size'] - i['done'] for i in items if i['state'] in ('down', 'wait', 'paused'))
        v, sub = self.kpi['eta']
        v.setText(self._value(fmt_time(left / total) if total else '—'))
        sub.setText(f"<span style='font-family:\"{theme.MONO}\"'>{fmt_size(left)}</span> kaldı")
        v, sub = self.kpi['today']
        v.setText(self._value(f'{today_gb:.1f}', 'GB'))
        if yesterday_gb:
            change = (today_gb - yesterday_gb) / yesterday_gb * 100
            color = theme.C['mint_tx'] if change >= 0 else theme.C['coral_tx']
            sub.setText(f"<b style='color:{color}'>{change:+.0f}%</b> düne göre")
        v, _ = self.kpi['disk']
        v.setText(self._value(f'{disk_free_gb:.0f}', 'GB boş'))
        if disk_used_frac is not None:
            self.disk_bar.set_progress(disk_used_frac, 'done')
        for it in items:
            row = self.rows.get(it['id'])
            if row is None:
                row = self.rows[it['id']] = QueueRow(it, self.torrent_mode)
                row.opened.connect(self.controls.open_row)
                row.action.connect(self._row_action)
                self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
                self._apply_columns(row)
                self.controls.add_row(row)
            else:
                row.update_item(it)
        self.set_filter(self.filter)

    # ---- N1: row menu, priority order, column chooser ----
    def _row_action(self, item_id, key):
        if key != 'menu':
            self.row_action.emit(item_id, key)
            return
        from PySide6.QtGui import QCursor
        row = self.rows.get(item_id)
        row_menu(self, lambda k: self._picked(item_id, k), item=row.item if row else None,
                 limits=self.row_limits).popup(QCursor.pos())

    def _picked(self, item_id, key):
        if key in ('top', 'up', 'down'):
            if self.controls.sort_key:
                self.controls.sort_key = None
                for index, old in enumerate(self.rows.values(), 1):
                    self.rows_layout.insertWidget(index, old)
            row = self.rows[item_id]
            i = self.rows_layout.indexOf(row)
            j = 1 if key == 'top' else max(1, min(self.rows_layout.count() - 2, i + (-1 if key == 'up' else 1)))
            self.rows_layout.insertWidget(j, row)
            self.controls.refresh()
        self.row_action.emit(item_id, key)

    def _column_menu(self):
        btn = self.header.columns_btn
        column_menu(self, self.visible_columns, self._toggle_column, self.column_names).popup(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _toggle_column(self, name, on):
        (self.visible_columns.add if on else self.visible_columns.discard)(name)
        for w in [self.header, *self.rows.values()]:
            self._apply_columns(w)

    def _apply_columns(self, w):
        for i, name in enumerate(self.column_names, start=2):
            w.cells[i].setVisible(name in self.visible_columns)

    def show_footer(self, ext_connected, conns, parallel, folder, version, sleep_guard=False):
        ok = theme.C['mint_tx'] if ext_connected else theme.C['coral_tx']
        values = {'ext': f"<b style='color:{ok}'>{'bağlı' if ext_connected else 'bağlı değil'}</b>",
                  'conn': f"<b style='font-family:\"{theme.MONO}\"'>{conns}</b>",
                  'par': f"<b style='font-family:\"{theme.MONO}\"'>{parallel}</b>",
                  'dir': f'<b>{folder}</b>'}
        for key, (w, caption) in self.foot_labels.items():
            w.setText(f'{caption}: {values[key]}')
        self.sleep_pill.setVisible(bool(sleep_guard))
        self.version.setText(f'SDM {version}')
