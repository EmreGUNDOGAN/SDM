"""Real window timing with gated slow/offline updater transport; fake profiles only."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parent


def sample(mode):
    assert os.environ.get('SDM_DATA_DIR'), 'Disposable SDM_DATA_DIR required'
    started = time.monotonic()
    import threading
    import requests
    import main as entry
    import media_runtime as runtime
    entered = threading.Event()
    release = threading.Event()
    def network(*args):
        entered.set()
        if mode == 'slow':
            release.wait(10)
        raise requests.Timeout('synthetic unavailable network')
    runtime.MediaTools._get = network
    runtime.activate()
    from gui import MainWindow
    result = {}
    errors = []
    class Window(MainWindow):
        def __init__(self):
            super().__init__()
            def callback_failed(kind, error, tb):
                errors.append(''.join(traceback.format_exception(kind, error, tb)))
                self.destroy()
            self.report_callback_exception = callback_failed
            self.after(25, self.visible)
            self.beats = 0

        def heartbeat(self):
            self.beats += 1

        def visible(self):
            if not self.winfo_viewable():
                self.after(10, self.visible)
                return
            result['window_s'] = time.monotonic() - started
            # Independent deadlines: recursive after(20) accumulates scheduler
            # delay and tests timer precision rather than a responsive window.
            # All five callbacks still must run before the 220 ms observation.
            for delay in (40, 80, 120, 160, 200):
                self.after(delay, self.heartbeat)
            self.after(220, self.finish)

        def finish(self):
            result['heartbeats'] = self.beats
            result['network_started'] = entered.is_set()
            result['worker_pending_at_visible'] = bool(runtime._update_thread and runtime._update_thread.is_alive())
            if mode == 'slow':
                assert entered.is_set() and not release.is_set(), ('slow network gate', result)
                assert result['worker_pending_at_visible'], ('update worker ended before observation', result)
            assert self.beats >= 5, ('heartbeat count in 220 ms', result)
            release.set()
            self.destroy()

    class Tray:
        def __init__(self, window): pass
        def start(self): pass
        def stop(self): pass

    import gui
    gui.MainWindow = Window
    entry.TrayManager = Tray  # no changes to the user's actual tray
    entry.check_single_instance = lambda: True
    if mode == 'baseline':
        runtime.start_update_check = lambda: None
    try:
        entry.main()
    finally:
        release.set()
        if runtime._update_thread:
            runtime._update_thread.join(3)
    assert not errors, errors
    assert result.get('window_s') is not None, result
    print('STARTUP_SAMPLE ' + json.dumps(result), flush=True)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--sample':
        assert sys.argv[2] in ('baseline', 'offline', 'slow')
        sample(sys.argv[2])
        return
    assert os.environ.get('SDM_DATA_DIR'), 'Run via tools/run_ui_checks.py'
    def run(mode):
        with tempfile.TemporaryDirectory(prefix='media-startup-', dir=ROOT / 'build') as folder:
            profile = Path(folder)
            (profile / 'config.json').write_text(json.dumps(dict(
                download_dir=str(profile / 'downloads'), clipboard_monitoring=False,
                notifications_enabled=False, update_check_on_start=False,
                start_minimized=False, mini_hud=False)), encoding='utf-8')
            env = dict(os.environ, SDM_DATA_DIR=str(profile), SDM_BRIDGE_PORT='0',
                       SDM_INSTANCE_PORT='0', PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
            process = subprocess.run([sys.executable, __file__, '--sample', mode], cwd=ROOT,
                                     env=env, capture_output=True, text=True, encoding='utf-8', timeout=25)
            assert process.returncode == 0, process.stdout + process.stderr
            return json.loads(next(line.removeprefix('STARTUP_SAMPLE ') for line in process.stdout.splitlines()
                                   if line.startswith('STARTUP_SAMPLE ')))
    run('baseline')  # font/import disk-cache warmup; excluded from measurements
    samples = {mode: [] for mode in ('baseline', 'offline', 'slow')}
    for _ in range(3):
        for mode in samples:
            samples[mode].append(run(mode))
    medians = {mode: statistics.median(row['window_s'] for row in rows) for mode, rows in samples.items()}
    # Desktop scheduling noise is allowed, network latency is not: in every
    # slow sample the network remains gated until AFTER the window + heartbeat.
    tolerance = max(.15, medians['baseline'] * .20)
    for mode in ('offline', 'slow'):
        assert medians[mode] <= medians['baseline'] + tolerance, (medians, tolerance)
    report = dict(medians_s=medians, tolerance_s=tolerance, samples=samples)
    (ROOT / 'build' / 'media-startup-result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
