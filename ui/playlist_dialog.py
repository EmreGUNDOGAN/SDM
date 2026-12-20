"""2.1.0 Madde 2: YouTube oynatma listesi (playlist) seçici penceresi."""
import os
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.add_dialog import option_row
from ui.settings_page import Switch, segmented

QUALITIES = [('En iyi', 'En iyi'), ('1080p', '1080p'), ('720p', '720p'), ('MP3 320', 'MP3 320')]


class PlaylistDialog(QFrame):
    confirmed = Signal(list, dict, bool)  # entries [(url, title)], opts {quality, subtitles, folder, queue}, start

    def __init__(self, title, entries, queues, folder, parent=None):
        super().__init__(parent)
        self.setObjectName('doneWin')
        self.setWindowTitle('Oynatma listesi indir')
        self.setFixedWidth(680)
        self.entries = list(entries[:100])
        self.off = set()
        self.quality = '1080p'
        self.folder = folder
        self.queue = queues[0] if queues else 'Ana kuyruk'
        self.subtitles = True

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        t = QLabel(title or 'Oynatma listesi')
        t.setStyleSheet('font-size: 16px; font-weight: 700;')
        badge = QLabel(f'{len(self.entries)} video')
        badge.setObjectName('newBadge')
        close = QPushButton('✕')
        close.setObjectName('smallBtn')
        close.setFixedWidth(30)
        close.clicked.connect(self.close)
        head.addWidget(t, 1)
        head.addWidget(badge)
        head.addWidget(close)
        lay.addLayout(head)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName('inp')
        self.search.setPlaceholderText('Liste içinde ara…')
        self.search.textChanged.connect(self._filter)
        all_btn = QPushButton('Tümünü seç')
        all_btn.setObjectName('smallBtn')
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton('Temizle')
        none_btn.setObjectName('smallBtn')
        none_btn.clicked.connect(lambda: self._set_all(False))
        bar.addWidget(self.search, 1)
        bar.addWidget(all_btn)
        bar.addWidget(none_btn)
        lay.addLayout(bar)

        self.host = QWidget()
        self.list_lay = QVBoxLayout(self.host)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(4)
        self.checks = []
        for idx, (url, name) in enumerate(self.entries):
            row = QFrame()
            row.setObjectName('previewCard')
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 6, 10, 6)
            cb = QCheckBox(f'{idx + 1:02d} · {name or url}')
            cb.setChecked(True)
            cb.toggled.connect(lambda on, i=idx: self._toggle(i, on))
            rl.addWidget(cb, 1)
            self.list_lay.addWidget(row)
            self.checks.append((row, cb, (name or url).lower()))
        self.list_lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setFixedHeight(230)
        scroll.setWidget(self.host)
        lay.addWidget(scroll)

        qseg, qbtns = segmented(QUALITIES, lambda v: setattr(self, 'quality', v))
        qbtns[self.quality].setChecked(True)
        r1 = option_row('Ortak kalite', 'Seçilen tüm videolara uygulanır.', qseg)
        r1.setObjectName('plainRow')
        lay.addWidget(r1)

        self.sub_sw = Switch()
        self.sub_sw.setChecked(True)
        self.sub_sw.clicked.connect(lambda on: setattr(self, 'subtitles', on))
        r2 = option_row('Altyazı (TR/EN)', 'Varsa videolara eklenir.', self.sub_sw)
        r2.setObjectName('plainRow')
        lay.addWidget(r2)

        fbtn = QPushButton('Değiştir')
        fbtn.setObjectName('smallBtn')
        fbtn.clicked.connect(self._pick_folder)
        r3 = option_row('Klasör', self.folder, fbtn, mono_desc=True)
        r3.setObjectName('plainRow')
        self.folder_label = r3.findChildren(QLabel)[1]
        lay.addWidget(r3)

        if len(queues) > 1:
            kseg, kbtns = segmented([(q, q) for q in queues], lambda v: setattr(self, 'queue', v))
            kbtns[self.queue].setChecked(True)
            r4 = option_row('Kuyruk', 'Seçilen videolar bu kuyruğa eklenir.', kseg)
            r4.setObjectName('plainRow')
            lay.addWidget(r4)

        foot = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px;")
        cancel = QPushButton('Vazgeç')
        cancel.setObjectName('ghostBtn')
        cancel.clicked.connect(self.close)
        self.queue_btn = QPushButton('Sıraya ekle')
        self.queue_btn.clicked.connect(lambda: self._go(False))
        self.start_btn = QPushButton('Seçilenleri indir')
        self.start_btn.setProperty('primary', True)
        self.start_btn.clicked.connect(lambda: self._go(True))
        foot.addWidget(self.summary, 1)
        foot.addWidget(cancel)
        foot.addWidget(self.queue_btn)
        foot.addWidget(self.start_btn)
        lay.addLayout(foot)
        self._update_summary()

    def _toggle(self, idx, on):
        (self.off.discard if on else self.off.add)(idx)
        self._update_summary()

    def _set_all(self, on):
        for idx, (row, cb, _) in enumerate(self.checks):
            if not row.isHidden():
                cb.setChecked(on)

    def _filter(self, text):
        q = text.strip().lower()
        for row, _, hay in self.checks:
            row.setVisible(not q or q in hay)

    def _pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, 'Kayıt klasörü', self.folder)
        if path:
            self.folder = os.path.normpath(path)
            self.folder_label.setText(self.folder)

    def chosen(self):
        return [item for i, item in enumerate(self.entries) if i not in self.off]

    def _update_summary(self):
        n = len(self.chosen())
        self.summary.setText(f'{n} / {len(self.entries)} video seçildi')
        self.queue_btn.setEnabled(n > 0)
        self.start_btn.setEnabled(n > 0)

    def _go(self, start):
        opts = dict(quality=self.quality, subtitles=self.subtitles, folder=self.folder, queue=self.queue)
        self.confirmed.emit(self.chosen(), opts, start)
        self.close()

    def open_over(self, host):
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setParent(host, self.windowFlags())
        self.adjustSize()
        g = host.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        self.raise_()
        motion.rise_in([self])
