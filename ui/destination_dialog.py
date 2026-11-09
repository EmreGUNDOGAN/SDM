"""D5 file-conflict decision using existing dialog typography and button roles."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QHBoxLayout,QLabel,QPushButton,QVBoxLayout
from ui import theme


class DestinationDialog(QDialog):
    def __init__(self,name,parent):
        super().__init__(parent)
        self.choice='cancel'
        self.setObjectName('doneWin');self.setWindowTitle('Aynı dosya zaten var')
        self.setFixedWidth(480)
        layout=QVBoxLayout(self);layout.setContentsMargins(20,18,20,16);layout.setSpacing(12)
        title=QLabel('Aynı dosya zaten var');title.setStyleSheet('font-size:16px;font-weight:700;')
        file=QLabel(name);file.setFont(theme.mono(12.5,True));file.setWordWrap(True)
        note=QLabel('Üzerine yazmayı seçersen eski dosya, yeni indirme doğrulanana kadar korunur.')
        note.setWordWrap(True);note.setStyleSheet(f"color:{theme.C['tx3']};font-size:12.5px;")
        for widget in (title,file,note):layout.addWidget(widget)
        footer=QHBoxLayout();self.buttons={}
        for key,label in (('cancel','İptal'),('overwrite','Üzerine yaz'),('rename','Yeni adla kaydet')):
            button=QPushButton(label);button.setAccessibleName(label)
            if key=='overwrite':button.setObjectName('dangerBtn')
            if key=='rename':button.setProperty('primary',True);button.setDefault(True)
            button.clicked.connect(lambda _=False,k=key:self.choose(k))
            self.buttons[key]=button;footer.addWidget(button)
        layout.addLayout(footer)

    def choose(self,key):
        self.choice=key
        self.accept() if key!='cancel' else self.reject()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:return self.reject()
        super().keyPressEvent(event)

    @classmethod
    def ask(cls,path,parent):
        dialog=cls(path.name,parent)
        dialog.buttons['rename'].setFocus()
        dialog.exec()
        result=dialog.choice
        dialog.deleteLater()
        return result
