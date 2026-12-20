"""Real Qt desktop/tray package acceptance, only in workspace/build profiles."""
import json
import os
from pathlib import Path


def run(app):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QSystemTrayIcon
    from ui.app import main as qt_main
    data = Path(os.environ['SDM_DATA_DIR']).resolve()
    if not data.is_relative_to((Path.cwd() / 'build').resolve()):
        raise RuntimeError('Package check profile must be inside workspace/build')
    if not QSystemTrayIcon.isSystemTrayAvailable():
        raise RuntimeError('Real desktop system tray is required for package acceptance')
    errors, views = [], []

    def ready(window):
        def check(index=0):
            try:
                mode = ('light', 'dark')[index]
                window.apply_look(mode)
                app.processEvents()
                assert window.isVisible() and not window.grab().isNull()
                for section in window.settings.sec_buttons:
                    window.settings.show_section(section)
                    assert window.settings.panes.currentWidget() is window.settings.pane_by_key[section]
                window.shell.show_hud()
                window.shell.hud.set_live(True)  # 2.0.6: shown only while downloading; force it for the check
                assert window.shell.hud.isVisible()
                window.shell.hud.close()
                assert window.shell.tray.isVisible()
                views.append('qt_' + mode)
                if index == 0:
                    QTimer.singleShot(40, lambda: check(1))
                else:
                    (data / 'package-result.json').write_text(json.dumps(dict(
                        views=views, tray_visible=True, qt=True)), encoding='utf-8')
                    window.shell.quit()  # normal tray exit path; never kill the process.
            except Exception:
                errors.append('Qt desktop/package acceptance failed')
                window.shell.quit()
        QTimer.singleShot(60, check)

    result = qt_main(app=app, on_ready=ready)
    if errors:
        raise RuntimeError(errors[0])
    if views != ['qt_light', 'qt_dark']:
        raise RuntimeError('Qt package acceptance did not complete')
    return result
