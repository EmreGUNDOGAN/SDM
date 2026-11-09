"""Qt application assembly; main.py owns startup, bridge and single-instance IPC."""
import sys

from media_runtime import activate
activate()  # before anything imports yt-dlp: the managed copy must be the one bound (as main.py)

from pathlib import Path  # noqa: E402

from PySide6.QtCore import QCoreApplication, QEvent, QTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from engine_adapter import EngineAdapter  # noqa: E402
from media_adapter import MediaAdapter, shared_ids  # noqa: E402
from ui import motion, theme  # noqa: E402
from app_version import VERSION  # noqa: E402
from ui.app_shell import Shell  # noqa: E402
from ui.engine_link import EngineLink  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.page_link import PageLink  # noqa: E402
from ui.row_link import RowLink  # noqa: E402
from ui.tools_link import ToolsLink  # noqa: E402
from ui.queue_end import QueueEndLink  # noqa: E402
from ui.update_link import UpdateLink  # noqa: E402
from ui.welcome_link import WelcomeLink  # noqa: E402
from utils import load_settings  # noqa: E402

APP_ICON = Path(__file__).resolve().parent.parent / 'assets' / 'sdm.ico'  # SDM.spec ships it as assets/sdm.ico


def main(bridge=None, background=False, *, app=None, instance=None, smoke=False, integration=False, on_ready=None,
         open_link=None):
    """`bridge`: a started BrowserBridge (main.py owns its life); `background`: start hidden in the tray."""
    settings = load_settings()
    app = app or QApplication.instance() or QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)  # closing the window hides it to the tray
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setWindowIcon(QIcon(str(APP_ICON)))  # taskbar and every window frame; without it Windows shows a blank icon
    app.setStyleSheet(theme.qss())
    motion.install()
    adapter = EngineAdapter(settings=settings)  # queues, E1/E3 limits, category folders from the start
    media = MediaAdapter(adapter.database, shared_ids(adapter))
    window = MainWindow()
    window.integration_test = integration
    window.link = EngineLink(window, adapter, settings['download_dir'], media=media)
    window.shell = Shell(app, window, window.link, settings, bridge)
    window.pages = PageLink(window, window.link, settings, bridge, VERSION)
    window.rows = RowLink(window, window.link, settings, window.shell)
    window.tools_link = ToolsLink(window, adapter.database, settings['download_dir'])
    window.updates = UpdateLink(window, window.link, window.shell, settings)
    window.queue_end = QueueEndLink(window, window.link, settings, window.shell)
    window.apply_look(settings.get('qt_look', 'dark'))  # the saved look, not only the dark default
    if not (background or settings.get('start_minimized', False)):
        window.show()
    window.welcome = None if smoke or background else WelcomeLink(window, settings, bridge)
    if instance is not None:
        instance.activated.connect(window.shell.show_window)
        instance.opened.connect(window.shell.open_link)  # a .torrent/magnet opened while SDM already runs
    if open_link:
        QTimer.singleShot(0, lambda: window.shell.open_link(open_link))  # SDM was started by that file/link
    if smoke:
        QTimer.singleShot(1200, window.shell.quit)
    if on_ready is not None:
        QTimer.singleShot(0, lambda: on_ready(window))
    try:
        return app.exec()
    finally:
        window.link.timer.stop()
        window.pages.timer.stop()
        window.shell.timer.stop()
        window.shell.quit()
        window.link.torrents.close()
        window.pages.scan_link.close()
        media.close()
        adapter.close()
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()

if __name__ == '__main__':
    from main import main as entry
    sys.exit(entry())
