"""F1b · Qt entry point on the real engine: `python -m ui.app`. The Tkinter app stays the default until the
video/music, browser bridge and tray paths are moved here too (later F1b slices)."""
import sys

from PySide6.QtWidgets import QApplication

from engine_adapter import EngineAdapter
from ui import motion, theme
from ui.engine_link import EngineLink
from ui.main_window import MainWindow
from utils import load_settings


def main():
    settings = load_settings()
    app = QApplication(sys.argv)
    theme.use('dark')
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    adapter = EngineAdapter()
    window = MainWindow()
    window.link = EngineLink(window, adapter, settings['download_dir'])
    window.show()
    try:
        return app.exec()
    finally:
        window.link.timer.stop()
        adapter.close()


if __name__ == '__main__':
    sys.exit(main())
