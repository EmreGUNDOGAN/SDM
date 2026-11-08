"""F1b · E1 Ayarlar, E3 İstatistik, E15 Geçmiş and the queue page's side panel on real data. Reads the downloads
table (ui/page_data.py turns rows into page values); writes settings with utils.save_settings and removes history
rows through the engine that owns them. Files on disk are never deleted from here."""
import csv
import os
import subprocess
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QFileDialog

import engine_contract as c
from ui import page_data, theme
from utils import save_settings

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
        page = window.settings
        page.load(page_data.settings_values(settings))
        page.saved.connect(self.save_settings)
        self.apply(page.cur)
        window.stats.range_changed.disconnect()  # the board sample
        window.stats.range_changed.connect(self.show_stats)
        window.rail.changed.connect(self._entered)
        h = window.history
        h.reveal.connect(self.reveal)
        h.find_file.connect(self.reveal)
        h.redownload.connect(self.redownload)
        h.deleted.connect(self.delete_later)
        h.restored.connect(self.undo)
        h.keep_changed.connect(self.keep)
        h.export_csv.connect(self.export_csv)
        h.clear_all.connect(self.clear_all)
        shell = getattr(window, 'shell', None)
        if shell:
            shell.tray.limit_changed.connect(self.tray_limit)
        self.prune()
        self.show_history()
        self.show_stats('d30')
        self.timer = QTimer(self, interval=SIDE_MS, timeout=self.side)
        self.timer.start()
        self.side()

    def rows(self):
        return self.db.get_all_downloads()

    # ---- E1 ----
    def save_settings(self, values):
        self.settings.update(page_data.settings_saved(values, self.settings))
        save_settings(self.settings)
        self.apply(values)

    def apply(self, values):
        self.link.adapter.max_concurrent = values['par']
        self.link.connections = values['conn']
        self.link.adapter.submit(c.SetSpeedLimit(None, values['limit'] * MB))
        theme.USER_ANIMATIONS = values['anim']
        self.settings['clipboard_monitoring'] = values['clip']
        shell = getattr(self.window, 'shell', None)
        if shell:
            shell.tray.set_limit(values['limit'])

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
        self.window.stats.show_data(page_data.stats_board(self.rows(), rng))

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

    def redownload(self, did):
        row = self._row(did)
        if row:
            self.link.add(dict(url=row['url'], mode='video', quality='En iyi'), start=True)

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
        self.settings['history_keep_days'] = days
        save_settings(self.settings)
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

    # ---- queue side panel ----
    def side(self):
        d = page_data.queue_side(self.rows())
        self.link.today = (d['today_gb'], d['yesterday_gb'] or None)
        speed = sum(i['speed'] for i in self.link.items)
        self.peak = max(self.peak, speed)
        q = self.window.queue
        q.show_stats(speed, self.peak, d['week'], self.window.settings.cur['limit'])
        q.show_breakdown(d['sites'], d['types'], d['success'], None, d['biggest_mib'])
        clients = self.bridge.client_snapshot() if self.bridge else {}
        connected = any(time.monotonic() - v['seen'] < 120 for v in clients.values())
        q.show_footer(connected, self.link.connections, self.link.adapter.max_concurrent, self.link.folder,
                      self.version)
