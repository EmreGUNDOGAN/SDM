"""F1b · the Qt window on the real engine. Sends engine_contract commands to engine_adapter and turns its
replies/events into the queue page's item dicts (sizes in MiB, speed in MB/s). The window never sees DownloadTask."""
import os
import shutil

from PySide6.QtCore import QObject, QTimer

import engine_contract as c

MIB = 1 << 20
STATE = {c.State.QUEUED: 'wait', c.State.PROBING: 'down', c.State.DOWNLOADING: 'down', c.State.VERIFYING: 'down',
         c.State.PAUSED: 'paused', c.State.FINISHED: 'done', c.State.FAILED: 'err', c.State.CANCELLED: 'paused'}
KIND = {'.mp4': 'video', '.webm': 'video', '.mkv': 'video', '.mov': 'video', '.mp3': 'music', '.m4a': 'music',
        '.flac': 'music', '.opus': 'music'}


def item(view, speed_bps=0.0):
    ext = os.path.splitext(view.file_name)[1].lower()
    return dict(id=view.download_id, kind=KIND.get(ext, 'file'), name=view.file_name, site=view.url_host or '',
                fmt=ext[1:].upper(), size=(view.size or 0) / MIB, done=view.done_bytes / MIB,
                speed=speed_bps / 1e6 if STATE[view.state] == 'down' else 0, state=STATE[view.state])


class EngineLink(QObject):
    def __init__(self, window, adapter, folder, interval_ms=200):
        super().__init__(window)
        self.window, self.adapter, self.folder = window, adapter, folder
        self.speeds = {}    # download id -> last Progress speed (bytes/s)
        self.history = []   # total MB/s per tick, for the queue page sparkline
        window.add_dialog.started.connect(lambda choice: self.add(choice, start=True))
        window.add_dialog.queued.connect(lambda choice: self.add(choice, start=False))
        window.queue.row_action.connect(self.act)
        self.timer = QTimer(self, interval=interval_ms, timeout=self.poll)
        self.timer.start()
        self.refresh()

    def add(self, choice, start):
        reply = self.adapter.submit(c.Add(url=choice['url'].strip(), folder=self.folder))
        if reply.ok and start:
            self.adapter.submit(c.Start(reply.download_id))
        return reply

    def act(self, download_id, key):
        if key == 'pause':
            self.adapter.submit(c.Pause(download_id))
        elif key in ('play', 'retry', 'restart'):
            self.adapter.submit(c.Start(download_id))
        elif key == 'remove':
            self.adapter.submit(c.Remove(download_id))
        elif key == 'folder':
            view = next((v for v in self.adapter.snapshot() if v.download_id == download_id), None)
            if view and os.path.isdir(view.folder):
                os.startfile(view.folder)

    def poll(self):
        for event in self.adapter.drain():
            if isinstance(event, c.Progress):
                self.speeds[event.env.download_id] = event.speed_bps
            elif isinstance(event, (c.StateChanged, c.Finished, c.Failed)):
                self.speeds.pop(event.env.download_id, None)
            elif isinstance(event, c.Removed):
                self.speeds.pop(event.download_id, None)
                row = self.window.queue.rows.pop(event.download_id, None)
                if row:
                    row.deleteLater()
        self.refresh()

    def refresh(self):
        items = [item(v, self.speeds.get(v.download_id, 0.0)) for v in self.adapter.snapshot()]
        self.history = (self.history + [sum(i['speed'] for i in items)])[-20:]
        free = shutil.disk_usage(self.folder).free / 1e9 if os.path.isdir(self.folder) else 0
        self.window.queue.show_items(items, self.history, 0.0, free)
