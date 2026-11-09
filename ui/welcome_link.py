"""F1b · E14 İlk açılış on real choices: shown once, only to a new user (no `welcome_done` and no downloads yet, so a
Tk user moving to Qt is not asked again). Real folders (Windows Downloads, the fixed drive with the most free space,
or one the user picks), per-type sub-folders through E4 `category_folders`, the look applied live, the extension
step: the unpacked extension folder + the browser's extensions page, "Bağlı" once the bridge hears the browser."""
import os
import shutil
import string
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from ui.welcome import WelcomeWindow
from utils import DEFAULT_DOWNLOAD_DIR, save_settings

CATEGORIES = ('Video', 'Müzik', 'Belgeler', 'Resimler', 'Arşivler', 'Programlar', 'Diğer')  # E4 keys
GB = 1e9
PAGES = {'chrome': 'chrome://extensions', 'edge': 'edge://extensions'}
EXES = {'chrome': ('Google/Chrome/Application/chrome.exe',), 'edge': ('Microsoft/Edge/Application/msedge.exe',)}


def should_welcome(settings, rows):
    return not settings.get('welcome_done') and not rows


def roomiest_drive(drives=None, usage=shutil.disk_usage):
    """(folder, free bytes) on the fixed drive with most free space, or None when it is the system drive anyway."""
    best = None
    for letter in drives if drives is not None else string.ascii_uppercase:
        root = f'{letter}:\\'
        try:
            free = usage(root).free
        except OSError:
            continue
        if best is None or free > best[1]:
            best = (root + 'İndirilenler', free)
    system = os.environ.get('SystemDrive', 'C:').upper()
    return None if best is None or best[0].upper().startswith(system) else best


def open_extension_setup(browser):
    """The extension is not in a web store: show its folder and open the browser's extensions page."""
    folder = Path(sys.executable).parent.parent / 'extension'
    if folder.is_dir():
        subprocess.Popen(['explorer', os.path.normpath(folder)])
    exe = next((Path(os.environ.get(base, '')) / rel for base in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')
                for rel in EXES[browser] if (Path(os.environ.get(base, '')) / rel).is_file()), None)
    if exe:
        subprocess.Popen([str(exe), PAGES[browser]])


def welcome_saved(choices, folders, settings):
    folder = folders[choices['dir']]
    cats = {name: str(Path(folder) / name) for name in CATEGORIES} if choices['sub'] else {}
    return dict(settings, download_dir=folder, category_folders=cats, qt_look=choices['look'], welcome_done=True)


class WelcomeLink(QObject):
    def __init__(self, window, settings, bridge=None):
        super().__init__(window)
        self.window, self.settings, self.bridge = window, settings, bridge
        self.dialog = None
        if should_welcome(settings, window.link.adapter.database.get_all_downloads()):
            self.show()

    def show(self):
        d = self.dialog = WelcomeWindow()
        self.folders = [str(DEFAULT_DOWNLOAD_DIR), None, str(DEFAULT_DOWNLOAD_DIR)]
        d.dirs[0].title = str(DEFAULT_DOWNLOAD_DIR)
        roomy = roomiest_drive()
        if roomy:
            self.folders[1] = roomy[0]
            d.dirs[1].title, d.dirs[1].note = roomy[0], f'En çok boş yer olan sürücü · {roomy[1] / GB:.0f} GB'
        else:
            d.dirs[1].hide()
            d.dirs[0].setChecked(True)
        d.dirs[2].clicked.connect(self._pick)
        d.look_changed.connect(self.window.apply_look)
        d.connect_requested.connect(self._connect)
        d.finished.connect(self._finished)
        area = QGuiApplication.primaryScreen().availableGeometry()
        d.move(area.center().x() - d.width() // 2, area.center().y() - d.height() // 2)
        d.show()

    def _pick(self):
        path = QFileDialog.getExistingDirectory(self.dialog, 'İndirme klasörü', self.folders[0])
        if path:
            self.folders[2] = os.path.normpath(path)
            self.dialog.dirs[2].title = self.folders[2]
            self.dialog.dirs[2].update()

    def _connect(self, browser):
        open_extension_setup(browser)
        self.watch = QTimer(self, interval=500, timeout=self._heard)
        self.watch.start()

    def _heard(self):
        if self.bridge is not None and self.bridge.client_snapshot() and self.dialog:
            self.dialog.set_connection(2)
            self.watch.stop()

    def _finished(self, choices):
        self.settings.update(welcome_saved(choices, self.folders, self.settings))
        save_settings(self.settings)
        self.window.link.folder = self.settings['download_dir']
        self.window.add_dialog.set_folder(self.window.link.folder)
        self.window.link.adapter.apply_settings(self.settings)  # category folders for the next Add
        self.dialog = None
