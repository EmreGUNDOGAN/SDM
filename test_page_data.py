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
        # 2.0.6: a limit outside the presets is kept exactly (Özel · 4,8), no longer rounded to 5
        self.assertEqual((v['par'], v['conn'], v['limit'], v['clip'], v['look']), (8, 8, 4.8, False, 'dark'))
        out = p.settings_saved(dict(v, limit=2, look='light', anim=False), s)
        self.assertEqual((out['speed_limit_kbs'], out['qt_look'], out['animations']), (2000, 'light', False))
        self.assertEqual((out['design'], out['color_mode']), ('atlas', 'light'))  # the Tk keys stay as they were

    def test_n6_keys_round_trip(self):
        from utils import DEFAULT_SETTINGS
        s = dict(DEFAULT_SETTINGS, download_dir='D:/İnen', capture_paused_until=-1)
        v = p.settings_values(s)
        self.assertEqual((v['pause'], v['cats'], v['cat_dirs']['Video'].replace('\\', '/')), ('restart', False, 'D:/İnen/Video'))
        v.update(minimized=True, autostart=False, lang='en', cats=True, idle_limit=True, idle_min=5, end='lock',
                 cap=False, exts=['.zip'], sites=['canva.com', 'a.com'], hud=True, hud_size='large', sound=True,
                 auto_update=True, pause='none')
        out = p.settings_saved(v, s)
        self.assertEqual((out['start_minimized'], out['auto_start_downloads'], out['language'], out['idle_threshold_seconds'],
                          out['queue_end_action'], out['browser_capture'], out['capture_extensions'], out['mini_hud'],
                          out['hud_text_size'], out['completion_sound'], out['update_check_on_start'],
                          out['capture_paused_until']),
                         (True, False, 'en', 300, 'lock', False, ['.zip'], True, 'large', True, True, 0))
        self.assertEqual(set(out['category_folders']), set(p.CATEGORIES))
        self.assertEqual(p.settings_values(out)['sites'], ['canva.com', 'a.com'])
        self.assertEqual(p.settings_saved(dict(v, cats=False), s)['category_folders'], {})
        self.assertEqual(p.settings_saved(dict(v, pause='restart'), s)['capture_paused_until'], -1)  # unchanged: kept

    def test_schedule_round_trip_on_the_main_queue(self):
        from queue_rules import default_queue
        s = dict(queues=[default_queue(), default_queue('Gece')], queue_end_action='shutdown', design='atlas')
        plan = p.schedule_plan(s)
        self.assertEqual({k: plan[k] for k in ('on', 'start', 'stop', 'days', 'after', 'rep')},
                         dict(on=False, start='02:00', stop='07:00', days=[1] * 7, after='off', rep='week'))
        out = p.schedule_saved(dict(plan, on=True, start='01:30', stop='', days=[1, 0, 0, 0, 0, 0, 1], after='sleep'), s)
        q = out['queues'][0]
        self.assertEqual((q['enabled'], q['start'], q['stop'], q['days']), (True, '01:30', '01:29', [0, 6]))
        self.assertEqual((out['queue_end_action'], out['queues'][1], out['design']), ('sleep', s['queues'][1], 'atlas'))
        self.assertEqual(p.schedule_plan(out)['stop'], '')  # "no stop time" survives the round trip
        self.assertEqual(p.schedule_saved(dict(plan, after='off'), s)['queue_end_action'], 'shutdown')
        with self.assertRaises(ValueError):
            p.schedule_saved(dict(plan, start='25:00', stop=''), s)  # other bad times: validate_settings

    def test_one_off_schedule_on_a_named_queue_switches_itself_off(self):
        from queue_rules import default_queue, scheduled_active, validate_queues
        s = dict(queues=[default_queue(), default_queue('Gece')], queue_end_action='none')
        plan = dict(p.schedule_plan(s, 'Gece'), on=True, rep='once', date='2026-11-12', start='03:00', stop='',
                    days=[1, 0, 0, 0, 0, 0, 0])
        out = p.schedule_saved(plan, s, 'Gece')
        night = out['queues'][1]
        self.assertEqual((night['once'], night['days'], out['queues'][0]), ('2026-11-12 03:00', [3], s['queues'][0]))
        validate_queues(out['queues'])
        self.assertTrue(scheduled_active(night, datetime(2026, 11, 12, 3, 30)))  # Thursday, inside the window
        self.assertFalse(scheduled_active(night, datetime(2026, 11, 12, 2, 59)))
        back = p.schedule_plan(out, 'Gece')
        self.assertEqual((back['rep'], back['date'], back['days']), ('once', '2026-11-12', [1, 0, 0, 0, 0, 0, 0]))
        self.assertIsNone(p.once_due(out, datetime(2026, 11, 12, 23, 59)))
        off = p.once_due(out, datetime(2026, 11, 13, 0, 1))['queues'][1]
        self.assertEqual((off['enabled'], off['once'], off['days']), (False, '', [0]))  # the weekly pick is back



class PauseExpiryTests(unittest.TestCase):
    def test_unrelated_save_does_not_rearm_an_expired_pause(self):
        from unittest.mock import patch
        from ui.page_data import settings_values,settings_saved
        from utils import DEFAULT_SETTINGS
        settings=dict(DEFAULT_SETTINGS,capture_paused_until=1900)
        with patch('ui.page_data.time.time',return_value=1000):values=settings_values(settings)
        values['anim']=not values['anim']
        with patch('ui.page_data.time.time',return_value=2000):updated=settings_saved(values,settings)
        self.assertLessEqual(updated['capture_paused_until'],2000)

class SettingsWriteTests(unittest.TestCase):
    def test_failed_serialization_keeps_previous_settings_file_intact(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import utils
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'config.json';target.write_bytes(b'{"existing":true}')
            def interrupted(data,handle,**kwargs):
                handle.write('{');raise OSError('synthetic disk full')
            with patch.object(utils,'CONFIG_DIR',Path(folder)),patch.object(utils,'CONFIG_FILE',target), \
                 patch.object(utils.json,'dump',side_effect=interrupted):
                self.assertFalse(utils.save_settings(utils.DEFAULT_SETTINGS))
            self.assertEqual(target.read_bytes(),b'{"existing":true}')
            self.assertEqual(list(Path(folder).iterdir()),[target])

if __name__ == '__main__':unittest.main()
