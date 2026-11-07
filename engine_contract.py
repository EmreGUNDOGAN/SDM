"""SDM 2.0.0 engine <-> UI contract (draft, Claude; GPT reviews before engine code uses it).

The UI sees the engine only through these types: it sends Commands, receives Events. No UI
toolkit import may appear on the engine side. Rules:
- Every command returns Reply(ok, error_code). The engine answers at once; work happens later.
- Each (re)start of a download gets a new run_id. Events carry (download_id, run_id, seq);
  seq rises by 1 per download per run. The UI drops events whose run_id is not the current
  one, and any Progress after it saw Paused/Cancelled/Finished/Failed for that run.
- Progress is batched: at most ~4 per second per download.
- Secrets (cookies, Authorization, POST body) never appear in events, logs or the database.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Union


class ErrorCode(str, Enum):
    SOURCE_CHANGED = 'source_changed'        # ETag/size/overlap mismatch on resume (A1, A2)
    TRANSIENT_NETWORK = 'transient_network'  # gave up after retries without progress (A8)
    AUTH_REQUIRED = 'auth_required'          # 401/403 on first connection, no bytes yet
    LINK_EXPIRED = 'link_expired'            # signed link / cookie no longer valid; refresh from browser
    WEB_PAGE = 'web_page'                    # got HTML instead of the file (A11)
    NOT_FOUND = 'not_found'                  # 404 / 410
    CHECKSUM_MISMATCH = 'checksum_mismatch'  # server-announced or user hash differs (A10)
    DISK_FULL = 'disk_full'
    DISK_ERROR = 'disk_error'
    CANCELLED = 'cancelled'
    UNSUPPORTED = 'unsupported'              # command not valid in the current state
    UNKNOWN_DOWNLOAD = 'unknown_download'


class State(str, Enum):
    QUEUED = 'queued'
    PROBING = 'probing'
    DOWNLOADING = 'downloading'
    PAUSED = 'paused'
    VERIFYING = 'verifying'
    FINISHED = 'finished'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


# ---- Commands (UI -> engine) ----

@dataclass(frozen=True)
class Add:
    url: str
    folder: str
    file_name: Optional[str] = None
    connections: int = 16
    speed_limit_bps: int = 0          # 0 = unlimited
    queue: str = 'Ana kuyruk'
    referer: Optional[str] = None
    headers_ref: Optional[str] = None  # opaque in-memory handle to secret headers; never the values


@dataclass(frozen=True)
class Start:
    download_id: int


@dataclass(frozen=True)
class Pause:
    download_id: int


@dataclass(frozen=True)
class Cancel:
    download_id: int
    delete_partial: bool = True


@dataclass(frozen=True)
class SetConnections:
    download_id: int
    connections: int


@dataclass(frozen=True)
class SetSpeedLimit:
    download_id: Optional[int]   # None = global
    bytes_per_sec: int


@dataclass(frozen=True)
class ChangeUrl:
    download_id: int
    url: str                     # accepted only if size/validators match (A1)


@dataclass(frozen=True)
class ConfirmRestart:
    download_id: int             # answer to SOURCE_CHANGED: start over from 0


Command = Union[Add, Start, Pause, Cancel, SetConnections, SetSpeedLimit, ChangeUrl, ConfirmRestart]


@dataclass(frozen=True)
class Reply:
    ok: bool
    download_id: Optional[int] = None
    error_code: Optional[ErrorCode] = None


# ---- Events (engine -> UI) ----

@dataclass(frozen=True)
class Envelope:
    download_id: int
    run_id: int
    seq: int


@dataclass(frozen=True)
class Probed:
    env: Envelope
    file_name: str
    size: Optional[int]          # None = unknown
    resumable: bool
    host_limit: Optional[int]    # learned connection budget for this origin, if any


@dataclass(frozen=True)
class Segment:
    start: int
    pos: int
    end: int
    active: bool


@dataclass(frozen=True)
class Progress:
    env: Envelope
    done_bytes: int
    speed_bps: float
    eta_s: Optional[float]
    connections: int
    segments: tuple[Segment, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class StateChanged:
    env: Envelope
    state: State


@dataclass(frozen=True)
class Finished:
    env: Envelope
    path: str
    size: int
    seconds: float
    verified: bool               # True only if a hash was actually checked


@dataclass(frozen=True)
class Failed:
    env: Envelope
    code: ErrorCode
    message: str                 # short Turkish text for the user, no secrets
    can_retry: bool


Event = Union[Probed, Progress, StateChanged, Finished, Failed]
