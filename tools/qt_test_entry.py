"""Qt callback exceptions must fail a test, not only print a traceback."""
import runpy
import sys
from pathlib import Path

def close_qt_windows():
    """Windows left alive are torn down by Qt during interpreter exit, and that order
    faults (0xC0000005) on Windows/offscreen. Close and delete them while the app runs."""
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if not isinstance(app, QApplication):  # a bare QCoreApplication owns no widgets
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def main():
    script = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(script.parent))
    sys.argv = [str(script), *sys.argv[2:]]
    errors = []
    original = sys.excepthook
    def failed(kind, error, tb):
        errors.append(error)
        original(kind, error, tb)
        core = sys.modules.get('PySide6.QtCore')
        if core and core.QCoreApplication.instance():
            core.QCoreApplication.instance().quit()
    sys.excepthook = failed
    result = 0
    try:
        runpy.run_path(str(script), run_name='__main__')
    except SystemExit as error:
        result = error.code or 0
    finally:
        sys.excepthook = original
        close_qt_windows()
    if errors:
        raise RuntimeError('Qt test failed inside an event callback') from errors[0]
    return result

if __name__ == '__main__':
    raise SystemExit(main())
