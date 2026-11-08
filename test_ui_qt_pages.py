"""F1b: settings, history, statistics and the queue side panel on a real (temp) database; the error chip carries
the engine's Failed.message. Temp profile only."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-pages-'))
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine_adapter as a  # noqa: E402
import engine_contract as c  # noqa: E402
from database import DownloadDatabase  # noqa: E402
from media_adapter import MediaAdapter, shared_ids  # noqa: E402
from origin_budget import OriginBudget  # noqa: E402
from ui import page_link, theme  # noqa: E402
from ui.engine_link import EngineLink, item  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from utils import load_settings  # noqa: E402


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.use('dark')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        class IsolatedDatabase(DownloadDatabase):
            _instance = None
        self.budget = patch('origin_budget.GLOBAL_BUDGET', OriginBudget(self.root / 'origins.db'))
        self.budget.start()
        self.db = IsolatedDatabase(self.root / 'test.db')
        kept = self.root / 'klip.mp4'
        kept.write_bytes(b'x')
        for name, path, size in (('klip.mp4', kept, 2_000_000_000), ('eski.zip', self.root / 'yok.zip', 5_000_000)):
            did = self.db.add_download('https://files.example.org/' + name, name, str(path), size,
                                       category='Video' if name.endswith('mp4') else 'Diğer', status='Tamamlandı')
            self.db.update_download_status(did, 'Tamamlandı', completed=True)
        self.adapter = a.EngineAdapter(self.db)
        self.media = MediaAdapter(self.db, shared_ids(self.adapter))
        self.window = MainWindow()
        self.link = EngineLink(self.window, self.adapter, str(self.root), interval_ms=20, media=self.media)
        self.settings = load_settings()
        self.pages = page_link.PageLink(self.window, self.link, self.settings, None, '2.0.0')

    def tearDown(self):
        self.pages.timer.stop()
        self.link.timer.stop()
        self.media.close()
        self.adapter.close()
        self.window.deleteLater()
        theme.USER_ANIMATIONS = True
        self.budget.stop()
        self.temp.cleanup()

    def spin(self, until, limit=5):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return
            time.sleep(0.02)
        self.fail('condition never met')

    def test_settings_load_save_and_apply(self):
        page = self.window.settings
        self.assertEqual(page.cur['par'], self.settings['max_simultaneous_downloads'])
        self.assertEqual(page.changes(), 0)
        page.set('par', 5)
        page.set('limit', 2)
        page.set('anim', False)
        page.save()
        self.assertEqual(load_settings()['max_simultaneous_downloads'], 5)
        self.assertEqual(load_settings()['speed_limit_kbs'], 2000)
        self.assertEqual(self.adapter.max_concurrent, 5)
        self.assertFalse(theme.animations_enabled())
        self.assertEqual(load_settings()['design'], self.settings['design'])  # the old Tk key is untouched

    def test_history_lists_finished_rows_and_undo_keeps_the_record(self):
        h = self.window.history
        self.assertEqual(sorted(i['name'] for i in h.items), ['eski.zip', 'klip.mp4'])
        gone = {i['name']: i['gone'] for i in h.items}
        self.assertEqual(gone, {'klip.mp4': False, 'eski.zip': True})
        target = next(i['id'] for i in h.items if i['name'] == 'eski.zip')
        with patch.object(page_link, 'UNDO_MS', 50):
            h.remove(target)
            h._undo()
            time.sleep(0.2)
            self.app.processEvents()
            self.assertIsNotNone(self.db.get_download(target))
            h.remove(target)
            self.spin(lambda: self.db.get_download(target) is None)
        self.assertTrue((self.root / 'klip.mp4').exists())  # history removal never touches files

    def test_csv_and_stats_and_side_panel(self):
        out = self.root / 'gecmis.csv'
        self.pages.write_csv(out)
        text = out.read_text(encoding='utf-8-sig').splitlines()
        self.assertEqual(text[0], 'Tarih;Ad;Site;Boyut (bayt);Klasör')
        self.assertEqual(len(text), 3)
        self.window.stats.range_changed.emit('d7')
        self.assertEqual(self.window.stats_range, 'd7')
        self.assertAlmostEqual(self.link.today[0], 2.005)
        self.assertEqual(self.window.queue.version.text(), 'SDM 2.0.0')

    def test_error_chip_carries_the_engines_message(self):
        view = c.DownloadView(9, 1, 3, c.State.FAILED, 'a.zip', str(self.root), 'e.example.org', 10, 5, 'Ana kuyruk',
                              c.ErrorCode.LINK_EXPIRED, c.NextAction.CHANGE_URL)
        it = item(view)
        self.assertEqual(it['chip'], 'Bağlantı eskidi')
        self.assertEqual(it['msg'], a.MESSAGES[c.ErrorCode.LINK_EXPIRED])
        self.window.queue.show_items([it], [0], 0, 1)
        row = self.window.queue.rows[9]
        self.assertEqual((row.chip.text(), row.chip.toolTip()), ('Bağlantı eskidi', it['msg']))


if __name__ == '__main__':
    unittest.main()
