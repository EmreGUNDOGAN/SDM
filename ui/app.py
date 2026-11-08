"""F1b · Qt entry point on the real engine: `python -m ui.app`. The Tkinter app stays the default until the
browser bridge and tray paths are moved here too (later F1b slices)."""
import sys

from media_runtime import activate
activate()  # before anything imports yt-dlp: the managed copy must be the one bound (as main.py)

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
from utils import load_settings  # noqa: E402


def main(bridge=None, background=False):
    """`bridge`: a started BrowserBridge (main.py owns its life); `background`: start hidden in the tray."""
    settings = load_settings()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # closing the window hides it to the tray
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    adapter = EngineAdapter()
    media = MediaAdapter(adapter.database, shared_ids(adapter))
    window = MainWindow()
    window.link = EngineLink(window, adapter, settings['download_dir'], media=media)
    window.shell = Shell(app, window, window.link, settings, bridge)
    window.pages = PageLink(window, window.link, settings, bridge, VERSION)
    window.rows = RowLink(window, window.link, settings, window.shell)
    if not (background or settings.get('start_minimized', False)):
        window.show()
    try:
        return app.exec()
    finally:
        window.link.timer.stop()
        media.close()
        adapter.close()

if __name__ == '__main__':
    sys.exit(main())
