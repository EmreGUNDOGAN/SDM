"""2.0.5 Kara kutu: ties `blackbox` (records, locks) to the engine and the Kara kutu window.

- a download added with "Kara kutuya indir" is recorded; when it finishes the file gets locks 2 and 3, the
  6 h deadline starts, the window opens centred and the local antivirus scans at once;
- clean: locks off, real name back (engine + database follow), the record goes;
- threat / user abort / deadline passed: the file is deleted for good and the queue row removed;
- unsure: the file stays locked and the deadline keeps running;
- SDM restarted: finished records are scanned again; expired ones are deleted (checked every 60 s too).
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

import antivirus
import blackbox as bb
import engine_contract as c
from ui.blackbox_window import BlackBoxWindow


class BlackBoxLink(QObject):
    scanned = Signal(int, int, str, str)   # download id, scan number, state, short text (from the scan thread)

    def __init__(self, rows):
        super().__init__(rows)
        self.rows, self.link, self.window = rows, rows.link, rows.window
        self.windows = {}    # download id -> BlackBoxWindow
        self.scans = self.link.locked_scans   # download id -> scan number still running (newer scan / abort wins)
        self.counter = 0
        try:
            self.link.locked = bb.load()
            self.broken = False
        except OSError:
            self.link.locked, self.broken = {}, True   # never release or delete on an unreadable record file
        self.link.on_blackbox = self.added
        self.window.locked_open = self.open_locked
        self.scanned.connect(self._scanned)
        self.clock = QTimer(self, interval=60_000, timeout=self.sweep)
        self.clock.start()
        QTimer.singleShot(0, self.resume)

    # ---- records ----
    def _write(self, call, *args, **values):
        if self.broken:
            return
        call(*args, **values)
        self.link.locked = bb.load()

    def added(self, did):
        self._write(bb.add, did)

    def resume(self):
        self.sweep()
        for did, record in list(self.link.locked.items()):
            if record.get('deadline') and Path(record['path']).is_file():
                self.show(did, scan=True)

    def sweep(self, now=None):
        """Delete what was not scanned clean in time (an ongoing scan finishes first)."""
        if self.broken:
            return
        for did in bb.expired(now):
            if did not in self.scans:
                self._destroy(did, 'Kara kutu: taranmadığı için silindi')

    # ---- finishing ----
    def finished(self, event):
        """RowLink.on_finished asks first; True means the Kara kutu window took over."""
        did = event.env.download_id
        if did not in self.link.locked:
            return False
        path = Path(event.path)
        try:
            bb.lock(path)
        except OSError:
            pass   # lock 1 (.karakutu) still holds; the scan and the deadline go on
        self._write(bb.update, did, path=str(path), deadline=bb.deadline_from(), state='locked')
        self.show(did, scan=True)
        return True

    def show(self, did, scan=False):
        record = self.link.locked.get(did)
        if record is None:
            return
        win = self.windows.get(did)
        if win is None:
            win = self.windows[did] = BlackBoxWindow(bb.real_name(Path(record['path']).name), str(Path(record['path']).parent))
            win.abort.connect(lambda: self._abort(did))
            win.rescan.connect(lambda: self.scan(did))
            win.delete_now.connect(lambda: self._destroy(did, None))
            win.closed.connect(lambda: self.windows.pop(did, None))
            screen = QGuiApplication.primaryScreen().availableGeometry()
            win.present(screen.center())
        else:
            win.show()
            win.raise_()
        win.set_left(bb.left_seconds(record))
        if scan:
            self.scan(did)

    def open_locked(self, did):
        """A locked row was opened: the Kara kutu window instead of the details (the file stays shut)."""
        record = self.link.locked.get(did)
        if record is None or not record.get('deadline'):
            return False
        self.show(did, scan=did not in self.scans)
        return True

    # ---- scanning ----
    def scan(self, did):
        record = self.link.locked.get(did)
        win = self.windows.get(did)
        if record is None or win is None:
            return
        self.counter += 1   # unique per scan: a stale answer never matches
        number = self.scans[did] = self.counter
        win.set_state('scanning')
        threading.Thread(target=lambda: self.scanned.emit(did, number, *antivirus.scan(record['path'])),
                         daemon=True, name='SDM-BlackBoxScan').start()

    def _scanned(self, did, number, state, text):
        if self.scans.get(did) != number:
            return   # aborted or superseded meanwhile
        del self.scans[did]
        win = self.windows.get(did)
        record = self.link.locked.get(did)
        if record is None:
            return
        if state == 'clean' and not self.broken:
            try:
                target = bb.release(record['path'])
                self.link.owner(did).rename_finished(did, target)
            except (OSError, ValueError):
                return win and win.set_state('unsure', 'Dosyanın kilidi kaldırılamadı; dosya kilitli kalıyor.')
            self._write(bb.forget, did)
            self.link.refresh()
            if win:
                win.set_path(target)
                win.open_file.connect(lambda: os.startfile(target))
                win.reveal.connect(lambda: subprocess.Popen(['explorer', '/select,', os.path.normpath(target)]))
                win.set_state('clean')
        elif state == 'threat':
            self._destroy(did, None)
            if win:
                win.set_state('threat')
        elif win:
            win.set_state('unsure', text if state == 'unsure' else None)

    # ---- deleting ----
    def _abort(self, did):
        self.scans.pop(did, None)   # the running scan's answer is ignored
        win = self.windows.get(did)
        if self._destroy(did, None) and win:
            win.set_state('gone')
        elif win:   # the scanner still holds the file: the deadline sweep removes it soon after
            self._write(bb.update, did, deadline=datetime.now(timezone.utc).isoformat())
            win.set_state('gone', 'Dosya şu an kullanımda; birkaç dakika içinde kalıcı silinecek.')

    def _destroy(self, did, notice):
        record = self.link.locked.get(did)
        if record is None or self.broken:
            return False
        try:
            bb.destroy(record['path'])   # deny-execute does not stop a delete; a quarantined file is already gone
        except OSError:
            return False
        self._write(bb.forget, did)
        self.link.owner(did).submit(c.Remove(did, delete_files=False))
        self.link.refresh()
        if notice and self.link.notice:
            self.link.notice(notice, bb.real_name(Path(record['path']).name))
        win = self.windows.get(did)
        if win and notice:
            win.set_state('gone')
        return True
