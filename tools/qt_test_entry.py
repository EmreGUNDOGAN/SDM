"""Qt callback exceptions must fail a test, not only print a traceback."""
import runpy
import sys
from pathlib import Path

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
    if errors:
        raise RuntimeError('Qt test failed inside an event callback') from errors[0]
    return result

if __name__ == '__main__':
    raise SystemExit(main())
