"""E4 · Ekle / kalite seçimi (approved board Ekle.dc.html): scrim + 720 px modal over the main window.
Video / Yalnız ses, 4-column quality cards (EN İYİ tag, ≈ size), subtitle / part toggles with sliding
start–end fields, folder row, total, Sıraya ekle / Hemen indir. Enter = start now, Esc = close.
N4 (approved 8 Nov): while the site's formats load, skeleton cards of the same size shimmer in place of the
preview and quality cards, the hint reads "Biçimler alınıyor…" and both start buttons wait.
N5 (approved 8 Nov): a plain file link swaps the media part for a file card (type tile, source, name, size), an
editable name with its label above, Boyut / Sürdürme / Bağlantı facts, the folder row and, for a browser capture,
"Tarayıcıda indir" on the left of the footer."""
import os
from urllib.parse import urlsplit

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.detail_drawer import Placeholder
from ui.settings_page import Switch, segmented
from ui.widgets import icon_pixmap

VIDEO = [('2160p', '4K · VP9', 1800), ('1440p', '2K · VP9', 980), ('1080p', 'Full HD · H.264', 410),
         ('720p', 'HD · H.264', 210), ('480p', 'SD', 96), ('360p', 'SD', 58), ('240p', 'Düşük', 34),
         ('144p', 'En düşük', 18)]
AUDIO = [('MP3 320', 'kb/sn · en iyi MP3', 13.6), ('MP3 256', 'kb/sn', 10.9), ('MP3 192', 'kb/sn', 8.2),
         ('MP3 128', 'kb/sn', 5.4), ('M4A', 'özgün · 160 kb/sn', 6.8), ('OPUS', 'özgün · 160 kb/sn', 6.6)]
CUT_FRACTION = 105 / 348  # 1:45 of 5:48, as the board
NAMES = {2160: '4K', 1440: '2K', 1080: 'Full HD', 720: 'HD', 480: 'SD', 360: 'SD', 240: 'Düşük', 144: 'En düşük'}
SHINE_MS = 1300  # board .sk::after
HINT = 'Boyutlar tahminidir; sunucu bildirmezse süre × bit hızından hesaplanır.'


class Skeleton(QWidget):
    """Board .sk: card-coloured rounded box; a soft light band crosses it while visible (static when Windows
    animations are off). Same size as what it stands for, so nothing moves when the real content lands."""

    def __init__(self, w=None, h=80, radius=12):  # 80 = QualityCard height
        super().__init__()
        if w:
            self.setFixedWidth(w)
        self.setFixedHeight(h)
        self.setSizePolicy(QSizePolicy.Policy.Ignored if not w else QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.radius, self.phase = radius, -1.0
        self.anim = motion.loop(self, SHINE_MS, self._step) if theme.animations_enabled() else None

    def _step(self, v):
        self.phase = v
        self.update()

    def showEvent(self, e):
        if self.anim:
            self.anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        if self.anim:
            self.anim.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        p.fillPath(path, QColor(theme.C['card2']))
        if self.phase >= 0:
            x = -r.width() + 2 * r.width() * self.phase
            band = QLinearGradient(QPointF(x, 0), QPointF(x + r.width(), 0))
            glow = QColor(theme.C['tx'])
            glow.setAlphaF(0.07)
            clear = QColor(glow)
            clear.setAlphaF(0)
            band.setColorAt(0, clear)
            band.setColorAt(0.5, glow)
            band.setColorAt(1, clear)
            p.fillPath(path, band)
        p.setPen(QColor(theme.C['line']))
        p.drawPath(path)


def video_list(qualities):
    """inspect_url() qualities -> (label, sub, MB) cards, highest first; one 'En iyi' card if the site lists none."""
    cards = [(q['label'], f"{NAMES.get(q['height'], q['label'])} · {q['extension'].upper()}",
              q['filesize'] / 1e6) for q in qualities]
    return cards or [('En iyi', 'site seçer', 0)]


def audio_list(duration):
    """MP3 sizes from the chosen bitrate; M4A/OPUS keep the site's own audio, about 160 kb/s."""
    mb = lambda kbps: (duration or 0) * kbps / 8 / 1000  # noqa: E731
    return [(f'MP3 {r}', 'kb/sn · en iyi MP3' if r == 320 else 'kb/sn', mb(r)) for r in (320, 256, 192, 128)] + [
        ('M4A', 'özgün · ≈160 kb/sn', mb(160)), ('OPUS', 'özgün · ≈160 kb/sn', mb(160))]


def fmt_size(mb):
    if not mb:
        return '—'  # the site gave no size and no duration
    return f'{mb / 1000:.2f} GB' if mb >= 1000 else f'{mb:.0f} MB'


class QualityCard(QFrame):
    """Board .q: 3 lines (mono label 15/700, sub 11 muted, ≈ size mono 11 tx2), tag top-right, selected = accent
    border + 10% fill. A frame, not a button: a QPushButton lays its own children out over its text."""
    clicked = Signal()

    def __init__(self, label, sub, size, best):
        super().__init__()
        self.setObjectName('qcard')
        self.setFixedHeight(80)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty('on', False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f'{label}, {sub}')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.title = QLabel(label)
        self.title.setFont(theme.mono(15, True))
        self.title.setFixedHeight(20)
        top.addWidget(self.title)
        top.addStretch(1)
        if best:
            tag = QLabel('EN İYİ')
            tag.setObjectName('bestTag')
            top.addWidget(tag, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        self.sub = QLabel(sub)
        self.sub.setObjectName('qsub')
        self.sub.setFixedHeight(15)
        self.size = QLabel(f'≈ {size}')
        self.size.setFont(theme.mono(11))
        self.size.setFixedHeight(15)
        self.size.setStyleSheet(f"color: {theme.C['tx2']};")
        lay.addWidget(self.sub)
        lay.addWidget(self.size)
        lay.addStretch(1)
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def setChecked(self, on):
        self.setProperty('on', on)
        self.style().unpolish(self)
        self.style().polish(self)

    def isChecked(self):
        return bool(self.property('on'))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.isChecked():  # board .q.on::after — 8 px accent dot, bottom-right
            from PySide6.QtGui import QColor, QPainter
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.C['acc']))
            p.drawEllipse(self.width() - 18, self.height() - 18, 8, 8)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def set_size(self, text):
        self.size.setText(f'≈ {text}')


def option_row(title, desc, control, mono_desc=False):
    row = QFrame()
    row.setObjectName('setrow')
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 10, 0, 10)
    lay.setSpacing(12)
    txt = QVBoxLayout()
    txt.setSpacing(0)
    t = QLabel(title)
    t.setStyleSheet('font-size: 13px; font-weight: 600;')
    d = QLabel(desc)
    d.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
    if mono_desc:
        d.setFont(theme.mono(11.5))
    txt.addWidget(t)
    txt.addWidget(d)
    lay.addLayout(txt, 1)
    lay.addWidget(control)
    return row


class AddDialog(QWidget):
    """Full-window overlay: dimmed scrim + centred modal."""
    queued = Signal(dict)
    started = Signal(dict)
    closed = Signal()
    link_changed = Signal(str)  # the user stopped typing a new link: look its formats up
    to_browser = Signal()       # N5: leave this file to the browser's own download

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('scrim')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.mode, self.pick = 'video', {'video': 2, 'audio': 0}
        self.preferred_height = None   # 2.0.5: the quality the browser card was clicked on
        self.default_quality = 'best'  # 2.1.0 F: Ayarlar › Varsayılan video kalitesi
        self.lists = {'video': VIDEO, 'audio': AUDIO}
        self.duration, self.loading = 348, False  # board sample: 5:48
        self.extra = {}  # request fields the choice carries on (headers_ref of a browser capture)
        self.cut = False
        self.sub = True
        self.separate_subtitles = False
        self.queue_names = ['Ana kuyruk']
        self.selected_queue = 'Ana kuyruk'
        self.sub_tracks = []   # 2.0.7: the site's subtitle languages (set_formats)
        self.sub_pick = None   # 2.0.7: the language picked in the browser menu
        root = QVBoxLayout(self)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.modal = QFrame()
        self.modal.setObjectName('modal')
        self.modal.setFixedWidth(720)
        self.modal.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        glow = QGraphicsDropShadowEffect(self.modal)   # 2.0.4 taslak A4: mint glow lifts the window off the app
        glow.setBlurRadius(44)
        glow.setOffset(0, 0)
        tint = QColor(theme.C['bg'])
        tint.setAlpha(160)
        glow.setColor(tint)
        self.modal.setGraphicsEffect(glow)
        root.addWidget(self.modal)
        m = QVBoxLayout(self.modal)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(0)
        # header
        head = QHBoxLayout()
        head.setContentsMargins(20, 18, 20, 0)
        head.setSpacing(10)
        self.title = title = QLabel('İndirme ekle')
        title.setStyleSheet('font-size: 21px; font-weight: 700;')
        self.chip = chip = QLabel('Eklentiden geldi')
        chip.setStyleSheet(f"color: {theme.C['mint_tx']}; border: 1px solid {theme.C['mint_tx']}; "
                           'border-radius: 10px; padding: 1px 8px; font-size: 10.5px; font-weight: 700;')
        close = QPushButton()
        close.setObjectName('ibPush')
        close.setFixedSize(30, 30)
        close.setIcon(icon_pixmap('remove', theme.C['tx2'], 16))
        close.setToolTip('Kapat (Esc)')
        close.setAccessibleName('Kapat')
        close.clicked.connect(self.close_dialog)
        head.addWidget(title)
        head.addSpacing(4)
        head.addWidget(chip)
        head.addStretch(1)
        head.addWidget(close)
        m.addLayout(head)
        # 2.0.11: scrollable body so header & footer buttons never clip on 768p/900p windows
        self.body_scroll = QScrollArea()
        self.body_scroll.setWidgetResizable(True)
        self.body_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_host = QWidget()
        body_lay = QVBoxLayout(self.body_host)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        self.body_scroll.setWidget(self.body_host)
        # link + preview
        box = QVBoxLayout()
        box.setContentsMargins(20, 14, 20, 0)
        box.setSpacing(6)
        lab = QLabel('Bağlantı')
        lab.setStyleSheet('font-size: 12px; font-weight: 600;')
        self.url = QLineEdit('https://www.youtube.com/watch?v=dQw4…')
        self.url.setObjectName('inp')
        self.url.setFont(theme.mono(12.5))
        self.url.setAccessibleName('Bağlantı')
        self.typing = QTimer(self, singleShot=True, interval=450,
                             timeout=lambda: self.link_changed.emit(self.url.text().strip()))
        self.url.textEdited.connect(self._editing)
        box.addWidget(lab)
        box.addWidget(self.url)
        box.addSpacing(6)
        card = QFrame()
        card.setObjectName('previewCard')
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        cl = QHBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(12)
        self.cover = Placeholder('[Kapak]', 128, 72)
        cl.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(3)
        self.vtitle = QLabel('Interstellar — Docking Scene (4K)')
        self.vtitle.setStyleSheet('font-size: 14px; font-weight: 700;')
        self.vmeta = QLabel(f"Kanal adı · <span style='font-family:\"{theme.MONO}\"'>5:48</span> · altyazı: TR, EN")
        self.vmeta.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        self.vsrc = QLabel('Kaynak: youtube.com · 8 kalite, 2 ses akışı bulundu')
        self.vsrc.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        info.addWidget(self.vtitle)
        info.addWidget(self.vmeta)
        info.addSpacing(3)
        info.addWidget(self.vsrc)
        info.addStretch(1)
        cl.addLayout(info, 1)
        skel = QFrame()
        skel.setObjectName('previewCard')
        sl = QHBoxLayout(skel)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(12)
        sl.addWidget(Skeleton(128, 72, 8), 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lines = QVBoxLayout()
        lines.setSpacing(8)
        lines.setContentsMargins(0, 4, 0, 0)
        for width, height in ((300, 13), (180, 10), (220, 10)):
            lines.addWidget(Skeleton(width, height, 6), 0, Qt.AlignmentFlag.AlignLeft)
        lines.addStretch(1)
        sl.addLayout(lines, 1)
        skel.setAccessibleName('Bağlantı inceleniyor')
        self.preview = QStackedWidget()
        self.preview.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.preview.addWidget(card)
        self.preview.addWidget(skel)
        self.preview.addWidget(self._file_card())
        box.addWidget(self.preview)
        body_lay.addLayout(box)
        from PySide6.QtWidgets import QCheckBox, QComboBox, QListWidget
        self.playlist = QFrame()
        playlist_layout = QVBoxLayout(self.playlist)
        playlist_layout.setContentsMargins(20, 8, 20, 4)
        self.select_all = QCheckBox('Tümünü seç')
        self.select_all.clicked.connect(self._select_all)
        self.videos = QListWidget()
        self.videos.setFixedHeight(185)
        self.videos.itemChanged.connect(self._count_selection)
        self.resolution = QComboBox()
        self.resolution.setAccessibleName('Video kalitesi')
        self.resolution.addItems(['En iyi', '2160p', '1440p', '1080p', '720p', '480p', 'MP3 320'])
        playlist_layout.addWidget(self.select_all)
        playlist_layout.addWidget(self.videos)
        playlist_layout.addWidget(QLabel('Video kalitesi · Seçilen çözünürlük yoksa daha düşük kalite kullanılır.'))
        playlist_layout.addWidget(self.resolution)
        self.playlist.hide()
        body_lay.addWidget(self.playlist)
        # mode + quality grid
        self.media_box = QWidget()
        q = QVBoxLayout(self.media_box)
        q.setContentsMargins(20, 12, 20, 0)
        q.setSpacing(0)
        # 2.1.0 A: editable filename for video / music downloads
        mn_row = QHBoxLayout()
        mn_row.setSpacing(8)
        mn_lbl = QLabel('Dosya adı')
        mn_lbl.setStyleSheet('font-size: 12px; font-weight: 600;')
        self.media_name = QLineEdit()
        self.media_name.setObjectName('inp')
        self.media_name.setPlaceholderText('Boş bırakılırsa site başlığı kullanılır')
        self.media_name.setAccessibleName('Video veya müzik dosya adı')
        mn_row.addWidget(mn_lbl)
        mn_row.addWidget(self.media_name, 1)
        q.addLayout(mn_row)
        q.addSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        seg, self.mode_buttons = segmented([('video', 'Video'), ('audio', 'Yalnız ses')], self.set_mode)
        self.mode_buttons['video'].setChecked(True)
        bar.addWidget(seg)
        self.hint = QLabel(HINT)
        self.hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        bar.addWidget(self.hint)
        bar.addStretch(1)
        q.addLayout(bar)
        q.addSpacing(10)
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        for c in range(4):
            self.grid.setColumnStretch(c, 1)
        q.addLayout(self.grid)
        body_lay.addWidget(self.media_box)
        body_lay.addWidget(self._file_box())
        self.cards = []
        # options
        opts = QVBoxLayout()
        opts.setContentsMargins(20, 8, 20, 0)
        opts.setSpacing(0)
        self.sub_switch = Switch()
        self.sub_switch.setChecked(True)
        self.sub_switch.setAccessibleName('Altyazı')
        self.sub_switch.clicked.connect(lambda on: setattr(self, 'sub', on))
        self.sub_row = option_row('Altyazı', 'Türkçe ve İngilizce varsa videonun içine eklenir. İzlerken açıp kapatabilirsin.',
                                  self.sub_switch)
        opts.addWidget(self.sub_row)
        self.srt_switch = Switch()
        self.srt_switch.setAccessibleName('Ayrı .srt dosyası')
        self.srt_switch.clicked.connect(lambda on: setattr(self, 'separate_subtitles', on))
        self.srt_row = option_row('Ayrı .srt dosyası da kaydet', 'Videonun yanına ayrı altyazı dosyası ekler.', self.srt_switch)
        opts.addWidget(self.srt_row)
        self.cut_switch = Switch()
        self.cut_switch.setAccessibleName('Yalnız bir bölüm')
        self.cut_switch.clicked.connect(self.set_cut)
        self.cut_row = option_row('Yalnız bir bölüm', 'Başlangıç ve bitiş arasını indirir.', self.cut_switch)
        opts.addWidget(self.cut_row)
        self.reveal = QFrame()
        rl = QHBoxLayout(self.reveal)
        rl.setContentsMargins(0, 0, 0, 10)
        rl.setSpacing(10)
        self.start_edit, self.end_edit = QLineEdit('01:20'), QLineEdit('03:05')
        for lab_text, edit in (('Başlangıç', self.start_edit), ('Bitiş', self.end_edit)):
            col = QVBoxLayout()
            col.setSpacing(6)
            l = QLabel(lab_text)
            l.setStyleSheet('font-size: 12px; font-weight: 600;')
            edit.setObjectName('inp')
            edit.setFont(theme.mono(13))
            edit.setAccessibleName(lab_text)
            edit.textChanged.connect(self._update_cut_dur)
            col.addWidget(l)
            col.addWidget(edit)
            rl.addLayout(col, 1)
        self.cut_dur = QLabel('1:45')
        self.cut_dur.setFont(theme.mono(13))
        self.cut_dur.setStyleSheet(f"color: {theme.C['tx3']};")
        rl.addWidget(self.cut_dur, 0, Qt.AlignmentFlag.AlignBottom)
        self.reveal.hide()
        opts.addWidget(self.reveal)
        self.queue_row_host = QWidget()
        self.queue_row_lay = QVBoxLayout(self.queue_row_host)
        self.queue_row_lay.setContentsMargins(0, 0, 0, 0)
        self.queue_row_host.hide()
        opts.addWidget(self.queue_row_host)
        change = QPushButton('Değiştir')
        change.clicked.connect(self._pick_folder)
        self.folder = ''
        folder_row = option_row('Klasör', r'D:\İndirilenler\Video', change, mono_desc=True)
        self.folder_label = folder_row.findChildren(QLabel)[1]
        opts.addWidget(folder_row)
        self.blackbox = False   # 2.0.5 Kara kutu (file downloads only; taslak sekme 1)
        self.box_switch = Switch()
        self.box_switch.setProperty('tone', 'amber')
        self.box_switch.setAccessibleName('Kara kutuya indir')
        self.box_switch.clicked.connect(self.set_blackbox)
        self.box_row = option_row('Kara kutuya indir',
                                  'Taranana kadar açılamaz; taranmazsa 6 saatte kalıcı silinir.', self.box_switch)
        self.box_row.hide()
        opts.addWidget(self.box_row)
        body_lay.addLayout(opts)
        m.addWidget(self.body_scroll, 1)
        # footer
        foot = QFrame()
        foot.setObjectName('modalFoot')
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(20, 14, 20, 14)
        fl.setSpacing(10)
        self.total = QLabel()
        self.total.setTextFormat(Qt.TextFormat.RichText)
        keys = QLabel(f"<span style='{self._kbd()}'>Enter</span> hemen indir · "
                      f"<span style='{self._kbd()}'>Esc</span> kapat")
        keys.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px;")
        self.queue = queue = QPushButton('Sıraya ekle')
        queue.clicked.connect(lambda: self._go(self.queued))
        self.now = QPushButton('Hemen indir')
        self.now.setProperty('primary', True)
        self.now.setObjectName('startBtn')
        from PySide6.QtGui import QIcon
        self.now.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        self.now.clicked.connect(lambda: self._go(self.started))
        self.browser_btn = QPushButton('Tarayıcıda indir')
        self.browser_btn.setObjectName('linkBtn')
        self.browser_btn.setToolTip('SDM indirmez; dosya tarayıcının kendi indirmesine bırakılır')
        self.browser_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browser_btn.clicked.connect(self._browser)
        self.browser_btn.hide()
        fl.addWidget(self.browser_btn)
        fl.addWidget(self.total)
        fl.addWidget(keys)
        fl.addStretch(1)
        fl.addWidget(queue)
        fl.addWidget(self.now)
        m.addSpacing(6)
        m.addWidget(foot)
        self.hide()
        self._rebuild()

    @staticmethod
    def _kbd():
        return (f"font-family:'{theme.MONO}'; font-weight:700; font-size:10px; color:{theme.C['tx2']}; "
                f"border:1px solid {theme.C['line']}; padding:1px 5px;")

    # ---- state ----
    def _list(self):
        return self.lists[self.mode]

    def _fraction(self):
        """Part of the video the cut keeps: real start/end over the real length, else the board sample."""
        if not self.cut:
            return 1
        from ui.engine_link import seconds
        try:
            kept = seconds(self.end_edit.text()) - seconds(self.start_edit.text())
            return max(0.0, min(1.0, kept / self.duration))
        except (ValueError, ZeroDivisionError):
            return CUT_FRACTION

    # ---- file link (N5) ----
    def _file_card(self):
        card = QFrame()
        card.setObjectName('previewCard')
        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(14)
        self.tile = QFrame()
        self.tile.setObjectName('fileTile')
        self.tile.setFixedSize(72, 72)
        tl = QVBoxLayout(self.tile)
        tl.setContentsMargins(0, 12, 0, 10)
        tl.setSpacing(4)
        icon = QLabel()
        icon.setPixmap(icon_pixmap('file', theme.C['acc'], 22))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tile_ext = QLabel('FILE')
        self.tile_ext.setFont(theme.mono(11, True))
        self.tile_ext.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tile_ext.setStyleSheet(f"color: {theme.C['acc']};")
        tl.addWidget(icon)
        tl.addWidget(self.tile_ext)
        self.tile_lock = QLabel(self.tile)   # 2.0.5 Kara kutu badge
        self.tile_lock.setStyleSheet(f"background: {theme.C['amber']}; border-radius: 11px;")   # beats #modal QLabel
        self.tile_lock.setPixmap(icon_pixmap('lock', '#1A1405', 12))
        self.tile_lock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tile_lock.setGeometry(50, 50, 22, 22)
        self.tile_lock.hide()
        lay.addWidget(self.tile)
        col = QVBoxLayout()
        col.setSpacing(3)
        self.fsrc = QLabel()
        self.fsrc.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        self.fname = QLabel()
        self.fname.setStyleSheet('font-size: 14px; font-weight: 700;')
        self.fmeta = QLabel()
        self.fmeta.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px;")
        for w in (self.fsrc, self.fname, self.fmeta):
            col.addWidget(w)
        lay.addLayout(col, 1)
        return card

    def _file_box(self):
        self.file_box = QWidget()
        lay = QVBoxLayout(self.file_box)
        lay.setContentsMargins(20, 14, 20, 0)
        lay.setSpacing(6)
        lab = QLabel('Dosya adı')
        lab.setStyleSheet('font-size: 12px; font-weight: 600;')
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName('inp')
        self.name_edit.setFont(theme.mono(12.5))
        self.name_edit.setAccessibleName('Dosya adı')
        self.name_edit.textEdited.connect(self._renamed)
        lay.addWidget(lab)
        lay.addWidget(self.name_edit)
        lay.addSpacing(4)
        facts = QHBoxLayout()
        facts.setSpacing(8)
        self.facts = {}
        for key, title in (('size', 'Boyut'), ('resume', 'Sürdürme'), ('conn', 'Bağlantı')):
            box = QFrame()
            box.setObjectName('fact')
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(3)
            small = QLabel(title)
            small.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px;")
            value = QLabel()
            value.setStyleSheet('font-size: 14px; font-weight: 700;')
            bl.addWidget(small)
            bl.addWidget(value)
            facts.addWidget(box, 1)
            self.facts[key] = value
        lay.addLayout(facts)
        self.file_box.hide()
        return self.file_box

    def set_blackbox(self, on):
        from PySide6.QtGui import QIcon
        self.blackbox = on
        self.box_switch.setChecked(on)
        self.tile_lock.setVisible(on)
        self.tile_lock.raise_()
        for w in (self.tile, self.now):
            w.setProperty('amber', on)
            w.style().unpolish(w)
            w.style().polish(w)
        self.now.setText('Kara kutuya indir' if on else 'Hemen indir')
        self.now.setIcon(QIcon(icon_pixmap('chev', '#1A1405' if on else theme.C['on_acc'], 15)))

    def _renamed(self, text):
        self.fname.setText(text)
        ext = text.rsplit('.', 1)[1][:4].upper() if '.' in text.strip('.') else 'FILE'
        self.tile_ext.setText(ext)

    def set_file(self, url, found, connections=16):
        """prepare_transfer() result for a plain file link: name, size, whether the server serves ranges."""
        if url != self.url.text().strip():
            return
        self._reset_list()
        self.loading, self.mode = False, 'file'
        self.preview.setCurrentIndex(2)
        self.box_row.show()
        self.set_blackbox(False)
        self.media_box.hide()
        self.sub_row.hide()
        self.srt_row.hide()
        self.cut_row.hide()
        self.reveal.hide()
        self.file_box.show()
        self.browser_btn.setVisible(self.chip.isVisible())
        self.total.hide()
        name = found.get('filename') or 'dosya'
        self.name_edit.setText(name)
        self._renamed(name)
        size = found.get('filesize') or 0
        size_text = fmt_size(size / 1e6) if size else 'Bilinmiyor'
        resumable = bool(found.get('supports_ranges'))
        self.fsrc.setText(('Tarayıcıdan yakalandı · ' if self.chip.isVisible() else 'Kaynak: ') + (urlsplit(url).hostname or ''))
        self.fmeta.setText(f"<span style='font-family:\"{theme.MONO}\"'>{size_text}</span> · "
                           + ('sunucu parça parça indirmeye izin veriyor' if resumable else 'sunucu tek parça veriyor'))
        self.facts['size'].setText(size_text)
        self.facts['size'].setFont(theme.mono(14, True))
        self.facts['resume'].setText('Destekleniyor' if resumable else 'Yok')
        self.facts['resume'].setStyleSheet('font-size: 14px; font-weight: 700; color: '
                                           + (theme.C['mint_tx'] if resumable else theme.C['tx2']) + ';')
        self.facts['conn'].setText(str(connections if resumable else 1))
        self.facts['conn'].setFont(theme.mono(14, True))
        for button in (self.queue, self.now):
            button.setEnabled(True)
        self.now.setToolTip('Hemen indir (Enter)')
        if self.isVisible():
            self._fit_modal()
        motion.rise_in([self.preview, self.file_box])

    def _editing(self):
        self._reset_list()
        self.typing.start()
        self.queue.setEnabled(False)
        self.now.setEnabled(False)

    def _reset_list(self):
        self.playlist.hide()
        self.videos.clear()
        self.preview.show()
        self.title.setText('İndirme ekle')
        self.queue.setText('Sıraya ekle')

    def set_playlist(self, url, result):
        if url != self.url.text().strip():
            return
        from PySide6.QtWidgets import QListWidgetItem
        from PySide6.QtCore import QSignalBlocker
        self._media_mode()
        self.loading = False
        self.title.setText('Oynatma listesi')
        for widget in (self.preview, self.media_box, self.sub_row, self.srt_row, self.cut_row, self.reveal):
            widget.hide()
        self.playlist.show()
        self.select_all.setText('Tümünü seç · İlk 100 öğe' if len(result['entries']) >= 100 else 'Tümünü seç')
        self.select_all.setEnabled(bool(result['entries']))
        with QSignalBlocker(self.videos):
            self.videos.clear()
            for link, title in result['entries']:
                item = QListWidgetItem(title or 'Video', self.videos)
                item.setData(Qt.ItemDataRole.UserRole, link)
                item.setCheckState(Qt.CheckState.Checked)
        self.resolution.setCurrentIndex(max(0, self.resolution.findText(f'{self.preferred_height}p' if self.preferred_height else str(self.default_quality) + 'p')))
        self._count_selection()
        if self.isVisible():
            self._fit_modal()

    def _select_all(self, on):
        from PySide6.QtCore import QSignalBlocker
        with QSignalBlocker(self.videos):
            for i in range(self.videos.count()):
                self.videos.item(i).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._count_selection()

    def _selected_videos(self):
        return [(item.data(Qt.ItemDataRole.UserRole), item.text()) for i in range(self.videos.count())
                if (item := self.videos.item(i)).checkState() == Qt.CheckState.Checked]

    def _count_selection(self):
        count = len(self._selected_videos())
        self.select_all.setChecked(bool(count) and count == self.videos.count())
        self.total.setText(f'{count} / {self.videos.count()} video' if self.videos.count() else 'Erişilebilir video bulunamadı')
        self.queue.setText(f'Sıraya ekle ({count})')
        self.now.setToolTip('Seçili videoları indir')
        self.queue.setEnabled(bool(count))
        self.now.setEnabled(bool(count))

    def _media_mode(self):
        self._reset_list()
        if self.mode == 'file':
            self.mode = 'audio' if self.mode_buttons['audio'].isChecked() else 'video'
        self.media_box.show()
        self.box_row.hide()
        self.blackbox = False
        self.sub_row.show()
        self.srt_row.show()
        self.cut_row.show()
        self.reveal.setVisible(self.cut)
        self.file_box.hide()
        self.browser_btn.hide()
        self.total.show()

    # ---- formats (N4) ----
    def set_loading(self):
        self._media_mode()
        self.loading = True
        self.preview.setCurrentIndex(1)
        self.hint.setText(f"<span style='color:{theme.C['acc']}'>●</span> Biçimler alınıyor…")
        self._clear()
        for i in range(8):
            self.grid.addWidget(Skeleton(), i // 4, i % 4)
        for button in (self.queue, self.now):
            button.setEnabled(False)
        self.now.setToolTip('Biçimler gelince açılır')
        self.total.setText(f"<span style='color:{theme.C['tx3']}; font-size:12px'>Toplam ≈ …</span>")

    def set_formats(self, url, found):
        """inspect_url() result for `url`; a stale answer (the link changed meanwhile) is dropped."""
        if url != self.url.text().strip():
            return
        self.duration = found.get('duration') or 0
        qualities = found.get('qualities') or []
        self.lists = {'video': video_list(qualities), 'audio': audio_list(self.duration)}
        self.pick = {'video': 0, 'audio': 0}
        target_h = self.preferred_height or (int(self.default_quality) if str(self.default_quality).isdigit() else None)
        if target_h and qualities:   # browser pick wins; else Ayarlar › Varsayılan video kalitesi
            self.pick['video'] = min(range(len(qualities)),
                                     key=lambda i: abs((qualities[i].get('height') or 0) - target_h))
        title = found.get('title') or 'Video'
        self.vtitle.setText(title)
        if not self.extra.get('name'):
            self.media_name.setText(title)
            self._initial_media_title = title
        else:
            self.media_name.setText(self.extra['name'])
            self._initial_media_title = self.extra['name']
        self.sub_tracks = [track['lang'] for track in found.get('subtitles') or []]
        from PySide6.QtGui import QImage
        self.cover.set_image(QImage.fromData(found['cover']) if found.get('cover') else None)
        minutes, secs = divmod(int(self.duration), 60)
        self.vmeta.setText(f"<span style='font-family:\"{theme.MONO}\"'>{minutes}:{secs:02d}</span>"
                           if self.duration else 'Süre bilinmiyor')
        self.vsrc.setText(f"Kaynak: {urlsplit(url).hostname or ''} · {len(qualities)} kalite bulundu")
        self._ready()

    def set_failed(self, url, text):
        if url != self.url.text().strip():
            return
        self.duration = 0
        self.lists = {'video': video_list([]), 'audio': audio_list(0)}
        self.pick = {'video': 0, 'audio': 0}
        self.vtitle.setText('Biçimler alınamadı')
        self.sub_tracks = []
        self.cover.set_image(None)
        self.vmeta.setText(text)
        self.vsrc.setText('En iyi kalite yine de denenebilir.')
        self._ready()

    def _ready(self):
        self._media_mode()
        self.loading = False
        self.preview.setCurrentIndex(0)
        self.hint.setText(HINT)
        for button in (self.queue, self.now):
            button.setEnabled(True)
        self.now.setToolTip('Hemen indir (Enter)')
        self._rebuild()
        motion.rise_in([self.preview] + self.cards)

    def _clear(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.hide()  # deleteLater waits for the event loop; never let the old card show under the new one
                w.deleteLater()
        self.cards = []

    def _rebuild(self):
        self._clear()
        k = self._fraction()
        for i, (label, sub, mb) in enumerate(self._list()):
            card = QualityCard(label, sub, fmt_size(mb * k), i == 0)
            card.clicked.connect(lambda idx=i: self._pick(idx))
            self.grid.addWidget(card, i // 4, i % 4)
            self.cards.append(card)
        self.cards[self.pick[self.mode]].setChecked(True)
        self._update_total()
        if self.isVisible():
            self._fit_modal()

    def _pick(self, idx):
        self.pick[self.mode] = idx
        for i, c in enumerate(self.cards):
            c.setChecked(i == idx)
        self._update_total()

    def set_mode(self, mode):
        self.mode = mode
        if not self.loading:
            self._rebuild()

    def set_cut(self, on):
        self.cut = on
        self.reveal.setVisible(on)
        if on:
            self._update_cut_dur()
            motion.rise_in([self.reveal])
        k = self._fraction()
        for card, (_, _, mb) in zip(self.cards, self._list()):
            card.set_size(fmt_size(mb * k))
        self._update_total()
        if self.isVisible():
            self._fit_modal()

    def _update_cut_dur(self):
        from ui.engine_link import seconds
        try:
            diff = int(round(seconds(self.end_edit.text()) - seconds(self.start_edit.text())))
            if diff <= 0:
                raise ValueError
            h, rem = divmod(diff, 3600)
            m, s = divmod(rem, 60)
            self.cut_dur.setText(f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}')
            self.cut_dur.setStyleSheet(f"color: {theme.C['mint_tx']};")
        except ValueError:
            self.cut_dur.setText('Geçersiz')
            self.cut_dur.setStyleSheet(f"color: {theme.C['coral_tx']};")
        if self.cut and not self.loading and self.cards:
            k = self._fraction()
            for card, (_, _, mb) in zip(self.cards, self._list()):
                card.set_size(fmt_size(mb * k))
            self._update_total()

    def set_queues(self, names):
        self.queue_names = list(names) or ['Ana kuyruk']
        if self.selected_queue not in self.queue_names:
            self.selected_queue = self.queue_names[0]
        while self.queue_row_lay.count():
            w = self.queue_row_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        if len(self.queue_names) > 1:
            seg, btns = segmented([(q, q) for q in self.queue_names], lambda v: setattr(self, 'selected_queue', v))
            btns[self.selected_queue].setChecked(True)
            self.queue_row_lay.addWidget(option_row('Kuyruk', 'Bu indirme seçilen kuyruğa gider.', seg))
            self.queue_row_host.show()
        else:
            self.queue_row_host.hide()

    def set_default_quality(self, value):
        self.default_quality = value if value in ('best', '1080', '720') else 'best'

    def _update_total(self):
        if self.loading:
            return
        _, _, mb = self._list()[self.pick[self.mode]]
        k = self._fraction()
        self.total.setText(f"<span style='color:{theme.C['tx3']}; font-size:12px'>Toplam ≈ </span>"
                           f"<b style='font-family:\"{theme.MONO}\"; font-size:12px; color:{theme.C['tx']}'>"
                           f"{fmt_size(mb * k)}</b>")

    def choice(self):
        if not self.playlist.isHidden():
            return dict(url=self.url.text().strip(), videos=self._selected_videos(), folder=self.folder,
                        mode='audio' if self.resolution.currentText().startswith('MP3') else 'video',
                        quality=self.resolution.currentText(), queue=self.selected_queue,
                        subtitles=self._subtitles(), separate_subtitles=self.separate_subtitles)
        if self.mode == 'file':
            return dict(self.extra, url=self.url.text(), mode='file', name=self.name_edit.text().strip(),
                        folder=self.folder, queue=self.selected_queue, blackbox=self.blackbox)
        label, _, mb = self._list()[self.pick[self.mode]]
        out = dict(url=self.url.text(), mode=self.mode, folder=self.folder, queue=self.selected_queue,
                   quality=label, subtitles=self._subtitles(), separate_subtitles=self.separate_subtitles,
                   cut=self.cut, **self.extra, start=self.start_edit.text() if self.cut else None,
                   end=self.end_edit.text() if self.cut else None, size_mb=mb * self._fraction())
        typed = self.media_name.text().strip()
        if typed and typed != getattr(self, '_initial_media_title', ''):
            from utils import clean_filename
            out['name'] = clean_filename(typed)
        return out

    def _subtitles(self):
        """2.0.7: languages to embed: the browser's pick, else the site's Turkish and English tracks."""
        if not self.sub or self.mode != 'video' or self.cut:
            return ()
        if self.sub_pick in self.sub_tracks:
            return (self.sub_pick,)
        return tuple(lang for lang in self.sub_tracks if lang.split('-')[0].split('_')[0].lower() in ('tr', 'en'))

    # ---- show / hide ----
    def open_with(self, host: QWidget, url='', from_browser=False, extra=None, probe=True):
        """Open on a real link (clipboard, tray, browser); its formats are looked up at once."""
        self._reset_list()
        self.chip.setVisible(from_browser)
        self.preferred_height = None
        self.sub = True
        self.sub_switch.setChecked(True)
        self.sub_pick = None
        self.media_name.clear()
        self._initial_media_title = ''
        self.extra = dict(extra or {})
        self.url.setText(url)
        self.open_over(host)
        self.typing.stop()
        if probe and not url.strip():
            self.loading = True
            for widget in (self.preview, self.media_box, self.file_box, self.sub_row, self.cut_row,
                           self.reveal, self.box_row, self.browser_btn, self.total):
                widget.hide()
            self.queue.setEnabled(False)
            self.now.setEnabled(False)
            self.url.setPlaceholderText('Video, oynatma listesi veya dosya bağlantısını yapıştır')
            self.url.setFocus()
        elif probe:
            self.link_changed.emit(url.strip())

    def prefer(self, audio, height=None):
        """2.0.5: the browser's Video / Yalnız ses choice (and the clicked height) carries into this dialog."""
        self.preferred_height = None if audio else height
        self.mode_buttons['audio' if audio else 'video'].click()

    def prefer_subtitle(self, lang):
        """2.0.7: the browser menu's Altyazı choice: a language, or '' for Altyazısız."""
        self.sub = bool(lang)
        self.sub_switch.setChecked(self.sub)
        self.sub_pick = lang or None

    def _fit_modal(self):
        """Keep the modal snug to its content without ever clipping header/footer on short windows."""
        self.body_host.adjustSize()
        body_h = self.body_host.sizeHint().height()
        max_h = max(360, self.height() - 32)
        chrome_h = 132  # header + footer + margins
        avail_body = max(200, max_h - chrome_h)
        self.body_scroll.setFixedHeight(min(body_h + 6, avail_body))
        self.modal.setMaximumHeight(max_h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible():
            self._fit_modal()

    def open_over(self, host: QWidget):
        self.setGeometry(host.rect())
        self._fit_modal()
        self.show()
        self.raise_()
        self.setFocus()
        motion.rise_in([self.modal])

    def set_folder(self, folder):
        self.folder = folder
        self.folder_label.setText(folder)

    def _pick_folder(self):
        from PySide6.QtWidgets import QFileDialog
        folder = QFileDialog.getExistingDirectory(self, 'Kayıt klasörü', self.folder)
        if folder:
            self.set_folder(os.path.normpath(folder))

    def _browser(self):
        self.to_browser.emit()
        self.close_dialog()

    def _go(self, signal):
        if not self.now.isEnabled() or self.typing.isActive():
            return
        signal.emit(self.choice())
        self.close_dialog()

    def close_dialog(self):
        self.hide()
        self.closed.emit()

    def mousePressEvent(self, e):
        if not self.modal.geometry().contains(e.position().toPoint()):
            self.close_dialog()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_dialog()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self.loading:
                self._go(self.started)
        else:
            super().keyPressEvent(e)
