"""F1b · E1 Ayarlar, E3 İstatistik, E15 Geçmiş and the queue page's side panel on real data. Reads the downloads
table (ui/page_data.py turns rows into page values); writes settings with utils.save_settings and removes history
rows through the engine that owns them. Files on disk are never deleted from here."""
import csv
import os
import subprocess
import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QFileDialog

import engine_contract as c
from preferences import validate_settings
from ui import page_data, theme
from ui.queues_dialog import QueuesDialog
from utils import load_settings, save_settings

MB = 1_000_000
SIDE_MS = 5000      # the side panel's day totals change slowly; the live speed comes from EngineLink
UNDO_MS = 4000      # history "Geri al": the row really goes when the toast is gone


class PageLink(QObject):
    def __init__(self, window, link, settings, bridge=None, version=''):
        super().__init__(window)
        self.window, self.link, self.settings, self.bridge, self.version = window, link, settings, bridge, version
        self.pending = {}  # history id -> removal timer (undo window)
        self.peak = 0.0
        self.db = link.adapter.database
        from ui.scan_link import ScanLink
        self.scan_link = window.scan_link = ScanLink(window)
        from ui.music_link import MusicLink
        self.music_link = window.music_link = MusicLink(window, link, settings)
        page = window.settings
        page.load(page_data.settings_values(settings))
        page.before_save.connect(self.sync_capture)
        page.saved.connect(self.save_settings)
        page.pick_dir.connect(self.pick_dir)
        page.manage_queues.connect(self.open_queues)
        page.install_extension.connect(self.install_extension)
        page.torrent_default.connect(self.make_torrent_default)
        page.check_update.connect(self.check_update)
        page.key_test.connect(self.test_key)
        page.key_remove.connect(self.remove_key)  # UpdateLink (made after this) wires key_checked back here
        from PySide6.QtGui import QGuiApplication
        # Re-read on coming back to SDM: the user may have just picked an app in Windows Default apps. A bound slot
        # (not a lambda) so Qt drops the connection when this link and its window are destroyed.
        QGuiApplication.instance().applicationStateChanged.connect(self._app_state)
        self.refresh_torrent_state()
        page.export_requested.connect(self.export_backup)
        page.import_requested.connect(self.import_backup)
        window.schedule_link = self
        q = window.queue
        q.manage_queues.connect(self.open_queues)
        q.move_to_queue.connect(self.move_selected)
        q.set_queues([x['name'] for x in settings['queues']])
        window.torrent.manage_queues.connect(self.open_queues)
        window.torrent.move_to_queue.connect(self.move_selected)
        window.torrent.set_queues([x['name'] for x in settings['queues']])
        window.add_dialog.set_queues([x['name'] for x in settings['queues']])
        window.add_dialog.set_default_quality(settings.get('default_video_quality', 'best'))
        window.add_dialog.srt_switch.setChecked(bool(settings.get('separate_subtitles', False)))
        window.scan.set_folder(settings.get('download_dir') or link.folder)
        self.apply(page.cur)
        window.stats.range_changed.disconnect()  # the board sample
        window.stats.range_changed.connect(self.show_stats)
        window.stats.export_csv.connect(self.export_stats_csv)
        window.rail.changed.connect(self._entered)
        h = window.history
        h.reveal.connect(self.reveal)
        h.find_file.connect(self.find_file)
        h.redownload.connect(self.redownload)
        h.deleted.connect(self.delete_later)
        h.restored.connect(self.undo)
        h.keep_changed.connect(self.keep)
        h.export_csv.connect(self.export_csv)
        h.clear_all.connect(self.clear_all)
        h.clean_missing.connect(self.clean_missing_history)
        h.bulk_redownload.connect(lambda ids: [self.redownload(i) for i in ids])
        shell = getattr(window, 'shell', None)
        if shell:
            shell.tray.limit_changed.connect(self.tray_limit)
            shell.tray.sleep_changed.connect(self.tray_sleep)
            shell.tray.sleep_act.setChecked(settings.get('queue_end_action') == 'sleep')
        self.prune()
        self.show_history()
        self.show_stats('d30')
        self.timer = QTimer(self, interval=SIDE_MS, timeout=self.side)
        self.timer.start()
        self.side()

    def rows(self):
        return self.db.get_all_downloads()

    def stats_rows(self):
        """2.0.6: İstatistik and the queue side panel also count removed downloads (stats_archive)."""
        return self.db.get_all_downloads() + self.db.get_stats_archive()

    # ---- E1 ----
    def save_settings(self, values):
        """Validated + taken by the running engine (E1/E3/E4 keys) before it is written; refused = the page reverts."""
        if not self.commit(page_data.settings_saved(values, self.settings), 'Ayarlar kaydedilmedi'):
            return self.window.settings.load(page_data.settings_values(self.settings))
        saved = page_data.settings_values(self.settings)
        self.window.settings.load(saved)
        self.apply(saved)

    # ---- N6 actions ----
    def pick_dir(self, category):
        page = self.window.settings
        start = page.cur.get('extract_dir') if category == 'extract_dir' else (
            page.cur['cat_dirs'].get(category) if category else page.cur['dir'])
        path = QFileDialog.getExistingDirectory(self.window, 'Klasör seç', start or '')
        if not path:
            return
        path = os.path.normpath(path)
        if category == 'extract_dir':
            page.set('extract_dir', path)
        elif category:
            page.set('cat_dirs', dict(page.cur['cat_dirs'], **{category: path}))
        else:
            page.set('dir', path)

    def check_update(self):
        updates = getattr(self.window, 'updates', None)
        if updates is None:
            return
        page = self.window.settings
        if not getattr(self, '_update_wired', False):
            updates.checked.connect(page.set_update_status)
            self._update_wired = True
        page.set_update_status('GitHub denetleniyor…', busy=True)
        updates.check(manual=True)

    # ---- 2.0.6 update key ----
    def test_key(self, text):
        updates = getattr(self.window, 'updates', None)
        if updates is not None:
            updates.test_key(text)

    def remove_key(self):
        updates = getattr(self.window, 'updates', None)
        if updates is not None:
            updates.remove_key()
        self.window.settings.show_key('none')

    def _key_checked(self, state, days, message):
        self.window.settings.show_key(state, days, message or None)
        if state == 'ok':
            self.check_update()  # a working key: look for a release there right away

    def _app_state(self, state):
        from PySide6.QtCore import Qt
        if state == Qt.ApplicationState.ApplicationActive:
            self.refresh_torrent_state()
            self.sync_capture()

    def sync_capture(self):
        page = self.window.settings
        changed = getattr(self.bridge, 'capture_changed', None)
        if changed and changed.is_set():
            changed.clear()
            current = load_settings()
            before = self.settings['excluded_sites']
            after = current['excluded_sites']
            # Merge sites added in the browser without discarding edits on the open page.
            if before != after:
                additions = [site for site in after if site not in before and site not in page.cur['sites']]
                page.saved_values['sites'] = list(after)
                page.set('sites', sorted(set(page.cur['sites'] + additions)))
            self.settings.update(excluded_sites=after, capture_paused_until=current['capture_paused_until'])
        pause = page_data.pause_kind(self.settings.get('capture_paused_until', 0))
        if pause != page.saved_values['pause_saved']:
            if page.cur['pause'] == page.saved_values['pause']:
                page.cur['pause'] = pause
            page.saved_values['pause'] = page.saved_values['pause_saved'] = page.cur['pause_saved'] = pause
            page._sync_controls()

    def refresh_torrent_state(self):
        import file_association
        available = file_association.available()
        self.window.settings.set_torrent_state(available and file_association.is_default(), available)

    def make_torrent_default(self):
        """Already SDM: open Windows Default apps so the user can switch away; otherwise register SDM (which opens
        that page itself when another app keeps the user's choice)."""
        import file_association
        if not file_association.available():
            return
        try:
            if file_association.is_default():
                os.startfile('ms-settings:defaultapps?registeredAppUser=SDM')
            else:
                file_association.register()
        except OSError:
            self.window.shell._say('Torrent ayarı yazılamadı', 'Windows kaydı değiştirilemedi; yeniden deneyin.')
        self.refresh_torrent_state()

    def install_extension(self):
        from ui.welcome_link import open_extension_setup
        open_extension_setup('chrome')

    def ext_status(self):
        clients = self.bridge.client_snapshot() if self.bridge is not None else {}
        if not clients:
            return 'Bağlı değil'
        name, info = next(iter(clients.items()))
        return f"Bağlı · {name} · eklenti {info['version']}"

    def export_backup(self):
        from preferences import export_settings
        path, _ = QFileDialog.getSaveFileName(self.window, 'Ayarları dışa aktar', 'sdm-ayarlar.json', 'JSON (*.json)')
        if path:
            try:
                export_settings(path, self.settings)
            except (OSError, ValueError) as error:
                self._refused('Yedek', error, 'Yedek yazılamadı.')

    def import_backup(self):
        """Into the page only: Kaydet applies it, Geri al drops it."""
        from preferences import import_settings
        path, _ = QFileDialog.getOpenFileName(self.window, 'Ayar yedeği', '', 'JSON (*.json)')
        if not path:
            return
        try:
            loaded = import_settings(path)
        except (OSError, ValueError) as error:
            return self._refused('Yedek', error, 'Bu dosya okunamadı.')
        page = self.window.settings
        for key, value in page_data.settings_values(dict(self.settings, **loaded)).items():
            page.set(key, value)

    # ---- N2 schedule ----
    def plan(self, queue='Ana kuyruk'):
        return page_data.schedule_plan(self.settings, queue)

    def save_schedule(self, plan, queue='Ana kuyruk'):
        """Written to settings, then the running engine takes it (queue window, days, after-queue action)."""
        try:
            updated = page_data.schedule_saved(plan, self.settings, queue)
        except ValueError as error:
            return self._refused('Zamanlama kaydedilmedi', error, 'Saatleri SS:DD biçiminde yaz.')
        return self.commit(updated, 'Zamanlama kaydedilmedi')

    def commit(self, updated, title):
        """Validated, taken by the running engine, then written; on refusal nothing changes and the user is told."""
        previous = dict(self.link.adapter.settings)
        try:
            checked = validate_settings(updated)
            if 'excluded_sites' in checked:
                updated['excluded_sites'] = checked['excluded_sites']
            self.link.adapter.apply_settings(updated)
        except ValueError as error:
            return self._refused(title, error, 'Ayar geçersiz.')
        if not save_settings(dict(self.settings, **updated)):
            self.link.adapter.apply_settings(previous)
            return self._refused(title, OSError('Ayarlar diske yazılamadı; klasör izinlerini ve boş alanı kontrol et.'), '')
        self.settings.update(updated)
        names = [q['name'] for q in self.settings['queues']]
        self.window.queue.set_queues(names)
        self.window.torrent.set_queues(names)
        self.window.add_dialog.set_queues(names)
        return True

    def move_selected(self, queue):
        """Move the explicit selection, or the open detail row when not selecting."""
        drawer = self.window.drawer
        page = self.window.torrent if self.window.stack.currentWidget() is self.window.torrent else self.window.queue
        ids = tuple(page.controls.selected) if page.controls.selecting else (drawer.item_id,) if drawer.isVisible() else ()
        if not ids:
            return self._refused('Kuyruğa taşı', ValueError('Önce bir indirmeye tıklayıp seç.'), '')
        replies = [self.link.owner(did).submit(c.SetQueue(did, queue)) for did in ids]
        if any(not reply.ok for reply in replies):
            self._refused('Kuyruğa taşı', ValueError('Bu indirme taşınamadı.'), '')

    def _refused(self, title, error, fallback):
        shell = getattr(self.window, 'shell', None)
        if shell:
            shell._say(title, str(error) or fallback)
        return False

    # ---- N10 queues ----
    def views(self):
        return [v for engine in self.link.adapters() for v in engine.snapshot()]

    def open_queues(self):
        counts = {}
        for v in self.views():
            if v.state != c.State.FINISHED:
                counts[v.queue] = counts.get(v.queue, 0) + 1
        d = self.window.queues_dialog = QueuesDialog(self.settings['queues'], counts)
        d.saved.connect(lambda queues, renames: self.save_queues(queues, renames) and d.committed())
        d.schedule.connect(lambda name: self.window.open_schedule(name, counts.get(name, 0)))
        d.open_over(self.window)

    def save_queues(self, queues, renames):
        """Downloads follow a renamed queue and leave a deleted one for Ana kuyruk. The engine refuses a list that
        drops a queue still holding downloads, so: old+new names together, move the downloads, then the final list."""
        names = {q['name'] for q in queues}
        target = lambda old: renames.get(old) or (old if old in names else 'Ana kuyruk')  # noqa: E731
        moving = [v for v in self.views() if target(v.queue) != v.queue]
        keep = [q for q in self.settings['queues'] if q['name'] not in names and any(v.queue == q['name'] for v in moving)]
        if keep and not self.commit(dict(self.settings, queues=queues + keep), 'Kuyruklar kaydedilmedi'):
            return False
        for v in moving:
            self.link.owner(v.download_id).submit(c.SetQueue(v.download_id, target(v.queue)))
        return self.commit(dict(self.settings, queues=queues), 'Kuyruklar kaydedilmedi')

    def apply(self, values):
        self.link.adapter.max_concurrent = values['par']
        self.link.connections = values['conn']
        self.window.top.limit.set(values['limit'])
        self.link.adapter.submit(c.SetSpeedLimit(None, round(values['limit'] * MB)))
        theme.USER_ANIMATIONS = values['anim']
        self.settings['clipboard_monitoring'] = values['clip']
        self.link.folder = self.settings['download_dir']
        self.window.add_dialog.set_folder(self.link.folder)
        self.window.add_dialog.set_default_quality(self.settings.get('default_video_quality', 'best'))
        self.window.add_dialog.srt_switch.setChecked(bool(self.settings.get('separate_subtitles', False)))
        self.window.scan.set_folder(self.link.folder)
        shell = getattr(self.window, 'shell', None)
        t_up = int(self.settings.get('torrent_upload_kbs') or 0)
        t_adapter = self.link.torrents.adapter
        if t_adapter is not None:
            t_adapter.submit(c.SetUploadLimit(None, t_up * 1024))
        if shell:
            shell.tray.set_limit(values['limit'])
            if hasattr(shell.tray, 'set_torrent_upload'):
                shell.tray.set_torrent_upload(t_up)
            if values['hud'] and shell.hud is None:
                shell.show_hud()
            elif not values['hud'] and shell.hud is not None:
                shell.hud.close()
                shell.hud = None
            elif shell.hud is not None:
                shell.place_hud()  # a new corner (the save cleared the dropped spot)
            if shell.hud is not None:
                shell.hud.set_scale(values['hud_size'])

    def tray_sleep(self, on):
        """Tray › Bitince uyut = Kuyruk bitince: Uyut (the N7 60 s card warns first)."""
        page = self.window.settings
        if on != (page.cur['end'] == 'sleep'):
            page.set('end', 'sleep' if on else 'none')
            page.save()

    def tray_limit(self, mb):
        """Tray › Hız sınırı is the same setting as E1's, so both stay in step and it is remembered."""
        self.window.settings.set('limit', mb)
        self.window.settings.save()

    # ---- E3 / E15 ----
    def _entered(self, key):
        if key == 'stats':
            self.show_stats(self.window.stats_range if hasattr(self.window, 'stats_range') else 'd30')
        elif key == 'history':
            self.show_history()

    def show_stats(self, rng):
        self.window.stats_range = rng
        self.window.stats.show_data(page_data.stats_board(self.stats_rows(), rng))

    def show_history(self):
        self.window.history.show_data(*page_data.history_board(self.rows()))

    def _row(self, did):
        return self.db.get_download(did)

    def reveal(self, did):
        row = self._row(did)
        if row and os.path.exists(row['filepath']):
            subprocess.Popen(['explorer', '/select,', os.path.normpath(row['filepath'])])
        elif row and os.path.isdir(os.path.dirname(row['filepath'])):
            os.startfile(os.path.dirname(row['filepath']))

    def find_file(self, did):
        row = self._row(did)
        if not row:
            return
        if row['filepath'] and os.path.exists(row['filepath']):
            return self.reveal(did)
        start = os.path.dirname(row['filepath']) if row['filepath'] else self.link.folder
        if not os.path.isdir(start):
            start = self.link.folder
        path, _ = QFileDialog.getOpenFileName(self.window, 'Taşınan dosyayı seç', start)
        if not path or not os.path.isfile(path):
            return
        norm = os.path.normpath(path)
        try:
            size = os.path.getsize(norm)
        except OSError:
            size = row['filesize'] or 0
        self.db.update_download_metadata(did, os.path.basename(norm), norm, size, row['category'])
        self.show_history()

    def redownload(self, did):
        row = self._row(did)
        if not row:
            return
        import json
        from video_downloader import is_video_site
        try:
            options = json.loads(row.get('options_json') or '{}')
        except (TypeError, ValueError):
            options = {}
        folder = os.path.dirname(row['filepath']) if row.get('filepath') else self.link.folder
        if not os.path.isdir(folder):
            folder = self.link.folder
        audio = options.get('audio') or {}
        stream = options.get('stream') or {}
        if audio:
            codec = (audio.get('codec') or 'mp3').upper()
            rate = audio.get('bitrate')
            quality = f'{codec} {rate}' if codec == 'MP3' and rate else codec
            choice = dict(url=row['url'], mode='audio', quality=quality, folder=folder)
        elif stream or options.get('height') or options.get('subtitles') or is_video_site(row['url']):
            height = options.get('height')
            choice = dict(url=row['url'], mode='video', quality=f'{height}p' if height else 'En iyi', folder=folder)
            if options.get('subtitles'):
                choice['subtitles'] = list(options['subtitles'])
            if stream:
                choice.update(stream_kind=stream.get('kind'), page_url=stream.get('page_url'))
            if options.get('subtitle_tracks'):
                choice['subtitle_tracks'] = list(options['subtitle_tracks'])
            if options.get('output_name'):
                choice['name'] = options['output_name']
        else:
            choice = dict(url=row['url'], mode='file', folder=folder, name=row.get('filename') or None)
        self.link.add(choice, start=True)

    def delete_later(self, did):
        timer = QTimer(self, singleShot=True, interval=UNDO_MS, timeout=lambda: self._forget(did))
        self.pending[did] = timer
        timer.start()

    def undo(self, did):
        timer = self.pending.pop(did, None)
        if timer:
            timer.stop()

    def _forget(self, did):
        self.pending.pop(did, None)
        self.link.owner(did).submit(c.Remove(did, delete_files=False))  # the record only; the file stays

    def keep(self, days):
        if not self.commit(dict(self.settings, history_keep_days=days), 'Geçmiş ayarı kaydedilmedi'):
            return
        self.prune()
        self.show_history()

    def prune(self):
        days = self.settings.get('history_keep_days', 0)
        if not days:
            return
        limit = time.time() - days * 86400
        for when, row in page_data.finished(self.rows()):
            if when.timestamp() < limit:
                self.link.owner(row['id']).submit(c.Remove(row['id'], delete_files=False))

    def clean_missing_history(self):
        """2.0.10 N: remove only history records whose files no longer exist on disk (never touches real files)."""
        ids = [it['id'] for it in self.window.history.items
               if it.get('gone') and it['id'] not in self.window.history.removed]
        if ids:
            self.window.history.remove_many(ids)

    def clear_all(self):
        for _, row in page_data.finished(self.rows()):
            self.link.owner(row['id']).submit(c.Remove(row['id'], delete_files=False))
        self.window.history.show_data([], [], dict(gb='0', files=0, moved=0, bars=[0] * 14))

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self.window, 'Geçmişi dışa aktar', 'sdm-gecmis.csv', 'CSV (*.csv)')
        if path:
            self.write_csv(path)

    def write_csv(self, path):
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:  # BOM: Excel opens Turkish text right
            out = csv.writer(f, delimiter=';')
            out.writerow(['Tarih', 'Ad', 'Site', 'Boyut (bayt)', 'Klasör'])
            for when, row in page_data.finished(self.rows()):
                out.writerow([when.strftime('%Y-%m-%d %H:%M'), row['filename'], page_data._site(row['url']),
                              row['filesize'], os.path.dirname(row['filepath'])])

    def export_stats_csv(self):
        path, _ = QFileDialog.getSaveFileName(self.window, 'İstatistikleri dışa aktar', 'sdm-istatistik.csv', 'CSV (*.csv)')
        if path:
            rng = getattr(self.window, 'stats_range', 'd30')
            self.write_stats_csv(path, rng)

    def write_stats_csv(self, path, rng='d30'):
        board = page_data.stats_board(self.stats_rows(), rng)
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            out = csv.writer(f, delimiter=';')
            out.writerow(['Bölüm', 'Ad', 'Değer', 'Birim'])
            for title, val, unit, *_ in board['kpis']:
                out.writerow(['Özet', title, val, unit])
            for name, count, _ in board['types']:
                out.writerow(['Tür', name, count, 'dosya'])
            for site, gb in board['sites']:
                out.writerow(['Site', site, gb, 'GB'])

    # ---- queue side panel ----
    def side(self):
        self.sync_capture()
        self.window.settings.set_extension_status(self.ext_status())
        due = page_data.once_due(self.settings, datetime.now())
        if due:
            self.commit(due, 'Zamanlama')  # a one-off schedule's day is over: it switches itself off
        d = page_data.queue_side(self.stats_rows())
        self.link.today = (d['today_gb'], d['yesterday_gb'] or None)
        speed = sum(i['speed'] for i in self.link.items)
        self.peak = max(self.peak, speed)
        q = self.window.queue
        q.show_stats(speed, self.peak, d['week'], self.window.settings.cur['limit'])
        q.show_breakdown(d['sites'], d['types'], d['success'], None, d['biggest_mib'])
        clients = self.bridge.client_snapshot() if self.bridge else {}
        connected = any(time.monotonic() - v['seen'] < 120 for v in clients.values())
        sleep_guard = bool(self.settings.get('prevent_sleep', True) and any(i['state'] == 'down' for i in self.link.items))
        q.show_footer(connected, self.link.connections, self.link.adapter.max_concurrent, self.link.folder,
                      self.version, sleep_guard=sleep_guard)
        t = self.window.torrent
        t.show_stats(sum(i['speed'] for i in self.link.items if i['torrent']), self.peak, d['week'], self.window.settings.cur['limit'])
        t.show_breakdown(d['sites'], d['types'], d['success'], None, d['biggest_mib'])
        t.show_footer(connected, self.link.connections, self.link.adapter.max_concurrent, self.link.folder, self.version,
                      sleep_guard=sleep_guard)
