"""Native torrent core. UI commands/IDs remain owned by engine_contract/adapter.

No seeding job is retained: completion force-pauses and removes the handle.
Trackers and magnets remain in memory and never appear in snapshots/errors.
"""
from dataclasses import dataclass, field
from pathlib import Path
import secrets
import threading

import libtorrent as lt

from archive_tools import safe_member
from file_tools import ensure_space
from queue_rules import scheduled_active
from utils import DEFAULT_SETTINGS, normalize_download_settings, save_settings


WARNING = 'Torrent indirirken dosya başkalarıyla da paylaşılır.'


@dataclass(repr=False)
class TorrentJob:
    engine: object = field(repr=False)
    download_id: int
    source: object = field(repr=False)
    folder: Path
    queue: str
    priority: int = 0
    speed_limit: int = 0
    upload_limit: int = 0             # bytes/s, 0 = unlimited (2.0.2 row menu)
    selected: tuple | None = None
    state: str = 'queued'
    error: str | None = None
    files: tuple = ()
    handle: object = field(default=None, repr=False)
    wanted: bool = False
    configured: bool = False
    metadata_only: bool = False
    allow_existing: bool = False
    disk_ready: bool = False
    charged_bytes: int = 0
    done: int = 0
    total: int = 0
    download_rate: int = 0
    upload_rate: int = 0
    peers: int = 0
    peers_known: int = 0

    def __repr__(self):
        return f'<TorrentJob {self.download_id}: {self.state}>'

    def start(self, selected=None):
        with self.engine.lock:
            if self.engine.stopped.is_set() or self.state in ('finished', 'failed', 'finishing'):
                raise ValueError('Bu torrent görevi yeniden başlatılamaz.')
            if self.state == 'pausing':
                raise ValueError('Torrent henüz duruyor.')
            if selected is not None:
                values = tuple(selected)
                if not values or any(type(index) is not int or index < 0 for index in values):
                    raise ValueError('Torrent dosya seçimi geçersiz.')
                if self.configured and values != self.selected:
                    raise ValueError('Başlamış torrentin dosya seçimi değiştirilemez.')
                self.selected = values
            if self.state == 'selecting':
                self.state = 'queued'
                self.metadata_only = False
            if self.state == 'cancelled':
                self.state = 'queued'
                self.configured = self.disk_ready = False
                self.allow_existing = True
                self.charged_bytes = 0
            self.wanted = True
            if self.state == 'paused':
                self.state = 'queued'
            self.engine.changed.set()

    def pause(self):
        with self.engine.lock:
            if self.state in ('finished', 'failed', 'cancelled', 'finishing'):
                return
            self.wanted = False
            if self.handle is not None:
                self.state = 'pausing'
                self.handle.pause()
                self.engine.changed.set()
            else:
                self.state = 'paused'
                self.download_rate = self.upload_rate = 0

    def cancel(self):
        with self.engine.lock:
            if self.state in ('finished', 'cancelled'):
                return
            self.engine._remove(self)
            self.wanted = False
            self.state = 'cancelled'

    def snapshot(self):
        with self.engine.lock:
            return dict(download_id=self.download_id, state=self.state, error=self.error,
                        done_bytes=self.done, total_bytes=self.total, files=self.files,
                        download_rate=self.download_rate, upload_rate=self.upload_rate,
                        peers=self.peers, peers_known=self.peers_known)


class TorrentEngine:
    def __init__(self, settings, persist=save_settings, listen_host='0.0.0.0', discovery=True):
        self.settings = normalize_download_settings(dict(DEFAULT_SETTINGS, **settings))
        if (type(self.settings['speed_limit_kbs']) is not int or not 0 <= self.settings['speed_limit_kbs'] <= 1000000
                or type(self.settings['max_simultaneous_downloads']) is not int
                or not 1 <= self.settings['max_simultaneous_downloads'] <= 10):
            raise ValueError('Torrent kuyruk/hız ayarı geçersiz.')
        if not self.settings['torrent_port']:
            self.settings['torrent_port'] = 49152 + secrets.randbelow(16384)
            persist(dict(self.settings))
        self.port = self.settings['torrent_port']
        self.lock = threading.RLock()
        self.changed = threading.Event()
        self.stopped = threading.Event()
        self.jobs = {}
        self.admit = None
        self.release = None
        self.consume = None
        self.limits_enabled = lambda: True
        self.limited = lambda job: False
        self.queues = {queue['name']: queue for queue in self.settings['queues']}
        self.session = lt.session({
            'listen_interfaces': f'{listen_host}:{self.port}', 'max_retry_port_bind': 0,
            'enable_upnp': False, 'enable_natpmp': False, 'enable_lsd': False,
            'enable_dht': bool(discovery),
            'dht_bootstrap_nodes': lt.default_settings()['dht_bootstrap_nodes'] if discovery else '',
            'max_web_seed_connections': 0, 'active_seeds': 0,
            'alert_mask': int(lt.alert.category_t.status_notification
                              | lt.alert.category_t.error_notification | lt.alert.category_t.storage_notification),
            'download_rate_limit': self.settings['speed_limit_kbs'] * 1024,
            # 2.0.2: no hidden upload cap. Peers serve those who upload; the old fixed 16 KB/s held downloads
            # near 0.24 MiB/s (35 MiB/s without it). SDM never seeds after completion, so upload ends with the download.
            'upload_rate_limit': self.settings['torrent_upload_kbs'] * 1024, 'alert_queue_size': 256})
        # Native alert callbacks acquire Python's GIL and can deadlock session
        # destruction. The existing 50 ms loop already drains all alerts;
        # Python commands still wake it through self.changed.
        # https://www.libtorrent.org/python_binding.html#set-alert-notify
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def set_upload_rate(self, bytes_per_sec):
        """Global torrent upload cap (tray / settings); 0 = unlimited."""
        if type(bytes_per_sec) is not int or bytes_per_sec < 0:
            raise ValueError('Gönderme hızı geçersiz.')
        with self.lock:
            self.session.apply_settings({'upload_rate_limit': bytes_per_sec})

    def add(self, download_id, source, folder, queue='Ana kuyruk', priority=0, speed_limit=0):
        # Caller reserves IDs from EngineAdapter.condition/next_id when wired.
        if (type(download_id) is not int or download_id < 1 or type(priority) is not int
                or type(speed_limit) is not int or speed_limit < 0 or queue not in self.queues):
            raise ValueError('Torrent görev seçenekleri geçersiz.')
        with self.lock:
            if self.stopped.is_set() or download_id in self.jobs:
                raise ValueError('Torrent görev kimliği kullanılamıyor.')
            job = TorrentJob(self, download_id, source, Path(folder).resolve(), queue, priority, speed_limit)
            self.jobs[download_id] = job
            return job

    def _begin(self, job):
        if job.handle is not None:
            job.handle.resume()
            job.state = 'downloading' if job.configured else 'probing'
            return
        if isinstance(job.source, str) and job.source.startswith('magnet:?'):
            if len(job.source) > 65536:
                raise ValueError('Magnet bağlantısı çok büyük.')
            params = lt.parse_magnet_uri(job.source)
        else:
            source = Path(job.source)
            if source.suffix.lower() != '.torrent' or source.stat().st_size > 4 * 1024 * 1024:
                raise ValueError('Torrent dosyası geçersiz veya çok büyük.')
            params = lt.add_torrent_params()
            params.ti = lt.torrent_info(source.read_bytes())
        job.folder.mkdir(parents=True, exist_ok=True)
        params.save_path = str(job.folder)
        params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
        params.flags |= (lt.torrent_flags.default_dont_download | lt.torrent_flags.override_web_seeds
                         | lt.torrent_flags.duplicate_is_error)
        params.url_seeds, params.http_seeds = [], []
        if params.ti is not None:
            params.file_priorities = [0] * params.ti.num_files()
        job.handle = self.session.add_torrent(params)
        job.state = 'probing'

    def _configure_files(self, job):
        info = job.handle.torrent_file()
        storage = info.files()
        if storage.num_files() > 100000:
            raise ValueError('Torrent çok fazla dosya içeriyor.')
        files, seen = [], set()
        for index in range(storage.num_files()):
            flags = storage.file_flags(index)
            if flags & lt.file_storage.flag_symlink:
                raise ValueError('Torrent bağlantı dosyası içeriyor.')
            if flags & lt.file_storage.flag_pad_file:
                continue
            raw_path = job.folder / storage.file_path(index)
            if any(part.is_symlink() for part in (raw_path, *raw_path.parents) if part != job.folder.parent):
                raise ValueError('Torrent hedefinde bağlantı dosyası var.')
            path = safe_member(job.folder, storage.file_path(index))
            key = str(path).casefold()
            if key in seen or path.exists() and not job.allow_existing:
                raise ValueError('Torrent hedefinde dosya çakışması var.')
            seen.add(key)
            files.append((index, storage.file_path(index), storage.file_size(index)))
        job.files = tuple(files)
        if job.metadata_only:
            job.total = sum(size for _, _, size in files)
            job.wanted = False
            # Zero file priorities prevent payload; preserve peers to avoid reconnect backoff.
            job.state = 'selecting'
            return
        selected = set(job.selected) if job.selected is not None else {item[0] for item in files}
        if not selected or not selected.issubset({item[0] for item in files}):
            raise ValueError('Torrent dosya seçimi geçersiz.')
        job.total = sum(size for index, _, size in files if index in selected)
        ensure_space(job.folder / 'torrent-output', job.total, 1)
        from owned_folders import store
        store().create_many(job.folder, {safe_member(job.folder, name).parent for index,name,_ in files if index in selected})
        job.files = tuple(files)
        job.handle.prioritize_files([4 if index in selected else 0 for index in range(storage.num_files())])
        job.configured = True
        job.state = 'downloading'

    def _remove(self, job):
        if job.handle is not None:
            job.handle.pause()  # Force pause: disconnect peers, no graceful upload drain.
            self.session.remove_torrent(job.handle)
            # This serializes removal, not disk writes. Completion first waits for
            # torrent_paused_alert, which acknowledges all disk IO and closed files.
            self.session.get_torrents()
            job.handle = None
        job.download_rate = job.upload_rate = 0

    def _loop(self):
        while not self.stopped.is_set():
            self.changed.wait(.05)
            self.changed.clear()
            charges=[]
            with self.lock:
                for alert in self.session.pop_alerts():
                    if isinstance(alert, lt.torrent_paused_alert):
                        for job in self.jobs.values():
                            if job.handle != alert.handle:
                                continue
                            if job.state == 'finishing':
                                job.disk_ready = True
                            elif job.state == 'pausing':
                                job.done = job.handle.status().total_wanted_done
                                job.state = 'paused'
                                job.download_rate = job.upload_rate = 0
                active = [j for j in self.jobs.values() if j.state in ('probing', 'downloading', 'pausing', 'finishing')]
                for job in sorted(self.jobs.values(), key=lambda j: (-j.priority, j.download_id)):
                    try:
                        queue = self.queues[job.queue]
                        if job.wanted and job.state == 'queued':
                            if (len(active) >= self.settings['max_simultaneous_downloads']
                                    or sum(j.queue == job.queue for j in active) >= queue['limit']
                                    or queue['enabled'] and not scheduled_active(queue)):
                                continue
                            if self.admit is not None and not self.admit(job):continue
                            self._begin(job)
                            active.append(job)
                        if job.handle is None or job.state not in ('probing', 'downloading', 'finishing'):
                            continue
                        status = job.handle.status()
                        if status.errc.value():
                            raise OSError('Torrent aktarımı tamamlanamadı.')
                        if job.state == 'finishing':
                            if job.disk_ready:
                                self._remove(job)
                                job.state, job.wanted, job.done = 'finished', False, job.total
                                active.remove(job)
                            continue
                        if status.has_metadata and not job.configured:
                            self._configure_files(job)
                            status = job.handle.status()
                        received=status.total_payload_download
                        delta=max(0,received-job.charged_bytes);job.charged_bytes=max(received,job.charged_bytes)
                        if delta and self.consume is not None:
                            charges.append((job,delta))
                        job.done = status.total_wanted_done
                        job.download_rate = status.download_payload_rate
                        job.upload_rate = status.upload_payload_rate
                        job.peers = status.num_peers
                        job.peers_known = max(status.num_peers, status.list_peers)
                        if job.configured and (job.total == 0 or status.total_wanted > 0) and status.is_finished:
                            job.state, job.wanted = 'finishing', False
                            job.handle.pause()  # Disconnect immediately; wait for disk acknowledgement.
                            job.download_rate = job.upload_rate = 0
                            continue
                        limits = [job.speed_limit] if self.limits_enabled() else []
                        if self.limits_enabled() and queue['speed_limit_kbs']:
                            peers = max(1, sum(j.queue == job.queue for j in active))
                            limits.append(queue['speed_limit_kbs'] * 1024 // peers)
                        effective=min((v for v in limits if v > 0), default=0)
                        job.handle.set_download_limit(1 if delta and self.limited(job) else effective)
                        job.handle.set_upload_limit(job.upload_limit)
                    except Exception:
                        self._remove(job)
                        job.state, job.wanted, job.error = 'failed', False, 'Torrent aktarımı tamamlanamadı.'
                        if job in active:
                            active.remove(job)
                if self.release is not None:
                    for job in self.jobs.values():
                        if job.state not in ('probing','downloading','pausing','finishing'):self.release(job)
            # Rate waits never hold the native lock or run on the GUI thread.
            # A 1 byte/s native gate keeps peers connected while shared bucket credit is unavailable.
            for job,size in charges:
                self.consume(job,size)

    def close(self):
        if self.stopped.is_set():
            return
        self.stopped.set()
        self.changed.set()
        self.thread.join()
        with self.lock:
            for job in self.jobs.values():
                self._remove(job)
                if self.release is not None:self.release(job)
                if job.state not in ('finished', 'failed', 'cancelled'):
                    job.state, job.wanted = 'paused', False
            self.session.pause()
            self.session = None
