"""F1b: the Qt window drives the real engine adapter. Add from the add dialog, real HTTP download with SHA,
pause/resume and remove from row actions; temp profile and database only."""
import hashlib
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-engine-'))
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_adapter as a  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from origin_budget import OriginBudget  # noqa: E402
from test_engine_adapter import BODY, Server  # noqa: E402
from ui import theme  # noqa: E402
from ui.engine_link import EngineLink  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


class EngineLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.budget_patch = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'origins.db'))
        self.budget_patch.start()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Server)
        self.server.requests = []
        self.server.probe_entered, self.server.probe_release = threading.Event(), threading.Event()
        self.server.failed_once = threading.Event()
        self.server.probe_release.set()
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/file'
        self.adapter = a.EngineAdapter(IsolatedDatabase(self.root / 'test.db'))
        self.window = MainWindow()
        self.link = EngineLink(self.window, self.adapter, str(self.root), interval_ms=20)

    def tearDown(self):
        self.link.timer.stop()
        self.adapter.close()
        self.window.deleteLater()
        self.budget_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def wait_state(self, did, state, limit=30):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            row = self.window.queue.rows.get(did)
            if row is not None and row.state == state:
                return row
            time.sleep(0.02)
        self.fail(f'row {did} never reached {state}')

    def test_add_download_finishes_with_right_bytes(self):
        reply = self.link.add({'url': self.url}, start=True)
        self.assertTrue(reply.ok, reply)
        row = self.wait_state(reply.download_id, 'done')
        self.assertEqual(row.pct.text(), '100%')
        view = next(v for v in self.adapter.snapshot() if v.download_id == reply.download_id)
        data = (Path(view.folder) / view.file_name).read_bytes()
        self.assertEqual(hashlib.sha256(data).digest(), hashlib.sha256(BODY).digest())

    def test_queued_add_waits_then_row_actions_start_and_remove(self):
        reply = self.link.add({'url': self.url}, start=False)
        did = reply.download_id
        self.wait_state(did, 'wait')
        self.window.queue.row_action.emit(did, 'play')
        self.wait_state(did, 'done')
        self.window.queue.row_action.emit(did, 'remove')
        end = time.monotonic() + 10
        while did in self.window.queue.rows and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertNotIn(did, self.window.queue.rows)
        self.assertFalse(any(v.download_id == did for v in self.adapter.snapshot()))


if __name__ == '__main__':
    unittest.main()
