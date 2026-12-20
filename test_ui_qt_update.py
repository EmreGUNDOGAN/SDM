"""F1b · E9 on the update flow: no window when current or offline, the window for a newer release, download progress,
the verified phase with running downloads counted, a failed download back to the start, install = handoff + quit."""
import contextlib
import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-update-'))
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from ui import theme  # noqa: E402
from ui.update_link import UpdateLink, note_lines  # noqa: E402

DIGEST = 'sha256:' + 'ab' * 32
UPDATE = {'version': 'v9.0.0', 'asset': {'size': 42_000_000, 'digest': DIGEST},
          'notes': '## Yenilikler\n- Kargo Terminali\n\n* Hızlı motor'}  # 2.0.6: check() carries the notes


class FakeUpdater:
    result, fail = UPDATE, None

    def __init__(self, token=''):
        self.token = token

    def check(self):
        return self.result

    @contextlib.contextmanager
    def _get(self, url):
        yield MagicMock(json=lambda: {'body': '## Yenilikler\n- Kargo Terminali\n\n* Hızlı motor'})

    def download(self, update, progress):
        progress(21_000_000, 42_000_000)
        if self.fail:
            raise RuntimeError(self.fail)
        return 'C:/updates/SDM-Setup-9.0.0.exe'


class UpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.window = QWidget()
        self.shell = MagicMock()
        self.link = MagicMock(items=[dict(state='down'), dict(state='wait')])
        FakeUpdater.result, FakeUpdater.fail = UPDATE, None
        self.patches = [patch('updater.GitHubUpdater', FakeUpdater), patch('update_handoff.read_result', lambda: None)]
        for p in self.patches:
            p.start()
        self.up = UpdateLink(self.window, self.link, self.shell, {})

    def tearDown(self):
        if self.up.dialog:
            self.up.dialog.close()
        for p in self.patches:
            p.stop()

    def spin(self, until, limit=5):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.02)
        self.fail('condition never met')

    def test_notes_become_plain_lines(self):
        self.assertEqual(note_lines('## Yenilikler\n- Kargo\n\n* Motor'), ['Yenilikler', 'Kargo', 'Motor'])
        self.assertEqual(note_lines(''), ['Sürüm notu yok.'])

    def test_quiet_when_current_or_offline(self):
        FakeUpdater.result = None
        self.up._check()
        with patch.object(FakeUpdater, 'check', side_effect=OSError('offline')):
            self.up._check()
        self.app.processEvents()
        self.assertIsNone(self.up.dialog)
        self.shell._say.assert_not_called()

    def test_download_verify_and_install(self):
        self.up._check()
        self.spin(lambda: self.up.dialog is not None)
        d = self.up.dialog
        self.assertEqual(d.phase, 0)
        d.act.click()
        self.spin(lambda: d.phase == 3)
        self.assertTrue(d.sha.text().count('abababababab'))
        self.assertTrue(d.warn_text.text().startswith('1 indirme'))
        with patch('updater.launch_installer') as launch:
            d.act.click()
        launch.assert_called_once_with('C:/updates/SDM-Setup-9.0.0.exe')
        self.shell.quit.assert_called_once()

    def test_failures_are_told_and_nothing_quits(self):
        FakeUpdater.fail = 'Setup bütünlük kontrolünden geçemedi; kurulum başlatılmadı.'
        self.up._check()
        self.spin(lambda: self.up.dialog is not None)
        self.up.dialog.act.click()
        self.spin(lambda: self.shell._say.called)
        self.assertEqual(self.up.dialog.phase, 0)
        self.assertIn('bütünlük', self.shell._say.call_args[0][1])
        FakeUpdater.fail = None
        self.up.dialog.act.click()
        self.spin(lambda: self.up.dialog.phase == 3)
        with patch('updater.launch_installer', side_effect=RuntimeError('Otomatik kurulum yalnızca kurulu SDM')):
            self.up.dialog.act.click()
        self.shell.quit.assert_not_called()
        self.assertIn('kurulu SDM', self.shell._say.call_args[0][1])

    def test_last_install_result_is_told_once(self):
        with patch('update_handoff.read_result', lambda: {'ok': False, 'message': 'Kurulum iptal edildi.'}):
            UpdateLink(self.window, self.link, self.shell, {})
        self.shell._say.assert_called_once_with('Güncelleme', 'Kurulum iptal edildi.')


if __name__ == '__main__':
    unittest.main()
