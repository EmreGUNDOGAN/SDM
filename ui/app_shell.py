"""F1b · what lives around the Qt window: tray (E10), closing to the tray, clipboard links and the browser bridge
queue. The Tk app did this in main.py/app_actions.py; here every request ends in the add dialog or an engine
command, and every bridge ticket gets exactly one decision (start / queue / cancel)."""
import os
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from PySide6.QtCore import QEvent, QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication

import engine_contract as c
from clipboard_monitor import is_downloadable_url
from ui.hud import Hud, hud_state, hud_title
from ui.tray import Tray
from utils import save_settings

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def set_sleep_prevented(on: bool) -> bool:
    """Keep Windows awake while a download runs; never forces the display on."""
    import sys
    if sys.platform != 'win32':
        return False
    import ctypes
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))

MB = 1_000_000  # tray limits are MB/s

EXIT_WATCHDOG = os.environ.get('SDM_EXIT_WATCHDOG') == '1'  # 2.0.4: armed by main.py's entry; in-process tests never
EXIT_SECONDS = 15


def exit_watchdog(seconds=None):
    """A quit must end the process: an engine or thread that hangs gets a hard exit, so update and restart work."""
    import time

    def fire():
        time.sleep(EXIT_SECONDS if seconds is None else seconds)
        os._exit(0)
    threading.Thread(target=fire, name='SDM-ExitWatchdog', daemon=True).start()


def activate(hwnd):
    """Bring the window in front of the browser that asked for it (ported from the Tk app_dialogs.activate).

    Windows refuses SetForegroundWindow to a process that is not in front; joining the foreground thread's
    input for this call is the documented way for an app the user just acted on to answer."""
    import sys
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    for name in ('SetForegroundWindow', 'BringWindowToTop'):
        getattr(user32, name).argtypes = (wintypes.HWND,)
    current = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(other and other != current and user32.AttachThreadInput(other, current, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(other, current, False)
KINDS = {'video': ('mp4', 'webm', 'mkv', 'mov', 'avi'), 'stream': ('m3u8', 'mpd'),
         'audio': ('mp3', 'm4a', 'ogg', 'opus', 'flac', 'wav'),
         'img': ('jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'ico'), 'arc': ('zip', 'rar', '7z', 'tar', 'gz')}
LABELS = {'video': 'video', 'stream': 'akış', 'audio': 'ses', 'img': 'resim', 'doc': 'belge', 'arc': 'arşiv'}


def scan_item(url):
    """A scanned page link as a Tarayıcı card row (kind, name, EXT, MB, meta); the size is unknown until download."""
    from video_downloader import is_video_site
    parts = urlsplit(url)
    host = (parts.hostname or '').removeprefix('www.')
    site = is_video_site(url)  # a watch page: its path ("watch") says nothing, the site does
    name = host if site else unquote(os.path.basename(parts.path)) or host or url
    ext = name.rsplit('.', 1)[1].lower() if '.' in name and not site else ''
    kind = 'video' if site else next((k for k, exts in KINDS.items() if ext in exts), 'doc')
    stem = name.rsplit('.', 1)[0] if ext else name
    return kind, stem, (ext or kind).upper()[:4], 0, f'{LABELS[kind]} · {parts.hostname}'


class Shell(QObject):
    list_found = Signal(object, object)  # music request, (entries, title) or None; from the lookup thread

    def __init__(self, app, window, link, settings, bridge=None):
        super().__init__(window)
        self.app, self.window, self.link, self.settings, self.bridge = app, window, link, settings, bridge
        if bridge is not None:
            bridge.status_provider = self._bridge_status
        self.quitting = False
        self.ticket = None  # the bridge request the add dialog is answering
        self.tray = Tray(window)
        link.notice = self._say  # N6 "Aynı bağlantıyı uyar"
        self.tray.open_main.connect(self.show_window)
        self.tray.paste_link.connect(self.paste)
        self.tray.toggle_pause.connect(lambda: self.link.resume_all() if self._can_resume()
                                       else self.link.pause_all())
        self.tray.limit_changed.connect(lambda mb: self.link.adapter.submit(c.SetSpeedLimit(None, round(mb * MB))))
        self.tray.set_upload(settings.get('torrent_upload_kbs', 0))
        self.tray.upload_changed.connect(self.set_torrent_upload)
        self.tray.quit_requested.connect(self.quit)
        self.tray.show()
        window.top.add.connect(self.open_link)
        window.top.pause_all.connect(lambda: self.link.resume_all() if self._can_resume()
                                     else self.link.pause_all())
        window.top.limit_changed.connect(self.tray.limit_changed.emit)
        window.installEventFilter(self)
        dialog = window.add_dialog
        dialog.started.connect(lambda _: self._decide('start'))
        dialog.queued.connect(lambda _: self._decide('queue'))
        dialog.closed.connect(lambda: self._decide('cancel'))
        dialog.to_browser.connect(lambda: self._decide('browser'))
        window.scan.add_selected.connect(self._scan_selected)
        self.list_found.connect(self._music_list)
        self.clip_seen = ''
        QGuiApplication.clipboard().dataChanged.connect(self._clipboard)
        self.hud = None
        self._sleep_lock = False
        if settings.get('mini_hud'):
            self.show_hud()
        self.timer = QTimer(self, interval=250, timeout=self._tick)
        self.timer.start()

    # ---- desktop HUD (E8) ----
    def show_hud(self):
        """2.0.6: created with the setting, shown only while a download is live (`_tick`)."""
        self.hud = Hud()
        self.hud.set_scale(self.settings.get('hud_text_size', 'normal'))
        self.hud.toggle_pause.connect(self.tray.toggle_pause.emit)
        self.hud.open_main.connect(self.show_window)
        self.hud.moved.connect(self._hud_moved)
        state = hud_state(self.link.items)
        self.hud.show_state(*state, title=hud_title(self.link.items))
        self.place_hud()
        self.hud.set_live(state[1] + state[2] > 0)

    def place_hud(self):
        """At the spot the user dropped it while that is still on a screen, otherwise the chosen corner
        (Ayarlar › HUD konumu, default bottom right) of the primary screen."""
        if self.hud is None:
            return
        spot = self.settings.get('hud_position') or []
        on_screen = len(spot) == 2 and QGuiApplication.screenAt(QPoint(*spot)) is not None
        screen = QGuiApplication.screenAt(QPoint(*spot)) if on_screen else QGuiApplication.primaryScreen()
        self.hud.place(screen.availableGeometry(), self.settings.get('hud_corner', 'br') or 'br',
                       QPoint(*spot) if on_screen else None)

    def _hud_moved(self, x, y):
        """Remembered when the user lets go; the corner choice gives way to the dropped spot."""
        updated = dict(self.settings, hud_position=[x, y], hud_corner='')
        if save_settings(updated):
            self.settings.update(updated)
            self.window.settings.set_saved_value('hud_corner', '')
            self.place_hud()  # re-anchor to the nearest corner
        else:
            self._say('Ayarlar kaydedilmedi', 'HUD konumu diske yazılamadı.')

    # ---- window ----
    def eventFilter(self, obj, e):
        if obj is self.window and e.type() == QEvent.Type.Close and not self.quitting:
            e.ignore()  # the close button hides to the tray; Çıkış in the tray menu quits
            self.window.hide()
            return True
        return super().eventFilter(obj, e)

    def show_window(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()
        activate(int(self.window.winId()))

    def set_torrent_upload(self, kbs):
        """2.0.2 Tray › Gönderme hızı: remembered, and applied at once to a running torrent engine."""
        if save_settings(dict(self.settings, torrent_upload_kbs=kbs)):
            self.settings['torrent_upload_kbs'] = kbs
        else:
            self._say('Gönderme hızı kaydedilmedi', 'Ayarlar diske yazılamadı; bu oturumda yine uygulanır.')
        self.window.settings.set_saved_value('torrent_up', kbs)
        self.link.adapter.settings['torrent_upload_kbs'] = kbs  # a torrent engine started later reads it here
        adapter = self.link.torrents.adapter
        if adapter is not None:
            adapter.submit(c.SetUploadLimit(None, kbs * 1024))

    def quit(self):
        if EXIT_WATCHDOG and not self.quitting:
            exit_watchdog()
        self.quitting = True
        if self._sleep_lock:
            self._sleep_lock = False
            set_sleep_prevented(False)
        self.tray.hide()
        if self.hud is not None:
            self.hud.close()
        self.app.quit()

    def open_link(self, url, from_browser=False):
        self.show_window()
        self.window.add_dialog.open_with(self.window, url, from_browser)

    # ---- clipboard ----
    def _clipboard(self):
        data = QGuiApplication.clipboard().mimeData()
        if data is not None and data.hasImage():
            return   # 2.0.4: right-click "Copy image" is not a download request
        text = (QGuiApplication.clipboard().text() or '').strip()
        if text == self.clip_seen or not self.settings.get('clipboard_monitoring', False):
            return
        self.clip_seen = text
        extensions = [e.lower().lstrip('.') for e in self.settings.get('monitored_extensions', [])]
        if is_downloadable_url(text, extensions) and not self.window.add_dialog.isVisible():
            self.open_link(text)

    def paste(self):
        self.open_link((QGuiApplication.clipboard().text() or '').strip())

    # ---- browser bridge ----
    def _can_resume(self):
        states = {item['state'] for item in self.link.items}
        return 'paused' in states and 'down' not in states

    def _tick(self):
        paused = self._can_resume()
        self.tray.set_state(*self.link.summary(), paused=paused)
        self.window.top.set_any_paused(paused)
        state = hud_state(self.link.items)
        want_awake = bool(self.settings.get('prevent_sleep', True) and state[1] > 0)
        if want_awake != self._sleep_lock:
            self._sleep_lock = want_awake
            set_sleep_prevented(want_awake)
        if self.hud is not None:
            self.hud.show_state(*state, title=hud_title(self.link.items))
            self.hud.set_live(state[1] + state[2] > 0)  # 2.0.6: only while something downloads, waits or is paused
        if (getattr(self.window, 'integration_test', False) and self.ticket is not None
                and self.window.add_dialog.isVisible() and self.window.add_dialog.now.isEnabled()):
            self.window.add_dialog.now.click()  # explicit isolated installer test mode only.
        if self.bridge is None or self.ticket is not None:
            return  # one browser request at a time in the dialog; the rest wait in the bridge queue
        while not self.bridge.pending.empty():
            if self._request(self.bridge.pending.get_nowait()):
                return

    def _bridge_status(self):
        """2.0.10 M: privacy-safe summary for browser popup (active count & total speed only, no names/URLs)."""
        items = self.link.items
        active = sum(1 for i in items if i['state'] == 'down')
        speed_bps = sum(i['speed'] for i in items if i['state'] == 'down') * 1e6
        return {'active': active, 'speed_bps': speed_bps}

    def _request(self, request):
        """True when the request now waits on the add dialog."""
        kind = request['kind']
        if kind == 'open':
            self.show_window()
            return False
        if kind == 'music' and not request['list']:
            reply = self.link.add_command(c.AddMedia(url=request['url'], folder=self.link.folder, audio_codec='mp3',
                                                     audio_bitrate=request['bitrate']), start=self.auto_start())
            self._say('Müzik eklendi' if reply.ok else 'Müzik eklenemedi', f"MP3 · {request['bitrate']} kb/sn")
            return False
        if kind == 'music':
            self._music_lookup(request)
            return False
        if kind == 'video' and self.settings.get('quick_browser_video', False) and not request.get('more'):
            from utils import clean_filename
            is_audio = bool(request.get('audio'))
            height = request.get('height')
            choice = dict(url=request['url'], mode='audio' if is_audio else 'video',
                          quality='MP3 320' if is_audio else (f'{height}p' if height else 'En iyi'))
            if request.get('stream'):
                stream = request['stream']
                choice.update(stream_kind=stream['kind'], page_url=stream['page_url'])
                if request.get('subtitle_tracks'):
                    choice['subtitle_tracks'] = request['subtitle_tracks']
                if request.get('filename', '').strip(' .'):
                    choice['name'] = clean_filename(request['filename'] + '.mp4')
            sub = request.get('subtitle')
            if sub and not is_audio:
                choice['subtitles'] = [sub]
            reply = self.link.add(choice, start=self.auto_start())
            if self.bridge and request.get('ticket'):
                self.bridge.decide(request['ticket'], 'start' if reply.ok else 'cancel')
            self._say('İndirme başladı' if reply.ok else 'İndirme başlatılamadı',
                      f"{choice['quality']}" + (f" · altyazı: {sub}" if sub and not is_audio else ''))
            return False
        if kind == 'video' and request.get('stream'):
            self.ticket = request['ticket']
            stream = request['stream']
            self.show_window()
            extra = {'stream_kind': stream['kind'], 'page_url': stream['page_url']}
            if request.get('subtitle_tracks'):  # 2.0.8: the player's own subtitle files
                extra['subtitle_tracks'] = request['subtitle_tracks']
            # 2.0.7: the page's title, not the playlist's own name ("master"); the real extension replaces .mp4
            from utils import clean_filename
            if request.get('filename', '').strip(' .'):
                extra['name'] = clean_filename(request['filename'] + '.mp4')
            self.window.add_dialog.open_with(self.window, request['url'], True, extra, probe=False)
            self.link.probe_stream(request['url'], stream['kind'], stream['page_url'], request.get('filename', ''),
                                   request.get('subtitle_tracks'))
            self.window.add_dialog.prefer(bool(request.get('audio')), request.get('height'))
            if request.get('subtitle') is not None:
                self.window.add_dialog.prefer_subtitle(request['subtitle'])
            return True
        if kind == 'batch':
            self.show_window()
            self.window.rail.select('scan')
            self.window.scan.set_items([scan_item(u) for u in request['urls']], request['urls'])
            if getattr(self.window, 'scan_link', None) is not None:
                self.window.scan_link.probe_sizes(request['urls'])
            return False
        if kind == 'video':
            self.ticket = request['ticket']
            self.open_link(request['url'], from_browser=True)
            self.window.add_dialog.prefer(bool(request.get('audio')), request.get('height'))
            if request.get('subtitle') is not None:
                self.window.add_dialog.prefer_subtitle(request['subtitle'])
            return True
        if kind == 'file':  # N5; already inspected by the bridge (with the page's cookie), no second lookup
            self.ticket = request['ticket']
            self.show_window()
            dialog = self.window.add_dialog
            dialog.open_with(self.window, request['url'], True, {'headers_ref': request.get('headers_ref')}, probe=False)
            dialog.set_file(request['url'], request)
            return True
        self.bridge.decide(request['ticket'], 'cancel')  # unknown kind: nothing waits on it
        return False

    def _music_lookup(self, request):
        """YouTube Music list: one row whose songs download in turn; only album lists (OLAK5uy_) are numbered."""
        def run():
            from dialog_inspection import inspect_url
            from music_album import ALBUM_LIMIT
            try:
                result = inspect_url(request['url'], force_video=True)
                entries = ([u for u, _ in result['entries']][:ALBUM_LIMIT] if result['kind'] == 'playlist'
                           else [request['url']])
                found = (entries, result.get('title') or 'YouTube Music')
            except Exception:
                found = None
            self.list_found.emit(request, found)
        threading.Thread(target=run, name='SDM-MusicList', daemon=True).start()

    def _music_list(self, request, found):
        if not found:
            return self._say('Liste alınamadı', 'Site yanıt vermedi ya da oturum istiyor.')
        entries, title = found
        album = parse_qs(urlsplit(request['url']).query).get('list', [''])[0].startswith('OLAK5uy_')
        reply = self.link.add_command(c.AddMedia(
            url=request['url'], folder=self.link.folder, audio_codec='mp3', audio_bitrate=request['bitrate'],
            entries=tuple(entries), numbered=album, title=title), start=self.auto_start())
        self._say('Müzik eklendi' if reply.ok else 'Müzik eklenemedi',
                  f"{len(entries)} parça tek indirmede · MP3 · {request['bitrate']} kb/sn")

    def _scan_selected(self, indices):
        urls = self.window.scan.urls
        q = getattr(self.window.scan, 'quality', 'En iyi') or 'En iyi'
        folder = getattr(self.window.scan, 'folder', '') or self.link.folder
        mode = 'audio' if q.startswith('MP3') else 'video'
        for i in indices:
            if i < len(urls):
                self.link.add(dict(url=urls[i], mode=mode, quality=q, folder=folder), start=self.auto_start())
        self.window.scan.clear_selection()
        self.window.rail.select('queue')

    def auto_start(self):
        """N6 "Eklenenleri hemen başlat": downloads added without a start/queue choice (browser, page scan)."""
        return bool(self.link.adapter.settings.get('auto_start_downloads', True))

    def _decide(self, action):
        ticket, self.ticket = self.ticket, None
        if ticket and self.bridge:
            self.bridge.decide(ticket, action)

    def _say(self, title, text):
        self.tray.showMessage(title, text, self.tray.icon(), 3000)
