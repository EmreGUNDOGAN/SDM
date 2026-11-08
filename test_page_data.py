"""F1b: the Qt pages' numbers from downloads-table rows (ui/page_data.py); no Qt, no network."""
import unittest
from datetime import datetime

from ui import page_data as p

NOW = datetime(2026, 11, 8, 15, 0, 0)  # a Sunday


def row(i, name, size, done_at, status='Tamamlandı', url='https://www.youtube.com/watch?v=x', category='Video',
        path=None):
    return dict(id=i, filename=name, filesize=size, status=status, url=url, category=category,
                date_added=done_at, date_completed=done_at if status == 'Tamamlandı' else None,
                filepath=path or rf'C:\yok\{name}', download_type='video' if category != 'Diğer' else 'direct')


ROWS = [row(1, 'klip.mp4', 2_000_000_000, '2026-11-08 14:06:00'),
        row(2, 'Albüm · 12 parça', 300_000_000, '2026-11-08 13:41:00', url='https://music.youtube.com/x',
            category='Müzik'),
        row(3, 'ubuntu.iso', 5_800_000_000, '2026-11-07 11:20:00', url='https://releases.ubuntu.com/a.iso',
            category='Diğer'),
        row(4, 'eski.mp4', 1_000_000_000, '2026-10-20 10:00:00'),
        row(5, 'kırık.zip', 0, '2026-11-08 12:00:00', status='Hata', url='https://e.example.org/k.zip',
            category='Diğer')]


class PageDataTests(unittest.TestCase):
    def test_queue_side_panel(self):
        d = p.queue_side(ROWS, NOW)
        self.assertAlmostEqual(d['today_gb'], 2.3)
        self.assertAlmostEqual(d['yesterday_gb'], 5.8)
        self.assertEqual([w[0] for w in d['week']], ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Bugün'])
        self.assertEqual(d['sites'][0][0], 'releases.ubuntu.com')
        self.assertEqual(sum(s[2] for s in d['sites']), 100)
        self.assertEqual(d['types'], [('Video', 2), ('Müzik', 1), ('Dosya', 1)])
        self.assertEqual(d['success'], 80.0)  # 4 finished, 1 failed
        self.assertEqual(d['biggest_mib'], 5800.0)

    def test_stats_board_counts_only_the_period_and_compares_with_the_one_before(self):
        d = p.stats_board(ROWS, 'd7', NOW)
        self.assertEqual(len(d['series']), 7)
        self.assertAlmostEqual(d['series'][-1], 2.3)
        self.assertAlmostEqual(sum(d['series']), 8.1)
        self.assertEqual(d['kpis'][0][:3], ('Toplam veri', '8,1', 'GB'))
        self.assertEqual(d['kpis'][1][1], '3')
        self.assertEqual(d['kpis'][0][3], '—')  # nothing the week before: no invented change
        self.assertEqual(d['kpis'][2][1], '—')  # speed is not stored
        self.assertEqual(d['heat'][6][14], 1.0)  # Sunday 14:xx, the busiest cell
        self.assertEqual(d['records'][0][2], 'ubuntu.iso')
        self.assertEqual(d['records'][2][2:], ('Albüm', '12 parça'))
        month = p.stats_board(ROWS, 'd30', NOW)
        self.assertEqual(month['kpis'][1][1], '4')
        self.assertEqual(len(p.stats_board(ROWS, 'y1', NOW)['series']), 52)

    def test_history_groups_by_day_and_marks_missing_files(self):
        days, items, month = p.history_board(ROWS, NOW)
        self.assertEqual(days, ['Bugün · 8 Kasım', 'Dün · 7 Kasım', 'Ekim 2026'])
        self.assertEqual([i['id'] for i in items], [1, 2, 3, 4])  # the failed one is not history
        self.assertEqual((items[0]['kind'], items[1]['kind'], items[2]['kind']), ('video', 'music', 'file'))
        self.assertTrue(all(i['gone'] for i in items))
        self.assertEqual(items[3]['time'], '20.10')
        self.assertEqual((month['gb'], month['files'], month['moved']), ('8,1', 3, 4))
        self.assertEqual(len(month['bars']), 14)

    def test_settings_round_trip_keeps_old_keys(self):
        s = dict(max_simultaneous_downloads=12, default_connections=8, speed_limit_kbs=4800, design='atlas',
                 color_mode='light', clipboard_monitoring=False)
        v = p.settings_values(s)
        self.assertEqual((v['par'], v['conn'], v['limit'], v['clip'], v['look']), (8, 8, 5, False, 'dark'))
        out = p.settings_saved(dict(v, limit=2, look='light', anim=False), s)
        self.assertEqual((out['speed_limit_kbs'], out['qt_look'], out['animations']), (2000, 'light', False))
        self.assertEqual((out['design'], out['color_mode']), ('atlas', 'light'))  # the Tk keys stay as they were


if __name__ == '__main__':
    unittest.main()
