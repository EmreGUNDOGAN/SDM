"""N11 (approved 9 Nov, board YeniKaldir.dc.html): removing a download asks first.
2.0.5 (taslak sekme 4): one step, three choices: only the queue row goes (default, the file stays), the Recycle Bin
(a finished file can be restored there; an unfinished download's partial data cannot), or permanent deletion."""
import ctypes
import os
from ctypes import wintypes

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ui import motion, theme

FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
# 2.0.5: a file too big for the Recycle Bin is otherwise destroyed WITHOUT asking (FOF_NOCONFIRMATION);
# this flag makes Windows ask first. Answering no aborts, so the caller keeps the record and says so.
FOF_WANTNUKEWARNING = 0x4000
RECYCLE_FLAGS = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING


class _Op(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_uint16), ('fAnyOperationsAborted', wintypes.BOOL),
                ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]


def to_recycle_bin(path):
    """Windows Recycle Bin (undoable); the only shell dialog is the too-big-to-recycle question (2.0.5).
    False when the file is still where it was."""
    op = _Op(wFunc=FO_DELETE, pFrom=os.path.abspath(path) + '\0',
             fFlags=RECYCLE_FLAGS)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return result == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)


def to_recycle_bin_many(paths):
    """A single shell operation for the exact selected payload files, never their base directory."""
    paths = list(dict.fromkeys(os.path.abspath(p) for p in paths))
    if not paths:
        return True
    op = _Op(wFunc=FO_DELETE, pFrom='\0'.join(paths)+'\0',
             fFlags=RECYCLE_FLAGS)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return result == 0 and not op.fAnyOperationsAborted and not any(os.path.exists(p) for p in paths)


class Choice(QFrame):
    """A whole card is the click target for its radio button (taslak 2.0.5 sekme 4)."""

    def __init__(self, key, title, text, danger=False):
        super().__init__()
        self.key = key
        self.setObjectName('choice')
        self.setProperty('danger', danger)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        self.radio = QRadioButton(title)
        self.radio.setObjectName('choiceRadio')
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px; padding-left: 28px;")
        lay.addWidget(self.radio)
        lay.addWidget(self.text)

    def mousePressEvent(self, e):
        if self.radio.isEnabled():
            self.radio.setChecked(True)
        super().mousePressEvent(e)


class RemoveDialog(QFrame):
    confirmed = Signal(bool)  # with the file; `permanent` says whether it skips the Recycle Bin

    def __init__(self, name, size_text, finished, names=(), some_finished=None):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowTitle('İndirmeyi kaldır')
        self.setFixedWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)
        self.count = len(names) or 1
        bin_ok = finished if some_finished is None else some_finished   # nothing finished: nothing can be restored
        head = QLabel(f'{self.count} öğeyi kaldır' if names else 'İndirmeyi kaldır')
        head.setStyleSheet('font-size: 16px; font-weight: 700;')
        file_row = QFrame()
        file_row.setObjectName('previewCard')
        fr = QHBoxLayout(file_row)
        fr.setContentsMargins(12, 10, 12, 10)
        fname = QLabel(name)
        fname.setFont(theme.mono(12.5, True))
        size = QLabel(size_text)
        size.setFont(theme.mono(12))
        fr.addWidget(fname, 1)
        fr.addWidget(size)
        lay.addWidget(head)
        lay.addWidget(file_row)
        if names:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFixedHeight(min(150, len(names)*30+18))
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(12, 8, 12, 8)
            bl.setSpacing(8)
            for filename in names:
                label = QLabel(filename)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                bl.addWidget(label)
            scroll.setWidget(body)
            lay.addWidget(scroll)
        if not bin_ok:
            bin_text = 'Bitmemiş indirmenin yarım parçaları çöp kutusuna gitmez.'
        elif finished:
            bin_text = 'Oradan geri alabilirsin. Çöp kutusuna sığmayacak kadar büyükse Windows önce sorar.'
        else:
            bin_text = 'Tamamlananlar çöp kutusuna gider; yarım indirme parçaları kalıcı silinir.'
        self.choices = [Choice('keep', 'Yalnız listeden kaldır',
                               'Dosyalar klasöründe kalır.' if names else 'Dosya klasöründe kalır.'),
                        Choice('bin', 'Çöp kutusuna gönder', bin_text),
                        Choice('delete', 'Kalıcı olarak sil',
                               'Geri alınamaz.' if finished else 'Yarım parçalar da silinir. Geri alınamaz.', danger=True)]
        self.group = QButtonGroup(self)
        for i, choice in enumerate(self.choices):
            self.group.addButton(choice.radio, i)
            lay.addWidget(choice)
        self.choices[1].radio.setEnabled(bin_ok)
        self.group.idToggled.connect(lambda _id, on: on and self._chosen())
        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = QPushButton('Vazgeç')
        cancel.setObjectName('ghostBtn')
        cancel.clicked.connect(self.close)
        self.go = QPushButton()
        self.go.clicked.connect(self._go)
        foot.addWidget(cancel)
        foot.addWidget(self.go)
        lay.addLayout(foot)
        self.choices[0].radio.setChecked(True)   # the safe default: Enter keeps the file

    @property
    def choice(self):
        return next(c.key for c in self.choices if c.radio.isChecked())

    @property
    def permanent(self):
        return self.choice == 'delete'

    def pick(self, key):
        next(c for c in self.choices if c.key == key).radio.setChecked(True)

    def _chosen(self):
        key = self.choice
        for c in self.choices:
            c.setProperty('on', c.key == key)
            c.style().unpolish(c)
            c.style().polish(c)
        self.go.setText({'keep': 'Listeden kaldır', 'bin': 'Çöp kutusuna gönder', 'delete': 'Kalıcı olarak sil'}[key])
        self.go.setProperty('primary', key == 'keep')
        self.go.setObjectName('dangerFill' if key == 'delete' else '')
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)

    def _go(self):
        self.confirmed.emit(self.choice != 'keep')
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            return self.close()
        if e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):   # the cards sit in separate frames: move the choice here
            usable = [c for c in self.choices if c.radio.isEnabled()]
            i = next(i for i, c in enumerate(usable) if c.radio.isChecked())
            nxt = usable[(i + (1 if e.key() == Qt.Key.Key_Down else -1)) % len(usable)]
            nxt.radio.setChecked(True)
            nxt.radio.setFocus()
            return
        super().keyPressEvent(e)

    def open_over(self, parent):
        self.setParent(parent, Qt.WindowType.Dialog)
        self.adjustSize()
        g = parent.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        self.go.setFocus()  # Enter keeps the safe default: the file stays
        self.setWindowOpacity(0.0)
        motion.animate(self, 0.0, 1.0, 200, self.setWindowOpacity)
