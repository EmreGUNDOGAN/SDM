"""F1b · E9 Güncelleme on the real updater (the Tk app_actions/update_dialog did the same): an optional check on
start, the window only when a newer stable release exists, download + SHA-256 through `updater.GitHubUpdater`
(it refuses a wrong size, digest or non-EXE), then the installer handoff and a real quit so the setup can replace
the files. The handoff's result from the previous run is told once in the tray."""
import threading
import time
from urllib.parse import quote

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication

from app_version import VERSION
from ui.update_window import UpdateWindow

MB = 1_000_000
CHECK_DELAY_MS = 2500  # as the Tk app: after the window is up


def note_lines(body, limit=5):
    """GitHub release text -> a few plain lines for the window (markdown bullets and headings dropped)."""
    lines = [line.strip().lstrip('-*#').strip() for line in (body or '').splitlines()]
    return [line for line in lines if line][:limit] or ['Sürüm notu yok.']


def notes_url(version):
    from updater import API
    return API.replace('api.github.com/repos/', 'github.com/') + '/releases/tag/' + quote(version, safe='')


class UpdateLink(QObject):
    found = Signal(object, object)   # updater, update (dict from updater.check plus notes); from the check thread
    loaded = Signal(int, int)        # bytes, total; from the download thread
    ready = Signal(object)           # verified setup path
    failed = Signal(str)
    checked = Signal(str)            # N6 "Güncellemeyi denetle": the result line, only for a check the user asked for

    def __init__(self, window, link, shell, settings):
        super().__init__(window)
        self.window, self.link, self.shell = window, link, shell
        self.dialog = self.update = self.path = None
        self.found.connect(self._found)
        self.loaded.connect(lambda got, total: self.dialog and self.dialog.set_phase(1, got / total if total else 0))
        self.ready.connect(self._ready)
        self.failed.connect(self._failed)
        from update_handoff import read_result
        result = read_result()
        if result:
            shell._say('Güncelleme', 'Güncelleme tamamlandı.' if result.get('ok')
                       else result.get('message') or 'Kurulum tamamlanamadı.')
        if settings.get('update_check_on_start'):
            QTimer.singleShot(CHECK_DELAY_MS, self.check)

    def check(self, manual=False):
        threading.Thread(target=self._check, args=(manual,), daemon=True, name='SDM-UpdateCheck').start()

    def _check(self, manual=False):
        from updater import API, GitHubUpdater
        say = self.checked.emit if manual else (lambda _: None)
        try:
            updater = GitHubUpdater()
            update = updater.check()
            if not update:
                return say('Güncel · son denetim ' + time.strftime('%H:%M'))  # quiet on start
            try:
                with updater._get(API + '/releases/tags/' + quote(update['version'], safe='')) as response:
                    update = dict(update, notes=response.json().get('body', ''))
            except Exception:
                update = dict(update, notes='')
            say('Yeni sürüm: ' + update['version'])
            self.found.emit(updater, update)
        except Exception as error:  # an automatic check never interrupts the user; a manual one says why
            say(str(error) if getattr(error, '__module__', '') == 'updater' else 'Denetlenemedi; bağlantıyı kontrol et.')

    def _found(self, updater, update):
        self.updater, self.update = updater, update
        size = f"{update['asset']['size'] / MB:.0f} MB"
        d = self.dialog = UpdateWindow(VERSION, update['version'].lstrip('v'), size, note_lines(update['notes']))
        d.setWindowTitle('Yeni sürüm hazır')
        d.start.connect(self._download)
        d.later.connect(d.close)
        d.notes.connect(lambda: QDesktopServices.openUrl(QUrl(notes_url(update['version']))))
        d.install.connect(self._install)
        d.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        d.move(area.center().x() - d.width() // 2, area.center().y() - d.height() // 2)
        d.show()

    def _download(self):
        self.dialog.set_phase(1)
        threading.Thread(target=self._fetch, daemon=True, name='SDM-UpdateDownload').start()

    def _fetch(self):
        try:
            self.ready.emit(self.updater.download(self.update, self.loaded.emit))
        except Exception as error:
            self.failed.emit(str(error) or 'Güncelleme indirilemedi.')

    def _ready(self, path):
        """`download` already compared size and SHA-256 with the release; the window shows the digest it checked."""
        self.path = path
        busy = sum(i['state'] == 'down' for i in self.link.items)
        if self.dialog:
            self.dialog.set_phase(3, 1.0, self.update['asset']['digest'].split(':')[1][:12] + '…', busy)

    def _failed(self, message):
        if self.dialog:
            self.dialog.set_phase(0)
        self.shell._say('Güncelleme', message)

    def _install(self):
        from updater import launch_installer
        try:
            launch_installer(self.path)  # waits for this process to end, then runs the setup and reopens SDM
        except Exception as error:
            return self._failed(str(error) or 'Kurulum başlatılamadı.')
        self.dialog.close()
        self.shell.quit()  # main() then closes both engines: active downloads stop where they can resume
