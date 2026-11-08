"""F1b: settings, history, statistics and the queue side panel on a real (temp) database; the error chip carries
the engine's Failed.message. Temp profile only."""
import copy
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
from utils import DEFAULT_SETTINGS, load_settings, save_settings  # noqa: E402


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
        save_settings(copy.deepcopy(DEFAULT_SETTINGS))  # every test starts from the defaults (queues included)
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

    def test_n6_sections_save_into_settings_and_the_engine(self):
        page = self.window.settings
        self.assertEqual([b.text() for b in page.sec_buttons.values()],
                         ['Genel', 'İndirme', 'Kuyruk', 'Tarayıcı eklentisi', 'Görünüm', 'Güncelleme', 'Yedek'])
        page.switches['minimized'].click()
        page.switches['cats'].click()
        self.assertTrue(page.cat_box.isVisibleTo(page))
        page.switches['idle_limit'].click()
        page.segs['end']['shutdown'].click()
        page._chip_add('exts', type('E', (), {'text': lambda s: 'iso', 'clear': lambda s: None})())
        self.assertEqual(page.cur['exts'], ['.iso'])
        page.save()
        s = load_settings()
        self.assertEqual((s['start_minimized'], s['queue_end_action'], s['capture_extensions'], s['limit_only_when_active']),
                         (True, 'shutdown', ['.iso'], True))
        self.assertTrue(s['category_folders'])
        self.assertTrue(self.adapter.settings['limit_only_when_active'])  # the running engine took it
        page.set('sites', ['bu bir site değil!!'])
        page.save()  # refused by validation: nothing written, the page shows the saved values again
        self.assertNotIn('bu bir site değil!!', load_settings()['excluded_sites'])
        self.assertEqual(page.cur['sites'], s['excluded_sites'])

    def test_queue_filters_search_type_queue_and_move(self):
        q = self.window.queue
        self.pages.commit(dict(self.settings, queues=self.settings['queues'] + [dict(self.settings['queues'][0],
                                                                                      name='Gece')]), 'x')
        a = self.adapter.submit(c.Add('https://files.example.org/rapor.pdf', str(self.root), 'rapor.pdf')).download_id
        b = self.adapter.submit(c.Add('https://iso.example.org/disk.iso', str(self.root), 'disk.iso',
                                      queue='Gece')).download_id
        self.spin(lambda: a in q.rows and b in q.rows)
        shown = lambda: {i for i, r in q.rows.items() if r.isVisibleTo(q)}  # noqa: E731
        q.type_buttons['Belge'].click()
        self.assertIn(a, shown())
        self.assertNotIn(b, shown())
        self.assertEqual(q.type_buttons['Arşiv'].text(), 'Arşiv  2')  # disk.iso + the finished eski.zip
        q.type_buttons['Tümü'].click()
        q.search.setText('iso.example')
        self.assertEqual(shown() & {a, b}, {b})
        q.search.clear()
        q.pick_queue('Gece')
        self.assertEqual(shown() & {a, b}, {b})
        with patch.object(self.window.drawer, 'isVisible', return_value=True):
            self.window.drawer.item_id = a
            q.move_to_queue.emit('Gece')
        self.spin(lambda: a in shown())
        self.assertEqual(next(v.queue for v in self.adapter.snapshot() if v.download_id == a), 'Gece')

    def test_queues_add_rename_and_delete_move_their_downloads(self):
        queue_of = lambda did: next(v.queue for v in self.adapter.snapshot() if v.download_id == did)  # noqa: E731
        self.pages.open_queues()
        d = self.window.queues_dialog
        d.add_queue()
        d.name.setText('Gece')
        d._rename('Gece')
        d._limit(-1)
        d.speed_buttons[2].click()
        d._save()
        q = load_settings()['queues'][1]
        self.assertEqual((q['name'], q['limit'], q['speed_limit_kbs']), ('Gece', 2, 2000))
        self.assertIn('Gece', self.adapter.queues)
        did = self.adapter.submit(c.Add('https://files.example.org/x.zip', str(self.root), queue='Gece')).download_id

        self.pages.open_queues()
        d = self.window.queues_dialog
        d.pick(1)
        self.assertEqual(d.delete.text(), 'Sil (1 indirme Ana kuyruğa geçer)')
        d._rename('Gündüz')
        d._save()
        self.assertEqual(queue_of(did), 'Gündüz')
        self.assertEqual([q['name'] for q in load_settings()['queues']], ['Ana kuyruk', 'Gündüz'])
        d.pick(1)
        d.remove_queue()
        d._save()
        self.assertEqual(queue_of(did), 'Ana kuyruk')
        self.assertEqual([q['name'] for q in load_settings()['queues']], ['Ana kuyruk'])
        self.spin(lambda: self.db.get_download(did) and self.db.get_download(did)['queue_name'] == 'Ana kuyruk')
        d.pick(0)
        self.assertFalse(d.delete.isEnabled())

    def test_schedule_dialog_reads_and_writes_the_real_queue(self):
        self.window.open_schedule()
        dialog = self.window.schedule
        self.assertEqual(dialog.plan['start'], self.settings['queues'][0]['start'])
        dialog.plan.update(on=True, start='03:15', stop='06:00', after='lock')
        dialog._save()
        saved = load_settings()
        self.assertEqual((saved['queues'][0]['enabled'], saved['queues'][0]['start'], saved['queue_end_action']),
                         (True, '03:15', 'lock'))
        self.assertEqual(self.adapter.queues['Ana kuyruk']['start'], '03:15')  # the running engine took it
        self.window.open_schedule()
        self.window.schedule.plan.update(start='3 gibi')
        self.window.schedule._save()  # refused: nothing written
        self.assertEqual(load_settings()['queues'][0]['start'], '03:15')
        self.window.open_schedule()
        dialog = self.window.schedule
        dialog.rep_buttons['once'].click()
        self.assertTrue(dialog.once_box.isVisibleTo(dialog) and not dialog.week_box.isVisibleTo(dialog))
        tomorrow = list(dialog.date_buttons)[1]
        dialog.date_buttons[tomorrow].click()
        self.assertIn('Yalnız bir kez · Yarın 03:15', dialog.sum.text())
        dialog._save()
        self.assertEqual(load_settings()['queues'][0]['once'], f'{tomorrow} 03:15')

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
