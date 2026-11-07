"""E5 · Müzik modu (approved board Muzik.dc.html): header with source chip + bit-rate segment, album hero
(vizör-corner cover, 28/800 title, progress), 24-track list with equalizer on the downloading ones, side column
(file layout chips, ID3 tags, options). Data in as dicts; `board_demo()` = the board's own numbers."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from ui import theme
from ui.detail_drawer import Placeholder
from ui.settings_page import Switch, segmented
from ui.widgets import ChevronBar, ElideLabel, Eq, icon_pixmap

RATES = [(320, 'MP3 320'), (256, '256'), (192, '192'), (128, '128 kb/sn')]
NAMES = ['Morning Coffee', 'Rainy Window', 'Late Bus', 'Paper Planes', 'Soft Static', 'Library Hours', 'Warm Tape',
         'Night Market', 'Slow Steps', 'City Lights', 'Old Radio', 'Blue Hour', 'Quiet Street', 'Window Seat',
         'Sunday Notes', 'Dust & Vinyl', 'Cloud Walk', 'Tea Break', 'Faded Photo', 'Snow Day', 'Last Train',
         'Small Room', 'Moon Glow', 'Goodnight']
TRACK_COLS = (34, None, 120, 64, 90, 30)


def board_demo():
    return [dict(no=i + 1, name=n, sec=150 + ((i * 37) % 90),
                 p=100 if i < 13 else 55 if i == 13 else 20 if i == 14 else 0) for i, n in enumerate(NAMES)]


def track_state(p):
    return 'done' if p >= 100 else 'down' if p > 0 else 'wait'


class Cover(QWidget):
    """Board .cover: 148 px, striped placeholder inset 8, 18 px mint vizör corners."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(148, 148)
        self.ph = Placeholder('[Albüm kapağı]', 132, 132)
        self.ph.setParent(self)
        self.ph.move(8, 8)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.C['mint']), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        s, k = self.width() - 1, 18
        for x, y, dx, dy in ((1, 1, 1, 1), (s, 1, -1, 1), (1, s, 1, -1), (s, s, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))


class TrackRow(QFrame):
    def __init__(self, t):
        super().__init__()
        self.setObjectName('trk')
        self.setMinimumHeight(44)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(12)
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
        self.dur = QLabel(f"{t['sec'] // 60}:{t['sec'] % 60:02d}")
        self.dur.setFont(theme.mono(12))
        self.dur.setStyleSheet(f"color: {theme.C['tx3']};")
        self.size = QLabel()
        self.size.setFont(theme.mono(12))
        self.mark = QLabel()
        self.mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from ui.main_window import grid_row  # same grid helper as the queue rows
        import ui.main_window as mw
        saved = mw.COLS
        mw.COLS = TRACK_COLS[:1] + (None,) + TRACK_COLS[2:]
        cells = [self.no_box, names, self.bar, self.dur, self.size, self.mark]
        for width, w in zip(mw.COLS, cells):
            if width:
                w.setFixedWidth(width)
                lay.addWidget(w)
            else:
                w.setMinimumWidth(0)
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                lay.addWidget(w, 1)
        mw.COLS = saved
        self.t = t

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
        self.size.setText(f"{t['sec'] * rate / 8 / 1000:.1f} MB")
        if st == 'done':
            self.mark.setPixmap(icon_pixmap('check', theme.C['mint_tx'], 16))
        else:
            self.mark.clear()


class Chip(QLabel):
    pass


class MusicPage(QWidget):
    toggle_all = Signal()
    open_dir = Signal()
    rate_changed = Signal(int)
    toggle_theme = Signal()

    def __init__(self):
        super().__init__()
        self.rate, self.paused = 320, False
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
        chip = QLabel('music.youtube.com')
        chip.setStyleSheet(f"color: {theme.C['acc_tx']}; border: 1px solid {theme.C['acc_tx']}; border-radius: 10px; "
                           'padding: 1px 8px; font-size: 10.5px; font-weight: 700;')
        lay.addWidget(title)
        lay.addWidget(chip)
        lay.addStretch(1)
        seg, self.rate_buttons = segmented(RATES, self._rate)
        seg.setAccessibleName('Ses kalitesi')
        self.rate_buttons[320].setChecked(True)
        lay.addWidget(seg)
        self.theme_btn = icon_button('moon', 'Açık / koyu tema')
        self.theme_btn.clicked.connect(self.toggle_theme.emit)
        lay.addWidget(self.theme_btn)
        return top

    def _hero(self):
        f = QFrame()
        f.setProperty('role', 'tile')
        lay = QHBoxLayout(f)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(18)
        lay.addWidget(Cover(), 0, Qt.AlignmentFlag.AlignBottom)
        mid = QVBoxLayout()
        mid.setSpacing(0)
        cap = QLabel('ALBÜM · 2024')
        cap.setProperty('role', 'lbl')
        self.album = QLabel('Lo-fi Beats')
        self.album.setObjectName('album')
        sub = QLabel(f"Sanatçı adı · <span style='font-family:\"{theme.MONO}\"'>24 parça · 1 sa 12 dk</span>")
        sub.setStyleSheet(f"color: {theme.C['tx3']};")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.done_label = QLabel()
        self.done_label.setFont(theme.mono(20, True))
        parts = QLabel('parça hazır')
        parts.setStyleSheet(f"color: {theme.C['tx3']};")
        self.speed = QLabel()
        self.speed.setFont(theme.mono(13, True))
        self.speed.setStyleSheet(f"color: {theme.C['acc_tx']};")
        row.addWidget(self.done_label)
        row.addWidget(parts)
        row.addStretch(1)
        row.addWidget(self.speed)
        self.all_bar = ChevronBar(8)
        self.all_bar.setMinimumWidth(200)
        mid.addStretch(1)
        mid.addWidget(cap)
        mid.addSpacing(4)
        mid.addWidget(self.album)
        mid.addSpacing(4)
        mid.addWidget(sub)
        mid.addSpacing(12)
        mid.addLayout(row)
        mid.addSpacing(10)
        mid.addWidget(self.all_bar)
        lay.addLayout(mid, 1)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.pause_btn = QPushButton('Duraklat')
        self.pause_btn.clicked.connect(self.toggle_all.emit)
        folder = QPushButton('Klasörü aç')
        folder.setProperty('primary', True)
        folder.clicked.connect(self.open_dir.emit)
        btns.addWidget(self.pause_btn)
        btns.addWidget(folder)
        lay.addLayout(btns)
        return f

    def _side(self):
        side = QWidget()
        side.setMinimumWidth(300)
        side.setMaximumWidth(360)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(12)
        from ui.widgets import tile
        f, l = tile('Dosya düzeni')
        l.addSpacing(8)
        pat = QLabel()
        pat.setTextFormat(Qt.TextFormat.RichText)
        pat.setWordWrap(True)
        chip = (f"background:{theme.C['card2']}; border:1px solid {theme.C['line']}; "
                "padding:3px 7px; border-radius:6px;")
        dim = f"color:{theme.C['tx3']}"
        pat.setText(
            f"<span style=\"font-family:'{theme.MONO}'; font-size:12px\">"
            + ''.join(f"<span style=\"{chip}\">&nbsp;{t}&nbsp;</span>" if v else f"<span style=\"{dim}\">{t}</span>"
                      for t, v in (('Sanatçı', True), ('\\', False), ('Albüm', True), ('\\', False), ('01', True),
                                   (' - ', False), ('Parça', True), ('.mp3', False))) + "</span>")
        l.addWidget(pat)
        l.addSpacing(10)
        ex = QLabel('D:\\Müzik\\Sanatçı adı\\Lo-fi Beats\\\n01 - Morning Coffee.mp3')
        ex.setFont(theme.mono(11))
        ex.setStyleSheet(f"color: {theme.C['tx3']};")
        l.addWidget(ex)
        s.addWidget(f)
        f, l = tile('Etiketler (ID3)')
        l.addSpacing(8)
        from PySide6.QtWidgets import QGridLayout
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(7)
        g.setColumnMinimumWidth(0, 96)
        for r, (k, v, mono) in enumerate([('Başlık', 'Morning Coffee', False), ('Sanatçı', 'Sanatçı adı', False),
                                          ('Albüm', 'Lo-fi Beats', False), ('Parça no', '1 / 24', True),
                                          ('Yıl', '2024', True), ('Kapak', 'Gömülü · 1200 × 1200', False)]):
            a = QLabel(k)
            a.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
            b = QLabel(v)
            b.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12px;")
            if mono:
                b.setFont(theme.mono(12))
            g.addWidget(a, r, 0)
            g.addWidget(b, r, 1)
        l.addLayout(g)
        s.addWidget(f)
        f, l = tile('Seçenekler')
        self.cover_sw, self.norm_sw = Switch(), Switch()
        self.cover_sw.setChecked(True)
        self.cover_sw.setAccessibleName('Kapağı göm')
        self.norm_sw.setAccessibleName('Ses düzeyini eşitle')
        from ui.add_dialog import option_row
        l.addWidget(option_row('Kapağı göm', "Her MP3'e albüm kapağı eklenir.", self.cover_sw))
        l.addWidget(option_row('Ses düzeyini eşitle', 'Parçalar aynı yükseklikte çalar.', self.norm_sw))
        s.addWidget(f)
        note = QLabel('DRM korumalı servisler (Spotify vb.) desteklenmez.')
        note.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        note.setContentsMargins(4, 0, 4, 0)
        s.addWidget(note)
        s.addStretch(1)
        return side

    def _rate(self, v):
        self.rate = v
        self.rate_changed.emit(v)
        self.refresh()

    def show_tracks(self, tracks, speed=0.0):
        self.tracks = tracks
        self.speed_value = speed
        if not self.rows:
            for t in tracks:
                row = TrackRow(t)
                self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
                self.rows.append(row)
        self.refresh()

    def refresh(self):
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
