"""E4 · Ekle / kalite seçimi (approved board Ekle.dc.html): scrim + 720 px modal over the main window.
Video / Yalnız ses, 4-column quality cards (EN İYİ tag, ≈ size), subtitle / part toggles with sliding
start–end fields, folder row, total, Sıraya ekle / Hemen indir. Enter = start now, Esc = close."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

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


def fmt_size(mb):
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

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('scrim')
        self.mode, self.pick = 'video', {'video': 2, 'audio': 0}
        self.cut = False
        self.sub = True
        root = QVBoxLayout(self)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.modal = QFrame()
        self.modal.setObjectName('modal')
        self.modal.setFixedWidth(720)
        self.modal.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        root.addWidget(self.modal)
        m = QVBoxLayout(self.modal)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(0)
        # header
        head = QHBoxLayout()
        head.setContentsMargins(20, 18, 20, 0)
        head.setSpacing(10)
        title = QLabel('İndirme ekle')
        title.setStyleSheet('font-size: 17px; font-weight: 700;')
        chip = QLabel('Eklentiden geldi')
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
        box.addWidget(lab)
        box.addWidget(self.url)
        box.addSpacing(6)
        card = QFrame()
        card.setObjectName('previewCard')
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        cl = QHBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(12)
        cl.addWidget(Placeholder('[Kapak]', 128, 72), 0, Qt.AlignmentFlag.AlignTop)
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
        box.addWidget(card)
        m.addLayout(box)
        # mode + quality grid
        q = QVBoxLayout()
        q.setContentsMargins(20, 14, 20, 0)
        q.setSpacing(0)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        seg, self.mode_buttons = segmented([('video', 'Video'), ('audio', 'Yalnız ses')], self.set_mode)
        self.mode_buttons['video'].setChecked(True)
        bar.addWidget(seg)
        hint = QLabel('Boyutlar tahminidir; sunucu bildirmezse süre × bit hızından hesaplanır.')
        hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11.5px;")
        bar.addWidget(hint)
        bar.addStretch(1)
        q.addLayout(bar)
        q.addSpacing(10)
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        for c in range(4):
            self.grid.setColumnStretch(c, 1)
        q.addLayout(self.grid)
        m.addLayout(q)
        self.cards = []
        # options
        opts = QVBoxLayout()
        opts.setContentsMargins(20, 8, 20, 0)
        opts.setSpacing(0)
        self.sub_switch = Switch()
        self.sub_switch.setChecked(True)
        self.sub_switch.setAccessibleName('Altyazı')
        self.sub_switch.clicked.connect(lambda on: setattr(self, 'sub', on))
        opts.addWidget(option_row('Altyazı', 'Türkçe ve İngilizce SRT olarak yanına kaydedilir.', self.sub_switch))
        self.cut_switch = Switch()
        self.cut_switch.setAccessibleName('Yalnız bir bölüm')
        self.cut_switch.clicked.connect(self.set_cut)
        opts.addWidget(option_row('Yalnız bir bölüm', 'Başlangıç ve bitiş arasını indirir.', self.cut_switch))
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
            col.addWidget(l)
            col.addWidget(edit)
            rl.addLayout(col, 1)
        dur = QLabel('1:45')
        dur.setFont(theme.mono(13))
        dur.setStyleSheet(f"color: {theme.C['tx3']};")
        rl.addWidget(dur, 0, Qt.AlignmentFlag.AlignBottom)
        self.reveal.hide()
        opts.addWidget(self.reveal)
        change = QPushButton('Değiştir')
        opts.addWidget(option_row('Klasör', r'D:\İndirilenler\Video', change, mono_desc=True))
        m.addLayout(opts)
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
        queue = QPushButton('Sıraya ekle')
        queue.clicked.connect(lambda: self.queued.emit(self.choice()))
        self.now = QPushButton('Hemen indir')
        self.now.setProperty('primary', True)
        self.now.setObjectName('startBtn')
        from PySide6.QtGui import QIcon
        self.now.setIcon(QIcon(icon_pixmap('chev', theme.C['on_acc'], 15)))
        self.now.clicked.connect(lambda: self.started.emit(self.choice()))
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
        return VIDEO if self.mode == 'video' else AUDIO

    def _rebuild(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cards = []
        k = CUT_FRACTION if self.cut else 1
        for i, (label, sub, mb) in enumerate(self._list()):
            card = QualityCard(label, sub, fmt_size(mb * k), i == 0)
            card.clicked.connect(lambda idx=i: self._pick(idx))
            self.grid.addWidget(card, i // 4, i % 4)
            self.cards.append(card)
        self.cards[self.pick[self.mode]].setChecked(True)
        self._update_total()

    def _pick(self, idx):
        self.pick[self.mode] = idx
        for i, c in enumerate(self.cards):
            c.setChecked(i == idx)
        self._update_total()

    def set_mode(self, mode):
        self.mode = mode
        self._rebuild()

    def set_cut(self, on):
        self.cut = on
        self.reveal.setVisible(on)
        if on:
            motion.rise_in([self.reveal])
        k = CUT_FRACTION if on else 1
        for card, (_, _, mb) in zip(self.cards, self._list()):
            card.set_size(fmt_size(mb * k))
        self._update_total()

    def _update_total(self):
        _, _, mb = self._list()[self.pick[self.mode]]
        k = CUT_FRACTION if self.cut else 1
        self.total.setText(f"<span style='color:{theme.C['tx3']}; font-size:12px'>Toplam ≈ </span>"
                           f"<b style='font-family:\"{theme.MONO}\"; font-size:12px; color:{theme.C['tx']}'>"
                           f"{fmt_size(mb * k)}</b>")

    def choice(self):
        label, _, mb = self._list()[self.pick[self.mode]]
        return dict(url=self.url.text(), mode=self.mode, quality=label, subtitles=self.sub, cut=self.cut,
                    start=self.start_edit.text() if self.cut else None, end=self.end_edit.text() if self.cut else None,
                    size_mb=mb * (CUT_FRACTION if self.cut else 1))

    # ---- show / hide ----
    def open_over(self, host: QWidget):
        self.setGeometry(host.rect())
        self.show()
        self.raise_()
        self.setFocus()
        motion.animate(self.modal, 0.0, 1.0, 260, lambda v: self.modal.move(self.modal.x(),
                                                                          self.modal.y() + round(8 * (1 - v)))
                       if False else None)
        motion.rise_in([self.modal])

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
            self.started.emit(self.choice())
        else:
            super().keyPressEvent(e)
