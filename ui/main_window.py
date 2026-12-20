"""Main window = approved board "3b · Ana pencere" (canvas Kompakt.dc.html), ported 1:1.

Measurements come from that board: top bar (paste pill with link icon + İndir inside, speed-limit segment,
pause-all, theme), 5 equal KPI tiles, tabs + "Bitenleri temizle", table with header row and grid
28 | name | 150 | 112 | 74 | 58 | 92 | 72, footer line, 300–360 px side panel.
Data arrives as plain dicts shaped like engine_contract events; this module never imports the engine.
"""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from ui import motion, theme
from ui.add_dialog import AddDialog
from ui.detail_drawer import DetailDrawer
from ui.history_page import HistoryPage
from ui.row_menu import COLUMNS, HashCard, column_menu, row_menu
from ui.limits import LimitChoice
from ui.settings_page import SettingsPage
from ui.music_page import MusicPage, board_demo as music_demo
from ui.scan_page import ScanPage
from ui.stats_page import StatsPage, board_demo
from ui.torrent_page import TorrentPage
from ui.widgets import ChevronBar, ElideLabel, Rail, Ring, Sparkline, StackBar, WeekBars, icon_pixmap, tile

PAGES = [('queue', 'Kuyruk'), ('torrent', 'Torrent'), ('history', 'Geçmiş'), ('music', 'Müzik'), ('scan', 'Tarayıcı'),
         ('stats', 'İstatistik'), ('settings', 'Ayarlar')]
from ui.queue_page import (QueuePage, QueueRow, HeaderRow, CHIP, CHIP_COLOR, KIND_ICON, FILTERS, TYPES,
                           ALL_QUEUES, COLS, LINE_MIBS, DEFAULT_SETTINGS, ACTION_TIPS,
                           fmt_size, fmt_time, row_actions, lbl, mono_label, icon_button, grid_row)

class TopBar(QFrame):
    """Board .top: paste pill (link icon, input, İndir inside), speed-limit segment, pause-all, theme."""
    add = Signal(str)
    multi = Signal()  # N9 many links at once
    limit_changed = Signal(float)  # MB/s; 2.0.6 Özel may be 3.5
    pause_all = Signal()
    toggle_theme = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName('top')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        pill = QFrame()
        pill.setObjectName('pasteWrap')
        pill.setFixedHeight(42)  # board .paste-wrap min-height 42
        pl = QHBoxLayout(pill)
        # 2.0.6 (kullanıcı 63.png): İndir really draws 36 px (style min-height 34 + its border); a 34 px slot let it
        # hang 2 px low. A 36 px slot with 2 px padding inside the 1 px border leaves 3 px above, below and right.
        pl.setContentsMargins(14, 2, 2, 2)
        pl.setSpacing(8)
        link = QLabel()
        link.setPixmap(icon_pixmap('link', theme.C['tx3'], 16))
        self.paste = QLineEdit()
        self.paste.setObjectName('paste')
        self.paste.setPlaceholderText('Bağlantıyı yapıştır — video, müzik, dosya, akış')
        self.paste.setAccessibleName('Bağlantı')
        self.paste.returnPressed.connect(self._add)
        self.go = QPushButton('İndirme ekle')
        self.go.setProperty('primary', True)
        self.go.setFixedHeight(36)
        self.go.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        self.go.setIconSize(QSize(15, 15))
        self.go.clicked.connect(self._add)
        self.more = icon_button('more', 'Çok bağlantı ekle', size=34)  # N9
        self.more.clicked.connect(self.multi.emit)
        pl.addWidget(link)
        pl.addWidget(self.paste, 1)
        pl.addWidget(self.go)
        pl.addWidget(self.more)
        lay.addWidget(pill, 1)
        self.limit = LimitChoice()
        self.limit.seg.setAccessibleName('Hız sınırı')
        self.limit.picked.connect(self.limit_changed.emit)
        lay.addWidget(self.limit.seg)
        self.pause_btn = icon_button('pause', 'Hepsini duraklat')
        self.pause_btn.setText('Tümünü duraklat')
        self.pause_btn.clicked.connect(self.pause_all.emit)
        self.theme_btn = icon_button('sun', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.pause_btn)
        lay.addWidget(self.theme_btn)

    def _add(self):
        text = self.paste.text().strip()
        self.add.emit(text)
        self.paste.clear()

    def set_any_paused(self, paused: bool):
        key, tip = ('play', 'Hepsini sürdür') if paused else ('pause', 'Hepsini duraklat')
        self.pause_btn.setIcon(QIcon(icon_pixmap(key, theme.C['tx2'], 16)))
        self.pause_btn.setText(tip.replace('Hepsini', 'Tümünü'))
        self.pause_btn.setToolTip(tip)
        self.pause_btn.setAccessibleName(tip)

    def repaint_icons(self, light: bool):
        self.go.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        self.theme_btn.setIcon(QIcon(icon_pixmap('moon' if light else 'sun', theme.C['tx2'], 16)))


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
        self.top = TopBar()  # board 3b header: only on the queue page (other boards have their own headers)
        flip = lambda: self.apply_look('dark' if theme.C['bg'] == theme.LIGHT['bg'] else 'light')  # noqa: E731
        self.top.toggle_theme.connect(flip)
        self.stack = QStackedWidget()
        self.queue = QueuePage()
        self.queue_page = QWidget()
        ql = QVBoxLayout(self.queue_page)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.setSpacing(0)
        ql.addWidget(self.queue, 1)
        self.stack.addWidget(self.queue_page)
        self.torrent = TorrentPage()  # 2.0.2: torrents have their own page; Kuyruk keeps ordinary downloads
        self.torrent.toggle_theme.connect(flip)
        self.torrent.row_limits = self.queue.row_limits
        self.torrent.row_action.connect(self._row_action)
        self.stack.addWidget(self.torrent)
        self.settings = SettingsPage(dict(DEFAULT_SETTINGS))
        self.stack.addWidget(self.settings)
        self.settings.look_changed.connect(self.apply_look)
        self.settings.toggle_theme.connect(flip)
        self.stats = StatsPage()
        self.stats.toggle_theme.connect(flip)
        self.stats.range_changed.connect(lambda r: self.stats.show_data(board_demo(r)))
        self.stack.addWidget(self.stats)
        self.music = MusicPage()
        self.music.toggle_theme.connect(flip)
        self.stack.addWidget(self.music)
        self.scan = ScanPage()
        self.scan.toggle_theme.connect(flip)
        self.stack.addWidget(self.scan)
        self.history = HistoryPage()
        self.history.toggle_theme.connect(flip)
        self.stack.addWidget(self.history)
        self.placeholders = {}
        for key, label in [p for p in PAGES[1:-1] if p[0] not in ('history', 'stats', 'music', 'scan', 'torrent')]:
            ph = QLabel(f'{label} — sonraki dilimde')
            ph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ph.setProperty('role', 'muted')
            self.placeholders[key] = ph
            self.stack.addWidget(ph)
        main.addWidget(self.top)
        main.addWidget(self.stack, 1)
        outer.addLayout(main, 1)
        self.rail.changed.connect(self.go)
        self.rail.select('queue')
        self.add_dialog = AddDialog(self)
        self.torrent.open_file.connect(lambda path: self.add_dialog.open_with(self, path))
        self.drawer = DetailDrawer(self)
        self.details = {}  # id -> full item dict for the drawer (segments, history, info, log)
        self.details_provider = None  # F1b: callable(id) -> that dict from real data
        self.locked_open = None       # 2.0.5 Kara kutu: callable(id) -> True when it showed its own window
        self.hash_handler = None      # F1b: callable(id) shows the real SHA-256 card
        self.tools_handler = None     # F1b: callable(ToolsWindow) puts the real workers behind it
        self.schedule_link = None     # F1b: .plan() / .save_schedule(plan) on the real queue settings
        self.queue.opened.connect(self.open_details)
        self.torrent.opened.connect(self.open_details)
        self.queue.row_action.connect(self._row_action)
        self.queue.schedule_btn.clicked.connect(lambda: self.open_schedule())  # clicked(bool) must not become the queue
        self.queue.tools_btn.clicked.connect(self.open_tools)
        self.torrent.schedule_btn.clicked.connect(lambda: self.open_schedule())
        self.torrent.tools_btn.clicked.connect(self.open_tools)
        self.schedule = self.tools = self.hash_card = None
        self.drawer.closed.connect(self._drawer_closed)

    def _drawer_closed(self):
        for page in (self.queue, self.torrent):
            for row in page.rows.values():
                row.set_selected(row.id in page.controls.selected)
            page.layout().setContentsMargins(16, 12, 16, 16)
            page.side.setVisible(page is self.torrent or self.queue.expanded.isChecked())
        self.queue.expanded.setEnabled(True)

    def open_details(self, item_id):
        if self.locked_open and self.locked_open(item_id):
            return   # 2.0.5 Kara kutu: a locked file opens its Kara kutu window, not the details
        it = self.details_provider(item_id) if self.details_provider else self.details.get(item_id)
        if it is None:
            return
        page = self.torrent if self.stack.currentWidget() is self.torrent else self.queue
        for rid, row in page.rows.items():
            row.set_selected(rid == item_id)
        # board E2: the drawer covers the window's right 440 px and only the list sits beside it
        self.queue.expanded.setEnabled(False)
        page.side.hide()
        page.layout().setContentsMargins(16, 12, 16 + self.drawer.width(), 16)
        self.drawer.open_over(self, it)

    def _row_action(self, item_id, key):
        if key == 'hash' and self.hash_handler:
            self.hash_handler(item_id)
        elif key == 'hash':
            it = self.details.get(item_id, {})
            self.hash_card = HashCard(it.get('name', ''), it.get('sha256', '—'))
            self.hash_card.open_over(self)

    def open_schedule(self, queue='Ana kuyruk', files=None):
        from ui.schedule_dialog import ScheduleDialog
        if files is None:
            files = sum(1 for r in self.queue.rows.values() if r.state in ('wait', 'paused'))
        link = self.schedule_link  # F1b: real plan in, saved plan out
        self.schedule = ScheduleDialog(queue, files, plan=link.plan(queue) if link else None)
        if link:
            self.schedule.saved.connect(lambda plan: link.save_schedule(plan, queue))
        self.schedule.open_over(self)

    def open_tools(self):
        from ui.tools_window import ToolsWindow
        self.tools = ToolsWindow()
        if self.tools_handler:
            self.tools_handler(self.tools)
        self.tools.show()
        # top-level window: fade only, never moved per frame
        self.tools.setWindowOpacity(0.0)
        motion.animate(self.tools, 0.0, 1.0, 200, self.tools.setWindowOpacity)

    def show_add_dialog(self):
        self.add_dialog.open_over(self)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.rail.set_wide(self.width() >= 1300)
        wide = self.width() >= 1300
        self.top.pause_btn.setFixedWidth(168 if wide else 30)
        self.top.pause_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if wide else
                                              Qt.ToolButtonStyle.ToolButtonIconOnly)
        if self.add_dialog.isVisible():
            self.add_dialog.setGeometry(self.rect())
        if self.drawer.isVisible():
            self.drawer.setGeometry(self.width() - self.drawer.width(), 0, self.drawer.width(), self.height())

    def apply_look(self, look):
        if look == 'system':
            from theme_catalog import system_color_mode
            look = system_color_mode()
        theme.use(look)
        QApplication.instance().setStyleSheet(theme.qss())
        for page in (self.queue, self.torrent):
            for row in page.rows.values():
                row._shown_actions = None
                row.state = None
            page.controls.refresh()
        for b in self.rail.buttons.values():
            b.toggled.emit(b.isChecked())
        self.top.repaint_icons(look == 'light')
        self.drawer.refresh_pin()
        self.update()

    def go(self, key):
        w = {'queue': self.queue_page, 'torrent': self.torrent, 'settings': self.settings, 'stats': self.stats, 'music': self.music,
             'scan': self.scan, 'history': self.history}.get(key) or self.placeholders[key]
        self.stack.setCurrentWidget(w)
        self.top.setVisible(key in ('queue', 'torrent'))
        if hasattr(self, 'drawer') and self.drawer.isVisible() and key in ('queue', 'torrent'):
            page = self.torrent if key == 'torrent' else self.queue
            page.side.hide()
            page.layout().setContentsMargins(16, 12, 16+self.drawer.width(), 16)
        motion.slide_in(w)
