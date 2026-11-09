"""Native torrent file selection; existing dialog, checkboxes and primary/ghost buttons."""
from PySide6.QtCore import Signal,Qt,QAbstractListModel,QModelIndex
from PySide6.QtWidgets import QDialog,QHBoxLayout,QLabel,QPushButton,QListView,QVBoxLayout
from torrent_engine import WARNING
from ui import theme


class TorrentFilesModel(QAbstractListModel):
    changed=Signal()

    def __init__(self,files,parent=None):
        super().__init__(parent);self.files=tuple(files);self.off=set()
        self.total=sum(size for _,_,size in self.files);self.selected_size=self.total

    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.files)

    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0<=index.row()<len(self.files):return None
        _,name,size=self.files[index.row()]
        if role==Qt.ItemDataRole.DisplayRole:return f'{name} · {size/1e6:.2f} MB'
        if role==Qt.ItemDataRole.CheckStateRole:return Qt.CheckState.Unchecked if index.row() in self.off else Qt.CheckState.Checked
        if role==Qt.ItemDataRole.AccessibleTextRole:return name

    def flags(self,index):return Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable|Qt.ItemFlag.ItemIsUserCheckable

    def setData(self,index,value,role=Qt.ItemDataRole.EditRole):
        if role!=Qt.ItemDataRole.CheckStateRole or not index.isValid():return False
        row=index.row()
        if not 0<=row<len(self.files):return False
        on=value in (Qt.CheckState.Checked,Qt.CheckState.Checked.value)
        before=row not in self.off
        if before==on:return True
        if on:self.off.discard(row)
        else:self.off.add(row)
        self.selected_size+=self.files[row][2]*(1 if on else -1)
        self.dataChanged.emit(index,index,[Qt.ItemDataRole.CheckStateRole]);self.changed.emit();return True

    def selected(self):return tuple(item[0] for row,item in enumerate(self.files) if row not in self.off)


class TorrentDialog(QDialog):
    chosen=Signal(tuple,bool)

    def __init__(self,files,parent):
        super().__init__(parent)
        self.setWindowTitle('Torrent dosyalarını seç');self.setObjectName('doneWin');self.setFixedWidth(600)
        self.accepted_choice=False
        layout=QVBoxLayout(self);layout.setContentsMargins(20,18,20,16);layout.setSpacing(12)
        title=QLabel('Torrent dosyalarını seç');title.setStyleSheet('font-size:16px;font-weight:700;')
        warning=QLabel(WARNING);warning.setWordWrap(True);warning.setStyleSheet(f"color:{theme.C['tx3']};font-size:12.5px;")
        layout.addWidget(title);layout.addWidget(warning)
        self.model=TorrentFilesModel(files,self)
        self.model.changed.connect(self._changed)
        self.list=QListView();self.list.setModel(self.model);self.list.setUniformItemSizes(True)
        self.list.setAccessibleName('Torrent dosyaları');self.list.setMinimumHeight(180);self.list.setMaximumHeight(360)
        layout.addWidget(self.list)
        self.summary=QLabel();self.summary.setFont(theme.mono(12));layout.addWidget(self.summary)
        foot=QHBoxLayout();cancel=QPushButton('İptal');cancel.setObjectName('ghostBtn');cancel.clicked.connect(self.reject)
        self.queue=QPushButton('Kuyruğa ekle');self.now=QPushButton('Hemen indir');self.now.setProperty('primary',True)
        self.queue.clicked.connect(lambda:self._choose(False));self.now.clicked.connect(lambda:self._choose(True))
        for button in (cancel,self.queue,self.now):foot.addWidget(button)
        layout.addLayout(foot);self._changed()

    def _changed(self,*_):
        count=len(self.model.files)-len(self.model.off)
        self.summary.setText(f'{count} dosya · {self.model.selected_size/1e6:.2f} MB')
        self.queue.setEnabled(bool(count));self.now.setEnabled(bool(count))

    def selected(self):return self.model.selected()

    def _choose(self,start):
        if not self.selected():return
        self.accepted_choice=True;self.chosen.emit(self.selected(),start);self.accept()
