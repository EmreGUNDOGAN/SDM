"""E5 · Müzik stüdyosu (2.0.10 Q): URL fetch, real album/playlist tracks with checkboxes, codec/bitrate selector,
folder layout pattern toggle, dynamic ID3 tag preview, cover art, click-to-preview, and live engine controls."""
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ui import theme
from ui.detail_drawer import Placeholder
from ui.settings_page import Switch, segmented
from ui.widgets import ChevronBar, ElideLabel, Eq, icon_pixmap, tile

RATES = [(320, 'MP3 320'), (256, '256'), (192, '192'), (128, '128'), ('m4a', 'M4A'), ('opus', 'OPUS')]
PATTERNS = [('artist_album', 'Sanatçı\\Albüm\\01 - Parça'), ('album', 'Albüm\\01 - Parça')]
NAMES = ['Morning Coffee', 'Rainy Window', 'Late Bus', 'Paper Planes', 'Soft Static', 'Library Hours', 'Warm Tape',
         'Night Market', 'Slow Steps', 'City Lights', 'Old Radio', 'Blue Hour', 'Quiet Street', 'Window Seat',
         'Sunday Notes', 'Dust & Vinyl', 'Cloud Walk', 'Tea Break', 'Faded Photo', 'Snow Day', 'Last Train',
         'Small Room', 'Moon Glow', 'Goodnight']
TRACK_COLS = (26, 34, None, 120, 64, 90, 30)


def board_demo():
    return [dict(no=i + 1, name=n, sec=150 + ((i * 37) % 90),
                 p=100 if i < 13 else 55 if i == 13 else 20 if i == 14 else 0) for i, n in enumerate(NAMES)]


def track_state(p):
    return 'done' if p >= 100 else 'down' if p > 0 else 'wait'


class Cover(QWidget):
    """Board .cover: 148 px, striped placeholder or real album artwork inset 8, 18 px mint vizör corners."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(148, 148)
        self.ph = Placeholder('[Albüm kapağı]', 132, 132)
        self.ph.setParent(self)
        self.ph.move(8, 8)
        self.img = QLabel(self)
        self.img.setFixedSize(132, 132)
        self.img.move(8, 8)
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.hide()

    def set_cover_bytes(self, data):
        if data:
            pix = QPixmap()
            if pix.loadFromData(data):
                scaled = pix.scaled(132, 132, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                    Qt.TransformationMode.SmoothTransformation)
                self.img.setPixmap(scaled)
                self.img.show()
                self.ph.hide()
                return
        self.img.hide()
        self.ph.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.C['mint']), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        s, k = self.width() - 1, 18
        for x, y, dx, dy in ((1, 1, 1, 1), (s, 1, -1, 1), (1, s, 1, -1), (s, s, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))


class TrackRow(QFrame):
    selected_changed = Signal(int, bool)
    preview_requested = Signal(int)

    def __init__(self, idx, t):
        super().__init__()
        self.idx = idx
        self.setObjectName('trk')
        self.setMinimumHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(10)
        self.chk = QCheckBox()
        self.chk.setChecked(t.get('checked', True))
        self.chk.setAccessibleName(f"{t['name']} seç")
        self.chk.toggled.connect(lambda on: self.selected_changed.emit(self.idx, on))
        self.no_box = QWidget()
        nb = QHBoxLayout(self.no_box)
        nb.setContentsMargins(0, 0, 0, 0)
        nb.addStretch(1)
        self.no = QLabel(f"{t['no']:02d}")
        self.no.setFont(theme.mono(12))
        self.eq = Eq()
        nb.addWidget(self.no)
        nb.addWidget(self.eq)
        names = QWidget()
        nl = QVBoxLayout(names)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(0)
        nl.addStretch(1)
        self.name = ElideLabel(t['name'])
        self.name.setObjectName('tn')
        self.feat = QLabel()
        self.feat.setObjectName('ta')
        nl.addWidget(self.name)
        nl.addWidget(self.feat)
        nl.addStretch(1)
        self.bar = ChevronBar(6)
        sec = int(t.get('sec') or 0)
        self.dur = QLabel(f'{sec // 60}:{sec % 60:02d}' if sec > 0 else '—')
        self.dur.setFont(theme.mono(12))
        self.dur.setStyleSheet(f"color: {theme.C['tx3']};")
        self.size = QLabel()
        self.size.setFont(theme.mono(12))
        self.mark = QLabel()
        self.mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cells = [self.chk, self.no_box, names, self.bar, self.dur, self.size, self.mark]
        for width, w in zip(TRACK_COLS, cells):
            if width:
                w.setFixedWidth(width)
                lay.addWidget(w)
            else:
                w.setMinimumWidth(0)
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                lay.addWidget(w, 1)
        self.t = t

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.preview_requested.emit(self.idx)
        super().mousePressEvent(e)

    def update_track(self, t, rate, paused):
        st = track_state(t['p'])
        if paused and st == 'down':
            st = 'paused'
        self.t = t
        self.state = st
        self.setProperty('st', st)
        self.style().unpolish(self)
        self.style().polish(self)
        self.no.setVisible(st != 'down')
        self.eq.setVisible(st == 'down')
        self.feat.setText({'done': 'Etiketlendi · kapak eklendi', 'down': 'İndiriliyor', 'paused': 'Duraklatıldı',
                           'wait': 'Sırada'}[st])
        self.bar.set_progress(t['p'] / 100, 'down' if st == 'down' else 'done' if st == 'done' else st)
        kbps = rate if isinstance(rate, int) else 256
        sec = int(t.get('sec') or 0)
        self.size.setText(f'{sec * kbps / 8 / 1000:.1f} MB' if sec > 0 else '—')
        if st == 'done':
            self.mark.setPixmap(icon_pixmap('check', theme.C['mint_tx'], 16))
        else:
            self.mark.clear()


class Chip(QLabel):
    pass


class MusicPage(QWidget):
    fetch_url = Signal(str)
    download_requested = Signal(dict)
    toggle_all = Signal()
    open_dir = Signal()
    rate_changed = Signal(object)
    preview_track = Signal(int)
    options_changed = Signal(dict)
    toggle_theme = Signal()

    def __init__(self):
        super().__init__()
        self.rate, self.paused = 320, False
        self.pattern = 'artist_album'
        self.tracks = []
        self.speed_value = 0.0
        self.album_meta = dict(title='', artist='', year='', source='', url='', folder='')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        content = QWidget()
        body = QHBoxLayout(content)
        body.setContentsMargins(16, 12, 16, 16)
        body.setSpacing(12)
        outer.addWidget(content, 1)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(12)
        left.addWidget(self._hero())
        table = QFrame()
        table.setObjectName('table')
        self.rows_layout = QVBoxLayout(table)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(0)
        self.empty_lbl = QLabel('Bir YouTube Music, YouTube veya SoundCloud albüm/parça adresi yapıştırıp “Albümü getir”e tıkla.')
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.setStyleSheet(f"color: {theme.C['tx3']}; padding: 36px 24px; font-size: 13px;")
        self.rows_layout.addWidget(self.empty_lbl)
        self.rows_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(table)
        left.addWidget(scroll, 1)
        lw = QWidget()
        lw.setLayout(left)
        body.addWidget(lw, 999)
        body.addWidget(self._side(), 1, Qt.AlignmentFlag.AlignTop)
        self.rows = []

    def _header(self):
        from ui.main_window import icon_button
        top = QFrame()
        top.setObjectName('top')
        top.setFixedHeight(62)
        lay = QHBoxLayout(top)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        title = QLabel('Müzik')
        title.setObjectName('h1')
        lay.addWidget(title)
        pill = QFrame()
        pill.setObjectName('pasteWrap')
        pill.setFixedHeight(38)
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(12, 2, 2, 2)
        pl.setSpacing(8)
        self.url_in = QLineEdit()
        self.url_in.setObjectName('paste')
        self.url_in.setPlaceholderText('YouTube Music / SoundCloud albüm veya parça adresi yapıştır…')
        self.url_in.setAccessibleName('Müzik adresi')
        self.url_in.returnPressed.connect(self._emit_fetch)
        self.fetch_btn = QPushButton('Albümü getir')
        self.fetch_btn.setProperty('primary', True)
        self.fetch_btn.setFixedHeight(32)
        self.fetch_btn.clicked.connect(self._emit_fetch)
        pl.addWidget(self.url_in, 1)
        pl.addWidget(self.fetch_btn)
        lay.addWidget(pill, 1)
        seg, self.rate_buttons = segmented(RATES, self._rate)
        seg.setAccessibleName('Ses kalitesi')
        self.rate_buttons[320].setChecked(True)
        lay.addWidget(seg)
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        return top

    def _emit_fetch(self):
        url = self.url_in.text().strip()
        if url:
            self.fetch_url.emit(url)

    def _hero(self):
        f = QFrame()
        f.setProperty('role', 'tile')
        lay = QHBoxLayout(f)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(18)
        self.cover = Cover()
        lay.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignBottom)
        mid = QVBoxLayout()
        mid.setSpacing(0)
        self.cap = QLabel('MÜZİK STÜDYOSU')
        self.cap.setProperty('role', 'lbl')
        self.album = QLabel('Henüz albüm seçilmedi')
        self.album.setObjectName('album')
        self.sub = QLabel('Albüm veya oynatma listesi bağlantısı yapıştırın.')
        self.sub.setStyleSheet(f"color: {theme.C['tx3']};")
        self.status_lbl = QLabel()
        self.status_lbl.setStyleSheet(f"color: {theme.C['coral_tx']}; font-size: 12px;")
        self.status_lbl.hide()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.done_label = QLabel('0 / 0')
        self.done_label.setFont(theme.mono(20, True))
        parts = QLabel('parça hazır')
        parts.setStyleSheet(f"color: {theme.C['tx3']};")
        self.speed = QLabel('0.0 MB/sn')
        self.speed.setFont(theme.mono(13, True))
        self.speed.setStyleSheet(f"color: {theme.C['acc_tx']};")
        row.addWidget(self.done_label)
        row.addWidget(parts)
        row.addStretch(1)
        row.addWidget(self.speed)
        self.all_bar = ChevronBar(8)
        self.all_bar.setMinimumWidth(200)
        mid.addStretch(1)
        mid.addWidget(self.cap)
        mid.addSpacing(4)
        mid.addWidget(self.album)
        mid.addSpacing(4)
        mid.addWidget(self.sub)
        mid.addWidget(self.status_lbl)
        mid.addSpacing(10)
        mid.addLayout(row)
        mid.addSpacing(8)
        mid.addWidget(self.all_bar)
        lay.addLayout(mid, 1)
        btns = QVBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        self.download_btn = QPushButton('Seçili parçaları indir')
        self.download_btn.setProperty('primary', True)
        self.download_btn.setEnabled(False)
        self.download_btn.clicked.connect(self._emit_download)
        row_b = QHBoxLayout()
        row_b.setSpacing(8)
        self.pause_btn = QPushButton('Duraklat')
        self.pause_btn.clicked.connect(self.toggle_all.emit)
        folder = QPushButton('Klasörü aç')
        folder.clicked.connect(self.open_dir.emit)
        row_b.addWidget(self.pause_btn)
        row_b.addWidget(folder)
        btns.addWidget(self.download_btn)
        btns.addLayout(row_b)
        lay.addLayout(btns)
        return f

    def _side(self):
        side = QWidget()
        side.setMinimumWidth(300)
        side.setMaximumWidth(360)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        f, l = tile('Dosya düzeni')
        l.addSpacing(8)
        pseg, self.pattern_buttons = segmented(PATTERNS, self._set_pattern)
        pseg.setAccessibleName('Klasör düzeni')
        self.pattern_buttons['artist_album'].setChecked(True)
        l.addWidget(pseg)
        l.addSpacing(8)
        self.example_path = QLabel()
        self.example_path.setWordWrap(True)
        self.example_path.setFont(theme.mono(11))
        self.example_path.setStyleSheet(f"color: {theme.C['tx3']};")
        l.addWidget(self.example_path)
        s.addWidget(f)
        f, l = tile('Etiketler (ID3)')
        l.addSpacing(8)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(7)
        g.setColumnMinimumWidth(0, 92)
        self.tag_labels = {}
        for r, (key, k, mono) in enumerate([('title', 'Başlık', False), ('artist', 'Sanatçı', False),
                                            ('album', 'Albüm', False), ('track', 'Parça no', True),
                                            ('year', 'Yıl', True), ('cover', 'Kapak', False)]):
            a = QLabel(k)
            a.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
            b = QLabel('—')
            b.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12px;")
            if mono:
                b.setFont(theme.mono(12))
            g.addWidget(a, r, 0)
            g.addWidget(b, r, 1)
            self.tag_labels[key] = b
        l.addLayout(g)
        s.addWidget(f)
        f, l = tile('Seçenekler')
        self.cover_sw, self.norm_sw = Switch(), Switch()
        self.cover_sw.setChecked(True)
        self.cover_sw.setAccessibleName('Kapağı göm')
        self.norm_sw.setAccessibleName('Ses düzeyini eşitle')
        self.cover_sw.toggled.connect(lambda _: self._emit_options())
        self.norm_sw.toggled.connect(lambda _: self._emit_options())
        from ui.add_dialog import option_row
        l.addWidget(option_row('Kapağı göm', 'Her ses dosyasına albüm kapağı eklenir.', self.cover_sw))
        l.addWidget(option_row('Ses düzeyini eşitle', 'Parçalar aynı ses yüksekliğinde çalar.', self.norm_sw))
        s.addWidget(f)
        note = QLabel('DRM korumalı servisler (Spotify, Apple Music vb.) desteklenmez.')
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        note.setContentsMargins(4, 0, 4, 0)
        s.addWidget(note)
        s.addStretch(1)
        self._update_example_path()
        return side

    def _emit_options(self):
        self.options_changed.emit(dict(embed_cover=self.cover_sw.isChecked(), normalize=self.norm_sw.isChecked()))

    def _set_pattern(self, val):
        self.pattern = val
        self._update_example_path()

    def _ext(self):
        return f'.{self.rate}' if isinstance(self.rate, str) else '.mp3'

    def _update_example_path(self):
        base = self.album_meta.get('folder') or 'Müzik'
        artist = self.album_meta.get('artist') or 'Sanatçı'
        album = self.album_meta.get('title') or 'Albüm'
        first = self.tracks[0]['name'] if self.tracks else 'Parça adı'
        ext = self._ext()
        if self.pattern == 'artist_album':
            txt = f'{base}\\{artist}\\{album}\\01 - {first}{ext}'
        else:
            txt = f'{base}\\{album}\\01 - {first}{ext}'
        self.example_path.setText(txt)

    def _rate(self, v):
        self.rate = v
        self.rate_changed.emit(v)
        self._update_example_path()
        self.refresh()

    def set_loading(self, busy, message=''):
        self.fetch_btn.setEnabled(not busy)
        self.fetch_btn.setText('Alınıyor…' if busy else 'Albümü getir')
        if message:
            self.status_lbl.setText(message)
            self.status_lbl.setStyleSheet(f"color: {theme.C['acc_tx' if busy else 'coral_tx']}; font-size: 12px;")
            self.status_lbl.show()
        else:
            self.status_lbl.hide()

    def set_empty(self):
        self.album_meta = dict(title='', artist='', year='', source='', url='', folder='')
        self.cover.set_cover_bytes(None)
        self.cap.setText('MÜZİK STÜDYOSU')
        self.album.setText('Henüz albüm seçilmedi')
        self.sub.setText('YouTube Music veya SoundCloud bağlantısı yapıştırın.')
        self.status_lbl.hide()
        self._clear_rows()
        self.tracks = []
        self.empty_lbl.show()
        self.download_btn.setEnabled(False)
        self.done_label.setText('0 / 0')
        self.speed.setText('0.0 MB/sn')
        self.all_bar.set_progress(0, 'wait', 0)
        for lbl in self.tag_labels.values():
            lbl.setText('—')
        self._update_example_path()

    def _clear_rows(self):
        for r in self.rows:
            self.rows_layout.removeWidget(r)
            r.deleteLater()
        self.rows = []

    def set_album(self, meta, tracks, cover_bytes=None):
        self.album_meta = dict(meta)
        self.cover.set_cover_bytes(cover_bytes)
        src = meta.get('source') or 'Müzik'
        yr = f" · {meta['year']}" if meta.get('year') else ''
        self.cap.setText(f'{src.upper()}{yr}')
        self.album.setText(meta.get('title') or 'Albüm')
        artist = meta.get('artist') or 'Çeşitli sanatçılar'
        self.sub.setText(f'{artist} · {len(tracks)} parça')
        self.status_lbl.hide()
        self._clear_rows()
        self.show_tracks(tracks, 0.0)
        self.update_id3(0)
        self._update_example_path()

    def update_id3(self, idx=0):
        t = self.tracks[idx] if 0 <= idx < len(self.tracks) else None
        self.tag_labels['title'].setText(t['name'] if t else '—')
        self.tag_labels['artist'].setText(self.album_meta.get('artist') or '—')
        self.tag_labels['album'].setText(self.album_meta.get('title') or '—')
        self.tag_labels['track'].setText(f"{t['no']} / {len(self.tracks)}" if t else '—')
        self.tag_labels['year'].setText(self.album_meta.get('year') or '—')
        self.tag_labels['cover'].setText('Gömülü · JPEG' if self.cover_sw.isChecked() else 'Kapalı')

    def _track_toggled(self, idx, on):
        if 0 <= idx < len(self.tracks):
            self.tracks[idx]['checked'] = on
        self._update_download_btn()

    def _update_download_btn(self):
        n = sum(1 for t in self.tracks if t.get('checked', True))
        self.download_btn.setEnabled(n > 0)
        self.download_btn.setText(f'Seçili parçaları indir ({n})' if n else 'Seçili parçaları indir')

    def _emit_download(self):
        chosen = [t for t in self.tracks if t.get('checked', True)]
        if not chosen:
            return
        codec = self.rate if isinstance(self.rate, str) else 'mp3'
        bitrate = None if isinstance(self.rate, str) else int(self.rate)
        self.download_requested.emit(dict(
            url=self.album_meta.get('url') or '',
            title=self.album_meta.get('title') or 'Müzik',
            tracks=chosen,
            codec=codec,
            bitrate=bitrate,
            numbered=True,
            pattern=self.pattern,
            embed_cover=self.cover_sw.isChecked(),
            normalize=self.norm_sw.isChecked(),
        ))

    def show_tracks(self, tracks, speed=0.0):
        self.tracks = [dict(t, checked=t.get('checked', True)) for t in tracks]
        self.speed_value = speed
        self.empty_lbl.setVisible(not self.tracks)
        if not self.rows and self.tracks:
            for idx, t in enumerate(self.tracks):
                row = TrackRow(idx, t)
                row.selected_changed.connect(self._track_toggled)
                row.preview_requested.connect(self._on_row_clicked)
                self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
                self.rows.append(row)
        self._update_download_btn()
        self.refresh()

    def _on_row_clicked(self, idx):
        self.update_id3(idx)
        self.preview_track.emit(idx)

    def refresh(self):
        if not self.tracks:
            return
        done = sum(1 for t in self.tracks if t['p'] >= 100)
        avg = sum(t['p'] for t in self.tracks) / len(self.tracks)
        self.done_label.setText(f'{done} / {len(self.tracks)}')
        running = any(0 < t['p'] < 100 for t in self.tracks) and not self.paused
        self.speed.setText(f'{self.speed_value:.1f} MB/sn' if running else '0.0 MB/sn')
        self.all_bar.set_progress(avg / 100, 'paused' if self.paused else 'down' if running else 'done',
                                  self.speed_value)
        self.pause_btn.setText('Devam et' if self.paused else 'Duraklat')
        for row, t in zip(self.rows, self.tracks):
            row.update_track(t, self.rate, self.paused)
