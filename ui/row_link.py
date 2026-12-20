"""F1b · what a queue row can do beyond play/pause: its menu (restart, priority, hash), the detail drawer, the
completion window, drops, shortcuts and the "done" notification. Everything reads the engine adapters and the
downloads table; nothing here deletes a file."""
import hashlib
import os
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut

import antivirus
import engine_contract as c
from ui.done_window import DoneWindow
from ui.multi_dialog import MultiDialog
from ui.remove_dialog import RemoveDialog, to_recycle_bin
from ui.row_menu import HashCard
from utils import ensure_config_dir, is_valid_url

MIB = 1 << 20
MEDIA = {'.mp4', '.webm', '.mkv', '.mov', '.avi', '.mp3', '.m4a', '.opus', '.flac', '.wav', '.ogg'}
# 2.0.6 (kullanıcı seçimi A): programs, scripts, archives, disk images and Office/PDF documents are scanned as soon as
# they finish (setting auto_scan); video, music and pictures keep the manual "Virüs tara" button.
RISKY = {'.exe', '.msi', '.msix', '.bat', '.cmd', '.ps1', '.scr', '.com', '.vbs', '.js', '.jar', '.zip', '.rar', '.7z',
         '.tar', '.gz', '.iso', '.img', '.pdf', '.doc', '.docx', '.docm', '.xls', '.xlsx', '.xlsm', '.ppt', '.pptx',
         '.pptm', '.rtf', '.apk', '.dll', '.reg', '.lnk'}


def mbps(value):
    return f'{value:.1f}'.replace('.', ',')


def size_text(size):
    return f'{size / 1e9:.2f} GB'.replace('.', ',') if size >= 1e9 else f'{size / 1e6:.0f} MB'


def clock(seconds):
    seconds = int(seconds)
    return f'{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}' if seconds >= 3600 \
        else f'{seconds // 60}:{seconds % 60:02d}'


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def open_scan_report():
    """Kaspersky writes a report per scan (the newest is this one); Defender keeps its own history in Windows Security."""
    reports = sorted(ensure_config_dir().joinpath('scan-reports').glob('*.txt'), key=os.path.getmtime)
    try:
        antivirus.find_kaspersky()
        if reports:
            return os.startfile(reports[-1])
    except ValueError:
        pass
    os.startfile('windowsdefender://threat')


def dropped_links(mime):
    """Links in a drop: dropped text/URLs, or lines of a small .url / .txt file (as the Tk window did)."""
    values = [u.toLocalFile() or u.toString() for u in mime.urls()] + (mime.text().split() if mime.hasText() else [])
    links = []
    for value in values:
        if is_valid_url(value):
            links.append(value)
        elif Path(value).suffix.lower() in ('.url', '.txt') and Path(value).is_file() and Path(value).stat().st_size < MIB:
            for line in Path(value).read_text(encoding='utf-8-sig', errors='replace').splitlines():
                line = line.removeprefix('URL=').strip()
                if is_valid_url(line):
                    links.append(line)
    return list(dict.fromkeys(links))


class RowLink(QObject):
    digest = Signal(int, str)   # download id, SHA-256 or '' when the file cannot be read; from the hashing thread
    scanned = Signal(object, str, str)   # completion window, state, short text; from the scanning thread
    removal_notice = Signal(str, str)

    def __init__(self, window, link, settings, shell=None):
        super().__init__(window)
        self.window, self.link, self.settings, self.shell = window, link, settings, shell
        self.db = link.adapter.database
        self.done = None       # the completion window on screen
        self.hash_cards = {}   # download id -> (card, first digest)
        window.details_provider = self.details
        window.hash_handler = self.show_hash
        window.queue.row_action.connect(self.act)
        window.torrent.row_action.connect(self.act)
        window.queue.remove_selected.connect(self.ask_remove_many)
        window.torrent.remove_selected.connect(self.ask_remove_many)
        for page in (window.queue, window.torrent):
            page.clear_done.connect(lambda p=page: self.ask_remove_many(tuple(
                did for did, row in p.rows.items() if row.state == 'done')))
        link.confirm_remove = self.ask_remove
        window.top.multi.connect(lambda: self.open_multi())
        drawer = window.drawer
        drawer.toggle.connect(self._drawer_toggle)
        drawer.cancel.connect(lambda did: self.link.owner(did).submit(c.Cancel(did)))
        drawer.copy_link.connect(self._copy_link)
        drawer.open_folder.connect(lambda did: self.link.act(did, 'folder'))
        drawer.limit_changed.connect(self._drawer_limit)
        drawer.refresh_url.connect(self.refresh_url_dialog)
        self.digest.connect(self._digest)
        self.scanned.connect(lambda win, state, text: win.set_scan(state, text))
        self.removal_notice.connect(self._say)
        link.finished.connect(self.on_finished)
        from ui.blackbox_link import BlackBoxLink
        self.blackbox = BlackBoxLink(self)   # 2.0.5 Kara kutu
        window.setAcceptDrops(True)
        window.installEventFilter(self)
        for keys, call in (('Ctrl+N', lambda: self.new_download()), ('F5', link.refresh),
                           ('Del', lambda: self.remove_open())):
            QShortcut(QKeySequence(keys), window, activated=call)
        self.live = QTimer(self, interval=500, timeout=self._live)
        self.live.start()

    # ---- row menu ----
    def act(self, did, key):
        if key == 'copy_link':
            from PySide6.QtGui import QGuiApplication
            row = self.db.get_download(did)
            if row and is_valid_url(row['url']):
                if self.shell:
                    self.shell.clip_seen = row['url'].strip()
                QGuiApplication.clipboard().setText(row['url'])
                if self.link.notice:
                    self.link.notice('Bağlantı kopyalandı', 'Dosya adresi panoya alındı.')
        elif key == 'restart':
            self.restart(did)
        elif key == 'refresh_url':
            self.refresh_url_dialog(did)
        elif key in ('top', 'up', 'down'):
            self.save_order()

    def _drawer_limit(self, did, bps):
        self.window.queue.row_limits.setdefault(did, {'dl': 0, 'ul': 0})['dl'] = bps
        self.link.act(did, f'dl:{bps}')

    def refresh_url_dialog(self, did):
        """2.1.0 I: paste a fresh URL for an expired/failed download and resume from where it stopped."""
        from PySide6.QtWidgets import QInputDialog
        row = self.db.get_download(did)
        if not row:
            return
        new_url, ok = QInputDialog.getText(
            self.window, 'Bağlantıyı yenile',
            f"{row.get('filename', '')}\nYeni indirme adresini yapıştır (kaldığı yerden devam eder):",
            text='')
        new_url = (new_url or '').strip()
        if not ok or not new_url:
            return
        if not is_valid_url(new_url):
            return self._say('Geçersiz adres', 'Lütfen geçerli bir HTTP veya HTTPS adresi yapıştır.')
        engine = self.link.owner(did)
        reply = engine.submit(c.ChangeUrl(did, new_url))
        if not reply.ok:
            return self._say('Bağlantı yenilenemedi', 'Adres doğrulanamadı ya da indirme uygun durumda değil.')
        engine.submit(c.Start(did))
        self._say('Bağlantı yenilendi', 'İndirme kaldığı yerden devam ediyor.')

    def save_order(self):
        """The list order is the priority: stored in the table (the first row is the highest)."""
        layout = self.window.queue.rows_layout
        ids = [layout.itemAt(i).widget().id for i in range(layout.count())
               if getattr(layout.itemAt(i).widget(), 'id', None) is not None]
        for rank, did in enumerate(ids):
            self.db.set_priority(did, len(ids) - rank)

    def restart(self, did):
        """Sıfırdan indir: a new row from the same address and options; the old row stays as it was."""
        row = self.db.get_download(did)
        if not row:
            return
        engine = self.link.owner(did)
        engine.submit(c.Cancel(did))
        import json
        options = json.loads(row.get('options_json') or '{}')
        folder = str(Path(row['filepath']).parent)
        if engine is self.link.media:
            audio, stream = options.get('audio') or {}, options.get('stream') or {}
            command = c.AddMedia(url=row['url'], folder=folder, height=options.get('height'),
                                 audio_codec=audio.get('codec'), audio_bitrate=audio.get('bitrate') if audio else None,
                                 entries=tuple(audio.get('entries') or ()), numbered=bool(audio.get('numbered')),
                                 title=audio.get('title'), stream_kind=stream.get('kind'), page_url=stream.get('page_url'),
                                 file_name=options.get('output_name'),
                                 subtitles=tuple(options.get('subtitles') or ()),
                                 subtitle_tracks=tuple((t['url'], t['label']) for t in options.get('subtitle_tracks') or ()))
        else:
            from utils import get_unique_filepath  # the old file stays; the new run gets "name (1).ext"
            command = c.Add(url=row['url'], folder=folder, file_name=get_unique_filepath(folder, row['filename']).name)
        self.link.add_command(command, start=True)

    # ---- hash ----
    def show_hash(self, did):
        row = self.db.get_download(did)
        if not row or row['status'] != 'Tamamlandı' or not os.path.isfile(row['filepath']):
            return self._say('SHA-256', 'Önce indirme tamamlanmalı.')
        threading.Thread(target=self._hash_worker, args=(did, row['filepath']), daemon=True, name='SDM-Hash').start()

    def _hash_worker(self, did, path):
        try:
            self.digest.emit(did, sha256_of(path))
        except OSError:
            self.digest.emit(did, '')

    def _digest(self, did, value):
        known = self.hash_cards.get(did)
        if known:  # "Yeniden doğrula": the file must still hash to what it did the first time
            known[0].set_result(bool(value) and value == known[1])
            return
        if not value:
            return self._say('SHA-256', 'Dosya okunamadı.')
        card = HashCard((self.db.get_download(did) or {}).get('filename', ''), value)
        card.verify.connect(lambda: self.show_hash(did))
        card.destroyed.connect(lambda *_: self.hash_cards.pop(did, None))
        self.hash_cards[did] = (card, value)
        self.window.hash_card = card
        card.open_over(self.window)

    # ---- drawer ----
    def details(self, did):
        it = next((i for i in self.link.items if i['id'] == did), None)
        if it is None:
            return None
        view = next((v for e in self.link.adapters() for v in e.snapshot() if v.download_id == did), None)
        event = self.link.progress.get(did)
        segs = [min(1.0, max(0.0, (s.pos - s.start) / (s.end - s.start))) for s in (event.segments if event else ())
                if s.end and s.end > s.start]
        info = [('Kaynak', it['site'], False), ('Klasör', view.folder if view else '', True),
                ('Kuyruk', view.queue if view else '', False)]
        if event:
            info.append(('Bağlantı', f'{event.connections_open} açık / hedef {event.connections_target}', False))
        if did in self.link.resumable:
            info.append(('Sürdürme', 'destekleniyor' if self.link.resumable[did] else 'yok', False))
        frags = self.link.media.fragments().get(did) if self.link.media and hasattr(self.link.media, 'fragments') else None
        lim_bps = self.window.queue.row_limits.get(did, {}).get('dl', 0)
        return dict(it, fmt=it['fmt'], segs=segs or None, hist=self.link.hist.get(did, []), info=info,
                    log=self.link.log.get(did, []), fragments=frags, limit_bps=lim_bps)

    def _live(self):
        drawer = self.window.drawer
        if drawer.isVisible():
            it = self.details(drawer.item_id)
            if it:
                drawer.show_item(it)

    def _drawer_toggle(self, did):
        it = next((i for i in self.link.items if i['id'] == did), None)
        if it is None:
            return
        if it['state'] == 'done':
            return self.link.act(did, 'folder')
        self.link.act(did, 'play' if it['state'] in ('paused', 'err') else 'pause')

    def _copy_link(self, did):
        row = self.db.get_download(did)
        if row:
            QGuiApplication.clipboard().setText(row['url'])

    # ---- completion ----
    def on_finished(self, event):
        from sounds import play_completion
        play_completion(self.settings)
        if self.blackbox.finished(event):
            return   # 2.0.5: locked until scanned; the Kara kutu window replaces the completion window
        did = event.env.download_id
        row = self.db.get_download(did) or {}
        name = row.get('filename') or Path(event.path).name
        from archive_tools import extraction_outcome
        arc = extraction_outcome(event.path) or {}
        if arc.get('status') == 'encrypted':
            self._say('Arşiv şifreli', arc.get('message') or 'Arşiv şifreli, otomatik açılmadı.')
        if self.settings.get('notifications_enabled', True) and self.shell:
            self.shell.tray.show_completion(name, event.path)
        if not self.settings.get('completion_popup', True):
            return
        hist = self.link.hist.get(did, [])
        speed = event.size / 1e6 / event.seconds if event.seconds else 0
        info = dict(name=name, folder=str(Path(event.path).parent), ext=Path(name).suffix.lstrip('.').upper() or 'FILE',
                    at=time.strftime('%H:%M'), size=size_text(event.size), time=clock(event.seconds),
                    speed=f'{mbps(speed)} MB/sn', peak=mbps(max(hist, default=speed)), history=hist[-40:],
                    media=Path(name).suffix.lower() in MEDIA,
                    extracted_dir=arc.get('path') if arc.get('status') == 'ok' else '',
                    archive_note=arc.get('message') if arc.get('status') == 'encrypted' else '')
        if self.done is not None:
            self.done.close_window()
        win = self.done = DoneWindow(info)
        win.scan_requested.connect(lambda: threading.Thread(target=self._scan_worker, args=(win, event.path),
                                                            daemon=True, name='SDM-Scan').start())
        win.report.connect(open_scan_report)
        win.open_file.connect(lambda: os.startfile(event.path))
        win.reveal.connect(lambda: subprocess.Popen(['explorer', '/select,', os.path.normpath(event.path)]))
        if info['extracted_dir']:
            win.open_extracted.connect(lambda p=info['extracted_dir']: os.startfile(p))
        win.hide_next_changed.connect(self._popup_pref)
        win.closed.connect(lambda: setattr(self, 'done', None))
        win.moved.connect(self._done_moved)
        win.adjustSize()
        # 2.0.4 (taslak C): centred and prominent; a dragged window opens where it was left.
        spot = self.settings.get('done_position') or []
        if len(spot) == 2 and QGuiApplication.screenAt(QPoint(*spot)) is not None:
            win.move(*spot)
        else:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            win.move(screen.center().x() - win.width() // 2, screen.center().y() - win.height() // 2)
        auto = bool(self.settings.get('done_auto_close', True))  # 2.0.6: closes after 2 min unless turned off
        win.present(countdown=auto, auto_close=auto)
        if self.settings.get('auto_scan', True) and Path(name).suffix.lower() in RISKY:
            win.start_scan()

    def _done_moved(self, x, y):
        from utils import save_settings
        updated = dict(self.settings, done_position=[x, y])
        if save_settings(updated):
            self.settings.update(updated)

    def _scan_worker(self, win, path):
        self.scanned.emit(win, *antivirus.scan(path))

    def _popup_pref(self, hidden):
        from utils import save_settings
        self.settings['completion_popup'] = not hidden
        save_settings(self.settings)
        self.window.settings.set_saved_value('donewin', not hidden)

    # ---- N11 remove ----
    def ask_remove(self, did):
        row = self.db.get_download(did) or {}
        finished = row.get('status') == 'Tamamlandı'
        self.remove_dialog = d = RemoveDialog(row.get('filename', ''), size_text(row.get('filesize') or 0), finished)
        d.confirmed.connect(lambda with_file: self._remove(did, with_file, finished, row.get('filepath', ''), d.permanent))
        d.open_over(self.window)

    def ask_remove_many(self, ids):
        rows = [self.db.get_download(did) for did in dict.fromkeys(ids)]
        rows = [row for row in rows if row]
        if not rows:
            return
        total = sum(row.get('filesize') or 0 for row in rows)
        names = tuple(row.get('filename', '') for row in rows)
        self.remove_dialog = d = RemoveDialog(f'{len(rows)} öğe seçildi', size_text(total),
            all(row.get('status') == 'Tamamlandı' for row in rows), names=names,
            some_finished=any(row.get('status') == 'Tamamlandı' for row in rows))
        def confirmed(with_file):
            for row in rows:
                self._remove(row['id'], with_file, row.get('status') == 'Tamamlandı',
                             row.get('filepath', ''), d.permanent)
        d.confirmed.connect(confirmed)
        d.open_over(self.window)

    def _remove(self, did, with_file, finished, path, permanent=False):
        """A finished file goes to the Recycle Bin first; if that fails nothing is removed and the user is told."""
        engine = self.link.owner(did)
        if with_file and finished and not permanent:
            threading.Thread(target=self._recycle_remove, args=(engine, did), daemon=True, name='SDM-Recycle').start()
            return
        engine.submit(c.Remove(did, delete_files=with_file))

    def _recycle_remove(self, engine, did):
        try:
            from file_removal import validate_file_parents
            from owned_folders import cleanup_files
            from ui.remove_dialog import to_recycle_bin_many
            paths = engine.removal_paths(did)
            validate_file_parents(paths)
            if any(p.is_dir() for p in paths):
                raise OSError('Cannot recycle a base directory')
            paths = [p for p in paths if p.exists()]
            ok = to_recycle_bin(str(paths[0])) if len(paths) == 1 else to_recycle_bin_many(paths)
            if not ok:
                raise OSError('Recycle operation failed')
            cleanup_files(paths)
            engine.submit(c.Remove(did, delete_files=False))
        except (OSError, RuntimeError, ValueError):
            self.removal_notice.emit('Kaldırılamadı', 'Dosyalar çöp kutusuna taşınamadı; açık veya kullanımda olabilir.')

    # ---- shortcuts and drops ----
    def new_download(self):
        self.window.show_add_dialog()

    def remove_open(self):
        """Del removes the explicit selection, or the row whose drawer is open."""
        page = self.window.torrent if self.window.stack.currentWidget() is self.window.torrent else self.window.queue
        if page.controls.selecting and page.controls.selected:
            return self.ask_remove_many(tuple(page.controls.selected))
        drawer = self.window.drawer
        if drawer.isVisible() and not self.window.add_dialog.isVisible():
            did = drawer.item_id
            drawer.close_drawer()
            self.link.act(did, 'remove')

    def eventFilter(self, obj, e):
        if obj is self.window and e.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if e.mimeData().hasUrls() or e.mimeData().hasText():
                e.acceptProposedAction()
                return True
        elif obj is self.window and e.type() == QEvent.Type.Drop:
            self.dropped(dropped_links(e.mimeData()))
            e.acceptProposedAction()
            return True
        return super().eventFilter(obj, e)

    def dropped(self, links):
        if not links:
            return self._say('Sürükle-bırak', 'Bir indirme bağlantısı veya bağlantılar içeren .url / .txt dosyası bırakın.')
        if len(links) == 1:
            return self.window.add_dialog.open_with(self.window, links[0])
        self.open_multi('\n'.join(links))  # several links: the N9 window shows them first

    def open_multi(self, text=''):
        d = self.multi = MultiDialog(
            [q['name'] for q in self.settings.get('queues') or [{'name': 'Ana kuyruk'}]], text, folder=self.link.folder)
        d.added.connect(self._add_many)
        d.open_over(self.window)

    def _add_many(self, urls, queue, start):
        """Apply chosen shared quality and folder from MultiDialog; each link is its own download."""
        q = getattr(getattr(self, 'multi', None), 'quality', 'En iyi') or 'En iyi'
        folder = getattr(getattr(self, 'multi', None), 'folder', '') or self.link.folder
        mode = 'audio' if q.startswith('MP3') else 'video'
        failed = sum(not self.link.add(dict(url=u, mode=mode, quality=q, queue=queue, folder=folder), start=start).ok
                     for u in urls)
        added = len(urls) - failed
        self._say('Bağlantılar eklendi', f'{added} bağlantı {"başladı" if start else "kuyrukta"}'
                  + (f' · {failed} eklenemedi' if failed else '') + '.')

    def _say(self, title, text):
        if self.shell:
            self.shell.tray.showMessage(title, text, self.shell.tray.icon(), 3000)
