"""F1b · the Qt window on the real engine. Sends engine_contract commands to engine_adapter and turns its
replies/events into the queue page's item dicts (sizes in MiB, speed in MB/s). The window never sees DownloadTask."""
import os
import shutil
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

import engine_contract as c
from engine_adapter import MESSAGES
from utils import get_category_by_extension
from video_downloader import is_video_site

CAT = {'Video': 'Video', 'Müzik': 'Müzik', 'Belgeler': 'Belge', 'Arşivler': 'Arşiv', 'Programlar': 'Program'}  # N8

MIB = 1 << 20
STATE_WORDS = {c.State.QUEUED: 'sıraya alındı', c.State.PROBING: 'bağlantı kuruluyor',
               c.State.DOWNLOADING: 'indirme başladı', c.State.PAUSED: 'duraklatıldı',
               c.State.VERIFYING: 'bütünlük kontrolü', c.State.CANCELLED: 'iptal edildi'}
CHIPS = {c.ErrorCode.SOURCE_CHANGED: 'Kaynak değişti', c.ErrorCode.RESUME_STATE_INVALID: 'Devam kaydı bozuk',
         c.ErrorCode.TRANSIENT_NETWORK: 'Bağlantı koptu', c.ErrorCode.PROTOCOL_ERROR: 'Sunucu hatası',
         c.ErrorCode.AUTH_REQUIRED: 'Oturum gerekli', c.ErrorCode.LINK_EXPIRED: 'Bağlantı eskidi',
         c.ErrorCode.WEB_PAGE: 'Sayfa indi', c.ErrorCode.NOT_FOUND: 'Dosya yok',
         c.ErrorCode.CHECKSUM_MISMATCH: 'Hash tutmadı', c.ErrorCode.BLOCKED_ADDRESS: 'Engellendi',
         c.ErrorCode.DRM_PROTECTED: 'Korumalı', c.ErrorCode.DISK_FULL: 'Disk dolu', c.ErrorCode.DISK_ERROR: 'Disk hatası',
         c.ErrorCode.INTERNAL_ERROR: 'Program hatası'}  # row chip; the tooltip carries Failed.message (MESSAGES)
STATE = {c.State.QUEUED: 'wait', c.State.PROBING: 'down', c.State.DOWNLOADING: 'down', c.State.VERIFYING: 'down',
         c.State.PAUSED: 'paused', c.State.FINISHED: 'done', c.State.FAILED: 'err', c.State.CANCELLED: 'paused'}
KIND = {'.mp4': 'video', '.webm': 'video', '.mkv': 'video', '.mov': 'video', '.mp3': 'music', '.m4a': 'music',
        '.flac': 'music', '.opus': 'music'}


def seconds(text):
    """'1:45' / '1:02:03' / '95' -> seconds; ValueError on anything else."""
    parts = [float(p) for p in (text or '').strip().split(':')]
    if not 1 <= len(parts) <= 3 or any(p < 0 for p in parts):
        raise ValueError(text)
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


def media_command(choice, folder):
    """The add dialog's video/music choice as AddMedia: 'MP3 320' / 'M4A' / 'OPUS' / '1080p'."""
    label = choice['quality']
    if choice['mode'] == 'audio':
        kind, _, rate = label.partition(' ')
        if kind not in ('MP3', 'M4A', 'OPUS') or bool(rate) != (kind == 'MP3'):
            raise ValueError(label)
        quality = dict(audio_codec=kind.lower(), audio_bitrate=int(rate) if rate else None)
    else:
        quality = dict(height=int(label[:-1]) if label.endswith('p') else None)  # 'En iyi': the site picks
    if choice.get('cut'):
        quality.update(start_s=seconds(choice['start']), end_s=seconds(choice['end']))
    if choice.get('stream_kind'):
        quality.update(stream_kind=choice['stream_kind'], page_url=choice['page_url'])
        if choice.get('subtitle_tracks'):
            quality.update(subtitle_tracks=tuple((t.get('url'), t.get('label', '')) for t in choice['subtitle_tracks']))
    if choice['mode'] != 'audio' and choice.get('subtitles'):
        quality.update(subtitles=tuple(choice['subtitles']))
        if choice.get('separate_subtitles'):
            quality.update(separate_subtitles=True)
    return c.AddMedia(url=choice['url'].strip(), folder=folder, queue=choice.get('queue') or 'Ana kuyruk', file_name=choice.get('name') or None, **quality)


def item(view, speed_bps=0.0, media=False):
    ext = os.path.splitext(view.file_name)[1].lower()
    kind = KIND.get(ext, 'video' if media else 'file')  # a yt-dlp row is video unless its file is audio
    error = dict(chip=CHIPS.get(view.error, 'Hata'), msg=MESSAGES.get(view.error, '')) if view.error else {}
    return dict(**error, id=view.download_id, kind=kind, name=view.file_name, site=view.url_host or '',
                queue=view.queue, cat=CAT.get(get_category_by_extension(view.file_name), 'Diğer'),
                fmt=ext[1:].upper(), size=(view.size or 0) / MIB, done=view.done_bytes / MIB,
                speed=speed_bps / 1e6 if STATE[view.state] == 'down' else 0, state=STATE[view.state],
                torrent=view.torrent, up=view.upload_bps, peers=view.peers, peers_known=view.peers_known,
                stopped=view.state == c.State.CANCELLED)


def with_cover(result):
    """Add the video's thumbnail as JPEG bytes (music.fetch_cover: square crop, at most 1000 px); none on failure."""
    if result and result.get('kind') == 'video' and result.get('thumbnail'):
        from music import fetch_cover
        try:
            result['cover'] = fetch_cover(result)
        except Exception:
            pass
    return result


class EngineLink(QObject):
    found = Signal(str, object)  # link, inspect_url() result or None; emitted on the probe thread, run on the UI
    disk_ready = Signal(str, object)
    finished = Signal(object)    # a c.Finished event: the shell shows the completion window and a notification

    def __init__(self, window, adapter, folder, interval_ms=200, media=None):
        super().__init__(window)
        self.window, self.adapter, self.folder, self.media = window, adapter, folder, media
        self.disk_cache = None
        self.disk_folder = None
        self.disk_checked = 0
        self.disk_running = False
        self.disk_ready.connect(self._disk_received)
        if media is not None:
            media.engine = adapter
        self.speeds = {}    # download id -> last Progress speed (bytes/s)
        self.items = []     # the queue page's rows as last shown (tray state reads them)
        self.progress = {}  # download id -> last c.Progress (the drawer's connection bars)
        self.hist = {}      # download id -> MB/s samples, one per Progress (drawer + completion sparkline)
        self.log = {}       # download id -> [(HH:MM:SS, text, strong)] from the run's events
        self.resumable = {}  # download id -> Probed.resumable
        self.today = (0.0, None)  # (today GB, yesterday GB) for the queue KPIs; the shell fills it from the DB
        self.connections = 16     # E1 Bağlantı sayısı for new direct downloads
        self.history = []
        self.sample_time = None
        self.torrent_history = []
        self.confirm_remove = None  # F1b N11: callable(id) asks before 'remove'; None removes the record at once
        self.notice = None          # N6: callable(title, text) for short notices (the shell's tray message)
        self.locked = {}            # 2.0.5 Kara kutu: download id -> record (blackbox.json), kept by BlackBoxLink
        self.on_blackbox = None     # 2.0.5: callable(id) for a download added with "Kara kutuya indir"
        self.locked_scans = {}      # 2.0.5: download id -> running Kara kutu scan
        window.add_dialog.started.connect(lambda choice: self.add(choice, start=True))
        window.add_dialog.queued.connect(lambda choice: self.add(choice, start=False))
        window.queue.row_action.connect(self.act)
        window.torrent.row_action.connect(self.act)
        window.queue.retry_failed.connect(lambda: self.retry_failed(torrent=False))
        window.torrent.retry_failed.connect(lambda: self.retry_failed(torrent=True))
        from ui.curl_link import CurlLink
        self.curl = CurlLink(window.add_dialog)
        window.add_dialog.link_changed.connect(self.probe)
        window.add_dialog.set_folder(folder)
        self.found.connect(self._found)
        from ui.torrent_link import TorrentLink
        self.torrents = TorrentLink(self)
        self.timer = QTimer(self, interval=interval_ms, timeout=self.poll)
        self.timer.start()
        self.refresh()

    def adapters(self):
        return [self.adapter] + ([self.media] if self.media else []) + ([self.torrents.adapter] if self.torrents.adapter else [])

    def owner(self, download_id):
        return next((owner for owner in self.adapters() if any(v.download_id==download_id for v in owner.snapshot())),self.adapter)

    def add(self, choice, start):
        if 'videos' in choice:
            return self._add_playlist(choice, start)
        url, folder = choice['url'].strip(), choice.get('folder') or self.folder
        media = choice.get('mode') != 'file' and (is_video_site(url) or choice.get('stream_kind'))
        engine = self.media if self.media and media else self.adapter
        try:
            if self.curl.request is not None:
                reply = self.add_command(self.curl.command(choice, folder, self.connections), start)
                if reply.ok:self.curl.transferred()
                return reply
            blackbox = bool(choice.get('blackbox')) and engine is self.adapter
            name = choice.get('name') or None
            if blackbox:   # 2.0.5: written as <name>.karakutu from the start; the folder follows the real name
                import blackbox as bb
                from utils import download_folder_for, extract_filename_from_url
                name = name or extract_filename_from_url(url)
                if folder == self.folder:
                    folder = str(download_folder_for(name, dict(self.adapter.settings, download_dir=self.folder)))
                name = bb.locked_name(name)
            command = media_command(choice, folder) if engine is self.media else c.Add(
                url=url, folder=folder, file_name=name, headers_ref=choice.get('headers_ref'),
                connections=self.connections, queue=choice.get('queue') or 'Ana kuyruk')
        except ValueError:
            return c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)
        reply = self.add_command(command, start)
        if blackbox and reply.ok and self.on_blackbox:
            self.on_blackbox(reply.download_id)
        return reply

    def _add_playlist(self, choice, start):
        videos = choice['videos']
        if not self.media or not 0 < len(videos) <= 100:
            return c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)
        folder = choice.get('folder') or self.folder
        accepted = 0
        reply = c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)
        previous = set()
        if self.adapter.settings.get('duplicate_warning', True):
            previous = {row['url'] for row in self.adapter.database.get_all_downloads()}
        duplicates = 0
        from dataclasses import replace
        for url, title in videos:
            if not is_video_site(url) or not url.startswith(('https://', 'http://')):
                continue
            command = replace(media_command(dict(choice, url=url), folder), title=title)
            reply = self.add_command(command, start, batch=True)
            if reply.ok:
                accepted += 1
                duplicates += int(url in previous)
                previous.add(url)
        if self.notice:
            self.notice('Oynatma listesi', f'{accepted} video eklendi · {len(videos)-accepted} eklenemedi · {duplicates} tekrar')
        return reply if accepted == len(videos) else c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)

    def add_command(self, command, start, *, batch=False):
        if isinstance(command, c.Add):
            from ui.destination_link import resolve
            command = resolve(self, command)
            if command is None:return c.Reply(False, error_code=c.ErrorCode.BUSY)
        engine = self.media if isinstance(command, c.AddMedia) else self.adapter
        if isinstance(command, c.AddMedia) and command.folder == self.folder:
            from dataclasses import replace
            from utils import download_folder_for
            filename = 'audio.' + command.audio_codec if command.audio_codec else 'video.mp4'
            settings = dict(self.adapter.settings, download_dir=self.folder)
            command = replace(command, folder=str(download_folder_for(filename, settings)))
        settings = self.adapter.settings
        url = getattr(command, 'url', None)
        if not batch and url and settings.get('duplicate_warning', True) and self.notice and any(
                r['url'] == url for r in self.adapter.database.get_all_downloads()):
            self.notice('Bu bağlantı daha önce eklendi', 'Yine de yeni bir indirme olarak eklendi.')
        reply = engine.submit(command)
        if reply.ok and start:
            engine.submit(c.Start(reply.download_id))
        if not batch and reply.ok and start and settings.get('auto_open_details', True):
            QTimer.singleShot(0, lambda: self.window.open_details(reply.download_id))  # once the row exists
        return reply

    def probe(self, url):
        """Look a link up off the UI thread: a video's real formats (N4 skeletons meanwhile) or a file's name, size
        and range support (N5)."""
        if self.torrents.probe(url):
            return
        if self.curl.probe(url):
            return
        if not url.startswith(('http://', 'https://')):
            return
        video = bool(self.media and is_video_site(url))
        if video:
            self.window.add_dialog.set_loading()

        def run():
            from dialog_inspection import inspect_url
            try:
                result = inspect_url(url, force_video=video)
            except Exception:  # yt-dlp/HTTP text may carry signed URLs; the dialog shows a fixed sentence
                result = None if video else {'kind': 'file', 'filename': os.path.basename(url.split('?')[0]) or 'dosya'}
            self.found.emit(url, with_cover(result))
        threading.Thread(target=run, name='SDM-FormatProbe', daemon=True).start()

    def probe_stream(self, url, kind, page_url, title='', tracks=None):
        """A stream the extension found on a page: formats through its page's Referer/Origin only."""
        self.window.add_dialog.set_loading()

        def run():
            from stream_media import fetch_stream_formats
            try:
                result = dict(fetch_stream_formats(url, page_url, kind, title, tracks), kind='video')
            except Exception:
                result = None
            self.found.emit(url, result)
        threading.Thread(target=run, name='SDM-StreamProbe', daemon=True).start()

    def _found(self, url, result):
        dialog = self.window.add_dialog
        if result and result.get('kind') == 'file':
            dialog.set_file(url, result)
        elif result and result.get('kind') == 'video':
            dialog.set_formats(url, result)
        elif result and result.get('kind') == 'playlist':
            dialog.set_playlist(url, result)
        else:
            dialog.set_failed(url, 'Site yanıt vermedi ya da oturum istiyor.')

    def pause_all(self):
        for engine in self.adapters():
            for v in engine.snapshot():
                if v.state in (c.State.QUEUED, c.State.PROBING, c.State.DOWNLOADING, c.State.VERIFYING):
                    engine.submit(c.Pause(v.download_id))

    def resume_all(self):
        for engine in self.adapters():
            for v in engine.snapshot():
                if v.state == c.State.PAUSED:
                    engine.submit(c.Start(v.download_id))

    def retry_failed(self, torrent=False):
        """2.1.0 D: retry failed rows in one click; warn instead of blindly retrying expired/changed links."""
        need_refresh = 0
        started = 0
        for engine in self.adapters():
            for v in engine.snapshot():
                if v.state != c.State.FAILED or bool(v.torrent) != bool(torrent):
                    continue
                if v.error in (c.ErrorCode.LINK_EXPIRED, c.ErrorCode.SOURCE_CHANGED):
                    need_refresh += 1
                    continue
                if engine.submit(c.Start(v.download_id)).ok:
                    started += 1
        if need_refresh and self.notice:
            self.notice('Bağlantı yenileme gerekiyor',
                        f'{need_refresh} indirmede adres eskimiş veya değişmiş; satırdan "Bağlantıyı yenile…" seç.')
        elif started and self.notice:
            self.notice('Yeniden deneniyor', f'{started} hatalı indirme başlatıldı.')

    def summary(self):
        """Tray state, menu header and tooltip, in words (E10: colour never speaks alone)."""
        states = [i['state'] for i in self.items]
        down = states.count('down')
        speed = sum(i['speed'] for i in self.items)
        if 'err' in states:
            return 'err', f"{states.count('err')} indirme hata verdi", 'SDM · hata var'
        if down:
            return 'down', f'{down} indiriliyor · {speed:.1f} MB/sn', f'SDM · {down} indiriliyor'
        if 'paused' in states:
            return 'paused', f"{states.count('paused')} indirme duraklatıldı", 'SDM · duraklatıldı'
        waiting = states.count('wait')
        return 'idle', f'{waiting} sırada' if waiting else 'Kuyruk boş', 'SDM · boşta'

    def act(self, download_id, key):
        engine = self.owner(download_id)
        if key == 'pause':
            engine.submit(c.Pause(download_id))
        elif key == 'stop':
            reply = engine.submit(c.Cancel(download_id, keep_parts=True))
            if not reply.ok and self.notice:
                self.notice('Durdurulamadı', 'Bu indirme zaten durmuş veya tamamlanmış.')
        elif key in ('play', 'retry'):
            reply = engine.submit(c.Start(download_id))
            if not reply.ok and self.notice:
                self.notice('Başlatılamadı', MESSAGES.get(reply.error_code, 'İndirme başlatılamadı.'))
        elif key == 'remove':
            if self.confirm_remove:
                return self.confirm_remove(download_id)  # N11: the user decides about the file first
            engine.submit(c.Remove(download_id))
        elif key.startswith(('dl:', 'ul:')):  # 2.0.2 row menu: this download's own limit, bytes/s (0 = unlimited)
            bps = int(key[3:])
            engine.submit(c.SetSpeedLimit(download_id, bps) if key[0] == 'd' else c.SetUploadLimit(download_id, bps))
        elif key == 'folder':
            view = next((v for v in engine.snapshot() if v.download_id == download_id), None)
            if view and os.path.isdir(view.folder):
                os.startfile(view.folder)

    def note(self, did, text, strong=False):
        self.log.setdefault(did, []).append((time.strftime('%H:%M:%S'), text, strong))
        del self.log[did][:-40]

    def poll(self):
        for event in [e for engine in self.adapters() for e in engine.drain()]:
            if isinstance(event, c.TorrentFiles):
                self.torrents.files(event)
            elif isinstance(event, c.Progress):
                did = event.env.download_id
                self.speeds[did] = event.speed_bps
                self.progress[did] = event
                self.hist.setdefault(did, []).append(event.speed_bps / 1e6)
                del self.hist[did][:-120]
            elif isinstance(event, c.Probed):
                self.resumable[event.env.download_id] = event.resumable
                self.note(event.env.download_id, 'dosya bilgisi alındı')
            elif isinstance(event, (c.StateChanged, c.Finished, c.Failed)):
                did = event.env.download_id
                self.speeds.pop(did, None)
                if isinstance(event, c.Finished):
                    avg_bps = (event.size / event.seconds) if event.seconds and event.seconds > 0 else 0.0
                    peak_bps = max((s * 1e6 for s in self.hist.get(did, [])), default=avg_bps)
                    try:
                        self.adapter.database.update_download_speeds(did, avg_bps, peak_bps)
                    except Exception:
                        pass
                    self.note(did, 'tamamlandı', True)
                    self.finished.emit(event)
                elif isinstance(event, c.Failed):
                    self.note(did, event.message)
                else:
                    self.note(did, STATE_WORDS.get(event.state, event.state.value))
            elif isinstance(event, c.Removed):
                for table in (self.speeds, self.progress, self.hist, self.log, self.resumable):
                    table.pop(event.download_id, None)
            elif isinstance(event, c.RemoveFailed) and self.notice:
                self.notice('Kaldırılamadı', event.message)
        self.refresh()

    def _added(self, did):
        """2.0.4 Tarih sütunu: date_added read once per download (rows refresh every 200 ms)."""
        cache = self.__dict__.setdefault('added_cache', {})
        if did not in cache:
            try:
                row = self.adapter.database.get_download(did)
            except Exception:
                row = None
            cache[did] = (row or {}).get('date_added')
        return cache[did]

    def refresh(self):
        self.items = items = [item(v, self.speeds.get(v.download_id, 0.0), engine is self.media)
                              for engine in self.adapters() for v in engine.snapshot()]
        waiting = self.media.waiting() if self.media is not None and hasattr(self.media, 'waiting') else {}
        for it in items:
            it['added'] = self._added(it['id'])
            if it['id'] in waiting and it['state'] == 'down':  # 2.0.10: the row says why it is not moving
                it['chip'], it['msg'] = waiting[it['id']], 'Site bekleme istedi; SDM süre dolunca kendiliğinden devam eder.'
            record = self.locked.get(it['id'])
            if record is not None:   # 2.0.5 Kara kutu: real name on screen, seconds left until deletion
                import blackbox as bb
                it['name'] = bb.real_name(it['name'])
                it['fmt'] = os.path.splitext(it['name'])[1][1:].upper()
                it['blackbox'] = bb.left_seconds(record)
                it['blackbox_scan'] = it['id'] in self.locked_scans
        second = int(time.monotonic())
        if second != self.sample_time:
            elapsed = 1 if self.sample_time is None else min(60, second - self.sample_time)
            self.history = (self.history + [0.0] * elapsed)[-60:]
            self.sample_time = second
        self.torrent_history = (self.torrent_history + [sum(i['speed'] for i in items if i['torrent'])])[-20:]
        self.history[-1] = sum(i['speed'] for i in items if i['state'] == 'down' and not i['torrent'])
        if not self.disk_running and (self.disk_folder != self.folder or time.monotonic()-self.disk_checked >= 5):
            self.disk_running = True
            folder = self.folder
            def inspect_disk():
                try:usage = shutil.disk_usage(folder)
                except OSError:usage = None
                try:self.disk_ready.emit(folder,usage)
                except RuntimeError:pass  # the window may have been destroyed during an OS call.
            threading.Thread(target=inspect_disk,name='SDM-DiskUsage',daemon=True).start()
        usage = self.disk_cache if self.disk_folder == self.folder else None
        free = usage.free / 1e9 if usage else 0
        self.window.queue.show_items([i for i in items if not i['torrent']], self.history, self.today[0], free,
                                     yesterday_gb=self.today[1], disk_used_frac=usage.used / usage.total if usage else None)
        tor_items = [i for i in items if i['torrent']]
        self.window.torrent.show_items([i for i in items if i['torrent']], self.torrent_history, self.today[0], free,
                                       yesterday_gb=self.today[1], disk_used_frac=usage.used / usage.total if usage else None)
        if hasattr(self.window.rail, 'set_badge'):
            active_tor = sum(1 for i in tor_items if i['state'] in ('down', 'wait', 'paused'))
            self.window.rail.set_badge('torrent', active_tor)

    def _disk_received(self,folder,usage):
        self.disk_running = False
        self.disk_folder, self.disk_cache = folder, usage
        self.disk_checked = time.monotonic()
