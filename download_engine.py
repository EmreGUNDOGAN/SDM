"""
download_engine.py - Core multi-threaded download engine with Range support for SDM.
"""
from __future__ import annotations

import collections
import logging
import os
import random
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import urllib.parse

import requests
from budget_http import budget_session
from origin_budget import BudgetCancelled
from progress_meter import ProgressMeter
from transfer_control import GLOBAL_LIMITER
from download_checkpoint import checkpoint_path, read_checkpoint, write_checkpoint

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
    ):
        self.download_id = download_id
        self.resume_legacy_parts = resume_legacy_parts
        self.url = url
        self.dest_path = Path(dest_path)
        self.num_connections = max(1, min(32, num_connections))
        self.headers = headers or {}
        self.headers_ref = headers_ref
        self._private_request = headers_ref is not None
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

    def _create_session(self) -> requests.Session:
        return budget_session(self.num_connections, self._stopped,
                              lambda: self.origin_reservation,
                              lambda: self._received_remote_byte,
                              headers_ref=(lambda: self.headers_ref) if self._private_request else None)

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

    def inspect_remote_file(self) -> bool:
        """Fetch headers to determine Content-Length, filename, and Accept-Ranges."""
        session = self._create_session()
        try:
            req_headers = self._get_request_headers({"Range": "bytes=0-0"})
            for attempt in range(1, 4):
                try:
                    resp = session.get(self.url, headers=req_headers, stream=True, timeout=15, allow_redirects=True)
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

            # Detect Content-Disposition filename
            cd = resp.headers.get("Content-Disposition")
            inferred_filename = extract_filename_from_url(resp.url or self.url, cd)

            # If current dest_path is generic or doesn't match inferred, update it
            if inferred_filename and (self.dest_path.name == "download" or not self.dest_path.suffix):
                new_dest = get_unique_filepath(self.dest_path.parent, inferred_filename)
                self.dest_path = new_dest
                if self.metadata_callback:
                    category = get_category_by_extension(new_dest.name)
                    self.metadata_callback(self.download_id, new_dest.name, str(new_dest), self.filesize, category)

            # The probe's first byte establishes a successful connection before
            # additional workers can classify a refusal as a capacity signal.
            self._received_remote_byte = bool(next(resp.iter_content(chunk_size=1), b''))
            self.url = resp.url or self.url
            resp.close()
            from file_tools import ensure_space
            if self.filesize:
                existing=sum(self.get_part_file(i).stat().st_size for i in range(32) if self.get_part_file(i).exists())
                ensure_space(self.dest_path,self.filesize,2,existing)
            return True
        except Exception as e:
            self.error_message = self._error_text(e)
            logger.error('Error inspecting remote file: %s', self.error_message)
            self.error_code = self._failure_code(e)
            return False
        finally:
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
        checkpoint.unlink(missing_ok=True)
        checkpoint.with_name(checkpoint.name + '.tmp').unlink(missing_ok=True)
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

            # 3. Restore only committed positions; discard any uncommitted tail.
            positions = (read_checkpoint(checkpoint_path(self.dest_path, self.download_id),
                                         self.filesize, self.segments)
                         if self.supports_ranges else None)
            for s in self.segments:
                pf = self.get_part_file(s.index)
                legacy = self.dest_path.parent / f"{self.dest_path.name}.part.{s.index}"
                if self.resume_legacy_parts and not pf.exists() and legacy.exists():
                    legacy.replace(pf)
                if not self.supports_ranges and pf.exists():
                    pf.unlink()
                if pf.exists():
                    existing_bytes = pf.stat().st_size
                    if positions is not None and self.supports_ranges:
                        received = positions[s.index]
                        if existing_bytes < received:
                            raise TransferFailure('İndirme parçası devam kaydından kısa; dosyalar korunuyor.',
                                                  'resume_state_invalid', False)
                        with open(pf, 'r+b') as handle:
                            handle.truncate(received)
                        s.downloaded_bytes = received
                    elif s.total_bytes > 0 and existing_bytes <= s.total_bytes:
                        s.downloaded_bytes = existing_bytes
                    elif s.total_bytes == 0:
                        s.downloaded_bytes = existing_bytes
                    else:
                        # Corrupted or oversized part file, restart segment
                        pf.unlink(missing_ok=True)
                        s.downloaded_bytes = 0
                elif positions is not None and self.supports_ranges and positions[s.index]:
                    raise TransferFailure('Kayıtlı indirme parçası bulunamadı; dosyalar korunuyor.',
                                          'resume_state_invalid', False)

            # Establish even the zero-byte checkpoint before any worker writes;
            # a crash before the first periodic checkpoint is not a legacy task.
            self._checkpoint(force=True)

            # 4. Spawn threads for segments
            self.meter.reset(sum(s.downloaded_bytes for s in self.segments))
            self._threads = []
            for s in self.segments:
                t = threading.Thread(
                    target=self._download_segment,
                    args=(s,),
                    name=f"Segment-{self.download_id}-{s.index}",
                    daemon=True,
                )
                self._threads.append(t)
                t.start()

            # Wait for all segments to finish
            for t in self._threads:
                t.join()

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

            # 5. Merge segments into target file
            self.status = "Birleştiriliyor"
            self._notify_status("Birleştiriliyor")
            self._merge_segments()
            if self._cancel_event.is_set():
                self.status='İptal Edildi'
                self._notify_status(self.status)
                return

            # Verify integrity if filesize is known
            if self.filesize > 0 and self.dest_path.exists():
                actual_size = self.dest_path.stat().st_size
                if actual_size != self.filesize:
                    self.status = "Hata"
                    self.error_message = (
                        f"Dosya boyutu uyuşmazlığı: Beklenen {self.filesize}, İndirilen {actual_size}"
                    )
                    self._notify_status("Hata", self.error_message)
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
            if (self.status in ('Tamamlandı', 'İptal Edildi') or self._cancel_event.is_set()
                    or self.error_code in ('auth_required', 'link_expired')):
                self._drop_headers()
            if self._cancel_event.is_set():
                self._cleanup_parts()
                self.dest_path.with_name(f'{self.dest_path.name}.sdm-{self.download_id}.temp_final').unlink(missing_ok=True)

    def _download_segment(self, segment: SegmentInfo) -> None:
        """Download a specific segment chunk."""
        if segment.total_bytes > 0 and segment.downloaded_bytes >= segment.total_bytes:
            segment.status = "Tamamlandı"
            return

        segment.status = "İndiriliyor"
        part_file = self.get_part_file(segment.index)
        session = self._create_session()

        max_retries = 3
        retry_count = 0
        best_received = segment.downloaded_bytes

        while retry_count < max_retries and not self._stopped():
            try:
                headers = self._get_request_headers()

                # If ranges are supported, add Range header
                if self.supports_ranges and segment.end_byte >= segment.current_byte:
                    request_end=min(segment.end_byte,segment.current_byte+self.request_chunk_size-1) if self.request_chunk_size else segment.end_byte
                    headers["Range"] = f"bytes={segment.current_byte}-{request_end}"
                    expected_after=request_end-segment.start_byte+1
                    expected_status = 206
                else:
                    expected_status = 200

                mode = "ab" if segment.downloaded_bytes > 0 else "wb"

                with session.get(self.url, headers=headers, stream=True, timeout=20) as resp:
                    self._check_status(resp, expected_status)
                    if expected_status == 206:
                        expected_range = f"bytes {segment.current_byte}-{request_end}/{self.filesize}"
                        if resp.headers.get("Content-Range") != expected_range:
                            raise TransferFailure('Geçersiz Content-Range yanıtı', 'source_changed', False)

                    with self._lock:
                        segment.connection_active=True
                        self._peak_connections=max(getattr(self,'_peak_connections',0),sum(s.connection_active for s in self.segments))

                    with open(part_file, mode) as f:
                        with self._lock:
                            self._part_files[segment.index] = f
                        try:
                            for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                                if self._stopped():
                                    break
                                if chunk:
                                    if self.filesize > 0 and segment.downloaded_bytes + len(chunk) > segment.total_bytes:
                                        raise TransferFailure('Sunucu beklenenden fazla veri gönderdi', 'source_changed', False)
                                    if expected_status==206 and segment.downloaded_bytes+len(chunk)>expected_after:raise TransferFailure('Sunucu istenen aralıktan fazla veri gönderdi', 'source_changed', False)
                                    chunk_len = len(chunk)
                                    with self._lock:
                                        if f.write(chunk) != chunk_len:
                                            raise OSError('İndirme parçası diske tam yazılamadı.')
                                        segment.downloaded_bytes += chunk_len
                                    self._received_remote_byte = True
                                    if segment.downloaded_bytes > best_received:
                                        best_received = segment.downloaded_bytes
                                        retry_count = 0
                                    self._notify_progress()

                                    # Speed throttling per segment if global limit is set
                                    GLOBAL_LIMITER.consume(chunk_len, self._stopped)
                        finally:
                            with self._lock:
                                try:
                                    f.flush()
                                finally:
                                    del self._part_files[segment.index]

                if self._stopped():
                    segment.status = "Duraklatıldı"
                    break

                # Segment finished
                if self.filesize > 0 and segment.downloaded_bytes != (expected_after if expected_status==206 else segment.total_bytes):
                    raise requests.RequestException("İndirme parçası eksik")
                if self.request_chunk_size and segment.downloaded_bytes<segment.total_bytes:
                    retry_count=0;continue
                segment.status = "Tamamlandı"
                break

            except Exception as e:
                with self._lock:segment.connection_active = False
                if isinstance(e, BudgetCancelled):
                    break
                if isinstance(e, OSError) and not isinstance(e, requests.RequestException):
                    self.error_message = f'İndirme diske kaydedilemedi: {self._error_text(e)}'
                    self.error_code = 'disk_full' if getattr(e, 'errno', None) == 28 else 'disk_error'
                    self._storage_failed.set()
                    segment.status = 'Hata'
                    break
                if isinstance(e, TransferFailure) and not e.retryable or not isinstance(e, (TransferFailure, requests.RequestException)):
                    self.error_message = self._error_text(e)
                    self.error_code = self._failure_code(e)
                    self._fatal_error.set()
                    segment.status = 'Hata'
                    break
                retry_count += 1
                logger.warning(
                    f"Segment {segment.index} attempt {retry_count}/{max_retries} failed: {self._error_text(e)}"
                )
                if retry_count >= max_retries:
                    segment.status = "Hata"
                    self.error_message = f"Parça {segment.index} indirme hatası: {self._error_text(e)}"
                    self.error_code = 'transient_network'
                else:
                    if not self.supports_ranges:
                        segment.downloaded_bytes = 0
                    self._retry_wait(retry_count)
            finally:
                with self._lock:segment.connection_active=False

        session.close()

    def _merge_segments(self) -> None:
        """Combine all segment parts into the destination file."""
        temp_dest = self.dest_path.parent / f"{self.dest_path.name}.sdm-{self.download_id}.temp_final"
        with open(temp_dest, "wb") as outfile:
            for s in self.segments:
                pf = self.get_part_file(s.index)
                if pf.exists():
                    with open(pf, "rb") as infile:
                        while True:
                            buf = infile.read(CHUNK_SIZE * 4)
                            if not buf:
                                break
                            if self._cancel_event.is_set():
                                raise RuntimeError('İndirme iptal edildi')
                            outfile.write(buf)

            outfile.flush()
            os.fsync(outfile.fileno())

        # Atomic replace / move on Windows
        if self._cancel_event.is_set():
            temp_dest.unlink(missing_ok=True)
            return
        temp_dest.replace(self.dest_path)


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
