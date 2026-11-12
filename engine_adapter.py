"""Toolkit-free command/lifecycle boundary for the legacy HTTP engine.

submit() returns acceptance without network/disk work. drain() is the UI's
ordered mailbox: the same Reply precedes its run/operation events. Only drain
publishes envelopes/sequence numbers. snapshot() is the last published view.
The adapter owns its database/task dispatcher; do not run a second legacy
DownloadEngine dispatcher over these same records.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace, field
import errno
import json
import logging
import math
import sqlite3
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import requests
import google_drive
from urllib3.exceptions import ProtocolError

import engine_contract as c
from budget_http import budget_session
from database import DownloadDatabase
from download_engine import DownloadTask
from download_checkpoint import checkpoint_path
from download_storage import data_path, recoverable_final
from file_removal import pending_delete
import origin_budget
import secret_headers
from transfer_control import GLOBAL_LIMITER, TransferLimiter
from queue_rules import default_queue, scheduled_active, validate_queues
from utils import (DEFAULT_SETTINGS, clean_filename, extract_filename_from_url, get_category_by_extension,
                   normalize_download_settings, download_folder_for)

logger = logging.getLogger('SDM.EngineAdapter')

MESSAGES = {
    c.ErrorCode.SOURCE_CHANGED: 'Kaynak dosya değişmiş; baştan indirme onayı gerekli.',
    c.ErrorCode.RESUME_STATE_INVALID: 'Devam kaydı geçersiz; dosyalar korundu.',
    c.ErrorCode.TRANSIENT_NETWORK: 'Bağlantı kurulamadı; yeniden deneyebilirsiniz.',
    c.ErrorCode.PROTOCOL_ERROR: 'Sunucu beklenen dosya yanıtını vermedi.',
    c.ErrorCode.AUTH_REQUIRED: 'Erişim izni gerekli; kaynak sayfayı yenileyin.',
    c.ErrorCode.LINK_EXPIRED: 'Bağlantıyı kaynak sayfadan yenileyin.',
    c.ErrorCode.WEB_PAGE: 'Bağlantı dosya yerine web sayfası döndürdü.',
    c.ErrorCode.NOT_FOUND: 'Dosya sunucuda bulunamadı.',
    c.ErrorCode.CHECKSUM_MISMATCH: 'Dosya doğrulaması başarısız.',
    c.ErrorCode.BLOCKED_ADDRESS: 'Bu adrese erişim engellendi.',
    c.ErrorCode.DRM_PROTECTED: 'Korumalı medya desteklenmiyor.',
    c.ErrorCode.DISK_FULL: 'Diskte yeterli boş alan yok.',
    c.ErrorCode.DISK_ERROR: 'Dosya işlemi tamamlanamadı; kalan dosyalar korundu.',
    c.ErrorCode.INTERNAL_ERROR: 'İşlem tamamlanamadı.',
}
LEGACY = {c.State.QUEUED: 'Bekliyor', c.State.PROBING: 'İndiriliyor',
          c.State.DOWNLOADING: 'İndiriliyor', c.State.PAUSED: 'Duraklatıldı',
          c.State.VERIFYING: 'Birleştiriliyor', c.State.FINISHED: 'Tamamlandı',
          c.State.FAILED: 'Hata', c.State.CANCELLED: 'İptal Edildi'}


def _url(value):
    if not isinstance(value, str) or not 0 < len(value) <= 8192 or any(ord(x) <= 32 for x in value):
        raise ValueError()
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError()
    if parsed.port == 0:
        raise ValueError()
    return parsed


def _public_url(value):
    parsed = _url(value)
    drive = google_drive.share_url(value)
    if drive is not None:
        return drive
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', ''))


def _origin_text(origin):
    scheme, host, port = origin
    return f'{scheme}://{("[" + host + "]") if ":" in host else host}:{port}'


class _SafeBody:
    def __init__(self, raw, task):
        self.raw, self.task = raw, task

    def __getattr__(self, name):
        return getattr(self.raw, name)

    def read(self, *args, **kwargs):
        try:
            data = self.raw.read(*args, **kwargs)
        except Exception:
            self.raw.close()
            raise ProtocolError('Aktarım bağlantısı kesildi') from None
        self.task._consume_limits(len(data or b''))
        return data

    def stream(self, *args, **kwargs):
        try:
            for data in self.raw.stream(*args, **kwargs):
                self.task._consume_limits(len(data))
                yield data
        except Exception:
            raise ProtocolError('Aktarım bağlantısı kesildi') from None
        finally:
            self.raw.close()


class _Task(DownloadTask):
    """Small legacy seams: transport observations, safe errors and probing."""
    def __init__(self, adapter, record):
        self.adapter, self.record = adapter, record
        self.run_id = record.run_id
        self.local = threading.local()
        self.observe_lock = threading.Lock()
        self.segment_states = {}
        self.open_origins = {}
        self.seen_origins = set()
        self.validators = {}
        self.worker_slots = threading.Condition()
        self.workers_open = 0
        self.limiter = TransferLimiter(adapter._limits_enabled)
        self.limiter.configure_bps(record.speed_limit)
        super().__init__(record.did, record.url, record.path, record.layout_connections or record.connections,
                         headers=dict(record.headers), progress_callback=self._durable_progress,
                         headers_ref=record.headers_ref,
                         preserve_server_date=adapter.settings['preserve_server_date'], overwrite=record.overwrite, request_method=record.method, request_body=record.body)

    def _consume_limits(self, size):
        self.limiter.consume(size, self._stopped)
        self.adapter.queue_limiters[self.record.queue].consume(size, self._stopped)

    def _transport(self, event, origin):
        with self.observe_lock:
            self.seen_origins.add(origin)
            index = getattr(self.local, 'segment', None)
            if event == 'opened':
                self.open_origins[origin] = self.open_origins.get(origin, 0) + 1
            elif event == 'closed':
                self.open_origins[origin] -= 1
            if index is not None and event != 'closed':
                self.segment_states[index] = (c.SegmentState.WAITING_BUDGET if event == 'waiting'
                                              else c.SegmentState.ACTIVE, None)

    def _create_session(self):
        session = budget_session(self.record.connections, self._stopped,
                                 lambda: self.origin_reservation,
                                 lambda: self._received_remote_byte, self._transport,
                                 headers_ref=lambda: self.headers_ref)
        for adapter in set(session.adapters.values()):
            send = adapter.send
            def safe_send(request, _send=send, **kwargs):
                try:
                    response = _send(request, **kwargs)
                except requests.Timeout:
                    raise requests.Timeout('Bağlantı süresi doldu') from None
                except requests.RequestException:
                    raise requests.ConnectionError('Bağlantı tamamlanamadı') from None
                if getattr(self.local, 'segment', None) is None and response.status_code in (200, 206):
                    self.validators = {key: response.headers.get(key) for key in ('ETag', 'Last-Modified')}
                response.raw = _SafeBody(response.raw, self)
                return response
            adapter.send = safe_send
        return session

    def _connection_target(self):
        return self.record.connections

    def inspect_remote_file(self):
        row = self.adapter.database.get_download(self.record.did)
        if row is not None:
            from download_integrity import stored_source
            try:
                self.saved_source = stored_source(json.loads(row.get('source_json') or '{}'))
            except (ValueError, TypeError):
                self.error_code = c.ErrorCode.RESUME_STATE_INVALID.value
                self.error_message = MESSAGES[c.ErrorCode.RESUME_STATE_INVALID]
                return False
        result = super().inspect_remote_file()
        if result:
            self.adapter._probed(self.record, self)
        return result

    def _request_probed(self):
        self.adapter._probed(self.record, self)

    def _verification_started(self):
        self.adapter._phase(self.record, self, c.State.VERIFYING)

    def _download_segment(self, segment):
        self.local.segment = segment.index
        with self.worker_slots:
            while self.workers_open >= self.record.connections:
                if self._stopped():
                    return
                self.worker_slots.wait(.05)
            self.workers_open += 1
        try:
            super()._download_segment(segment)
        finally:
            with self.worker_slots:
                self.workers_open -= 1
                self.worker_slots.notify_all()
            self.local.segment = None

    def _failure_code(self, error, fallback='transient_network'):
        if fallback in ('disk_full', 'disk_error') and isinstance(error, OSError) and error.errno is None and not isinstance(error, requests.RequestException):
            return fallback
        return self.adapter._code(None, error).value

    def _retry_started(self, deadline):
        index = getattr(self.local, 'segment', None)
        with self.observe_lock:
            if index is not None:
                # The legacy engine owns the jitter/cancellable waiting policy.
                self.segment_states[index] = (c.SegmentState.BACKOFF, deadline)

    def _durable_progress(self, did, done, total, speed, eta, state):
        # This callback is after A9 data fsync/checkpoint. UI live bytes are
        # sampled separately and must never be persisted through this method.
        self.adapter.database.update_download_progress(did, done, total)

    def _notify_status(self, status, error=''):
        # Raw exception text is deliberately not forwarded to UI or storage.
        if status == 'Birleştiriliyor':
            self.adapter._phase(self.record, self, c.State.VERIFYING)

    def snapshot(self):
        with self._lock:
            rows = [(s.index, s.start_byte, s.current_byte,
                     s.end_byte + 1 if self.filesize > 0 else None, s.status)
                    for s in self.segments]
        with self.observe_lock:
            states = dict(self.segment_states)
            opened = sum(self.open_origins.values())
            origins = tuple(self.seen_origins)
        segments = []
        for index, start, pos, end, state in rows:
            phase, deadline = states.get(index, (c.SegmentState.WAITING_BUDGET, None))
            phase = c.SegmentState.DONE if state == 'Tamamlandı' else phase
            segments.append(c.Segment(index, start, pos, end, phase,
                                      max(0., deadline - time.monotonic()) if phase == c.SegmentState.BACKOFF and deadline else None))
        budget = origin_budget.GLOBAL_BUDGET
        with budget.condition:
            uses = tuple(c.OriginUse(_origin_text(origin), budget.states[origin]['limit'],
                                     budget.states[origin]['inflight'])
                         for origin in sorted(origins) if origin in budget.states)
        done = sum(pos - start for _, start, pos, _, _ in rows)
        return dict(done_bytes=done, total_bytes=self.filesize or None, speed_bps=self.current_speed,
                    eta_s=self.eta if opened and self.filesize > 0 else None,
                    connections_open=opened, connections_target=self.record.connections,
                    segments=tuple(segments), origins=uses)


@dataclass
class _Record:
    did: int
    url: str
    path: Path
    connections: int
    speed_limit: int
    queue: str
    headers: dict
    headers_ref: str | None = None
    overwrite: bool = False
    method: str = "GET"
    body: bytes | None = field(default=None, repr=False)
    state: c.State = c.State.QUEUED
    run_id: int = 0
    seq: int = 0
    terminal: bool = True
    wanted: bool = False
    stopping: str | None = None
    worker: threading.Thread | None = None
    task: _Task | None = None
    inserted: bool = False
    operation_id: int | None = None
    error: c.ErrorCode | None = None
    next_action: c.NextAction = c.NextAction.NONE
    done: int = 0
    total: int | None = None
    keep_parts: bool = False
    restart: bool = False
    started_at: float = 0
    layout_connections: int | None = None
    refresh_required: bool = False
    probe: _Task | None = None


class EngineAdapter:
    def __init__(self, database=None, max_concurrent=3, clock=time.monotonic, queues=None,
                 settings=None, idle_reader=None):
        self.database = database or DownloadDatabase()
        self.max_concurrent = max(1, int(max_concurrent))
        self.clock = clock
        self.settings = normalize_download_settings(dict(DEFAULT_SETTINGS, **(settings or {})))
        self.queues = {q['name']: q for q in validate_queues(queues or self.settings['queues'])}
        from user_activity import idle_seconds
        self.idle_reader = idle_reader or idle_seconds
        self.queue_limiters = {}
        for queue in self.queues.values():
            limiter = TransferLimiter(self._limits_enabled)
            limiter.configure(queue['speed_limit_kbs'])
            self.queue_limiters[queue['name']] = limiter
        if settings is not None:
            self._configure_global_limit()
        self.condition = threading.Condition(threading.RLock())
        self.external_slots = {}
        self.records = {}
        self.views = {}
        self.headers = {}
        self.messages = deque()
        self.pending_progress = {}
        self.last_progress = {}
        self.sequences = {}
        self.actions = deque()
        self.operations = []
        self.order = self.operation = 0
        self.next_id = self.database.last_download_id() + 1
        self.closed = False
        self._restore()
        self.thread = threading.Thread(target=self._loop, name='SDM-EngineAdapter', daemon=True)
        self.thread.start()

    def reserve_external(self, key, queue):
        """Admission shares the existing condition with HTTP launches; no independent semaphore."""
        with self.condition:
            if self.closed:return False
            if key in self.external_slots:return True
            running=[r for r in self.records.values() if r.worker and r.worker.is_alive()]
            if len(running)+len(self.external_slots)>=self.max_concurrent:return False
            limits=self.queues.get(queue)
            if limits is None:return False
            if limits['enabled'] and not scheduled_active(limits):return False
            used=sum(r.queue==queue for r in running)+sum(q==queue for q in self.external_slots.values())
            if used>=limits['limit']:return False
            self.external_slots[key]=queue
            return True

    def release_external(self, key):
        with self.condition:
            self.external_slots.pop(key,None);self.condition.notify_all()

    def _limits_enabled(self):
        if not self.settings['limit_only_when_active']:
            return True
        try:
            idle = self.idle_reader()
            return idle is None or not math.isfinite(idle) or idle < self.settings['idle_threshold_seconds']
        except Exception:
            return True

    def _configure_global_limit(self):
        rate = self.settings['speed_limit_kbs']
        if self.settings.get('relax_mode'):
            rate = min(rate or self.settings['relax_limit_kbs'], self.settings['relax_limit_kbs'])
        GLOBAL_LIMITER.enabled = self._limits_enabled
        GLOBAL_LIMITER.configure(rate)

    def apply_settings(self, settings):
        normalized = normalize_download_settings(dict(DEFAULT_SETTINGS, **settings))
        queues = {q['name']:q for q in normalized['queues']}
        with self.condition:
            if any(record.queue not in queues for record in self.records.values()):
                raise ValueError('Görev içeren kuyruk kaldırılamaz.')
            self.settings, self.queues = normalized, queues
            for name, queue in queues.items():
                limiter = self.queue_limiters.setdefault(name, TransferLimiter(self._limits_enabled))
                limiter.configure(queue['speed_limit_kbs'])
            self._configure_global_limit()
            self.condition.notify_all()

    def _restore(self):
        reverse = {value: key for key, value in LEGACY.items()}
        for row in self.database.get_all_downloads():
            if row.get('download_type') != 'direct':
                continue
            record = _Record(row['id'], _public_url(row['url']), Path(row['filepath']),
                             row['num_connections'], 0, row.get('queue_name', 'Ana kuyruk'), {})
            record.inserted = True
            record.layout_connections = row['num_connections']
            options = json.loads(row.get('options_json') or '{}').get('adapter', {})
            record.connections = options.get('connections', record.connections)
            record.overwrite = options.get('overwrite') is True
            record.method = options.get('method', 'GET')
            record.speed_limit = options.get('speed_limit', 0)
            record.keep_parts = options.get('keep_parts', False)
            record.restart = bool(options.get('restart_pending', False))
            record.refresh_required = bool(record.method != 'GET' or options.get('refresh_required') or row.get('headers') not in ('{}', '', None)
                                           or urlsplit(row['url']).query)
            record.done, record.total = row['downloaded_bytes'], row['filesize'] or None
            record.state = reverse.get(row['status'], c.State.PAUSED)
            if record.state not in (c.State.FINISHED, c.State.CANCELLED):
                record.state = c.State.PAUSED
                if options.get('integrity_failure') in (c.ErrorCode.SOURCE_CHANGED.value, c.ErrorCode.CHECKSUM_MISMATCH.value):
                    record.error = c.ErrorCode(options['integrity_failure'])
                    record.state = c.State.FAILED
                    record.run_id = max(1, int(options.get('failed_run_id', 1)))
                    record.next_action = (c.NextAction.CONFIRM_RESTART if record.error == c.ErrorCode.SOURCE_CHANGED
                                          else c.NextAction.RETRY)
            if record.refresh_required and record.error is None and (record.state == c.State.PAUSED or record.state == c.State.CANCELLED and record.keep_parts):
                record.state, record.error, record.next_action = c.State.FAILED, c.ErrorCode.LINK_EXPIRED, c.NextAction.CHANGE_URL
            self.records[record.did] = record
            self.views[record.did] = self._view(record)

    def _view(self, record):
        return c.DownloadView(record.did, record.run_id, record.seq, record.state,
                              record.path.name, str(record.path.parent), _url(record.url).hostname,
                              record.total, record.done, record.queue, record.error, record.next_action)

    def register_headers(self, headers):
        if not isinstance(headers, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                               or '\r' in k + v or '\n' in k + v for k, v in headers.items()):
            raise ValueError('Geçersiz başlıklar')
        with self.condition:
            key = uuid4().hex
            self.headers[key] = dict(headers)
            return key

    def submit(self, command):
        with self.condition:
            if self.closed or len(self.messages) >= 1000:
                return c.Reply(False, error_code=c.ErrorCode.BUSY)
            try:
                reply = self._command(command)
            except (ValueError, TypeError, AttributeError):
                reply = c.Reply(False, error_code=c.ErrorCode.INVALID_ARGUMENT)
            self._queue(reply)
            self.condition.notify_all()
            return reply

    def _command(self, command):
        if isinstance(command, c.Add):
            _url(command.url)
            if (type(command.connections) is not int or not 1 <= command.connections <= 32
                    or type(command.speed_limit_bps) is not int or command.speed_limit_bps < 0
                    or not isinstance(command.folder, str) or not command.folder
                    or '\0' in command.folder
                    or not isinstance(command.queue, str) or command.queue not in self.queues):
                raise ValueError()
            if (command.method not in ('GET', 'POST') or command.method == 'GET' and command.body is not None
                    or command.method == 'POST' and (not isinstance(command.body, bytes) or len(command.body) > 1024*1024)):
                raise ValueError()
            if type(command.overwrite) is not bool:
                raise ValueError()
            if command.file_name is not None and (not isinstance(command.file_name, str) or not command.file_name):
                raise ValueError()
            reference = self._reference(command.headers_ref)
            headers = {}
            if command.referer is not None:
                _url(command.referer)
                headers['Referer'] = command.referer
            name = command.file_name or extract_filename_from_url(command.url)
            if not isinstance(name, str) or clean_filename(name) != name or not name or Path(name).name != name:
                raise ValueError()
            folder = Path(command.folder).expanduser().absolute()
            if folder == Path(self.settings['download_dir']).expanduser().absolute():
                folder = download_folder_for(name, self.settings)
            path = folder / name
            if command.overwrite and (path.is_symlink() or path.exists() and not path.is_file()):
                raise ValueError()
            if any(r.path == path for r in self.records.values()):
                raise ValueError()
            reference = self._claim_headers(reference, _url(command.url).hostname)
            record = _Record(self.next_id, command.url, path, command.connections,
                             command.speed_limit_bps, command.queue, headers, headers_ref=reference, overwrite=command.overwrite, method=command.method, body=command.body)
            record.refresh_required = bool(headers or reference or urlsplit(command.url).query)
            self.next_id += 1
            self.records[record.did] = record
            self.views[record.did] = self._view(record)
            self.actions.append((record, lambda: self._insert(record)))
            return c.Reply(True, record.did)
        if isinstance(command, c.SetSpeedLimit) and command.download_id is None:
            if type(command.bytes_per_sec) is not int or command.bytes_per_sec < 0:
                raise ValueError()
            GLOBAL_LIMITER.configure_bps(command.bytes_per_sec)
            return c.Reply(True)
        did = getattr(command, 'download_id', None)
        if type(did) is not int:
            raise ValueError()
        if did not in self.records:
            return c.Reply(False, error_code=c.ErrorCode.UNKNOWN_DOWNLOAD)
        record = self.records[did]
        if record.stopping or record.operation_id is not None:
            return c.Reply(False, did, error_code=c.ErrorCode.BUSY)
        if isinstance(command, (c.Start, c.ConfirmRestart)):
            if record.method != 'GET' and record.body is None and record.state != c.State.FINISHED:
                return c.Reply(False, did, error_code=c.ErrorCode.LINK_EXPIRED)
            if not record.terminal and isinstance(command, c.Start):
                return c.Reply(True, did, record.run_id)
            if not record.terminal:
                return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            restart = isinstance(command, c.ConfirmRestart)
            if restart:
                if type(command.run_id) is not int or command.run_id <= 0:
                    raise ValueError()
                if command.run_id != record.run_id or record.error != c.ErrorCode.SOURCE_CHANGED:
                    return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            elif (record.state == c.State.FINISHED or record.error == c.ErrorCode.SOURCE_CHANGED
                  or record.state == c.State.FAILED and record.next_action != c.NextAction.RETRY
                  or record.state == c.State.CANCELLED and not record.keep_parts):
                return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            record.run_id += 1
            record.seq = 0
            record.terminal = False
            record.wanted = True
            record.restart = restart or record.error == c.ErrorCode.CHECKSUM_MISMATCH or record.restart or (record.method != 'GET' and record.run_id > 0)
            record.error = None
            record.next_action = c.NextAction.NONE
            record.state = c.State.QUEUED
            # Reply enters the one ordered mailbox before any run event.
            run_id = record.run_id
            self.actions.append((record, lambda: self._queued(record, run_id)))
            return c.Reply(True, did, record.run_id)
        if isinstance(command, (c.Pause, c.Cancel, c.Remove)):
            if isinstance(command, c.Pause) and record.method != 'GET':
                return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            if isinstance(command, c.Cancel) and type(command.keep_parts) is not bool:
                raise ValueError()
            if isinstance(command, c.Remove) and type(command.delete_files) is not bool:
                raise ValueError()
            if isinstance(command, (c.Pause, c.Cancel)) and record.terminal:
                return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            record.stopping = ('remove_files' if command.delete_files else 'remove') if isinstance(command, c.Remove) else (
                'cancel_keep' if command.keep_parts else 'cancel') if isinstance(command, c.Cancel) else 'pause'
            if record.task:
                record.task._pause_event.set()
            return c.Reply(True, did)
        if isinstance(command, c.SetConnections):
            if type(command.connections) is not int or not 1 <= command.connections <= 32:
                raise ValueError()
            record.connections = command.connections
            self.actions.append((record, lambda: self._save_preferences(record)))
            # Legacy checkpoint layout stays fixed until the next safe run.
            return c.Reply(True, did)
        if isinstance(command, c.SetSpeedLimit):
            if type(command.bytes_per_sec) is not int or command.bytes_per_sec < 0:
                raise ValueError()
            record.speed_limit = command.bytes_per_sec
            self.actions.append((record, lambda: self._save_preferences(record)))
            if record.task:
                record.task.limiter.configure_bps(command.bytes_per_sec)
            return c.Reply(True, did)
        if isinstance(command, c.SetQueue):
            if not isinstance(command.queue, str) or command.queue not in self.queues:
                raise ValueError()
            record.queue = command.queue
            if did in self.views:  # the shown queue follows at once; seq stays (nothing was published)
                self.views[did] = replace(self.views[did], queue=command.queue)
            self.actions.append((record, lambda: self.database.set_queue(record.did, command.queue)))
            return c.Reply(True, did)
        if isinstance(command, c.ChangeUrl):
            if not record.terminal or record.state == c.State.FINISHED or record.state == c.State.CANCELLED and not record.keep_parts:
                return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)
            _url(command.url)
            if type(command.clear_headers) is not bool or command.clear_headers and command.headers_ref is not None:
                raise ValueError()
            reference = self._reference(command.headers_ref)
            headers = {} if command.clear_headers else dict(record.headers)
            reference = (None if command.clear_headers else record.headers_ref) if reference is None else self._claim_headers(
                reference, _url(command.url).hostname)
            self.operation += 1
            record.operation_id = self.operation
            self.actions.append((record, lambda: self._start_url_check(record, command.url, headers, reference)))
            return c.Reply(True, did, operation_id=self.operation)
        return c.Reply(False, did, error_code=c.ErrorCode.UNSUPPORTED)

    def _reference(self, reference):
        if reference is None:
            return None
        if not isinstance(reference, str) or not 0 < len(reference) <= 128:
            raise ValueError()
        return reference

    def _claim_headers(self, reference, host):
        # Compatibility for register_headers(): bind the old one-use handle to
        # the accepted Add/ChangeUrl host only after all command validation.
        if reference in self.headers:
            bound = secret_headers.STORE.put(host, self.headers[reference])
            del self.headers[reference]
            return bound
        return reference

    def _drop_headers(self, record):
        if record.method != 'GET':record.body = None
        if record.headers_ref is not None:
            secret_headers.STORE.drop(record.headers_ref)
            record.headers_ref = None
        if record.task:
            record.task._drop_headers()

    def _env(self, record):
        return c.Envelope(record.did, record.run_id, 0)

    def _queue(self, value):
        self.order += 1
        self.messages.append((self.order, value))

    def _event(self, record, value, terminal=False):
        with self.condition:
            if record.terminal or value.env.run_id != record.run_id:
                return
            if terminal:
                record.terminal = True
                self.pending_progress.pop(record.did, None)
            self._queue(value)

    def _queued(self, record, run_id):
        with self.condition:
            if run_id == record.run_id:
                self._event(record, c.StateChanged(self._env(record), c.State.QUEUED))

    def drain(self):
        """Replies first, then ordered events; at most one Progress/250 ms/job."""
        with self.condition:
            now = self.clock()
            ready = list(self.messages)
            self.messages.clear()
            for did, (order, event) in list(self.pending_progress.items()):
                if now - self.last_progress.get(did, -math.inf) >= .25:
                    ready.append((order, event))
                    del self.pending_progress[did]
            output = []
            for _, value in sorted(ready, key=lambda pair: pair[0]):
                env = getattr(value, 'env', None)
                if env is not None:
                    previous_run, previous_seq = self.sequences.get(env.download_id, (None, 0))
                    seq = previous_seq + 1 if previous_run == env.run_id else 1
                    self.sequences[env.download_id] = (env.run_id, seq)
                    value = replace(value, env=replace(env, seq=seq))
                    view = self.views.get(env.download_id)
                    if view:
                        values = dict(run_id=env.run_id, seq=seq)
                        if isinstance(value, c.Progress):
                            values.update(done_bytes=value.done_bytes, size=value.total_bytes)
                            self.last_progress[env.download_id] = now
                        elif isinstance(value, c.StateChanged):
                            values['state'] = value.state
                            if value.state == c.State.QUEUED:
                                values.update(error=None, next_action=c.NextAction.NONE)
                            if value.done_bytes is not None:
                                values.update(done_bytes=value.done_bytes, size=value.total_bytes)
                        elif isinstance(value, c.Probed):
                            values.update(file_name=value.file_name, size=value.size)
                        elif isinstance(value, c.Finished):
                            values.update(state=c.State.FINISHED, done_bytes=value.size, size=value.size)
                        elif isinstance(value, c.Failed):
                            values.update(state=c.State.FAILED, error=value.code, next_action=value.next_action)
                        self.views[env.download_id] = replace(view, **values)
                elif isinstance(value, c.Removed):
                    self.views.pop(value.download_id, None)
                    self.sequences.pop(value.download_id, None)
                    self.last_progress.pop(value.download_id, None)
                elif isinstance(value, c.UrlChecked) and value.ok:
                    view = self.views.get(value.download_id)
                    record = self.records.get(value.download_id)
                    if view and record:
                        self.views[value.download_id] = replace(view, url_host=_url(record.url).hostname,
                                                               error=record.error, next_action=record.next_action)
                output.append(value)
            self.condition.notify_all()
            return tuple(output)

    def snapshot(self):
        with self.condition:
            return tuple(self.views.values())

    def _insert(self, record):
        if not record.inserted:
            self.database.add_download(_public_url(record.url), record.path.name, str(record.path),
                                       num_connections=record.connections, headers={}, status='Duraklatıldı',
                                       download_id=record.did)
            self.database.set_queue(record.did, record.queue)
            record.inserted = True
            self._save_settings(record)

    def _save_settings(self, record):
        options = self._settings(record)
        if options is not None:
            self.database.set_options(record.did, options)

    def _save_preferences(self, record):
        try:
            self._save_settings(record)
        except (OSError, sqlite3.Error):
            logger.error('Tercihler kaydedilemedi; geçerli oturumda uygulanmaya devam ediyor.')

    def _settings(self, record):
        row = self.database.get_download(record.did)
        if row is None:
            return None
        options = json.loads(row.get('options_json') or '{}')
        options['adapter'] = dict(connections=record.connections, overwrite=record.overwrite, method=record.method,
                                  speed_limit=record.speed_limit, keep_parts=record.keep_parts,
                                  refresh_required=record.refresh_required,
                                  integrity_failure=record.error.value if record.error in (
                                      c.ErrorCode.SOURCE_CHANGED, c.ErrorCode.CHECKSUM_MISMATCH) else None,
                                  failed_run_id=record.run_id, restart_pending=record.restart)
        return options

    def _probed(self, record, task):
        with self.condition:
            if record.operation_id is not None or record.task is not task or task.run_id != record.run_id or record.terminal:
                return
        self.database.update_download_metadata(record.did, task.dest_path.name, str(task.dest_path),
                                               task.filesize, get_category_by_extension(task.dest_path.name))
        self.database.set_source_metadata(record.did, task.source)
        with self.condition:
            if task is not record.task or task.run_id != record.run_id:
                return
            record.path, record.total = task.dest_path, task.filesize or None
            self.pending_progress.pop(record.did, None)
            self._event(record, c.Probed(self._env(record), record.path.name, record.total, task.supports_ranges))
            self._phase(record, task, c.State.DOWNLOADING)

    def _phase(self, record, task, state):
        with self.condition:
            if record.task is task and task.run_id == record.run_id and not record.terminal:
                record.state = state
                self._event(record, c.StateChanged(self._env(record), state))

    def _code(self, task, error=None):
        try:
            return c.ErrorCode(task.error_code if task is not None else getattr(error, 'code', None))
        except (ValueError, TypeError, AttributeError):
            if isinstance(error, requests.RequestException):
                return c.ErrorCode.TRANSIENT_NETWORK
            if isinstance(error, OSError):
                return c.ErrorCode.DISK_FULL if error.errno == errno.ENOSPC else c.ErrorCode.DISK_ERROR
            return c.ErrorCode.INTERNAL_ERROR

    def _failed(self, record, code):
        with self.condition:
            if record.terminal and not (record.run_id == 0 and record.state == c.State.QUEUED):
                return
        if code in (c.ErrorCode.AUTH_REQUIRED, c.ErrorCode.LINK_EXPIRED):
            self._drop_headers(record)
        action = (c.NextAction.CONFIRM_RESTART if code == c.ErrorCode.SOURCE_CHANGED else
                  c.NextAction.CHANGE_URL if code in (c.ErrorCode.AUTH_REQUIRED, c.ErrorCode.LINK_EXPIRED) else
                  c.NextAction.RETRY if code in (c.ErrorCode.TRANSIENT_NETWORK, c.ErrorCode.DISK_FULL,
                                                 c.ErrorCode.CHECKSUM_MISMATCH) else c.NextAction.NONE)
        try:
            options = self._settings(replace(record, error=code))
            if options is not None:
                self.database.set_options(record.did, options)
            self.database.update_download_status(record.did, 'Hata', MESSAGES.get(code, MESSAGES[c.ErrorCode.INTERNAL_ERROR]))
        except (OSError, sqlite3.Error):
            code, action = c.ErrorCode.DISK_ERROR, c.NextAction.NONE
        with self.condition:
            if record.run_id == 0:
                record.terminal = False
            record.state, record.error, record.next_action = c.State.FAILED, code, action
            self._event(record, c.Failed(self._env(record), code, MESSAGES.get(code, MESSAGES[c.ErrorCode.INTERNAL_ERROR]), action), True)

    def _fail_after_stop(self, record, code):
        with self.condition:
            if record.worker and record.worker.is_alive():
                record.error = record.error or code
                record.stopping, record.wanted = 'fail', False
                record.task._pause_event.set()
                return True
        self._failed(record, code)
        return False

    def _start_url_check(self, record, url, headers, reference):
        def check():
            try:
                self._change_url(record, url, headers, reference)
            except Exception as error:
                with self.condition:
                    operation = record.operation_id
                    record.operation_id = None
                    self._queue(c.UrlChecked(record.did, operation, False, self._code(None, error)))
            finally:
                with self.condition:
                    record.probe = None
                if reference is not None and reference != record.headers_ref:
                    secret_headers.STORE.drop(reference)
        worker = threading.Thread(target=check, name='SDM-ChangeUrl', daemon=True)
        self.operations.append(worker)
        worker.start()

    def _change_url(self, record, url, headers, reference):
        operation = record.operation_id
        candidate = _Task(self, replace(record, url=url, headers=headers, headers_ref=reference))
        with self.condition:
            record.probe = candidate
            if self.closed:
                candidate._pause_event.set()
        # Probing is on an operation worker, never submit()/UI. The probe
        # has no callbacks that mutate the original record until validation.
        ok = candidate.inspect_remote_file()
        code = self._code(candidate) if not ok else None
        previous = record.task
        if ok and record.total is not None and candidate.filesize != record.total:
            ok, code = False, c.ErrorCode.SOURCE_CHANGED
        if ok and previous:
            for key in ('ETag', 'Last-Modified'):
                validator = previous.validators.get(key)
                if validator and not (key == 'ETag' and validator.startswith('W/')):
                    if candidate.validators.get(key) != validator:
                        ok, code = False, c.ErrorCode.SOURCE_CHANGED
                    break
        if ok:
            # URL values with signed query parameters never go to SQLite.
            replacement = replace(record, url=url, headers=headers, headers_ref=reference,
                                  refresh_required=bool(headers or reference or urlsplit(url).query),
                                  next_action=c.NextAction.RETRY if record.next_action == c.NextAction.CHANGE_URL else record.next_action)
            options = self._settings(replacement)
            if options is None:
                raise sqlite3.IntegrityError('Görev kaydı bulunamadı')
            self.database.update_adapter_source(record.did, _public_url(url), record.layout_connections or record.connections, options)
            with self.condition:
                previous_ref = record.headers_ref
                record.url, record.headers = url, headers
                record.headers_ref = reference
                record.refresh_required = replacement.refresh_required
                record.next_action = replacement.next_action
            if previous_ref is not None and previous_ref != reference:
                secret_headers.STORE.drop(previous_ref)
        with self.condition:
            record.operation_id = None
            self._queue(c.UrlChecked(record.did, operation, ok, code))

    def _run_task(self, record, task):
        try:
            if record.restart:
                task._cleanup_parts(strict=True)
                self.database.set_source_metadata(record.did, {})
                task.source = {}
                task.saved_source = {}
                record.done = 0
                record.restart = False
                self._save_settings(record)
            task._run()
            if task.status == 'Tamamlandı' and self.settings.get('auto_extract'):
                from archive_tools import extract_completed
                try:
                    extract_completed(task.dest_path, self.settings, task._stopped)
                except Exception:
                    logger.warning('Arşiv çıkarma tamamlanamadı; indirilen dosya korundu.')
        except Exception as error:
            task.status = 'Hata'
            task.error_code = self._code(None, error).value

    def _finish(self, record):
        task = record.task
        stopping = record.stopping
        if stopping == 'pause' and task and task.status == 'Tamamlandı':
            stopping = None
        record.wanted = False
        if stopping == 'fail':
            self._failed(record, record.error or c.ErrorCode.INTERNAL_ERROR)
            return
        if task:
            snap = task.snapshot()
            record.done, record.total = snap['done_bytes'], snap['total_bytes']
        if stopping in ('pause', 'cancel_keep') and task and task.status == 'Hata' and task.error_code in (
                'disk_error', 'disk_full', 'resume_state_invalid'):
            self._failed(record, self._code(task))
            return
        if stopping:
            if stopping.startswith('remove'):
                self._remove(record, stopping == 'remove_files')
                return
            record.keep_parts = stopping == 'cancel_keep'
            self._save_settings(record)
            state = c.State.PAUSED if stopping == 'pause' else c.State.CANCELLED
            if state == c.State.CANCELLED:
                self._drop_headers(record)
            if stopping == 'cancel':
                with pending_delete(self._files(record, False)):
                    self.database.update_download_status(record.did, LEGACY[state])
            else:
                self.database.update_download_status(record.did, LEGACY[state])
            with self.condition:
                record.state = state
                self._event(record, c.StateChanged(self._env(record), state, record.done, record.total), True)
        elif task.status == 'Tamamlandı':
            self._drop_headers(record)
            size = record.path.stat().st_size
            self.database.update_download_status(record.did, 'Tamamlandı', completed=True)
            with self.condition:
                record.state = c.State.FINISHED
                record.headers.clear()
                task.headers.clear()
                self._event(record, c.Finished(self._env(record), str(record.path), size,
                                               self.clock() - record.started_at, task.verified), True)
        else:
            self._failed(record, self._code(task))

    def _files(self, record, include_final):
        task = record.task or _Task(self, record)
        checkpoint = checkpoint_path(record.path, record.did)
        return [checkpoint, checkpoint.with_name(checkpoint.name + '.tmp'), data_path(record.path),
                record.path.with_name(f'{record.path.name}.sdm-{record.did}.temp_final'),
                *(task.get_part_file(i) for i in range(32)),
                *([record.path] if include_final else [])]

    def rename_finished(self, did, path):
        """2.0.5 Kara kutu: a released file got its real name; keep record, view and database in step."""
        path = Path(path)
        with self.condition:
            record = self.records.get(did)
            if record is None or record.state != c.State.FINISHED:
                raise ValueError('Yalnız tamamlanmış indirme yeniden adlandırılır.')
            record.path = path
            self.views[did] = replace(self.views[did], file_name=path.name, folder=str(path.parent))
            total = record.total
        self.database.update_download_metadata(did, path.name, str(path), total or 0,
                                               get_category_by_extension(path.name))

    def removal_paths(self, did):
        with self.condition:
            record = self.records.get(did)
            return self._files(record, True) if record else []

    def _remove(self, record, delete_files):
        # End an active run only after its writers/checkpoint stopped. Removal
        # is then an independent operation; failure cannot reopen that run.
        if not record.terminal:
            previous = record.stopping
            record.stopping = 'pause'
            self._finish(record)
            record.stopping = previous
        self._drop_headers(record)
        try:
            if delete_files:
                with pending_delete(self._files(record, True)):
                    self.database.delete_download(record.did)
                from owned_folders import cleanup_files
                cleanup_files(self._files(record, True))
            else:
                self.database.delete_download(record.did)
        except Exception as error:
            code = c.ErrorCode.DISK_ERROR if isinstance(error, OSError) else c.ErrorCode.INTERNAL_ERROR
            with self.condition:
                self._queue(c.RemoveFailed(record.did, code, MESSAGES[code]))
            return
        with self.condition:
            self.records.pop(record.did, None)
            self._queue(c.Removed(record.did, delete_files))

    def _loop(self):
        while True:
            with self.condition:
                if self.closed:
                    return
                # Pause/cancel still finish while the consumer is idle; new
                # actions/transfers wait rather than growing the event mailbox.
                actions = []
                if len(self.messages) < 1000:
                    for _ in range(min(len(self.actions), 1000 - len(self.messages))):
                        actions.append(self.actions.popleft())
                records = list(self.records.values())
            for record, action in actions:
                try:
                    action()
                except Exception as error:
                    self._fail_after_stop(record, self._code(None, error))
            with self.condition:
                active = sum(bool(r.worker and r.worker.is_alive()) for r in records) + len(self.external_slots)
            priorities = {}
            priority_ready = True
            if active < self.max_concurrent and any(r.wanted and not r.terminal for r in records):
                try:
                    priorities = self.database.get_priorities()
                except sqlite3.Error:
                    priority_ready = False
            records.sort(key=lambda record:(-priorities.get(record.did,0), record.did))
            for record in records:
                try:
                    if record.worker and not record.worker.is_alive() or record.stopping and record.worker is None:
                        self._finish(record)
                        with self.condition:
                            record.worker = None
                            record.stopping = None
                        continue
                    if record.worker and record.worker.is_alive():
                        if record.stopping:
                            continue
                        task = record.task
                        snap = task.snapshot()
                        with self.condition:
                            if not record.terminal and not record.stopping:
                                if record.did not in self.pending_progress:
                                    self.order += 1
                                    order = self.order
                                else:
                                    order = self.pending_progress[record.did][0]
                                self.pending_progress[record.did] = (order, c.Progress(self._env(record), **snap))
                    elif priority_ready and record.wanted and not record.terminal and active < self.max_concurrent and self._queue_ready(record, records) and len(self.messages) < 1000:
                        self._insert(record)
                        if record.restart:
                            record.layout_connections = record.connections
                        if record.layout_connections is None:
                            record.layout_connections = record.connections
                        self.database.update_adapter_source(record.did, _public_url(record.url), record.layout_connections)
                        self._save_settings(record)
                        task = _Task(self, record)
                        if record.path.exists() and not record.overwrite and not recoverable_final(record.path, record.did):
                            raise FileExistsError('Çıktı dosyası zaten var')
                        with self.condition:
                            if record.stopping or record.terminal or self.closed:
                                continue
                            running=[r for r in self.records.values() if r.worker and r.worker.is_alive()]
                            if len(running)+len(self.external_slots)>=self.max_concurrent:continue
                            in_queue=sum(r.queue==record.queue for r in running)+sum(q==record.queue for q in self.external_slots.values())
                            if in_queue>=self.queues[record.queue]['limit']:continue
                            record.task = task
                            record.started_at = self.clock()
                            record.state = c.State.PROBING
                            self._event(record, c.StateChanged(self._env(record), c.State.PROBING))
                            task.status = 'İndiriliyor'
                            thread = threading.Thread(target=self._run_task, args=(record, task), daemon=True)
                            task._worker = record.worker = thread
                            thread.start()
                        active += 1
                except Exception as error:
                    if self._fail_after_stop(record, self._code(None, error)):
                        continue
                    with self.condition:
                        record.worker = None
                        record.stopping = None
                        record.wanted = False
            with self.condition:
                self.condition.wait(.05)

    def _queue_ready(self, record, records):
        with self.condition:
            queue = self.queues.get(record.queue)
            if queue is None or queue['enabled'] and not scheduled_active(queue):
                return False
            count = sum(r.queue == record.queue and bool(r.worker and r.worker.is_alive()) for r in records)
            count += sum(queue_name == record.queue for queue_name in self.external_slots.values())
            return count < queue['limit']

    def close(self):
        if getattr(GLOBAL_LIMITER.enabled, '__self__', None) is self:
            GLOBAL_LIMITER.enabled = lambda: True
        with self.condition:
            records = list(self.records.values())
            for record in records:
                if record.task:
                    record.task._pause_event.set()
                if record.probe:
                    record.probe._pause_event.set()
            self.closed = True
            self.condition.notify_all()
        self.thread.join(5)
        if self.thread.is_alive():
            raise TimeoutError('Görev yöneticisi henüz durmadı')
        with self.condition:
            records = list(self.records.values())
        for record in records:
            if record.worker:
                record.worker.join(25)
                if record.worker.is_alive():
                    raise TimeoutError('İndirme henüz durmadı')
        for worker in self.operations:
            worker.join(25)
            if worker.is_alive():
                raise TimeoutError('Adres denetimi henüz durmadı')
        for record in records:
            self._insert(record)
            if not record.terminal or record.stopping:
                record.stopping = record.stopping or 'pause'
                self._finish(record)
                record.worker = record.stopping = None
            self._save_settings(record)
            self._drop_headers(record)
            record.headers.clear()
            if record.task:
                record.task.headers.clear()
        self.headers.clear()
