"""Main window, approved board "3b · Ana pencere" (first slice: rail, top bar, KPI tiles, queue table).

Data arrives as plain dicts shaped like engine_contract events; this module never imports the engine.
"""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.widgets import ChevronBar, Rail, Ring, Sparkline, StackBar, WeekBars, icon_pixmap, tile

from ui.settings_page import SettingsPage  # noqa: E402

DEFAULT_SETTINGS = dict(par=2, conn=16, limit=0, clip=True, done_toast=True, verify=True, sleep_after=False,
                        look='dark', anim=True)
FILTERS = {'Tümü': None, 'Sürenler': {'down', 'wait', 'paused'}, 'Bitenler': {'done'}, 'Hatalar': {'err'}}

LINE_MIBS = 119.0  # 1000 Mbps line; ring shows share of it (setting later)

PAGES = [('queue', 'Kuyruk'), ('history', 'Geçmiş'), ('music', 'Müzik'), ('scan', 'Tarayıcı'),
         ('stats', 'İstatistik'), ('settings', 'Ayarlar')]
CHIP = {'down': 'İndiriliyor', 'paused': 'Duraklatıldı', 'err': 'Hata', 'done': 'Tamamlandı', 'wait': 'Sırada'}
CHIP_COLOR = {'down': 'acc_tx', 'paused': 'amber', 'err': 'coral_tx', 'done': 'mint_tx', 'wait': 'tx3'}


def fmt_size(mib: float) -> str:
    return f'{mib / 1024:.2f} GB' if mib >= 1024 else f'{mib:.0f} MB'


ACTION_TIPS = {'pause': 'Duraklat', 'play': 'Devam et', 'retry': 'Tekrar dene', 'folder': 'Klasörde göster',
               'remove': 'Listeden kaldır'}


def row_actions(state: str) -> list:
    """Which buttons a row shows, by state (canvas 3b)."""
    first = {'down': ['pause'], 'wait': ['pause'], 'paused': ['play'], 'err': ['retry'], 'done': ['folder']}
    return first.get(state, []) + ['remove']


class QueueRow(QFrame):
    action = Signal(int, str)  # download id, action key

    def __init__(self, item: dict):
        super().__init__()
        self.setObjectName('qrow')
        self.setFixedHeight(52)
        g = QHBoxLayout(self)
        g.setContentsMargins(12, 0, 12, 0)
        g.setSpacing(12)
        names = QVBoxLayout()
        names.setSpacing(1)
        self.name = QLabel()
        self.name.setStyleSheet('font-weight: 600;')
        self.site = QLabel()
        self.site.setProperty('role', 'muted')
        self.site.setStyleSheet('font-size: 11px;')
        names.addWidget(self.name)
        names.addWidget(self.site)
        g.addLayout(names, 5)
        # fixed column widths (canvas 3b grid) keep every row aligned
        prog_box = QWidget()
        prog_box.setFixedWidth(160)
        prog = QVBoxLayout(prog_box)
        prog.setContentsMargins(0, 0, 0, 0)
        prog.setSpacing(4)
        prog.addStretch(1)
        self.bar = ChevronBar()
        self.pct = QLabel()
        self.pct.setFont(theme.mono(11))
        prog.addWidget(self.bar)
        prog.addWidget(self.pct)
        prog.addStretch(1)
        g.addWidget(prog_box)
        self.size = QLabel()
        self.speed = QLabel()
        self.size.setFixedWidth(150)
        self.speed.setFixedWidth(84)
        for w in (self.size, self.speed):
            w.setFont(theme.mono(12))
        g.addWidget(self.size)
        g.addWidget(self.speed)
        chip_box = QWidget()
        chip_box.setFixedWidth(100)
        cb = QHBoxLayout(chip_box)
        cb.setContentsMargins(0, 0, 0, 0)
        self.chip = QLabel()
        self.chip.setFixedHeight(20)
        cb.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        g.addWidget(chip_box)
        self.acts = QWidget()
        self.acts.setFixedWidth(72)
        self.acts_layout = QHBoxLayout(self.acts)
        self.acts_layout.setContentsMargins(0, 0, 0, 0)
        self.acts_layout.setSpacing(2)
        g.addWidget(self.acts)
        self.id = item['id']
        self._shown_actions = None
        self.update_item(item)

    def _build_actions(self, state):
        keys = row_actions(state)
        if keys == self._shown_actions:
            return
        self._shown_actions = keys
        while self.acts_layout.count():
            self.acts_layout.takeAt(0).widget().deleteLater()
        self.acts_layout.addStretch(1)
        for key in keys:
            b = QToolButton()
            b.setObjectName('rowAct')
            b.setIcon(QIcon(icon_pixmap(key, theme.C['coral_tx' if key == 'remove' else 'tx2'], 15)))
            b.setIconSize(QSize(15, 15))
            b.setFixedSize(30, 30)
            b.setToolTip(ACTION_TIPS[key])
            b.setAccessibleName(ACTION_TIPS[key])
            if key == 'remove':
                b.setProperty('danger', True)
            b.clicked.connect(lambda _=False, k=key: self.action.emit(self.id, k))
            self.acts_layout.addWidget(b)

    def update_item(self, it: dict):
        self.name.setText(it['name'])
        self.site.setText(f"{it['site']} · {it.get('fmt', '')}")
        frac = it['done'] / it['size'] if it['size'] else 0
        self.bar.set_progress(frac, it['state'], it.get('speed', 0))
        self.pct.setText(f'{frac * 100:.0f}%')
        self.size.setText(fmt_size(it['size']) if it['state'] == 'done'
                          else f"{fmt_size(it['done'])} / {fmt_size(it['size'])}")
        self.speed.setText(f"{it['speed']:.1f} MB/sn" if it['state'] == 'down' else '—')
        col = theme.C[CHIP_COLOR[it['state']]]
        self.chip.setText(CHIP[it['state']])
        self.chip.setStyleSheet(f'color: {col}; border: 1px solid {col}; border-radius: 9px; padding: 1px 8px;'
                                'font-size: 10.5px; font-weight: 700;')
        self.state = it['state']
        self._build_actions(it['state'])


class QueuePage(QWidget):
    def __init__(self):
        super().__init__()
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 16)
        outer.setSpacing(12)
        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        outer.addWidget(left, 1)
        outer.addWidget(self._side())
        kpis = QGridLayout()
        kpis.setSpacing(10)
        self.tiles = []
        # KPI tiles exactly as board 3b: big mono value + small muted unit, one detail line or graphic below
        f, l = tile('Toplam hız')
        self.total = QLabel()
        self.spark = Sparkline()
        l.addWidget(self.total)
        l.addWidget(self.spark)
        self.tiles.append(f)
        f, l = tile('Kuyruk')
        counts = QHBoxLayout()
        counts.setSpacing(14)
        self.count_labels = {}
        for key, caption, color in (('down', 'süren', 'acc_tx'), ('wait', 'sırada', 'tx2'), ('err', 'hata', 'coral_tx')):
            col = QVBoxLayout()
            col.setSpacing(0)
            n = QLabel()
            n.setFont(theme.mono(20, True))
            n.setStyleSheet(f"color: {theme.C[color]};")
            c = QLabel(caption)
            c.setProperty('role', 'muted')
            c.setStyleSheet('font-size: 10.5px; font-weight: 600;')
            col.addWidget(n)
            col.addWidget(c)
            counts.addLayout(col)
            self.count_labels[key] = n
        counts.addStretch(1)
        l.addLayout(counts)
        self.tiles.append(f)
        self.kpi = {}
        for key, label in (('eta', 'Kalan süre'), ('today', 'Bugün'), ('disk', 'Disk · D:')):
            f, l = tile(label)
            v = QLabel()
            sub = QLabel()
            sub.setProperty('role', 'muted')
            sub.setStyleSheet('font-size: 11px;')
            l.addWidget(v)
            if key == 'disk':
                self.disk_bar = ChevronBar(5)
                l.addSpacing(6)
                l.addWidget(self.disk_bar)
                l.addStretch(1)
            else:
                l.addWidget(sub)
            self.kpi[key] = (v, sub)
            self.tiles.append(f)
        for i, t in enumerate(self.tiles):
            kpis.addWidget(t, 0, i)
            kpis.setColumnStretch(i, 1)  # five equal columns (board 3b)
            t.setMinimumWidth(0)
            t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addLayout(kpis)
        tabs = QHBoxLayout()
        self.tab_group = QButtonGroup(self)
        self.tab_buttons = {}
        self.filter = 'Tümü'
        for i, label in enumerate(FILTERS):
            b = QPushButton(label)
            b.setProperty('tab', True)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, k=label: self.set_filter(k))
            self.tab_group.addButton(b)
            self.tab_buttons[label] = b
            tabs.addWidget(b)
        tabs.addStretch(1)
        lay.addLayout(tabs)
        table = QFrame()
        table.setProperty('role', 'tile')
        self.rows_layout = QVBoxLayout(table)
        self.rows_layout.setContentsMargins(0, 4, 0, 4)
        self.rows_layout.setSpacing(0)
        self.rows_layout.addStretch(1)  # rows stack at the top, never stretch
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(table)
        lay.addWidget(scroll, 1)
        self.rows = {}

    def _side(self):
        side = QWidget()
        side.setFixedWidth(320)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        f, l = tile('Hat kullanımı')
        row = QHBoxLayout()
        self.ring = Ring()
        row.addWidget(self.ring)
        info = QVBoxLayout()
        self.peak = QLabel()
        self.peak.setFont(theme.mono(13))
        self.limit = QLabel('Sınır: yok')
        self.limit.setProperty('role', 'muted')
        info.addStretch(1)
        info.addWidget(self.peak)
        info.addWidget(self.limit)
        info.addStretch(1)
        row.addLayout(info)
        l.addLayout(row)
        s.addWidget(f)
        f, l = tile('Son 7 gün')
        self.week = WeekBars()
        l.addWidget(self.week)
        s.addWidget(f)
        f, l = tile('Kaynak siteler · 30 gün')
        self.site_bar = StackBar()
        l.addWidget(self.site_bar)
        self.site_rows = QVBoxLayout()
        self.site_rows.setSpacing(4)
        l.addLayout(self.site_rows)
        s.addWidget(f)
        f, l = tile('Türler · 30 gün')
        self.type_row = QHBoxLayout()
        l.addLayout(self.type_row)
        self.success = QLabel()
        self.success.setFont(theme.mono(12))
        l.addWidget(self.success)
        s.addWidget(f)
        s.addStretch(1)
        self.side_tiles = [w for w in side.findChildren(QFrame) if w.property('role') == 'tile']
        return side

    def set_filter(self, key):
        self.filter = key
        allowed = FILTERS[key]
        for row in self.rows.values():
            row.setVisible(allowed is None or row.state in allowed)
        counts = {k: sum(1 for r in self.rows.values() if v is None or r.state in v) for k, v in FILTERS.items()}
        for k, b in self.tab_buttons.items():
            b.setText(f'{k}  {counts[k]}')

    def show_stats(self, total_mibs, peak_mibs, week):
        self.ring.set_value(total_mibs / LINE_MIBS, f'{total_mibs / LINE_MIBS * 100:.0f}%')
        self.peak.setText(f'Tepe: {peak_mibs:.1f} MB/sn')
        self.week.set_days(week)

    def show_breakdown(self, sites, types, success_pct):
        """sites: [(name, gb)]; types: [(label, count)]."""
        keys = ['acc', 'mint', 'amber', 'tx3']
        self.site_bar.set_parts([(gb, keys[i % 4]) for i, (_, gb) in enumerate(sites)])
        for lay in (self.site_rows, self.type_row):
            while lay.count():
                lay.takeAt(0).widget().deleteLater()
        total = sum(gb for _, gb in sites) or 1
        for i, (name, gb) in enumerate(sites):
            row = QLabel(f"<span style='color:{theme.C[keys[i % 4]]}'>■</span>&nbsp; {name}"
                         f"<span style='color:{theme.C['tx3']}'>&nbsp;·&nbsp;{gb:.0f} GB · {gb / total * 100:.0f}%</span>")
            self.site_rows.addWidget(row)
        for label, n in types:
            box = QLabel(f"<span style='color:{theme.C['tx3']};font-size:10px;font-weight:800'>{label.upper()}</span>"
                         f"<br><span style='font-family:\"{theme.MONO}\";font-size:17px;font-weight:700'>{n:,}</span>"
                         .replace(',', '.'))
            box.setStyleSheet(f"background:{theme.C['card2']};border:1px solid {theme.C['line']};"
                              'border-radius:10px;padding:6px 10px;')
            self.type_row.addWidget(box)
        self.success.setText(f'Başarı oranı  %{success_pct:.1f}'.replace('.', ','))

    @staticmethod
    def _value(number: str, unit: str = '') -> str:
        """Big mono number + small muted unit (rich text, colours from the theme)."""
        u = (f"<span style='font-family:\"Segoe UI\"; font-size:11px; font-weight:600; color:{theme.C['tx3']}'>"
             f"&nbsp;{unit}</span>") if unit else ''
        return (f"<span style='font-family:\"{theme.MONO}\"; font-size:22px; font-weight:700; color:{theme.C['tx']}'>"
                f"{number}</span>{u}")

    def show_items(self, items, history, today_gb, disk_free_gb, yesterday_gb=None, disk_used_frac=None):
        down = [i for i in items if i['state'] == 'down']
        total = sum(i['speed'] for i in down)
        self.total.setText(self._value(f'{total:.1f}', 'MB/sn'))
        self.spark.set_values(history)
        self.count_labels['down'].setText(str(len(down)))
        self.count_labels['wait'].setText(str(sum(i['state'] in ('wait', 'paused') for i in items)))
        self.count_labels['err'].setText(str(sum(i['state'] == 'err' for i in items)))
        left = sum(i['size'] - i['done'] for i in items if i['state'] in ('down', 'wait', 'paused'))
        eta = left / total if total else 0
        v, sub = self.kpi['eta']
        v.setText(self._value(f'{int(eta // 60)}:{int(eta % 60):02d}' if total else '—'))
        sub.setText(f'{fmt_size(left)} kaldı')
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
                row = self.rows[it['id']] = QueueRow(it)
                self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
            else:
                row.update_item(it)
        self.set_filter(self.filter)


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('root')
        self.setWindowTitle('Stenwick Download Manager')
        self.resize(1440, 900)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.rail = Rail(PAGES)
        outer.addWidget(self.rail)
        main = QVBoxLayout()
        main.setSpacing(0)
        top = QFrame()
        top.setObjectName('top')
        tl = QHBoxLayout(top)
        tl.setContentsMargins(16, 10, 16, 10)
        self.paste = QLineEdit()
        self.paste.setObjectName('paste')
        self.paste.setPlaceholderText('Bağlantıyı yapıştır — video, müzik, dosya, akış')
        self.paste.setAccessibleName('Bağlantı')
        self.add = QPushButton('İndir')
        self.add.setProperty('primary', True)
        tl.addWidget(self.paste, 1)
        tl.addWidget(self.add)
        main.addWidget(top)
        self.stack = QStackedWidget()
        self.queue = QueuePage()
        self.stack.addWidget(self.queue)
        self.placeholders = {}
        self.settings = SettingsPage(dict(DEFAULT_SETTINGS))
        self.stack.addWidget(self.settings)
        self.settings.look_changed.connect(self.apply_look)
        for key, label in PAGES[1:-1]:
            ph = QLabel(f'{label} — sonraki dilimde')
            ph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ph.setProperty('role', 'muted')
            self.placeholders[key] = ph
            self.stack.addWidget(ph)
        main.addWidget(self.stack, 1)
        outer.addLayout(main, 1)
        self.rail.changed.connect(self.go)
        self.rail.select('queue')

    def apply_look(self, look):
        from PySide6.QtWidgets import QApplication
        theme.use('dark' if look == 'system' else look)  # system follows Windows later (needs registry watch)
        QApplication.instance().setStyleSheet(theme.qss())
        for row in self.queue.rows.values():
            row._shown_actions = None
            row._build_actions(row.state)
        for b in self.rail.buttons.values():
            b.toggled.emit(b.isChecked())
        self.update()

    def go(self, key):
        w = {'queue': self.queue, 'settings': self.settings}.get(key) or self.placeholders[key]
        self.stack.setCurrentWidget(w)
        motion.slide_in(w)
