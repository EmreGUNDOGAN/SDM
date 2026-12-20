"""2.0.1 · .torrent files and magnet links open SDM: command-line acceptance and the running-instance hand-off."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-assoc-'))
from PySide6.QtCore import QCoreApplication

from app_instance import SingleInstance
from file_association import MAX_LINK, launch_target

ROOT = Path(__file__).resolve().parent
MAGNET = 'magnet:?xt=urn:btih:' + 'a' * 40 + '&dn=ubuntu&tr=udp%3A%2F%2Ftracker.example%3A80'


class LaunchTargetTests(unittest.TestCase):
    def test_magnet_and_existing_torrent_file_are_accepted(self):
        self.assertEqual(launch_target([MAGNET]), MAGNET)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'linux.torrent')
            path.write_bytes(b'd4:infod4:name5:linuxee')
            # abspath, not resolve(): Windows CI temp paths are 8.3 short names (RUNNER~1) that resolve() expands.
            self.assertEqual(launch_target([str(path)]), os.path.abspath(path))

    def test_everything_else_stays_an_unsupported_start_option(self):
        for args in ([], ['--background'], ['https://example.com/a.torrent'], ['C:/missing/none.torrent'],
                     ['file:///C:/x.torrent'], ['magnet:?xt=a\nshow'], ['magnet:?' + 'a' * MAX_LINK],
                     [MAGNET, MAGNET], ['notes.txt']):
            with self.subTest(args=args):
                self.assertIsNone(launch_target(args))


class RunningInstanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def handoff(self, link):
        with tempfile.TemporaryDirectory() as folder:
            owner = SingleInstance(folder, '0')
            got = []
            owner.activated.connect(lambda: got.append('show'))
            owner.opened.connect(got.append)
            self.assertTrue(owner.acquire())
            try:
                code = ("from PySide6.QtCore import QCoreApplication; from app_instance import SingleInstance; "
                        "import sys; app=QCoreApplication([]); other=SingleInstance(sys.argv[1],'0'); "
                        "assert not other.acquire(sys.argv[2]); other.close()")
                child = subprocess.Popen([sys.executable, '-c', code, folder, link], cwd=ROOT,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    end = time.monotonic() + 5
                    while child.poll() is None and time.monotonic() < end:
                        self.app.processEvents()
                        time.sleep(.01)
                    for _ in range(20):
                        self.app.processEvents()
                    _, error = child.communicate(timeout=1)
                    self.assertEqual(child.returncode, 0, error.decode(errors='replace'))
                    return got
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait()
            finally:
                owner.close()

    def test_magnet_reaches_the_running_sdm_once(self):
        long_magnet = MAGNET + '&tr=udp%3A%2F%2Ft.example%3A1' * 120  # many trackers: well past the old 64 bytes
        self.assertEqual(self.handoff(long_magnet), ['show', long_magnet])

    def test_background_start_does_not_activate_running_sdm(self):
        with tempfile.TemporaryDirectory() as folder:
            owner = SingleInstance(folder, '0')
            got = []
            owner.activated.connect(lambda: got.append('show'))
            self.assertTrue(owner.acquire())
            try:
                code = ("from PySide6.QtCore import QCoreApplication; from app_instance import SingleInstance; "
                        "import sys; app=QCoreApplication([]); other=SingleInstance(sys.argv[1],'0'); "
                        "assert not other.acquire(activate=False); other.close()")
                child = subprocess.Popen([sys.executable, '-c', code, folder], cwd=ROOT,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    end = time.monotonic() + 5
                    while child.poll() is None and time.monotonic() < end:
                        self.app.processEvents()
                        time.sleep(.01)
                    for _ in range(20):
                        self.app.processEvents()
                    _, error = child.communicate(timeout=1)
                    self.assertEqual(child.returncode, 0, error.decode(errors='replace'))
                    self.assertEqual(got, [])
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait()
            finally:
                owner.close()

    def test_unrelated_text_is_not_opened(self):
        # The owner rejects it (no 'ok'), so the second start keeps waiting and then reports SDM as closing.
        with tempfile.TemporaryDirectory() as folder:
            owner = SingleInstance(folder, '0')
            got = []
            owner.opened.connect(got.append)
            self.assertTrue(owner.acquire())
            try:
                from PySide6.QtNetwork import QLocalSocket
                peer = QLocalSocket()
                peer.connectToServer(owner.name)
                self.assertTrue(peer.waitForConnected(1000))
                peer.write(b'open https://example.com/x.exe\n')
                peer.flush()
                for _ in range(50):
                    self.app.processEvents()
                    time.sleep(.01)
                self.assertEqual(got, [])
                peer.abort()
            finally:
                owner.close()


if __name__ == '__main__':
    unittest.main()
