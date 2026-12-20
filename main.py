"""SDM Qt entry point; startup tools, bridge and instance ownership live here."""
from __future__ import annotations

import logging
import os
import sys


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    known = {'--background', '--smoke-test', '--package-self-test', '--integration-test'}
    from file_association import launch_target
    torrent = launch_target(args)  # 2.0.1: Windows opens SDM with a .torrent file or a magnet link
    if torrent is not None:
        args = []
    if any(arg not in known for arg in args):
        raise ValueError('Desteklenmeyen başlangıç seçeneği.')
    isolated = any(flag in args for flag in ('--smoke-test', '--package-self-test', '--integration-test'))
    if isolated and not os.environ.get('SDM_DATA_DIR'):
        raise RuntimeError('Test başlangıcı için geçici SDM_DATA_DIR gerekli.')
    # Must run before Qt/bridge/media imports bind any yt-dlp classes.
    from media_runtime import activate, start_update_check
    activate()

    from utils import CONFIG_DIR, ensure_config_dir
    log_dir = ensure_config_dir()
    logging.basicConfig(level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[logging.FileHandler(log_dir / 'sdm.log', encoding='utf-8')])
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('SDM.DownloadManager')
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    instance, bridge = None, None
    try:
        if '--package-self-test' in args:
            from package_smoke import run
            return run(app)
        if '--smoke-test' not in args:
            from app_instance import SingleInstance
            instance = SingleInstance(CONFIG_DIR, os.environ.get('SDM_INSTANCE_PORT', '49281'))
            if not instance.acquire(torrent, activate='--background' not in args):
                return 0
        integration = '--integration-test' in args
        if integration and (os.environ.get('SDM_INSTANCE_PORT', '49281') == '49281'
                            or os.environ.get('SDM_BRIDGE_PORT', '49282') == '49282'):
            raise RuntimeError('Entegrasyon testi için ayrı portlar gerekli.')
        from database import DownloadDatabase
        DownloadDatabase().recover_interrupted_downloads()
        if '--smoke-test' not in args:
            from utils import load_settings, save_settings
            settings = load_settings()
            if settings.get('capture_paused_until') == -1:
                settings['capture_paused_until'] = 0
                if not save_settings(settings):
                    raise OSError('Tarayıcı yakalama duraklatması kaldırılamadı.')
            from browser_bridge import BrowserBridge
            bridge = BrowserBridge()
            bridge.start()
        if not isolated:
            QTimer.singleShot(0, start_update_check)
        from ui.app import main as qt_main
        return qt_main(bridge=bridge, background='--background' in args,
                       app=app, instance=instance, smoke='--smoke-test' in args,
                       integration=integration, open_link=torrent)
    finally:
        if bridge is not None:
            bridge.stop()
        if instance is not None:
            instance.close()


if __name__ == '__main__':
    os.environ['SDM_EXIT_WATCHDOG'] = '1'  # 2.0.4: quitting always ends this process (updates reopen SDM)
    sys.exit(main())
