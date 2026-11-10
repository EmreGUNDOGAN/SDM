"""Torrent columns on the same list, selection, sorting and layout as Kuyruk."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog
from ui.queue_page import QueuePage


class TorrentPage(QueuePage):
    toggle_theme = Signal()
    add_magnet = Signal()
    open_file = Signal(str)

    def __init__(self):
        super().__init__(torrent=True)
        self.pick_torrent.connect(self._pick_file)

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '.torrent dosyası seç', '', 'Torrent (*.torrent)')
        if path:
            self.open_file.emit(path)
