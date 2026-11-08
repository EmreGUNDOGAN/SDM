"""N11 (approved 9 Nov, board YeniKaldir.dc.html): removing a download asks first. Unticked, only the queue row goes
and the file stays; "Dosyayı da sil" sends a finished file to the Recycle Bin (it can be restored there), while an
unfinished download's partial data is deleted for good — the text says which one happens."""
import ctypes
import os
from ctypes import wintypes

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ui import motion, theme

FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400


class _Op(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_uint16), ('fAnyOperationsAborted', wintypes.BOOL),
                ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]


def to_recycle_bin(path):
    """Windows Recycle Bin (undoable), no shell dialogs; False when the file is still where it was."""
    op = _Op(wFunc=FO_DELETE, pFrom=os.path.abspath(path) + '\0',
             fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return result == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)


class RemoveDialog(QFrame):
    confirmed = Signal(bool)  # with the file

    def __init__(self, name, size_text, finished):
        super().__init__()
        self.setObjectName('doneWin')
        self.setWindowTitle('İndirmeyi kaldır')
        self.setFixedWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)
        head = QLabel('İndirmeyi kaldır')
        head.setStyleSheet('font-size: 16px; font-weight: 700;')
        note = QLabel('Kuyruktan kaldırmak dosyaya dokunmaz. Dosyayı da silmek istersen aşağıdan seç.')
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12.5px;")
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
        self.with_file = QCheckBox('Dosyayı da sil')
        self.with_file.setAccessibleName('Dosyayı da sil')
        self.why = QLabel('Geri Dönüşüm Kutusu\'na gider; oradan geri alabilirsin.' if finished
                          else 'İndirme bitmedi: yarım inen parça kalıcı olarak silinir.')
        self.why.setWordWrap(True)
        self.why.setStyleSheet(f"color: {theme.C['tx3']}; font-size: 12px; padding-left: 26px;")
        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = QPushButton('Vazgeç')
        cancel.setObjectName('ghostBtn')
        cancel.clicked.connect(self.close)
        self.go = QPushButton('Kuyruktan kaldır')
        self.go.setProperty('primary', True)
        self.go.clicked.connect(self._go)
        self.with_file.toggled.connect(self._toggled)
        foot.addWidget(cancel)
        foot.addWidget(self.go)
        for w in (head, note, file_row, self.with_file, self.why):
            lay.addWidget(w)
        lay.addLayout(foot)

    def _toggled(self, on):
        """Ticked = the destructive action: the button says so and turns coral."""
        self.go.setText('Kaldır ve dosyayı sil' if on else 'Kuyruktan kaldır')
        self.go.setProperty('primary', not on)
        self.go.setObjectName('dangerBtn' if on else '')
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)

    def _go(self):
        self.confirmed.emit(self.with_file.isChecked())
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            return self.close()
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
