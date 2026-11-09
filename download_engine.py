"""
download_engine.py - Core multi-threaded download engine with Range support for SDM.
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import logging
import os
import random
import statistics
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import urllib.parse

import requests
import google_drive
from budget_http import budget_session
from origin_budget import BudgetCancelled
from progress_meter import ProgressMeter
from transfer_control import GLOBAL_LIMITER
from download_checkpoint import checkpoint_path, read_checkpoint, write_checkpoint, read_sparse_checkpoint, ResumeStateError, resume_source
from download_storage import SparseData, data_path, recoverable_final
from download_integrity import (IntegrityError, check_source, check_web_page,
                                decoded_digest, if_range, source_metadata, server_hashes, verify_file)

from utils import (
    clean_filename,
    extract_filename_from_url,
    get_category_by_extension,
    get_unique_filepath,
)

logger = logging.getLogger("SDM.Engine")

CHUNK_SIZE = 64 * 1024  # 64 KB read buffer
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


class TransferFailure(Exception):
    def __init__(self, message, code='transient_network', retryable=True):
        super().__init__(message)
        self.code, self.retryable = code, retryable


class SegmentInfo:
    """Tracks state and progress of an individual segment."""

    def __init__(self, index: int, start_byte: int, end_byte: int):
        self.index = index
        self.start_byte = start_byte
        self.end_byte = end_byte
        self.total_bytes = (end_byte - start_byte + 1) if end_byte >= start_byte else 0
        self.downloaded_bytes = 0
        self.status = "Hazırlanıyor"  # Hazırlanıyor, İndiriliyor, Tamamlandı, Hata, Duraklatıldı
        self.connection_active=False
        self.assigned = False
        self.replaced = threading.Event()
        self.response = None
        self.started_at = self.last_byte_at = 0.
        self.rate = 0.

    @property
    def current_byte(self) -> int:
        return self.start_byte + self.downloaded_bytes

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
            "total_bytes": self.total_bytes,
            "downloaded_bytes": self.downloaded_bytes,
            "progress_percent": (
                (self.downloaded_bytes / self.total_bytes * 100) if self.total_bytes > 0 else 0
            ),
            "status": self.status,
        }


class DownloadTask:
    """Controls and executes a single download operation."""

    def transfer_snapshot(self):
        with self._lock:
            rows=[dict(index=s.index+1,start=s.start_byte,received=s.downloaded_bytes,total=s.total_bytes,active=s.connection_active,state=s.status) for s in self.segments]
        return dict(rows=rows,active_count=sum(row['active'] for row in rows),part_count=len(rows),peak=getattr(self,'_peak_connections',0),method='HTTP Range' if self.supports_ranges else 'Tek HTTP bağlantısı')

    def __init__(
        self,
        download_id: int,
        url: str,
        dest_path: str | Path,
        num_connections: int = 8,
        headers: Optional[Dict[str, str]] = None,
        speed_limit_kbs: int = 0,
        progress_callback: Optional[Callable[[int, int, int, float, float, str], None]] = None,
        segment_callback: Optional[Callable[[int, List[Dict[str, Any]]], None]] = None,
        status_callback: Optional[Callable[[int, str, str], None]] = None,
        metadata_callback: Optional[Callable[[int, str, str, int, str], None]] = None,
        resume_legacy_parts: bool = False,
        headers_ref: Optional[str] = None,
        preserve_server_date: bool = False,
        byte_consumer=None,
        overwrite: bool = False,
        request_method: str = "GET",
        request_body: bytes | None = None,
    ):
        self.download_id = download_id
        self.resume_legacy_parts = resume_legacy_parts
        self.url = url
        self._drive_url = google_drive.download_url(url)
        self.dest_path = Path(dest_path)
        self.num_connections = max(1, min(32, num_connections))
        self.headers = headers or {}
        self.headers_ref = headers_ref
        self.preserve_server_date = preserve_server_date
        self.byte_consumer = byte_consumer
        self.overwrite = overwrite
        self.request_method, self.request_body = request_method, request_body
        self._private_request = headers_ref is not None or self._drive_url is not None or request_method != 'GET'
        self.speed_limit_kbs = speed_limit_kbs

        self.progress_callback = progress_callback
        self.segment_callback = segment_callback
        self.status_callback = status_callback
        self.metadata_callback = metadata_callback

        self.status = "Bekliyor"  # Bekliyor, İndiriliyor, Duraklatıldı, Tamamlandı, Hata, İptal Edildi
        self.error_message = ""
        self.filesize: int = 0
        self.supports_ranges = False
        self.segments: List[SegmentInfo] = []
        self.request_chunk_size=0

        self._pause_event = threading.Event()
        self._cancel_event = threading.Event()
        self._threads: List[threading.Thread] = []
        self._lock = threading.Lock()

        # Speed estimation
        self._speed_samples = collections.deque(maxlen=10)
        self._last_calc_time = time.time()
        self._last_calc_bytes = 0
        self.current_speed = 0.0  # bytes/sec
        self.eta = 0.0  # seconds
        self.meter = ProgressMeter()
        self._report_lock = threading.Lock()
        self._last_report = 0.0
        self._worker = None
        self._lifecycle_lock = threading.Lock()
        self._part_files = {}
        self._durable_bytes = 0
        self._last_checkpoint = 0.0
        self._storage_failed = threading.Event()
        self._fatal_error = threading.Event()
        self.error_code = None
        self._received_remote_byte = False
        self.origin_reservation = None
        self.storage = None
        self.slow_replacements = 0
        self.split_count = 0
        self.source = {}
        self.saved_source = {}
        self.verified = False
        self._verified_ranges = []

    def _create_session(self) -> requests.Session:
        return budget_session(self.num_connections, self._stopped,
                              lambda: self.origin_reservation,
                              lambda: self._received_remote_byte,
                              headers_ref=(lambda: self.headers_ref) if self._private_request else None,
                              consumer=self.byte_consumer)

    def _drop_headers(self):
        if self.headers_ref is not None:
            import secret_headers
            secret_headers.STORE.drop(self.headers_ref)
            self.headers_ref = None

    def _error_text(self, error):
        # Network exceptions can contain request headers. A13 tasks never send
        # raw exception text to logging, legacy callbacks, SQLite or UI events.
        return 'İşlem tamamlanamadı; kaynak sayfadan bağlantıyı yenileyin.' if self._private_request else str(error)

    def _stopped(self):
        return (self._pause_event.is_set() or self._cancel_event.is_set()
                or self._storage_failed.is_set() or self._fatal_error.is_set())

    def _retry_wait(self, failures):
        delay = min(30.0, .5 * 2 ** min(failures - 1, 6) * random.uniform(.75, 1.25))
        deadline = time.monotonic() + delay
        self._retry_started(deadline)
        while not self._stopped():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._pause_event.wait(min(.1, remaining))

    def _retry_started(self, deadline):
        """Observation seam; transport/retry policy stays in this engine."""
        pass

    def _failure_code(self, error, fallback='transient_network'):
        return getattr(error, 'code', None) or fallback

    @staticmethod
    def _check_status(response, expected):
        status = response.status_code
        if status == expected:
            return
        limited = getattr(response, '_sdm_capacity_limited', False)
        if status in (401, 403) and not limited:
            raise TransferFailure(f'HTTP Durum Kodu: {status}', 'auth_required', False)
        if status in (404, 410):
            raise TransferFailure(f'HTTP Durum Kodu: {status}', 'not_found', False)
        if status == 200 and expected == 206 or status == 416:
            raise TransferFailure('Sunucu istenen aralığı sağlamadı', 'source_changed', False)
        retryable = limited or status in (408, 429) or status >= 500
        raise TransferFailure(f'HTTP Durum Kodu: {status}', retryable=retryable)

    def _get_request_headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        req_headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept-Encoding": "identity"}
        req_headers.update(self.headers)
        if extra:
            req_headers.update(extra)
        return req_headers

    def get_part_file(self, segment_idx: int) -> Path:
        return self.dest_path.parent / f"{self.dest_path.name}.sdm-{self.download_id}.part.{segment_idx}"

    def _get_response(self, session, headers, timeout=20, probe=False):
        if self._drive_url is not None:
            if probe:
                return google_drive.probe(session, self._drive_url, headers, self._stopped)
            return google_drive.request(session, self.url, headers, self._stopped, timeout)
        return session.get(self.url, headers=headers, stream=True, timeout=timeout, allow_redirects=True)

    def inspect_remote_file(self) -> bool:
        """Fetch headers to determine Content-Length, filename, and Accept-Ranges."""
        session = self._create_session()
        resp = None
        try:
            source_error = None
            try:
                previous = resume_source(checkpoint_path(self.dest_path, self.download_id))
                if previous:
                    previous = dict(self.saved_source, **previous)
            except ResumeStateError as error:
                # Legacy non-Range downloads already restart at zero. Do not
                # trust corrupt metadata, but discover the transport first.
                previous, source_error = {}, error
            req_headers = self._get_request_headers({"Range": "bytes=0-0"})
            if if_range(previous):
                req_headers['If-Range'] = if_range(previous)
            for attempt in range(1, 4):
                try:
                    resp = self._get_response(session, req_headers, timeout=15, probe=True)
                    if previous and resp.status_code == 200:
                        raise IntegrityError('source_changed')
                    self._check_status(resp, 206 if resp.status_code == 206 else 200)
                    break
                except (requests.RequestException, TransferFailure) as error:
                    if isinstance(error, TransferFailure) and not error.retryable or attempt == 3:
                        raise
                    self._retry_wait(attempt)
                    if self._stopped():
                        return False

            # Check range support
            if resp.status_code == 206:
                if source_error is not None:
                    raise source_error
                self.supports_ranges = True
                content_range = resp.headers.get("Content-Range", "")
                if "/" in content_range:
                    try:
                        self.filesize = int(content_range.split("/")[-1])
                    except ValueError:
                        self.filesize = 0
            else:
                self.supports_ranges = resp.headers.get("Accept-Ranges", "").lower() == "bytes"
                self.filesize = int(resp.headers.get("Content-Length", 0))

            current = source_metadata(resp.headers, self.filesize,
                                      resp.status_code == 200 or self.filesize == 1)
            check_source(previous, current)
            # Keep an earlier announced object digest when a resumed server
            # omits it; a successful resume must still verify those bytes.
            self.source = dict(current, hashes=dict(previous.get('hashes', {}), **current['hashes']))
            # Detect Content-Disposition filename
            cd = resp.headers.get("Content-Disposition")
            inferred_filename = extract_filename_from_url(resp.url or self.url, cd)
            if self._drive_url and not cd:
                inferred_filename = google_drive.export_filename(self._drive_url) or inferred_filename

            # If current dest_path is generic or doesn't match inferred, update it
            if (inferred_filename and not checkpoint_path(self.dest_path,self.download_id).exists()
                    and not data_path(self.dest_path).exists()
                    and (self.dest_path.name == "download" or not self.dest_path.suffix)):
                new_dest = get_unique_filepath(self.dest_path.parent, inferred_filename)
                self.dest_path = new_dest
                if self.metadata_callback:
                    category = get_category_by_extension(new_dest.name)
                    self.metadata_callback(self.download_id, new_dest.name, str(new_dest), self.filesize, category)

            check_web_page(self.dest_path, resp.headers.get('Content-Type', ''))

            # The probe's first byte establishes a successful connection before
            # additional workers can classify a refusal as a capacity signal.
            self._received_remote_byte = bool(next(resp.iter_content(chunk_size=1), b''))
            self.url = resp.url or self.url
            resp.close()
            from file_tools import ensure_space
            if self.filesize:
                state = checkpoint_path(self.dest_path, self.download_id)
                existing = sum(row['downloaded_bytes'] for row in (read_sparse_checkpoint(state, self.filesize) or [])) if self.supports_ranges else 0
                ensure_space(self.dest_path,self.filesize,1,existing)
            return True
        except Exception as e:
            self.error_message = self._error_text(e)
            logger.error('Error inspecting remote file: %s', self.error_message)
            self.error_code = self._failure_code(e)
            return False
        finally:
            if resp is not None:
                resp.close()
            session.close()

    def start(self, only_if_queued=False) -> None:
        """Start or resume the download in a worker thread."""
        with self._lifecycle_lock:
            if self._worker and self._worker.is_alive():return False
            if only_if_queued and self.status != 'Bekliyor':return False
            self._pause_event.clear()
            self._cancel_event.clear()
            self.status = 'İndiriliyor'
            worker=threading.Thread(target=self._run,name=f'Download-{self.download_id}',daemon=True)
            self._worker=worker
        self._notify_status('İndiriliyor')
        with self._lifecycle_lock:
            if self.status!='İndiriliyor' or self._pause_event.is_set() or self._cancel_event.is_set():return False
            worker.start()
        return True

    def pause(self) -> None:
        """Pause the download gracefully."""
        with self._lifecycle_lock:
            self._pause_event.set()
            self.status = "Duraklatıldı"
        self._notify_status("Duraklatıldı")

    def cancel(self) -> None:
        """Cancel the download and clean up temporary segment files."""
        with self._lifecycle_lock:
            self._cancel_event.set()
            self._pause_event.set()
            self.status = "İptal Edildi"
        self._drop_headers()
        self._notify_status("İptal Edildi")
        if not self._worker or not self._worker.is_alive():
            self._cleanup_parts()

    def _cleanup_parts(self, strict=False) -> None:
        """Remove temporary part files."""
        # Remove the checkpoint first: a crash during cleanup cannot leave a
        # resume record claiming data from parts already deleted.
        checkpoint = checkpoint_path(self.dest_path, self.download_id)
        if self.storage is not None:
            self.storage.close()
        checkpoint.unlink(missing_ok=True)
        checkpoint.with_name(checkpoint.name + '.tmp').unlink(missing_ok=True)
        data_path(self.dest_path).unlink(missing_ok=True)
        for i in range(32):
            pf = self.get_part_file(i)
            if pf.exists():
                try:
                    pf.unlink()
                except OSError:
                    if strict:
                        raise
                    logger.warning("Geçici indirme parçası silinemedi: %s", pf)

    def _notify_status(self, status: str, error: str = "") -> None:
        if self.status_callback:
            try:
                self.status_callback(self.download_id, status, error or self.error_message)
            except Exception as e:
                logger.debug(f"Status callback error: {e}")

    def _checkpoint(self, force=False):
        """Hold writers while syncing data, then atomically commit its positions."""
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_checkpoint < 2.0:
                return
            rows = [s.to_dict() for s in self.segments]
            if self.storage is not None:
                self.storage.sync()
                write_checkpoint(checkpoint_path(self.dest_path, self.download_id), self.filesize, rows, version=2, source=self.source)
            else:
                for segment in self.segments:
                    handle = self._part_files.get(segment.index)
                    if handle is not None:
                        handle.flush()
                        os.fsync(handle.fileno())
                    else:
                        part = self.get_part_file(segment.index)
                        if part.exists():
                            with open(part, 'r+b') as handle:
                                os.fsync(handle.fileno())
                        elif segment.downloaded_bytes:
                            raise OSError('İndirme parçası kayboldu; devam kaydı yazılmadı.')
                write_checkpoint(checkpoint_path(self.dest_path, self.download_id),
                                 self.filesize, rows)
            self._durable_bytes = sum(row['downloaded_bytes'] for row in rows)
            self._last_checkpoint = now

    def _notify_progress(self, force=False) -> None:
        with self._report_lock:
            now = time.monotonic()
            if not force and now - self._last_report < 0.5 and self.status == 'İndiriliyor':
                return
            if self.status != 'Tamamlandı':
                self._checkpoint(force=force)
            self._last_report = now
            # Live speed/segment details remain live. The legacy progress callback
            # also persists to SQLite, so its byte count must be durable.
            with self._lock:
                total_downloaded = self._durable_bytes
                live_downloaded = sum(s.downloaded_bytes for s in self.segments)
            self.current_speed, self.eta = self.meter.update(live_downloaded, self.filesize)

        if self.progress_callback:
            try:
                self.progress_callback(
                    self.download_id,
                    total_downloaded,
                    self.filesize,
                    self.current_speed,
                    self.eta,
                    self.status,
                )
            except Exception as e:
                logger.debug(f"Progress callback error: {e}")

        if self.segment_callback:
            try:
                segment_data = [s.to_dict() for s in self.segments]
                self.segment_callback(self.download_id, segment_data)
            except Exception as e:
                logger.debug(f"Segment callback error: {e}")

    def _run(self) -> None:
        try:
            self._storage_failed.clear()
            self._fatal_error.clear()
            self.error_code = None
            if self.request_method != 'GET':
                self._run_request()
                return
            # 1. Inspect remote file if not already known
            if self.filesize <= 0:
                if not self.inspect_remote_file():
                    if self._cancel_event.is_set() or self._pause_event.is_set():
                        self.status='İptal Edildi' if self._cancel_event.is_set() else 'Duraklatıldı'
                        self._notify_status(self.status)
                        return
                    self.status = "Hata"
                    self._notify_status("Hata", self.error_message or "Sunucuya bağlanılamadı")
                    return

            if self._cancel_event.is_set() or self._pause_event.is_set():
                self.status='İptal Edildi' if self._cancel_event.is_set() else 'Duraklatıldı'
                self._notify_status(self.status)
                return
            # Ensure parent folder exists
            self.dest_path.parent.mkdir(parents=True, exist_ok=True)

            # 2. Divide into segments
            if not self.supports_ranges or self.filesize <= 0 or self.num_connections <= 1:
                # Fallback to single connection
                num_parts = 1
                self.segments = [SegmentInfo(0, 0, max(0, self.filesize - 1))]
            else:
                num_parts = min(self.num_connections, self.filesize)
                part_size = self.filesize // num_parts
                self.segments = []
                for i in range(num_parts):
                    start = i * part_size
                    end = (start + part_size - 1) if (i < num_parts - 1) else (self.filesize - 1)
                    self.segments.append(SegmentInfo(i, start, end))

            self._prepare_storage()
            if self._recovered_final:
                self._verification_started()
                self.verified = verify_file(self.dest_path, self.source.get('hashes', {}), self._stopped)
                if self._stopped():
                    return
                self.status = 'Tamamlandı'
                self._durable_bytes = self.filesize
                self._cleanup_parts()
                self._notify_progress()
                self._notify_status(self.status)
                return
            self._check_resume_overlap()
            self._checkpoint(force=True)
            self.meter.reset(sum(s.downloaded_bytes for s in self.segments))
            self._threads = [threading.Thread(target=self._segment_worker,
                name=f'Segment-{self.download_id}-{i}', daemon=True) for i in range(num_parts)]
            for worker in self._threads:
                worker.start()
            while any(worker.is_alive() for worker in self._threads):
                if self._stopped():
                    for segment in self.segments:
                        self._interrupt_response(segment.response)
                else:
                    self._retire_slow()
                    with self._lock:
                        assignable = any(not s.assigned and s.status != 'Hata' and s.current_byte <= s.end_byte for s in self.segments)
                        splittable = self.supports_ranges and any(s.connection_active and s.end_byte+1-s.current_byte >= 2*512*1024 for s in self.segments)
                    if assignable or splittable:
                        living = sum(worker.is_alive() for worker in self._threads)
                        for _ in range(max(0, self._connection_target()-living)):
                            worker = threading.Thread(target=self._segment_worker, daemon=True)
                            self._threads.append(worker)
                            worker.start()
                for worker in self._threads:
                    worker.join(.025)

            if self._cancel_event.is_set():
                self.status = "İptal Edildi"
                self._notify_status("İptal Edildi")
                self._cleanup_parts()
                return

            if self._storage_failed.is_set():
                raise OSError(self.error_message)
            if self._fatal_error.is_set():
                raise TransferFailure(self.error_message, self.error_code, False)
            self._notify_progress(force=True)

            if self._pause_event.is_set():
                self.status = "Duraklatıldı"
                self._notify_status("Duraklatıldı")
                return

            # Check if all segments are completed
            all_done = True
            for s in self.segments:
                if s.status != "Tamamlandı":
                    all_done = False
                    break

            if not all_done:
                if not self.error_message:
                    self.error_message = "Parçaların tümü indirilemedi."
                self.status = "Hata"
                self._notify_status("Hata", self.error_message)
                return

            self._finalize_storage()
            if self._stopped():
                self.status = 'İptal Edildi' if self._cancel_event.is_set() else 'Duraklatıldı'
                self._notify_status(self.status)
                return
            self._cleanup_parts()
            self.status = "Tamamlandı"
            self._notify_progress()
            self._notify_status("Tamamlandı")

        except Exception as e:
            if self._private_request:
                logger.error('Download task %s failed; refresh the source page.', self.download_id)
            else:
                logger.exception(f"Unexpected error in download task {self.download_id}: {e}")
            self.status = "İptal Edildi" if self._cancel_event.is_set() else "Hata"
            self.error_message = self._error_text(e)
            fallback = 'disk_error' if isinstance(e, OSError) else 'transient_network'
            self.error_code = self._failure_code(e, self.error_code or fallback)
            self._notify_status(self.status, self.error_message)
        finally:
            self.request_body = None
            if self.storage is not None:
                self.storage.close()
            if (self.status in ('Tamamlandı', 'İptal Edildi') or self._cancel_event.is_set()
                    or self.error_code in ('auth_required', 'link_expired')):
                self._drop_headers()
            if self._cancel_event.is_set():
                self._cleanup_parts()
                self.dest_path.with_name(f'{self.dest_path.name}.sdm-{self.download_id}.temp_final').unlink(missing_ok=True)

    def _request_probed(self):
        pass  # observation hook shared with the contract adapter.

    def _run_request(self):
        # One intentional form request. No probe, automatic replay, Range or resume.
        if self.request_method != 'POST' or self.request_body is None:
            raise TransferFailure('İstek yeniden yapıştırılmalı.', 'link_expired', False)
        with self._create_session() as session:
            response = session.request('POST', self.url, data=self.request_body,
                headers=self._get_request_headers(), stream=True, timeout=20, allow_redirects=False)
            with response:
                self._check_status(response, 200)
                size = response.headers.get('Content-Length', '')
                self.filesize = int(size) if size.isdecimal() else 0
                self.supports_ranges = False
                self.source = source_metadata(response.headers, self.filesize or None, full_body=True)
                check_web_page(self.dest_path, response.headers.get('Content-Type', ''))
                self._request_probed()
                self.segments = [SegmentInfo(0, 0, self.filesize-1)]
                self._prepare_storage()
                segment = self.segments[0]
                segment.status = 'İndiriliyor';segment.connection_active = True
                segment.started_at = segment.last_byte_at = time.monotonic()
                try:
                    for data in response.iter_content(65536):
                        if self._stopped():
                            self.status = 'İptal Edildi' if self._cancel_event.is_set() else 'Duraklatıldı'
                            return
                        if not data:continue
                        if self.filesize and segment.current_byte+len(data)>self.filesize:
                            raise TransferFailure('Yanıt boyutu geçersiz.', 'protocol_error', False)
                        self.storage.write(segment.current_byte, data)
                        segment.downloaded_bytes += len(data)
                        segment.last_byte_at = time.monotonic()
                        GLOBAL_LIMITER.consume(len(data), self._stopped)
                        self._notify_progress()
                finally:
                    segment.connection_active = False
                if self.filesize and segment.downloaded_bytes != self.filesize:
                    raise TransferFailure('Yanıt tamamlanamadı.', 'transient_network', False)
                if not self.filesize:
                    self.filesize = segment.downloaded_bytes
                    segment.end_byte = self.filesize-1;segment.total_bytes = self.filesize
                segment.status = 'Tamamlandı'
                self._checkpoint(force=True)
                self._finalize_storage()
                if self._stopped():return
                self._cleanup_parts()
                self.status = 'Tamamlandı';self._notify_progress(force=True)

    def _prepare_storage(self):
        self._recovered_final = False
        if self.overwrite and (self.dest_path.is_symlink() or self.dest_path.exists() and not self.dest_path.is_file()):
            raise FileExistsError('Çıktı sıradan bir dosya değil; dosyalar korundu.')
        if self.dest_path.exists() and not self.overwrite and not recoverable_final(self.dest_path, self.download_id):
            raise FileExistsError('Çıktı dosyası zaten var; dosyalar korundu.')
        path = checkpoint_path(self.dest_path, self.download_id)
        rows = read_sparse_checkpoint(path, self.filesize) if self.supports_ranges else None
        self.storage = SparseData(self.dest_path)
        if rows is not None:
            self.segments = [SegmentInfo(row['index'], row['start_byte'], row['end_byte']) for row in rows]
            for segment, row in zip(self.segments, rows):
                segment.downloaded_bytes = row['downloaded_bytes']
                if self.filesize and segment.downloaded_bytes == segment.total_bytes:
                    segment.status = 'Tamamlandı'
            if not self.storage.path.exists():
                if (not self.overwrite and self.filesize and all(s.downloaded_bytes == s.total_bytes for s in self.segments)
                        and self.dest_path.exists() and self.dest_path.stat().st_size == self.filesize):
                    self._recovered_final = True
                    return
                raise ResumeStateError('Devam dosyası bulunamadı; kayıt korundu.')
            self.storage.open(self.filesize, existing=True)
            return
        positions = read_checkpoint(path, self.filesize, self.segments) if self.supports_ranges else None
        sources = []
        for segment in self.segments:
            source = self.get_part_file(segment.index)
            legacy = self.dest_path.with_name(f'{self.dest_path.name}.part.{segment.index}')
            if self.resume_legacy_parts and not source.exists() and legacy.exists():
                source = legacy
            size = source.stat().st_size if source.exists() else 0
            done = positions[segment.index] if positions is not None else size
            if not self.supports_ranges:
                done = 0
            if done and (not source.exists() or size < done) or segment.total_bytes and done > segment.total_bytes:
                raise ResumeStateError('Eski indirme parçası geçersiz; dosyalar korundu.')
            segment.downloaded_bytes = done
            if self.filesize and done == segment.total_bytes:
                segment.status = 'Tamamlandı'
            sources.append((source, segment))
        if self.storage.path.exists() and (self.supports_ranges and positions is None or not path.exists()):
            raise ResumeStateError('Kayıtsız devam dosyası var; kullanıcı onayı gerekli.')
        self.storage.open(self.filesize, existing=self.storage.path.exists())
        if not self.supports_ranges:
            self.storage.handle.truncate(self.filesize)
        # The v1 record and old files remain intact until fsync + v2 publication.
        for source, segment in sources:
            if segment.downloaded_bytes:
                with open(source, 'rb') as handle:
                    left, offset = segment.downloaded_bytes, segment.start_byte
                    while left:
                        data = handle.read(min(1024*1024, left))
                        if not data:
                            raise ResumeStateError('Eski parça okunamadı; dosyalar korundu.')
                        self.storage.write(offset, data)
                        offset += len(data)
                        left -= len(data)
        self._checkpoint(force=True)
        for source, _ in sources:
            source.unlink(missing_ok=True)

    def _finalize_storage(self):
        self._verification_started()
        with self._lock:
            self.storage.sync()
            expected = self.filesize or sum(s.downloaded_bytes for s in self.segments)
            if self.storage.path.stat().st_size != expected:
                raise OSError('Dosya boyutu doğrulanamadı; çıktı yayımlanmadı.')
            self.storage.handle.seek(0)
            check_web_page(self.dest_path, prefix=self.storage.handle.read(512))
        # Writers have all joined. Keep snapshots/commands responsive while
        # reading a large file; deletion still waits for this worker to stop.
        self.verified = verify_file(self.storage.path, self.source.get('hashes', {}), self._stopped)
        if not self.verified:
            position = 0
            for start, end in sorted(self._verified_ranges):
                if start > position:
                    break
                position = max(position, end)
            self.verified = expected > 0 and position >= expected
        with self._lock:
            if self._stopped():
                return
            self.storage.close()
            if not self._cancel_event.is_set():
                if self.preserve_server_date:
                    from download_dates import apply_server_date
                    apply_server_date(self.storage.path, self.source.get('last_modified'))
                if self.overwrite:
                    from download_destination import publish_replacement
                    publish_replacement(self.storage.path, self.dest_path)
                else:
                    from download_destination import publish_new
                    publish_new(self.storage.path, self.dest_path)

    def _verification_started(self):
        """Adapter observation hook; no UI dependency."""
        pass

    def _check_resume_overlap(self):
        if not self.supports_ranges:
            return
        with self._create_session() as session:
            for segment in self.segments:
                if self._stopped():
                    raise BudgetCancelled()
                if not segment.downloaded_bytes:
                    continue
                end = segment.current_byte-1
                start = max(segment.start_byte, end+1-64*1024)
                headers = self._get_request_headers({'Range': f'bytes={start}-{end}'})
                if if_range(self.source):
                    headers['If-Range'] = if_range(self.source)
                with self._get_response(session, headers) as response:
                    self._check_status(response, 206)
                    if response.headers.get('Content-Range') != f'bytes {start}-{end}/{self.filesize}':
                        raise IntegrityError('source_changed')
                    check_source(self.source, source_metadata(response.headers, self.filesize))
                    remote = bytearray()
                    for block in response.iter_content(64*1024):
                        remote.extend(block)
                        if len(remote) > end-start+1:
                            raise IntegrityError('source_changed')
                    if response.headers.get('Content-MD5'):
                        expected = decoded_digest(response.headers['Content-MD5'].strip(), 16)
                        if not hmac.compare_digest(hashlib.md5(remote).hexdigest(), expected):
                            raise IntegrityError('checksum_mismatch')
                    with self._lock:
                        self.storage.handle.seek(start)
                        local = self.storage.handle.read(end-start+1)
                    if remote != local:
                        raise IntegrityError('source_changed')

    def _split_segment(self):
        candidates = [s for s in self.segments if s.assigned and s.connection_active and
                      s.end_byte+1-s.current_byte >= 2*512*1024]
        if not candidates or not self.supports_ranges:
            return None
        donor = max(candidates, key=lambda s: s.end_byte+1-s.current_byte)
        middle = ((donor.current_byte+donor.end_byte+1)//2)//4096*4096
        if middle-donor.current_byte < 512*1024 or donor.end_byte+1-middle < 512*1024:
            return None
        child = SegmentInfo(max(s.index for s in self.segments)+1, middle, donor.end_byte)
        donor.end_byte = middle-1
        donor.total_bytes = middle-donor.start_byte
        self.segments.append(child)
        self.split_count += 1
        return child

    def _connection_target(self):
        return self.num_connections

    def _segment_worker(self):
        while not self._stopped():
            with self._lock:
                segment = next((s for s in self.segments if not s.assigned and s.status != 'Hata'
                    and (not self.filesize and s.status != 'Tamamlandı'
                         or self.filesize and s.current_byte <= s.end_byte)), None)
                if segment is None:
                    segment = self._split_segment()
                if segment is None:
                    return
                segment.assigned = True
                segment.replaced.clear()
            try:
                self._download_segment(segment)
            except Exception as error:
                self.error_message = self._error_text(error)
                self.error_code = self._failure_code(error, 'internal_error')
                self._fatal_error.set()
                segment.status = 'Hata'
            finally:
                with self._lock:
                    segment.assigned = False

    def _retire_slow(self):
        if not self.supports_ranges:
            return
        now = time.monotonic()
        victims = []
        with self._lock:
            active = [s for s in self.segments if s.connection_active and not s.replaced.is_set()]
            rates = [s.rate for s in active if now-s.started_at >= 1.5 and s.rate > 0]
            if len(rates) < 2:
                return
            median = statistics.median(rates)
            for segment in active:
                effective = segment.rate if now-segment.last_byte_at < 1 else 0
                if (now-segment.started_at >= 1.5 and effective < median/4
                        and segment.end_byte+1-segment.current_byte >= 512*1024):
                    segment.replaced.set()
                    victims.append(segment.response)
                    self.slow_replacements += 1
        for response in victims:
            self._interrupt_response(response)

    @staticmethod
    def _interrupt_response(response):
        if response is not None:
            try:
                import socket
                response.raw._fp.fp.raw._sock.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError):
                pass

    def _download_segment(self, segment: SegmentInfo) -> None:
        segment.status = 'İndiriliyor'
        session = self._create_session()
        failures = 0
        best_received = segment.downloaded_bytes
        try:
            while failures < 3 and not self._stopped():
                before = segment.downloaded_bytes
                try:
                    if not self.supports_ranges and failures:
                        with self._lock:
                            segment.downloaded_bytes = 0
                            self.storage.handle.truncate(self.filesize)
                    with self._lock:
                        start, request_end = segment.current_byte, segment.end_byte
                    if self.filesize and start > request_end:
                        segment.status = 'Tamamlandı'
                        return
                    headers = self._get_request_headers()
                    if self.supports_ranges:
                        if self.request_chunk_size:
                            request_end = min(request_end, start+self.request_chunk_size-1)
                        headers['Range'] = f'bytes={start}-{request_end}'
                        if if_range(self.source):
                            headers['If-Range'] = if_range(self.source)
                    with self._get_response(session, headers) as response:
                        self._check_status(response, 206 if self.supports_ranges else 200)
                        check_source(self.source, source_metadata(response.headers, self.filesize))
                        check_web_page(self.dest_path, response.headers.get('Content-Type', ''))
                        full_body = not self.supports_ranges or start == 0 and request_end == self.filesize-1
                        announced = server_hashes(response.headers, full_body)
                        body_hash = hashlib.md5() if response.headers.get('Content-MD5') else None
                        if body_hash is not None:
                            body_expected = decoded_digest(response.headers['Content-MD5'].strip(), 16)
                        received = 0
                        body_complete = False
                        first_chunk = start == 0
                        with self._lock:
                            for name, digest in announced.items():
                                old = self.source.setdefault('hashes', {}).get(name)
                                if old is not None and old != digest:
                                    raise IntegrityError('checksum_mismatch')
                                self.source['hashes'][name] = digest
                        if self.supports_ranges and response.headers.get('Content-Range') != f'bytes {start}-{request_end}/{self.filesize}':
                            raise TransferFailure('Geçersiz Content-Range yanıtı', 'source_changed', False)
                        length = response.headers.get('Content-Length')
                        if self.supports_ranges and length is not None and int(length) != request_end-start+1:
                            raise TransferFailure('Geçersiz parça boyutu', 'source_changed', False)
                        with self._lock:
                            segment.connection_active = True
                            segment.response = response
                            segment.started_at = segment.last_byte_at = time.monotonic()
                            segment.started_bytes = segment.downloaded_bytes
                            segment.rate = 0.
                            self._peak_connections = max(getattr(self, '_peak_connections', 0), sum(s.connection_active for s in self.segments))
                        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                            if self._stopped() or segment.replaced.is_set():
                                break
                            if not chunk:
                                continue
                            if first_chunk:
                                check_web_page(self.dest_path, prefix=chunk)
                                first_chunk = False
                            received += len(chunk)
                            if body_hash is not None:
                                body_hash.update(chunk)
                            with self._lock:
                                now = time.monotonic()
                                allowed = segment.end_byte+1-segment.current_byte if self.filesize else len(chunk)
                                data = chunk[:max(0, allowed)]
                                if data:
                                    self.storage.write(segment.current_byte, data)
                                    segment.downloaded_bytes += len(data)
                                    segment.rate = (segment.downloaded_bytes-segment.started_bytes)/max(.000001, now-segment.started_at)
                                    segment.last_byte_at = now
                                finished = self.filesize and segment.current_byte > segment.end_byte
                            self._received_remote_byte = True
                            if segment.downloaded_bytes > best_received:
                                best_received = segment.downloaded_bytes
                                failures = 0
                            self._notify_progress()
                            GLOBAL_LIMITER.consume(len(data), self._stopped)
                            if finished:
                                break
                        else:
                            body_complete = True
                        if body_hash is not None and (body_complete or self.supports_ranges and received == request_end-start+1):
                            if not hmac.compare_digest(body_hash.hexdigest(), body_expected):
                                raise IntegrityError('checksum_mismatch')
                            with self._lock:
                                self._verified_ranges.append((start, min(start+received, segment.end_byte+1)))
                    if self._stopped() or segment.replaced.is_set():
                        segment.status = 'Hazırlanıyor' if segment.replaced.is_set() else 'Duraklatıldı'
                        return
                    if not self.filesize or segment.current_byte > segment.end_byte:
                        segment.status = 'Tamamlandı'
                        return
                    if self.request_chunk_size and segment.current_byte > request_end:
                        continue
                    raise requests.RequestException('İndirme parçası eksik')
                except BudgetCancelled:
                    return
                except Exception as error:
                    if segment.replaced.is_set():
                        segment.status = 'Hazırlanıyor'
                        return
                    if isinstance(error, OSError) and not isinstance(error, requests.RequestException):
                        self.error_code = 'disk_full' if getattr(error, 'errno', None) == 28 else 'disk_error'
                        self._storage_failed.set()
                    elif isinstance(error, TransferFailure) and not error.retryable or not isinstance(error, (TransferFailure, requests.RequestException)):
                        self.error_code = self._failure_code(error)
                        self._fatal_error.set()
                    else:
                        failures += 1
                        if failures < 3:
                            self._retry_wait(failures)
                            continue
                        self.error_code = 'transient_network'
                    self.error_message = self._error_text(error)
                    segment.status = 'Hata'
                    return
                finally:
                    with self._lock:
                        segment.connection_active = False
                        segment.response = None
        finally:
            session.close()



class DownloadEngine:
    """Manages concurrent downloads, task queue, and lifecycle."""

    def __init__(self, max_concurrent: int = 3, default_connections: int = 8, speed_limit_kbs: int = 0):
        GLOBAL_LIMITER.configure(speed_limit_kbs)
        self.max_concurrent = max_concurrent
        self.default_connections = default_connections
        self.speed_limit_kbs = speed_limit_kbs
        self.tasks: Dict[int, DownloadTask] = {}
        self._lock = threading.Lock()
        self._active_downloads: Dict[int, DownloadTask] = {}
        self._dispatcher_thread: Optional[threading.Thread] = None
        self._stop_dispatcher = threading.Event()
        self.external_active_count = lambda: 0

    def start_engine(self) -> None:
        self._stop_dispatcher.clear()
        if self._dispatcher_thread is None or not self._dispatcher_thread.is_alive():
            self._dispatcher_thread = threading.Thread(
                target=self._dispatcher_loop, name="DownloadDispatcher", daemon=True
            )
            self._dispatcher_thread.start()

    def stop_engine(self) -> None:
        self._stop_dispatcher.set()
        with self._lock:
            tasks=list(self.tasks.values())
        for task in tasks:
            if task.status == "İndiriliyor":task.pause()

    def _dispatcher_loop(self) -> None:
        """Periodically check for queued downloads and start them up to max_concurrent."""
        while not self._stop_dispatcher.is_set():
            external_active=self.external_active_count()
            with self._lock:
                active_count=external_active+sum(t.status in ('İndiriliyor','Birleştiriliyor') for t in self.tasks.values())
                tasks=sorted([task for task in self.tasks.values() if task.status=='Bekliyor'],key=lambda t:(-getattr(t,'priority',0),t.download_id))[:max(0,self.max_concurrent-active_count)]
            for task in tasks:
                if self._stop_dispatcher.is_set():break
                with self._lock:current=self.tasks.get(task.download_id)
                if current is not task:continue
                task.speed_limit_kbs=self.speed_limit_kbs
                task.start(only_if_queued=True)
            self._stop_dispatcher.wait(.5)

    def add_task(
        self,
        download_id: int,
        url: str,
        dest_path: str | Path,
        num_connections: Optional[int] = None,
        headers: Optional[Dict[str, str]] = None,
        auto_start: bool = True,
        progress_callback: Optional[Callable] = None,
        segment_callback: Optional[Callable] = None,
        status_callback: Optional[Callable] = None,
        metadata_callback: Optional[Callable] = None,
        resume_legacy_parts: bool = False,
        headers_ref: Optional[str] = None,
    ) -> DownloadTask:
        """Register a new download task."""
        conns = num_connections if num_connections is not None else self.default_connections
        task = DownloadTask(
            download_id=download_id,
            url=url,
            dest_path=dest_path,
            num_connections=conns,
            headers=headers,
            speed_limit_kbs=self.speed_limit_kbs,
            progress_callback=progress_callback,
            segment_callback=segment_callback,
            status_callback=status_callback,
            metadata_callback=metadata_callback,
            resume_legacy_parts=resume_legacy_parts,
            headers_ref=headers_ref,
        )
        with self._lock:
            self.tasks[download_id] = task

        if auto_start:
            task.status = "Bekliyor"
        else:
            task.status = "Duraklatıldı"

        return task

    def resume_task(self, download_id: int) -> bool:
        with self._lock:
            task = self.tasks.get(download_id)
            if task and task._worker and task._worker.is_alive():
                return False
            if task and task.status in ("Duraklatıldı", "Hata", "Bekliyor"):
                task.status = "Bekliyor"
                return True
        return False

    def pause_task(self, download_id: int) -> bool:
        with self._lock:
            task = self.tasks.get(download_id)
        if task and task.status in ("İndiriliyor", "Bekliyor"):
            task.pause()
            return True
        return False

    def cancel_task(self, download_id: int) -> bool:
        with self._lock:
            task = self.tasks.get(download_id)
        if task:
            task.cancel()
            return True
        return False

    def remove_task(self, download_id: int) -> None:
        with self._lock:
            task = self.tasks.pop(download_id, None)
        if task:task.cancel()

    def get_task(self, download_id: int) -> Optional[DownloadTask]:
        with self._lock:
            return self.tasks.get(download_id)

    def get_total_speed(self) -> float:
        with self._lock:
            return sum(t.current_speed for t in self.tasks.values() if t.status == "İndiriliyor")

    def get_active_count(self) -> int:
        with self._lock:
            return sum(1 for t in self.tasks.values() if t.status in ('İndiriliyor','Birleştiriliyor'))
