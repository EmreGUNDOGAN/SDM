"""E1 · Ayarlar (approved board): section list, live controls, "n değişiklik kaydedilmedi" bar with Geri al / Kaydet.
Values are a plain dict; the page emits `saved(dict)` and never writes settings itself."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QStackedWidget, QVBoxLayout, QWidget)

from ui import motion, theme

SECTIONS = [('general', 'Genel'), ('dl', 'İndirme'), ('net', 'Ağ'), ('music', 'Müzik'), ('ext', 'Tarayıcı eklentisi'),
            ('look', 'Görünüm'), ('update', 'Güncelleme'), ('backup', 'Yedek')]
TOGGLES = [('clip', 'Panodaki bağlantıyı yakala', 'Kopyaladığın bağlantı için küçük bir öneri çıkar.'),
           ('done_toast', 'Bitince bildir', 'Sağ altta kısa bir bildirim gösterir.'),
           ('verify', 'İndirmeden sonra bütünlük kontrolü', 'Sunucu SHA veya boyut veriyorsa karşılaştırır.'),
           ('sleep_after', 'Kuyruk bitince bilgisayarı uyut', 'Yalnız bu oturum için önerilir.')]
LIMITS = [(0, 'Sınırsız'), (10, '10'), (5, '5'), (2, '2 MB/sn')]
LOOKS = [('dark', 'Koyu'), ('light', 'Açık'), ('system', 'Sisteme uy')]


class Switch(QAbstractButton):
    """Sliding switch; knob animates (Windows animations off → jumps)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._x = 0.0
        self.toggled.connect(lambda on: motion.animate(self, self._x, 1.0 if on else 0.0, 220, self._set))

    def _set(self, v):
        self._x = v
        self.update()

    def setChecked(self, on):
        super().setChecked(on)
        self._x = 1.0 if on else 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QColor(theme.C['mint']) if self.isChecked() else QColor(theme.C['track'])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(self.rect()), 11, 11)
        p.setBrush(QColor('#FFFFFF') if self.isChecked() else QColor(theme.C['tx2']))
        p.drawEllipse(QRectF(3 + 16 * self._x, 3, 16, 16))
        if self.hasFocus() and self.property('kbd'):
            p.setPen(QColor(theme.C['acc']))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)


def segmented(options, on_pick):
    box = QFrame()
    box.setObjectName('seg')
    lay = QHBoxLayout(box)
    lay.setContentsMargins(3, 3, 3, 3)
    lay.setSpacing(2)
    group = QButtonGroup(box)
    buttons = {}
    for value, label in options:
        b = QPushButton(label)
        b.setObjectName('segBtn')
        b.setCheckable(True)
        b.clicked.connect(lambda _=False, v=value: on_pick(v))
        group.addButton(b)
        buttons[value] = b
        lay.addWidget(b)
    return box, buttons


def setting_row(title, desc, control):
    row = QFrame()
    row.setObjectName('setrow')
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 10, 0, 10)
    txt = QVBoxLayout()
    txt.setSpacing(1)
    t = QLabel(title)
    t.setStyleSheet('font-weight: 600;')
    d = QLabel(desc)
    d.setProperty('role', 'muted')
    d.setStyleSheet('font-size: 11.5px;')
    txt.addWidget(t)
    txt.addWidget(d)
    lay.addLayout(txt, 1)
    lay.addWidget(control)
    return row


class SettingsPage(QWidget):
    saved = Signal(dict)
    look_changed = Signal(str)

    def __init__(self, values: dict):
        super().__init__()
        self.saved_values = dict(values)
        self.cur = dict(values)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._header())  # board E1: own header (title, search, theme) — no paste bar here
        outer = QHBoxLayout()
        outer.setContentsMargins(16, 12, 16, 16)
        outer.setSpacing(20)
        root.addLayout(outer, 1)
        secs = QVBoxLayout()
        secs.setSpacing(2)
        self.sec_group = QButtonGroup(self)
        self.sec_buttons = {}
        for key, label in SECTIONS:
            b = QPushButton(label)
            b.setObjectName('secBtn')
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.show_section(k))
            self.sec_group.addButton(b)
            self.sec_buttons[key] = b
            secs.addWidget(b)
        secs.addStretch(1)
        sec_box = QWidget()
        sec_box.setFixedWidth(220)
        sec_box.setLayout(secs)
        outer.addWidget(sec_box)
        right = QVBoxLayout()
        self.panes = QStackedWidget()
        self.pane_by_key = {}
        for key, label in SECTIONS:
            pane = self._pane(key, label)
            self.pane_by_key[key] = pane
            self.panes.addWidget(pane)
        right.addWidget(self.panes, 1)
        self.bar = self._save_bar()
        right.addWidget(self.bar)
        outer.addLayout(right, 1)
        self._sync_controls()
        self.show_section('dl')

    toggle_theme = Signal()

    def _header(self):
        from PySide6.QtWidgets import QLineEdit
        from ui.widgets import icon_pixmap
        top = QFrame()
        top.setObjectName('top')
        top.setFixedHeight(62)
        lay = QHBoxLayout(top)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        title = QLabel('Ayarlar')
        title.setObjectName('h1')
        lay.addWidget(title)
        lay.addStretch(1)
        box = QFrame()
        box.setObjectName('searchWrap')
        box.setFixedSize(260, 38)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(12, 0, 12, 0)
        bl.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(icon_pixmap('search', theme.C['tx3'], 15))
        self.search = QLineEdit()
        self.search.setObjectName('search')
        self.search.setPlaceholderText('Ayarlarda ara')
        self.search.setAccessibleName('Ayarlarda ara')
        bl.addWidget(icon)
        bl.addWidget(self.search, 1)
        lay.addWidget(box)
        from ui.main_window import icon_button
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        return top

    # ---- panes ----
    def _pane(self, key, label):
        pane = QFrame()
        pane.setProperty('role', 'tile')
        lay = QVBoxLayout(pane)
        lay.setContentsMargins(18, 16, 18, 16)
        h = QLabel(label)
        h.setStyleSheet('font-size: 15px; font-weight: 700;')
        lay.addWidget(h)
        if key == 'dl':
            self.par_label = QLabel()
            self.par_label.setFont(theme.mono(13, True))
            step = QWidget()
            sl = QHBoxLayout(step)
            sl.setContentsMargins(0, 0, 0, 0)
            for txt, d in (('−', -1), (None, 0), ('+', 1)):
                if txt is None:
                    sl.addWidget(self.par_label)
                    continue
                b = QPushButton(txt)
                b.setFixedSize(32, 32)
                b.setAccessibleName('Azalt' if d < 0 else 'Artır')
                b.clicked.connect(lambda _=False, dd=d: self.set('par', max(1, min(8, self.cur['par'] + dd))))
                sl.addWidget(b)
            lay.addWidget(setting_row('Aynı anda indirme', 'Kuyruktan aynı anda kaç dosya insin.', step))
            self.conn = QSlider(Qt.Orientation.Horizontal)
            self.conn.setRange(1, 32)
            self.conn.setFixedWidth(200)
            self.conn.setAccessibleName('Dosya başına bağlantı')
            self.conn.valueChanged.connect(lambda v: self.set('conn', v))
            self.conn_label = QLabel()
            self.conn_label.setFont(theme.mono(13, True))
            cbox = QWidget()
            cl = QHBoxLayout(cbox)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.addWidget(self.conn)
            cl.addWidget(self.conn_label)
            lay.addWidget(setting_row('Dosya başına bağlantı', 'Çok bağlantı hızlandırır; bazı siteler sınırlayabilir.', cbox))
            seg, self.limit_buttons = segmented(LIMITS, lambda v: self.set('limit', v))
            lay.addWidget(setting_row('Hız sınırı', 'Bütün indirmelerin toplamı.', seg))
            self.switches = {}
            for k, title, desc in TOGGLES:
                sw = Switch()
                sw.setAccessibleName(title)
                sw.clicked.connect(lambda on, kk=k: self.set(kk, on))
                self.switches[k] = sw
                lay.addWidget(setting_row(title, desc, sw))
        elif key == 'look':
            seg, self.look_buttons = segmented(LOOKS, self._pick_look)
            lay.addWidget(setting_row('Tema', 'Seçtiğin tema hemen uygulanır; Kaydet\'e basmazsan geri döner.', seg))
            self.anim_switch = Switch()
            self.anim_switch.setAccessibleName('Animasyonlar')
            self.anim_switch.clicked.connect(lambda on: self.set('anim', on))
            lay.addWidget(setting_row('Animasyonlar', 'Windows\'ta animasyonlar kapalıysa bu ayardan bağımsız kapanır.',
                                      self.anim_switch))
        else:
            note = QLabel('Bu bölüm sonraki dilimde.')
            note.setProperty('role', 'muted')
            lay.addWidget(note)
        lay.addStretch(1)
        return pane

    def _save_bar(self):
        bar = QFrame()
        bar.setObjectName('savebar')
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 10, 10, 10)
        self.changes_label = QLabel()
        self.changes_label.setObjectName('saveText')
        lay.addWidget(self.changes_label, 1)
        undo = QPushButton('Geri al')
        undo.setObjectName('saveGhost')
        undo.clicked.connect(self.revert)
        save = QPushButton('Kaydet')
        save.setProperty('primary', True)
        save.clicked.connect(self.save)
        lay.addWidget(undo)
        lay.addWidget(save)
        bar.hide()
        return bar

    # ---- state ----
    def changes(self):
        return sum(1 for k in self.cur if self.cur[k] != self.saved_values.get(k))

    def set(self, key, value):
        self.cur[key] = value
        self._sync_controls()

    def _pick_look(self, look):
        self.set('look', look)
        self.look_changed.emit(look)

    def _sync_controls(self):
        c = self.cur
        self.par_label.setText(str(c['par']))
        if self.conn.value() != c['conn']:
            self.conn.blockSignals(True)
            self.conn.setValue(c['conn'])
            self.conn.blockSignals(False)
        self.conn_label.setText(str(c['conn']))
        self.limit_buttons[c['limit']].setChecked(True)
        for k, sw in self.switches.items():
            if sw.isChecked() != c[k]:
                sw.setChecked(c[k])
        self.look_buttons[c['look']].setChecked(True)
        if self.anim_switch.isChecked() != c['anim']:
            self.anim_switch.setChecked(c['anim'])
        n = self.changes()
        self.changes_label.setText(f'{n} değişiklik kaydedilmedi')
        if n and not self.bar.isVisible():
            self.bar.show()
            motion.rise_in([self.bar])
        elif not n:
            self.bar.hide()

    def load(self, values):
        """The saved app settings (F1b), replacing the defaults; nothing counts as changed."""
        self.saved_values, self.cur = dict(values), dict(values)
        self._sync_controls()

    def revert(self):
        look_changed = self.cur['look'] != self.saved_values['look']
        self.cur = dict(self.saved_values)
        self._sync_controls()
        if look_changed:
            self.look_changed.emit(self.cur['look'])

    def save(self):
        self.saved_values = dict(self.cur)
        self._sync_controls()
        self.saved.emit(dict(self.cur))

    def show_section(self, key):
        self.sec_buttons[key].setChecked(True)
        self.panes.setCurrentWidget(self.pane_by_key[key])
        motion.slide_in(self.pane_by_key[key])
