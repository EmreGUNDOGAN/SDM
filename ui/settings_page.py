"""E1 · Ayarlar (approved board): section list, live controls, "n değişiklik kaydedilmedi" bar with Geri al / Kaydet.
Values are a plain dict; the page emits `saved(dict)` and never writes settings itself."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider,
                               QStackedWidget, QVBoxLayout, QWidget, QScrollArea)

from ui import motion, theme
from capture_policy import normalize_domain, excluded, should_capture
from urllib.parse import urlsplit

SECTIONS = [('general', 'Genel'), ('dl', 'İndirme'), ('queue', 'Kuyruk'), ('ext', 'Tarayıcı eklentisi'),
            ('look', 'Görünüm'), ('update', 'Güncelleme'), ('backup', 'Yedek')]  # N6 (approved 9 Nov)
TOGGLES = [('clip', 'Panodaki bağlantıyı yakala', 'Kopyaladığın indirme bağlantısı için indirme penceresini açar.'),
           ('done_toast', 'Bitince bildir', 'Sağ altta kısa bir bildirim gösterir.'),
           ('donewin', 'Bitince Tamamlandı penceresini göster',
            '“Bir daha gösterme” ile kapatırsan buradan yeniden açabilirsin.')]
GENERAL = [('minimized', 'Simge durumunda başlat', 'Windows açılınca SDM tepside bekler, pencere açılmaz.'),
           ('autostart', 'Eklenenleri hemen başlat', 'Kapalıyken yeni indirme kuyrukta bekler.'),
           ('details', 'Ayrıntıyı kendiliğinden aç', 'İndirme başlayınca sağdaki ayrıntı paneli açılır.'),
           ('dup', 'Aynı bağlantıyı uyar', 'Daha önce indirilen bağlantıyı eklerken sorar.')]
CATEGORIES = ('Video', 'Müzik', 'Belgeler', 'Resimler', 'Arşivler', 'Programlar', 'Diğer')
ENDS = [('none', 'Hiçbir şey'), ('sleep', 'Uyut'), ('shutdown', 'Kapat'), ('lock', 'Kilitle')]
PAUSES = [('none', 'Kapalı'), ('15', '15 dk'), ('60', '1 saat'), ('restart', 'Yeniden açılana dek')]
HUD_SIZES = [('normal', 'Normal'), ('large', 'Büyük'), ('xlarge', 'Çok büyük')]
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
        track = QColor(theme.C[self.property('tone') or 'mint']) if self.isChecked() else QColor(theme.C['track'])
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
    row.setMinimumHeight(72)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 10, 0, 10)
    txt = QVBoxLayout()
    txt.setSpacing(1)
    t = QLabel(title)
    t.setStyleSheet('font-weight: 600;')
    d = QLabel(desc)
    d.setWordWrap(True)
    d.setProperty('role', 'muted')
    d.setStyleSheet('font-size: 11.5px;')
    txt.addWidget(t)
    txt.addWidget(d)
    lay.addLayout(txt, 1)
    lay.addWidget(control)
    return row


class SettingsPage(QWidget):
    before_save = Signal()
    saved = Signal(dict)
    look_changed = Signal(str)
    pick_dir = Signal(str)          # '' = download folder; 'extract_dir' = archive output; else a category name
    manage_queues = Signal()
    install_extension = Signal()
    torrent_default = Signal()      # 2.0.1: register SDM for .torrent/magnet, or open Windows Default apps
    check_update = Signal()
    export_requested = Signal()
    import_requested = Signal()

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
        self.switches, self.segs = {}, {}
        for key, label in SECTIONS:
            pane = self._pane(key, label)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(pane)
            self.pane_by_key[key] = scroll
            self.panes.addWidget(scroll)
        right.addWidget(self.panes, 1)
        self.bar = self._save_bar()
        right.addWidget(self.bar)
        outer.addLayout(right, 1)
        self.search.textChanged.connect(self._filter_settings)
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
            self.dir_label = QLabel()
            self.dir_label.setFont(theme.mono(12))
            lay.addWidget(setting_row('İndirme klasörü', 'Yeni indirmelerin varsayılan yeri.',
                                      self._pair(self.dir_label, 'Değiştir', lambda: self.pick_dir.emit(''))))
            self.torrent_status = QLabel()
            self.torrent_btn = QPushButton()
            self.torrent_btn.clicked.connect(self.torrent_default.emit)
            lay.addWidget(setting_row('Torrent ve magnet bağlantıları',
                                      'Dosyaya çift tıkla veya magnet bağlantısına tıkla, SDM indirme ekranı açılsın.',
                                      self._pair(self.torrent_status, None, None, self.torrent_btn)))
            self.set_torrent_state(False, True)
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
            for k, title, desc in TOGGLES:
                sw = Switch()
                sw.setAccessibleName(title)
                sw.clicked.connect(lambda on, kk=k: self.set(kk, on))
                self.switches[k] = sw
                lay.addWidget(setting_row(title, desc, sw))
            self._switch(lay, 'cats', 'Türe göre klasör', 'Video, Müzik, Belgeler… kendi klasörlerine iner.')
            self.cat_box = QWidget()
            cb = QVBoxLayout(self.cat_box)
            cb.setContentsMargins(0, 0, 0, 0)
            self.cat_labels = {}
            for name in CATEGORIES:
                path = QLabel()
                path.setFont(theme.mono(11.5))
                self.cat_labels[name] = path
                cb.addWidget(setting_row(name, '', self._pair(path, 'Değiştir', lambda _=False, n=name:
                                                                self.pick_dir.emit(n))))
            lay.addWidget(self.cat_box)
            self._switch(lay, 'idle_limit', 'Hız sınırını yalnız bilgisayar başındayken uygula',
                         'Klavye ve fare boşta kalınca indirmeler tam hıza çıkar; dönünce sınır geri gelir.')
            self.idle_label = QLabel()
            self.idle_label.setFont(theme.mono(13, True))
            self.idle_row = setting_row('Boşta sayılma süresi', 'Bu kadar dakika dokunulmazsa boşta sayılır.',
                                        self._stepper(self.idle_label, 'idle_min', 1, 60))
            lay.addWidget(self.idle_row)
            self._seg(lay, 'sponsorblock', [('off', 'Kapalı'), ('mark', 'İşaretle'), ('cut', 'Kes')],
                      'SponsorBlock', 'Üçüncü taraf SponsorBlock hizmeti; zaman aralığında uygulanmaz.')
            self._switch(lay, 'chapters', 'Video bölümlerini dosyaya göm', 'Varsa bölüm başlıkları oynatıcıda görünür.')
            self._switch(lay, 'server_date', 'Dosyanın sunucudaki tarihini koru',
                         'Sunucu Last-Modified gönderiyorsa dosyanın değiştirilme tarihi kullanılır.')
            self._switch(lay, 'extract', 'İndirme bitince arşivi aç',
                         'Desteklenen arşivler ayrı klasöre çıkarılır; kaynak dosya korunur.')
            self.extract_label = QLabel()
            self.extract_label.setFont(theme.mono(11.5))
            self.extract_row = setting_row('Arşiv çıktı klasörü', 'Boşsa arşivin bulunduğu klasör kullanılır.',
                self._pair(self.extract_label, 'Değiştir', lambda: self.pick_dir.emit('extract_dir')))
            lay.addWidget(self.extract_row)
        elif key == 'general':
            for k, title, desc in GENERAL:
                self._switch(lay, k, title, desc)
        elif key == 'queue':
            self._seg(lay, 'end', ENDS, 'Kuyruk bitince',
                      'Kapat, uyut ve kilitle önce 60 saniyelik iptal penceresi gösterir.')
            b = QPushButton('Kuyrukları yönet')
            b.clicked.connect(self.manage_queues.emit)
            lay.addWidget(setting_row('Kuyruklar ve zamanlama', 'Ad, aynı anda indirme, hız sınırı ve saat.', b))
        elif key == 'ext':
            self.ext_status = QLabel()
            install = QPushButton('Eklentiyi kur')
            install.clicked.connect(self.install_extension.emit)
            lay.addWidget(setting_row('Durum', 'Tarayıcı eklentisinin SDM ile bağlantısı.',
                                      self._pair(self.ext_status, None, None, install)))
            self._switch(lay, 'cap', 'Tarayıcı indirmelerini yakala',
                         'Kapalıyken dosyalar tarayıcıda indirilir.')
            self._seg(lay, 'bypass', [('alt', 'Alt'), ('ctrl', 'Ctrl'), ('shift', 'Shift'), ('off', 'Kapalı')],
                      'Bir kez tarayıcıyla indir', 'Seçtiğin tuşu basılı tutup bağlantıya sol tıkla. Yalnızca o indirme SDM’yi atlar.')
            self._seg(lay, 'pause', PAUSES, 'Yakalamayı bir süre duraklat',
                      'Süre bitince kendiliğinden açılır.')
            self.chip_rows = {}
            for k, title, hint in (('exts', 'Yakalanacak uzantılar · boş = bütün dosyalar', '.uzantı'),
                                   ('sites', 'Hariç tutulan siteler', 'site.com'),
                                   ('skip_exts', 'Her zaman tarayıcıyla indir', '.pdf, .webp')):
                self.chip_rows[k] = self._chips(lay, k, title, hint)
            from PySide6.QtWidgets import QCheckBox
            self.probe_key = QCheckBox()
            self.probe_key.toggled.connect(self._test_rule)
            self.probe = QLineEdit()
            self.probe.setObjectName('inp')
            self.probe.setMinimumWidth(290)
            self.probe.setPlaceholderText('https://site.com/dosya.zip')
            self.probe.setAccessibleName('İndirme bağlantısı')
            self.probe_result = QLabel('Bağlantı açılmaz. Yönlendirmeler ve sunucunun verdiği ad hesaba katılmaz.')
            self.probe_result.setWordWrap(True)
            self.probe_result.setProperty('role', 'muted')
            lay.addWidget(self.probe_key)
            self.probe.returnPressed.connect(self._test_rule)
            self.probe.textChanged.connect(self._test_rule)
            lay.addWidget(setting_row('Kuralı dene', 'Dosya bağlantısını gir. Sonucu kaydetmeden görebilirsin.', self.probe))
            lay.addWidget(self.probe_result)
        elif key == 'update':
            self.update_status = QLabel('Son denetim: bu oturumda yok')
            self.update_status.setProperty('role', 'muted')
            self.check_btn = QPushButton('Güncellemeyi denetle')
            self.check_btn.setProperty('primary', True)
            self.check_btn.clicked.connect(self.check_update.emit)
            lay.addWidget(setting_row('Güncelleme', 'Yalnız kararlı sürümler; kurulum dosyası SHA-256 ile karşılaştırılır.',
                                      self._pair(self.update_status, None, None, self.check_btn)))
            self._switch(lay, 'auto_update', 'Açılışta denetle',
                         'Program açıldıktan birkaç saniye sonra sessizce bakar; yeni sürüm yoksa bir şey göstermez.')
        elif key == 'backup':
            out, back = QPushButton('Dışa aktar…'), QPushButton('Geri yükle…')
            out.clicked.connect(self.export_requested.emit)
            back.clicked.connect(self.import_requested.emit)
            lay.addWidget(setting_row('Ayar yedeği', "Geri yüklenen ayar Kaydet'e basmadan uygulanmaz. Eklenti anahtarı, "
                                      'geçmiş ve dosyalar yedeğe girmez.', self._pair(out, None, None, back)))
        if key == 'look':
            seg, self.look_buttons = segmented(LOOKS, self._pick_look)
            lay.addWidget(setting_row('Tema', 'Seçtiğin tema hemen uygulanır; Kaydet\'e basmazsan geri döner.', seg))
            self.anim_switch = Switch()
            self.anim_switch.setAccessibleName('Animasyonlar')
            self.anim_switch.clicked.connect(lambda on: self.set('anim', on))
            lay.addWidget(setting_row('Animasyonlar', 'Windows\'ta animasyonlar kapalıysa bu ayardan bağımsız kapanır.',
                                      self.anim_switch))
            self._switch(lay, 'hud', 'Masaüstü HUD', 'Hızı ve kalan süreyi ekranın köşesinde küçük bir kartta gösterir.')
            self._seg(lay, 'hud_size', HUD_SIZES, 'HUD yazı boyutu', 'Uzaktan okumak için büyütülebilir.')
            self._switch(lay, 'sound', 'Bitince ses çal', 'İndirme bitince kısa bir ses.')
            self._seg(lay, 'sound_name', [('complete', 'Melodi'), ('droplet', 'Damla'), ('pop', 'Kısa')],
                      'Tamamlanma sesi', 'Bitince ses çal açıksa seçtiğin ses kullanılır.')
        lay.addStretch(1)
        return pane

    # ---- N6 row helpers (existing controls only) ----
    def _switch(self, lay, key, title, desc):
        sw = Switch()
        sw.setAccessibleName(title)
        sw.clicked.connect(lambda on, k=key: self.set(k, on))
        self.switches[key] = sw
        lay.addWidget(setting_row(title, desc, sw))

    def _seg(self, lay, key, options, title, desc):
        seg, buttons = segmented(options, lambda v, k=key: self.set(k, v))
        seg.setAccessibleName(title)
        self.segs[key] = buttons
        lay.addWidget(setting_row(title, desc, seg))

    def set_torrent_state(self, is_default, available):
        """Approved 9 Nov: 'SDM'yi varsayılan yap' until SDM opens both; then '✓ SDM açıyor' + Windows ayarları."""
        if not available:
            self.torrent_status.setText('Yalnız kurulu SDM’de')
            self.torrent_status.setStyleSheet(f"color: {theme.C['tx3']};")
        elif is_default:
            self.torrent_status.setText('✓ SDM açıyor')
            self.torrent_status.setStyleSheet(f"color: {theme.C['mint_tx']}; font-weight: 600;")
        else:
            self.torrent_status.setText('Başka program açıyor')
            self.torrent_status.setStyleSheet(f"color: {theme.C['tx3']};")
        self.torrent_btn.setText('Windows ayarları' if is_default else 'SDM’yi varsayılan yap')
        self.torrent_btn.setEnabled(available)

    def _pair(self, label, text, slot, button=None):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label)
        if button is None:
            button = QPushButton(text)
            button.setObjectName('smallBtn')
            button.clicked.connect(slot)
        h.addWidget(button)
        return box

    def _stepper(self, label, key, low, high):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        for txt, d in (('−', -1), (None, 0), ('+', 1)):
            if txt is None:
                h.addWidget(label)
                continue
            b = QPushButton(txt)
            b.setFixedSize(32, 32)
            b.setAccessibleName('Azalt' if d < 0 else 'Artır')
            b.clicked.connect(lambda _=False, dd=d: self.set(key, max(low, min(high, self.cur[key] + dd))))
            h.addWidget(b)
        return box

    def _chips(self, lay, key, title, hint):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        entry = QLineEdit()
        entry.setPlaceholderText(hint)
        entry.setAccessibleName(title)
        entry.setObjectName('inp')
        entry.setMinimumWidth(175)
        entry.textChanged.connect(self._sync_bar)
        entry.returnPressed.connect(lambda: self._chip_add(key, entry))
        add = QPushButton('Ekle')
        add.clicked.connect(lambda: self._chip_add(key, entry))
        row = setting_row(title, 'Örnek: zip, pdf' if key != 'sites' else 'Alt alan adları da hariç tutulur.',
                          self._pair(entry, None, None, add))
        lay.addWidget(row)
        strip = QScrollArea()
        strip.setFrameShape(QFrame.Shape.NoFrame)
        strip.setWidgetResizable(True)
        strip.setFixedHeight(48)
        strip.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        strip.setWidget(box)
        row.chips = strip
        lay.addWidget(strip)
        return h, entry

    def _test_rule(self):
        key = self.cur['bypass']
        self.probe_key.setEnabled(key != 'off')
        self.probe_key.setText(key.capitalize() + ' + sol tıklama ile dene' if key != 'off' else 'Kısayol kapalı')
        text = self.probe.text().strip()
        if not text:
            self.probe_result.setText('Bağlantı açılmaz. Yönlendirmeler ve sunucunun verdiği ad hesaba katılmaz.')
            return
        url = text if '://' in text else 'https://' + text
        try:
            if urlsplit(url).scheme not in ('http', 'https'):
                raise ValueError
            normalize_domain(url)
            rules = {'browser_capture': self.cur['cap'], 'capture_extensions': self.cur['exts'],
                     'excluded_sites': [normalize_domain(site) for site in self.cur['sites']]}
            if self.probe_key.isChecked() and key != 'off':
                result = 'Tarayıcı · ' + key.capitalize() + ' + sol tıklama'
            elif not self.cur['cap']:
                result = 'Tarayıcı · Yakalama kapalı'
            elif self.cur['pause'] != 'none':
                result = 'Tarayıcı · Yakalama duraklatıldı'
            elif excluded(url, rules):
                result = 'Tarayıcı · Site hariç tutuluyor'
            elif not should_capture(url, '', dict(rules, capture_extensions=[], excluded_extensions=self.cur['skip_exts'])):
                result = 'Tarayıcı · Dosya uzantısı hariç tutuluyor'
            elif not should_capture(url, '', rules):
                result = 'Tarayıcı · Uzantı yakalama listesinde yok'
            else:
                result = 'SDM · Bağlantı yakalama kurallarına uyuyor'
        except ValueError:
            result = 'Bağlantıyı ve hariç tutulan site adlarını kontrol et.'
        self.probe_result.setText(result)

    def _chip_add(self, key, entry):
        text = entry.text().strip().lower()
        if not text:
            return True
        try:
            if key == 'sites':
                values = [normalize_domain(text)]
            else:
                values = ['.' + v.lstrip('.') for v in text.replace(',', ' ').split()]
                if not values or any(not v[1:].isalnum() for v in values):
                    raise ValueError('Uzantıları zip, pdf biçiminde gir.')
        except ValueError as error:
            self.probe_result.setText(str(error))
            self.pane_by_key['ext'].ensureWidgetVisible(self.probe_result)
            entry.setFocus()
            return False
        entry.clear()
        self.set(key, list(dict.fromkeys(self.cur[key] + values)))
        return True

    def _sync_chips(self):
        for key, (h, entry) in self.chip_rows.items():
            while h.count():
                w = h.takeAt(0).widget()
                if w and w is not entry:
                    w.deleteLater()
            for value in self.cur[key]:
                chip = QPushButton(f'{value}  ×')
                chip.setObjectName('dayPill')
                chip.setAccessibleName(f'{value} kaldır')
                chip.clicked.connect(lambda _=False, k=key, v=value: self.set(k, [x for x in self.cur[k] if x != v]))
                h.addWidget(chip)
            h.parentWidget().setMinimumWidth(h.minimumSize().width())
            h.addStretch(1)

    def _filter_settings(self):
        query = self.search.text().strip().casefold()
        matches = []
        for key,scroll in self.pane_by_key.items():
            visible = False
            for row in scroll.findChildren(QFrame,'setrow'):
                text = ' '.join(label.text() for label in row.findChildren(QLabel)).casefold()
                shown = not query or query in text
                if row is self.idle_row:shown = shown and self.cur['idle_limit']
                if row is self.extract_row:shown = shown and self.cur.get('extract',False)
                row.setVisible(shown)
                if hasattr(row, 'chips'):
                    row.chips.setVisible(shown and row.chips.widget().layout().count() > 1)
                visible = visible or shown
            self.sec_buttons[key].setVisible(not query or visible)
            if visible:matches.append(key)
        if query and matches and self.panes.currentWidget() not in [self.pane_by_key[k] for k in matches]:
            self.show_section(matches[0])

    def set_extension_status(self, text):
        self.ext_status.setText(text)

    def set_update_status(self, text, busy=False):
        self.update_status.setText(text)
        self.check_btn.setEnabled(not busy)
        self.check_btn.setText('Denetleniyor…' if busy else 'Güncellemeyi denetle')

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
        return sum(1 for k in self.cur if self.cur[k] != self.saved_values.get(k)) + sum(
            bool(entry.text().strip()) for _, entry in self.chip_rows.values())

    def set(self, key, value):
        self.cur[key] = value
        self._sync_controls()

    def set_saved_value(self, key, value):
        """A preference committed elsewhere updates only its own field; keep other unsaved edits."""
        self.saved_values[key] = value
        self.set(key, value)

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
        for k, buttons in self.segs.items():
            if c[k] in buttons:
                buttons[c[k]].setChecked(True)
        self.dir_label.setText(c['dir'])
        self.extract_label.setText(c.get('extract_dir') or 'Arşivin yanında')
        self.extract_row.setVisible(c.get('extract', False))
        for name, label in self.cat_labels.items():
            label.setText(c['cat_dirs'].get(name, ''))
        self.cat_box.setVisible(c['cats'])
        self.idle_label.setText(f"{c['idle_min']} dk")
        self.idle_row.setVisible(c['idle_limit'])
        self._sync_chips()
        self._filter_settings()
        self.look_buttons[c['look']].setChecked(True)
        if self.anim_switch.isChecked() != c['anim']:
            self.anim_switch.setChecked(c['anim'])
        self._test_rule()
        self._sync_bar()

    def _sync_bar(self):
        n = self.changes()
        self.changes_label.setText(f'{n} değişiklik kaydedilmedi')
        if n and not self.bar.isVisible():
            self.bar.show()
            motion.rise_in([self.bar])
        elif not n:
            self.bar.hide()

    def load(self, values):
        """The saved app settings (F1b), replacing the defaults; nothing counts as changed."""
        for _, entry in self.chip_rows.values():
            entry.clear()
        self.saved_values, self.cur = dict(values), dict(values)
        self._sync_controls()

    def revert(self):
        look_changed = self.cur['look'] != self.saved_values['look']
        for _, entry in self.chip_rows.values():
            entry.clear()
        self.cur = dict(self.saved_values)
        self._sync_controls()
        if look_changed:
            self.look_changed.emit(self.cur['look'])

    def save(self):
        self.before_save.emit()
        for key, (_, entry) in self.chip_rows.items():
            if not self._chip_add(key, entry):
                self.show_section('ext')
                return
        self.saved_values = dict(self.cur)
        self._sync_controls()
        self.saved.emit(dict(self.cur))

    def show_section(self, key):
        self.sec_buttons[key].setChecked(True)
        self.panes.setCurrentWidget(self.pane_by_key[key])
        motion.slide_in(self.pane_by_key[key])
