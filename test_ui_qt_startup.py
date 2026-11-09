"""Native Qt single-instance IPC and real entry startup in disposable profiles."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-qt-entry-'))
from PySide6.QtCore import QCoreApplication
from app_instance import SingleInstance

ROOT = Path(__file__).resolve().parent


class StartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_second_process_activates_owner_without_acquiring_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            owner = SingleInstance(folder, '0')
            activated = []
            owner.activated.connect(lambda: activated.append(True))
            self.assertTrue(owner.acquire())
            try:
                code = ("from PySide6.QtCore import QCoreApplication; "
                        "from app_instance import SingleInstance; "
                        "import sys; app=QCoreApplication([]); "
                        "other=SingleInstance(sys.argv[1],'0'); "
                        "assert not other.acquire(); other.close()")
                child = subprocess.Popen([sys.executable, '-c', code, folder], cwd=ROOT,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    end = time.monotonic() + 5
                    while child.poll() is None and time.monotonic() < end:
                        self.app.processEvents()
                        time.sleep(.01)
                    out, error = child.communicate(timeout=1)
                    self.assertEqual(child.returncode, 0, error.decode(errors='replace'))
                    self.assertEqual(activated, [True])
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait()
            finally:
                owner.close()

    def test_relaunch_waits_for_a_closing_owner_then_acquires(self):
        with tempfile.TemporaryDirectory() as folder:
            code="""
import sys,time
from PySide6.QtCore import QCoreApplication
from app_instance import SingleInstance
app=QCoreApplication([]);owner=SingleInstance(sys.argv[1],'0')
assert owner.lock.tryLock(0)
print('LOCKED',flush=True)
time.sleep(1.0)
owner.lock.unlock()
"""
            child=subprocess.Popen([sys.executable,'-c',code,folder],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            contender=SingleInstance(folder,'0')
            try:
                self.assertEqual(child.stdout.readline().strip(),b'LOCKED')
                self.assertTrue(contender.acquire())
            finally:
                contender.close();child.communicate(timeout=5)

    def test_close_releases_lock_and_channel_for_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = SingleInstance(folder, '0'), SingleInstance(folder, '0')
            try:
                self.assertTrue(first.acquire())
                first.close()
                self.assertTrue(second.acquire())
            finally:
                first.close()
                second.close()

    def test_disposable_profiles_never_contend_with_each_other(self):
        with tempfile.TemporaryDirectory() as folder:
            first = SingleInstance(Path(folder) / 'one', '0')
            second = SingleInstance(Path(folder) / 'two', '0')
            try:
                self.assertTrue(first.acquire())
                self.assertTrue(second.acquire())
            finally:
                first.close()
                second.close()

    def test_real_smoke_recovers_interrupted_job_and_opens_no_network(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            (profile / 'config.json').write_text(json.dumps(dict(
                download_dir=str(profile / 'downloads'), clipboard_monitoring=False,
                notifications_enabled=False, welcome_done=True, update_check_on_start=False)), encoding='utf-8')
            env = dict(os.environ, SDM_DATA_DIR=folder, QT_QPA_PLATFORM='offscreen')
            code = """
import requests
def forbidden(*args, **kwargs):
    raise AssertionError('Startup must not open an external network request')
requests.Session.request = forbidden
from database import DownloadDatabase
from utils import CONFIG_DIR
db=DownloadDatabase()
did=db.add_download('https://example.invalid/fixture','fixture.bin',str(CONFIG_DIR/'fixture.bin'),1,status='İndiriliyor')
import main
assert main.main(['--smoke-test']) == 0
import sys
assert 'tkinter' not in sys.modules
from PySide6.QtWidgets import QApplication
assert not QApplication.instance().windowIcon().isNull()  # 2.0.1: taskbar/window frame show the SDM logo
assert db.get_download(did)['status'] == 'Duraklatıldı'
print('QT_SMOKE_OK')
"""
            child = subprocess.run([sys.executable, '-X', 'faulthandler', '-c', code],
                                   cwd=ROOT, env=env, capture_output=True, timeout=30)
            self.assertEqual(child.returncode, 0, child.stderr.decode(errors='replace'))
            self.assertIn(b'QT_SMOKE_OK', child.stdout)

    def test_isolated_mode_requires_explicit_profile_before_startup(self):
        env = dict(os.environ)
        env.pop('SDM_DATA_DIR', None)
        child = subprocess.run([sys.executable, str(ROOT / 'main.py'), '--smoke-test'],
                               cwd=ROOT, env=env, capture_output=True, timeout=10)
        self.assertNotEqual(child.returncode, 0)
        self.assertIn(b'SDM_DATA_DIR', child.stderr)


if __name__ == '__main__':
    unittest.main()
