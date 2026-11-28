"""2.0.10 Q · Real Music Download Studio controller wired to yt-dlp inspection + engine_contract AddMedia."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal

import engine_contract as c

DRM_HOSTS = ('spotify.com', 'music.apple.com', 'tidal.com', 'deezer.com', 'music.amazon.')


def is_drm_music_host(url: str) -> bool:
    host = (urlsplit(url).hostname or '').lower()
    return any(host == d or host.endswith('.' + d) or d in host for d in DRM_HOSTS)


class MusicLink(QObject):
    loaded = Signal(str, object, object)  # url, payload or None, cover_bytes or None

    def __init__(self, window, link, settings):
        super().__init__(window)
        self.window, self.link, self.settings = window, link, settings
        self.page = window.music
        self.active_did = None
        self.active_folder = None
        self.page.set_empty()
        self.page.fetch_url.connect(self.fetch)
        self.page.download_requested.connect(self.start_download)
        self.page.toggle_all.connect(self.toggle_pause)
        self.page.open_dir.connect(self.open_folder)
        self.page.preview_track.connect(self.preview)
        self.page.options_changed.connect(self._options_changed)
        self.loaded.connect(self._loaded)
        self.timer = QTimer(self, interval=500, timeout=self._sync_live)
        self.timer.start()

    def _options_changed(self, opts):
        self.link.adapter.settings['music_embed_cover'] = bool(opts.get('embed_cover', True))
        self.link.adapter.settings['music_normalize_audio'] = bool(opts.get('normalize', False))

    def fetch(self, url):
        url = (url or '').strip()
        if not url.startswith(('http://', 'https://')):
            return self.page.set_loading(False, 'Geçerli bir HTTP/HTTPS müzik adresi yapıştır.')
        if is_drm_music_host(url):
            return self.page.set_loading(False, 'DRM korumalı servisler (Spotify, Apple Music vb.) desteklenmez.')
        self.page.set_loading(True, 'Albüm ve parça listesi alınıyor…')

        def run():
            from dialog_inspection import inspect_url
            from music import fetch_cover
            try:
                res = inspect_url(url, force_video=True)
            except Exception:
                res = None
            cover = None
            if res and res.get('thumbnail'):
                try:
                    cover = fetch_cover(res)
                except Exception:
                    cover = None
            try:
                self.loaded.emit(url, res, cover)
            except RuntimeError:
                pass

        threading.Thread(target=run, name='SDM-MusicStudioFetch', daemon=True).start()

    def _loaded(self, url, res, cover):
        if not res:
            return self.page.set_loading(False, 'Albüm veya parça bilgisi alınamadı; bağlantıyı kontrol et.')
        host = (urlsplit(url).hostname or '').removeprefix('www.')
        if res.get('kind') == 'playlist':
            entries = res.get('entries') or []
            tracks = [dict(no=i + 1, name=title or f'Parça {i + 1}', url=u, sec=0, p=0, checked=True)
                      for i, (u, title) in enumerate(entries)]
            meta = dict(title=res.get('title') or 'Oynatma listesi', artist=res.get('uploader') or host,
                        year='', source=host, url=url, folder=self.link.folder)
        elif res.get('kind') == 'video':
            tracks = [dict(no=1, name=res.get('title') or 'Parça', url=url,
                           sec=int(res.get('duration') or 0), p=0, checked=True)]
            meta = dict(title=res.get('title') or 'Tekli parça', artist=res.get('uploader') or host,
                        year='', source=host, url=url, folder=self.link.folder)
        else:
            return self.page.set_loading(False, 'Bu adres desteklenen bir müzik veya video sayfası değil.')
        self.page.set_loading(False)
        self.page.set_album(meta, tracks, cover)

    def start_download(self, cfg):
        tracks = cfg.get('tracks') or []
        if not tracks or self.link.media is None:
            return
        self._options_changed(cfg)
        codec = cfg.get('codec') or 'mp3'
        bitrate = cfg.get('bitrate')
        entries = tuple(t['url'] for t in tracks if t.get('url'))
        if len(entries) > 1:
            cmd = c.AddMedia(url=cfg.get('url') or entries[0], folder=self.link.folder,
                             audio_codec=codec, audio_bitrate=bitrate,
                             entries=entries, numbered=bool(cfg.get('numbered', True)),
                             title=cfg.get('title') or 'Müzik')
        else:
            cmd = c.AddMedia(url=entries[0], folder=self.link.folder,
                             audio_codec=codec, audio_bitrate=bitrate)
        reply = self.link.add_command(cmd, start=True)
        if reply.ok:
            self.active_did = reply.download_id
            self.active_folder = self.link.folder
            self.page.paused = False
            self.page.set_loading(False, '')
            if self.link.notice:
                self.link.notice('Müzik indiriliyor', f"{len(entries)} parça kuyruğa eklendi ve başlatıldı.")
        else:
            self.page.set_loading(False, 'Müzik indirme başlatılamadı.')

    def toggle_pause(self):
        if self.active_did is None or self.link.media is None:
            return
        if self.page.paused:
            self.link.media.submit(c.Start(self.active_did))
            self.page.paused = False
        else:
            self.link.media.submit(c.Pause(self.active_did))
            self.page.paused = True
        self.page.refresh()

    def open_folder(self):
        target = self.active_folder or self.link.folder
        if self.active_did is not None:
            row = self.link.adapter.database.get_download(self.active_did)
            if row and row.get('filepath'):
                p = Path(row['filepath'])
                folder = p if p.is_dir() else p.parent
                if folder.is_dir():
                    target = str(folder)
        if target and os.path.isdir(target):
            os.startfile(target)

    def preview(self, idx):
        """Explicit user click only (never auto-play): open completed track in default system audio player."""
        if self.active_did is None or not (0 <= idx < len(self.page.tracks)):
            return
        row = self.link.adapter.database.get_download(self.active_did)
        if not row or not row.get('filepath'):
            return
        p = Path(row['filepath'])
        if p.is_file() and idx == 0:
            os.startfile(str(p))
        elif p.is_dir():
            files = sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in ('.mp3', '.m4a', '.opus', '.flac'))
            if idx < len(files):
                os.startfile(str(files[idx]))

    def _sync_live(self):
        if self.active_did is None or not self.page.tracks:
            return
        it = next((i for i in self.link.items if i['id'] == self.active_did), None)
        if it is None:
            return
        self.page.paused = it['state'] == 'paused'
        self.page.speed_value = float(it.get('speed') or 0.0)
        frac = 1.0 if it['state'] == 'done' else (it['done'] / it['size'] if it.get('size') else 0.0)
        n = len(self.page.tracks)
        scaled = max(0.0, min(float(n), frac * n))
        for i, t in enumerate(self.page.tracks):
            if it['state'] == 'done':
                t['p'] = 100
            elif i + 1 <= scaled:
                t['p'] = 100
            elif i < scaled:
                t['p'] = max(1, int((scaled - i) * 100))
            else:
                t['p'] = 0
        self.page.refresh()
