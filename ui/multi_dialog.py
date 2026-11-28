"""N9 (approved 9 Nov, board YeniCoklu.dc.html): many links at once — pasted one per line or taken from a .txt / .url
file. Each line is listed as it is typed: a non-link and a repeat are marked and skipped, the rest can be unticked;
one queue for all; "Kuyruğa ekle" waits, "Ekle ve başlat" starts. At most 100 links, as the Tk window."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.add_dialog import option_row
from ui.settings_page import segmented
from utils import is_valid_url
from video_downloader import is_video_site

LIMIT = 100
MIB = 1024 * 1024


def parse_lines(text):
    """[(url, note, usable)] in order: 'Bağlantı değil' / 'Tekrar' are not usable; 'Video' / 'Dosya' are."""
    seen, out = set(), []
    for line in (text or '').splitlines():
        url = line.strip().removeprefix('URL=').strip()
        if not url:
            continue
        if not is_valid_url(url):
            out.append((url, 'Bağlantı değil', False))
        elif url in seen:
            out.append((url, 'Tekrar', False))
        else:
            seen.add(url)
            out.append((url, 'Video · en iyi kalite' if is_video_site(url) else 'Dosya', len(seen) <= LIMIT))
    return out


class MultiDialog(QFrame):
    added = Signal(list, str, bool)  # urls, queue, start

    def __init__(self, queues, text='', folder=''):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowTitle('Çok bağlantı ekle')
        self.setFixedWidth(660)
        self.off = set()
        self.queue = queues[0]
        self.quality = 'En iyi'
        self.folder = folder or ''
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        title = QLabel('Çok bağlantı ekle')
        title.setStyleSheet('font-size: 16px; font-weight: 700;')
        from_file = QPushButton('.txt / .url dosyasından al…')
        from_file.setObjectName('smallBtn')
        from_file.clicked.connect(self._from_file)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(from_file)
        lay.addLayout(head)
        cap = QLabel('HER SATIRA BİR BAĞLANTI')
        cap.setProperty('role', 'lbl')
        lay.addWidget(cap)
        self.box = QPlainTextEdit(text)
        self.box.setObjectName('linksBox')
        self.box.setAccessibleName('Bağlantılar')
        self.box.setFont(theme.mono(12))
        self.box.setFixedHeight(128)
        self.box.textChanged.connect(self._refresh)
        lay.addWidget(self.box)
        self.list_host = QWidget()
        self.list = QVBoxLayout(self.list_host)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setFixedHeight(156)
        scroll.setWidget(self.list_host)
        lay.addWidget(scroll)
        qseg, self.qual_buttons = segmented(
            [('En iyi', 'En iyi'), ('1080p', '1080p'), ('720p', '720p'), ('MP3 320', 'MP3 320')], self._quality)
        qseg.setAccessibleName('Video kalitesi')
        self.qual_buttons['En iyi'].setChecked(True)
        qrow = option_row('Video kalitesi', 'Video bağlantıları için ortak kalite.', qseg)
        qrow.setObjectName('plainRow')
        lay.addWidget(qrow)
        seg, self.queue_buttons = segmented([(q, q) for q in queues], self._queue)
        seg.setAccessibleName('Kuyruk')
        self.queue_buttons[self.queue].setChecked(True)
        row = option_row('Kuyruk', 'Hepsi aynı kuyruğa eklenir.', seg)
        row.setObjectName('plainRow')
        lay.addWidget(row)
        frow_w = QWidget()
        fh = QHBoxLayout(frow_w)
        fh.setContentsMargins(0, 0, 0, 0)
        fh.setSpacing(8)
        self.folder_lbl = QLabel(self.folder or 'Varsayılan klasör')
        self.folder_lbl.setFont(theme.mono(11))
        self.folder_lbl.setStyleSheet(f"color: {theme.C['tx2']};")
        pick_btn = QPushButton('Değiştir…')
        pick_btn.setObjectName('smallBtn')
        pick_btn.clicked.connect(self._pick_folder)
        fh.addWidget(self.folder_lbl)
        fh.addWidget(pick_btn)
        frow = option_row('Klasör', 'Tüm dosyaların kaydedileceği yer.', frow_w)
        frow.setObjectName('plainRow')
        lay.addWidget(frow)
        foot = QHBoxLayout()
        self.sum = QLabel()
        self.sum.setAccessibleName('Özet')
        self.sum.setStyleSheet(f"color: {theme.C['tx2']}; font-size: 12.5px;")
        cancel = QPushButton('Vazgeç')
        cancel.setObjectName('ghostBtn')
        cancel.clicked.connect(self.close)
        self.queue_btn = QPushButton('Kuyruğa ekle')
        self.queue_btn.clicked.connect(lambda: self._add(False))
        self.start_btn = QPushButton('Ekle ve başlat')
        self.start_btn.setProperty('primary', True)
        self.start_btn.clicked.connect(lambda: self._add(True))
        foot.addWidget(self.sum, 1)
        foot.addWidget(cancel)
        foot.addWidget(self.queue_btn)
        foot.addWidget(self.start_btn)
        lay.addLayout(foot)
        self._refresh()

    def _quality(self, name):
        self.quality = name

    def _pick_folder(self):
        picked = QFileDialog.getExistingDirectory(self, 'Klasör seç', self.folder or '')
        if picked:
            self.folder = picked
            self.folder_lbl.setText(picked)

    def _queue(self, name):
        self.queue = name

    def _from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Bağlantı dosyası', '', 'Bağlantı dosyaları (*.txt *.url)')
        if path and Path(path).stat().st_size < MIB:
            text = Path(path).read_text(encoding='utf-8-sig', errors='replace')
            self.box.setPlainText((self.box.toPlainText().rstrip() + '\n' + text).strip())

    def _toggle(self, url, on):
        (self.off.discard if on else self.off.add)(url)
        self._sum()

    def chosen(self):
        return [u for u, _, ok in parse_lines(self.box.toPlainText()) if ok and u not in self.off]

    def _refresh(self):
        while self.list.count():
            w = self.list.takeAt(0).widget()  # the trailing stretch has none
            if w:
                w.deleteLater()
        for url, note, ok in parse_lines(self.box.toPlainText()):
            row = QFrame()
            row.setObjectName('previewCard')
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 4, 10, 4)
            tick = QCheckBox()
            tick.setChecked(ok and url not in self.off)
            tick.setEnabled(ok)
            tick.setAccessibleName(url)
            tick.toggled.connect(lambda on, u=url: self._toggle(u, on))
            text = QLabel(url)
            text.setFont(theme.mono(11.5))
            text.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            chip = QLabel(note if ok or note != 'Dosya' else 'Sınır aşıldı')
            color = theme.C['tx3'] if ok else theme.C['coral_tx']
            chip.setStyleSheet(f'color: {color}; border: 1px solid {color}; border-radius: 9px; padding: 0 7px;'
                               ' font-size: 10.5px; font-weight: 700;')
            h.addWidget(tick)
            h.addWidget(text, 1)
            h.addWidget(chip)
            self.list.addWidget(row)
        self.list.addStretch(1)
        self._sum()

    def _sum(self):
        rows = parse_lines(self.box.toPlainText())
        n, skipped = len(self.chosen()), sum(1 for *_, ok in rows if not ok)
        self.sum.setText(f'{n} bağlantı eklenecek' + (f' · {skipped} atlandı' if skipped else ''))
        self.queue_btn.setEnabled(n > 0)
        self.start_btn.setEnabled(n > 0)

    def _add(self, start):
        self.added.emit(self.chosen(), self.queue, start)
        self.close()

    def open_over(self, parent):
        self.setParent(parent, Qt.WindowType.Dialog)
        self.adjustSize()
        g = parent.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        self.box.setFocus()
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 200, self.setWindowOpacity)
