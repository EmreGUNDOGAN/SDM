"""N3 · Araçlar (approved 8 Nov, board YeniAraclar.dc.html): five tools in a left column (convert, cut, test links,
sort a folder by type, subtitles), the chosen tool's form on the right (slides in), output folder, progress strip and
a primary action. `run` carries (tool, params); the app reports back with set_progress / set_done."""
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ui import motion, theme
from ui.settings_page import segmented
from ui.widgets import ChevronBar, icon_pixmap

TOOLS = [('convert', 'Dönüştür', 'MP4, MKV, MP3, M4A, WAV', 'Biçim dönüştür', 'Dönüştür'),
         ('cut', 'Kes', 'Aralığı ayrı dosya yap', 'Video / ses kesme', 'Kes'),
         ('links', 'Bağlantıları sına', 'Listedeki adresleri dener', 'Bağlantıları sına', 'Sına'),
         ('sort', 'Klasörü düzenle', 'Dosyaları türe göre ayır', 'Klasörü türe göre düzenle', 'Düzenle'),
         ('subs', 'Altyazı indir', 'Video altyazı dilleri', 'Altyazı indir', 'İndir')]
ICON = {'convert': 'retry', 'cut': 'remove', 'links': 'link', 'sort': 'folder', 'subs': 'doc'}
FORMATS = [(f, f) for f in ('MP4', 'MKV', 'MP3', 'M4A', 'WAV')]


class ToolButton(QFrame):
    """A frame, not a QPushButton: the button style's own margins clipped the two-line content."""
    clicked = Signal()

    def __init__(self, key, title, note):
        super().__init__()
        self.setObjectName('toolBtn')
        self.setFixedHeight(58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f'{title} · {note}')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        ico = QLabel()
        ico.setObjectName('kind')
        ico.setFixedSize(34, 34)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icon_pixmap(ICON[key], theme.C['acc_tx'], 17))
        text = QVBoxLayout()
        text.setSpacing(0)
        t = QLabel(title)
        t.setStyleSheet('font-size: 13px; font-weight: 700;')
        n = QLabel(note)
        n.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px;")
        text.addWidget(t)
        text.addWidget(n)
        for w in (ico, t, n):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(ico)
        lay.addLayout(text, 1)

    def setChecked(self, on):
        self.setProperty('on', on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class ToolsWindow(QFrame):
    run = Signal(str, dict)
    closed = Signal()  # a running tool stops when the window goes

    def __init__(self, source_name='', folder='D:\\İndirilenler\\Araçlar'):
        super().__init__()
        self.setObjectName('welcomeWin')
        self.setWindowTitle('Araçlar')
        self.setFixedSize(900, 560)
        self.tool, self.fmt, self.source = 'convert', 'MP3', source_name
        self.source_path, self.sort_path, self.out_path = '', '', folder
        self.source_rows = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        left = QFrame()
        left.setObjectName('welcomeLeft')
        left.setFixedWidth(260)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(14, 18, 14, 14)
        ll.setSpacing(6)
        cap = QLabel('Araçlar')
        cap.setStyleSheet('font-size: 13px; font-weight: 700; padding: 2px 6px 10px;')
        ll.addWidget(cap)
        self.buttons = {}
        for key, title, note, _, _ in TOOLS:
            b = ToolButton(key, title, note)
            b.clicked.connect(lambda k=key: self.pick(k))
            ll.addWidget(b)
            self.buttons[key] = b
        ll.addStretch(1)
        hint = QLabel('İşlem bitince dosya klasörde seçili açılır.')
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 11px; padding: 0 6px;")
        ll.addWidget(hint)
        lay.addWidget(left)
        right = QVBoxLayout()
        right.setContentsMargins(24, 22, 24, 20)
        right.setSpacing(14)
        self.title = QLabel()
        self.title.setObjectName('paneTitle')
        right.addWidget(self.title)
        self.forms = QStackedWidget()
        self.form = {}
        for key, *_ in TOOLS:
            w = self._form(key)
            self.forms.addWidget(w)
            self.form[key] = w
        right.addWidget(self.forms)
        out = QHBoxLayout()
        ot = QVBoxLayout()
        ot.setSpacing(0)
        t = QLabel('Çıktı klasörü')
        t.setStyleSheet('font-size: 13px; font-weight: 600;')
        self.folder = QLabel(folder)
        self.folder.setFont(theme.mono(12))
        self.folder.setStyleSheet(f"color: {theme.C['tx3']};")
        ot.addWidget(t)
        ot.addWidget(self.folder)
        change = QPushButton('Değiştir')
        change.setObjectName('smallBtn')
        change.clicked.connect(self._choose_output)
        out.addLayout(ot, 1)
        out.addWidget(change)
        right.addLayout(out)
        right.addStretch(1)
        self.status = QLabel()
        self.status.setAccessibleName('Araç durumu')
        self.bar = ChevronBar(10)
        self.bar.hide()
        right.addWidget(self.status)
        right.addWidget(self.bar)
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = QPushButton('Kapat')
        close.setObjectName('ghostBtn')
        close.clicked.connect(self.close)
        self.action = QPushButton()
        self.action.setObjectName('startBtn')
        self.action.setProperty('primary', True)
        self.action.clicked.connect(self._run)
        foot.addWidget(close)
        foot.addWidget(self.action)
        right.addLayout(foot)
        lay.addLayout(right, 1)
        self.pick('convert')

    def _file_row(self, text, choose):
        f = QFrame()
        f.setObjectName('previewCard')
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 10, 12, 10)
        name = QLabel(text)
        name.setFont(theme.mono(12))
        b = QPushButton('Değiştir')
        b.setObjectName('smallBtn')
        b.clicked.connect(choose)
        h.addWidget(name, 1)
        h.addWidget(b)
        f.name = name
        return f

    # ---- paths: the file / folder a tool works on, and where its output goes ----
    def set_source(self, path):
        self.source_path = path
        for row in self.source_rows:
            row.name.setText(os.path.basename(path))

    def _choose_source(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Dosya seç', os.path.dirname(self.source_path))
        if path:
            self.set_source(os.path.normpath(path))

    def _choose_sort(self):
        path = QFileDialog.getExistingDirectory(self, 'Düzenlenecek klasör', self.sort_path)
        if path:
            self.sort_path = os.path.normpath(path)
            self.sort_row.name.setText(self.sort_path)

    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, 'Çıktı klasörü', self.out_path)
        if path:
            self.out_path = os.path.normpath(path)
            self.folder.setText(self.out_path)

    def _form(self, key):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        if key in ('convert', 'cut', 'subs'):
            row = self._file_row(self.source or 'Dosya seçilmedi', self._choose_source)
            self.source_rows.append(row)
            v.addWidget(row)
        if key == 'convert':
            seg, self.fmt_buttons = segmented(FORMATS, lambda f: setattr(self, 'fmt', f))
            seg.setAccessibleName('Hedef biçim')
            self.fmt_buttons['MP3'].setChecked(True)
            v.addWidget(seg, 0, Qt.AlignmentFlag.AlignLeft)
        elif key == 'cut':
            row = QHBoxLayout()
            self.cut_from, self.cut_to = QLineEdit('00:00'), QLineEdit('00:00')
            for e, name in ((self.cut_from, 'Başlangıç'), (self.cut_to, 'Bitiş')):
                e.setObjectName('timeInp')
                e.setFont(theme.mono(18, True))
                e.setAccessibleName(name)
                row.addWidget(e)
            v.addLayout(row)
        elif key == 'links':
            self.links = QPlainTextEdit()
            self.links.setObjectName('linksBox')
            self.links.setPlaceholderText('Her satıra bir adres')
            self.links.setAccessibleName('Bağlantılar')
            v.addWidget(self.links)
        elif key == 'sort':
            self.sort_row = self._file_row('Klasör seçilmedi', self._choose_sort)
            v.addWidget(self.sort_row)
            note = QLabel('Video, Müzik, Belgeler, Programlar, Arşivler alt klasörlerine taşınır. Aynı ad varsa '
                          'numara eklenir.')
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12.5px;")
            v.addWidget(note)
        elif key == 'subs':
            seg, self.lang_buttons = segmented([('tr', 'Türkçe'), ('en', 'English'), ('auto', 'Otomatik çeviri')],
                                               lambda _: None)
            seg.setAccessibleName('Diller')
            self.lang_buttons['tr'].setChecked(True)
            v.addWidget(seg, 0, Qt.AlignmentFlag.AlignLeft)
        v.addStretch(1)
        return w

    def pick(self, key):
        self.tool = key
        spec = next(t for t in TOOLS if t[0] == key)
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        self.title.setText(spec[3])
        self.action.setText(spec[4])
        self.forms.setCurrentWidget(self.form[key])
        motion.slide_in(self.form[key])
        self.status.clear()
        self.bar.hide()

    def params(self):
        if self.tool == 'convert':
            return {'format': self.fmt}
        if self.tool == 'cut':
            return {'from': self.cut_from.text(), 'to': self.cut_to.text()}
        if self.tool == 'links':
            return {'urls': [u.strip() for u in self.links.toPlainText().splitlines() if u.strip()]}
        if self.tool == 'subs':
            return {'langs': [k for k, b in self.lang_buttons.items() if b.isChecked()]}
        return {}

    def _run(self):
        self.action.setEnabled(False)
        self.action.setText('Çalışıyor…')
        self.set_progress(0.0, 'İşleniyor')
        self.run.emit(self.tool, self.params())

    def set_progress(self, frac, text):
        self.bar.show()
        self.bar.set_progress(frac, 'down', 4.0)
        self.status.setText(f'{text} · {int(frac * 100)}%')

    def set_ready(self, text, action):
        """A two-step tool (sort) waits for the user's go: the plan is shown, the button names the next step."""
        self.action.setEnabled(True)
        self.action.setText(action)
        self.bar.hide()
        self.status.setText(text)
        self.status.setStyleSheet('')

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)

    def set_done(self, text, ok=True):
        spec = next(t for t in TOOLS if t[0] == self.tool)
        self.action.setEnabled(True)
        self.action.setText(spec[4])
        self.bar.set_progress(1.0, 'done' if ok else 'err')
        self.status.setText(('✓  ' if ok else '✕  ') + text)
        self.status.setStyleSheet(f"color: {theme.C['mint_tx' if ok else 'coral_tx']}; font-weight: 600;")
