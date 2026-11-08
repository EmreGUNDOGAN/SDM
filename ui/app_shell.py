"""F1b · what lives around the Qt window: tray (E10), closing to the tray, clipboard links and the browser bridge
queue. The Tk app did this in main.py/app_actions.py; here every request ends in the add dialog or an engine
command, and every bridge ticket gets exactly one decision (start / queue / cancel)."""
import os
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

import engine_contract as c
from clipboard_monitor import is_downloadable_url
from ui.tray import Tray

MB = 1_000_000  # tray limits are MB/s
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
        self.quitting = False
        self.ticket = None  # the bridge request the add dialog is answering
        self.tray = Tray(window)
        self.tray.open_main.connect(self.show_window)
        self.tray.paste_link.connect(self.paste)
        self.tray.toggle_pause.connect(lambda: self.link.resume_all() if self.tray.state == 'paused'
                                       else self.link.pause_all())
        self.tray.limit_changed.connect(lambda mb: self.link.adapter.submit(c.SetSpeedLimit(None, mb * MB)))
        self.tray.quit_requested.connect(self.quit)
        self.tray.show()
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
        self.timer = QTimer(self, interval=250, timeout=self._tick)
        self.timer.start()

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

    def quit(self):
        self.quitting = True
        self.tray.hide()
        self.app.quit()

    def open_link(self, url, from_browser=False):
        self.show_window()
        self.window.add_dialog.open_with(self.window, url, from_browser)

    # ---- clipboard ----
    def _clipboard(self):
        text = (QGuiApplication.clipboard().text() or '').strip()
        if text == self.clip_seen or not self.settings.get('clipboard_monitoring', True):
            return
        self.clip_seen = text
        extensions = [e.lower().lstrip('.') for e in self.settings.get('monitored_extensions', [])]
        if is_downloadable_url(text, extensions) and not self.window.add_dialog.isVisible():
            self.open_link(text)

    def paste(self):
        self.open_link((QGuiApplication.clipboard().text() or '').strip())

    # ---- browser bridge ----
    def _tick(self):
        self.tray.set_state(*self.link.summary())
        if self.bridge is None or self.ticket is not None:
            return  # one browser request at a time in the dialog; the rest wait in the bridge queue
        while not self.bridge.pending.empty():
            if self._request(self.bridge.pending.get_nowait()):
                return

    def _request(self, request):
        """True when the request now waits on the add dialog."""
        kind = request['kind']
        if kind == 'music' and not request['list']:
            reply = self.link.add_command(c.AddMedia(url=request['url'], folder=self.link.folder, audio_codec='mp3',
                                                     audio_bitrate=request['bitrate']), start=True)
            self._say('Müzik eklendi' if reply.ok else 'Müzik eklenemedi', f"MP3 · {request['bitrate']} kb/sn")
            return False
        if kind == 'music':
            self._music_lookup(request)
            return False
        if kind == 'video' and request.get('stream'):
            self.ticket = request['ticket']
            stream = request['stream']
            self.show_window()
            self.window.add_dialog.open_with(self.window, request['url'], True,
                                             {'stream_kind': stream['kind'], 'page_url': stream['page_url']}, probe=False)
            self.link.probe_stream(request['url'], stream['kind'], stream['page_url'], request.get('filename', ''))
            return True
        if kind == 'batch':
            self.show_window()
            self.window.rail.select('scan')
            self.window.scan.set_items([scan_item(u) for u in request['urls']], request['urls'])
            return False
        if kind == 'video':
            self.ticket = request['ticket']
            self.open_link(request['url'], from_browser=True)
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
            entries=tuple(entries), numbered=album, title=title), start=True)
        self._say('Müzik eklendi' if reply.ok else 'Müzik eklenemedi',
                  f"{len(entries)} parça tek indirmede · MP3 · {request['bitrate']} kb/sn")

    def _scan_selected(self, indices):
        urls = self.window.scan.urls
        for i in indices:
            if i < len(urls):
                self.link.add(dict(url=urls[i], mode='video', quality='En iyi'), start=True)
        self.window.scan.clear_selection()
        self.window.rail.select('queue')

    def _decide(self, action):
        ticket, self.ticket = self.ticket, None
        if ticket and self.bridge:
            self.bridge.decide(ticket, action)

    def _say(self, title, text):
        self.tray.showMessage(title, text, self.tray.icon(), 3000)
