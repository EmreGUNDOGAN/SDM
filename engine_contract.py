"""SDM 2.0.0 engine <-> UI contract, draft 3 (Claude; GPT reviews 2.0.0-sozlesme-inceleme.md + taslak-2-notu applied).

The UI sees the engine only through these types: it sends Commands, receives Events. No UI toolkit import may
appear on the engine side; `engine_adapter.py` (GPT) owns command acceptance, task life cycle and event order,
and maps today's DownloadEngine/DownloadTask callbacks onto these types. Rules:

Commands
- Every command returns a Reply at once. ok=True means *accepted*, not done: work, network and disk happen later.
  Invalid values -> INVALID_ARGUMENT; wrong state -> UNSUPPORTED; still stopping a previous run -> BUSY.
- Add only registers the download (state QUEUED, held). Nothing transfers until Start.
- Start begins or resumes a run from QUEUED, PAUSED, a CANCELLED run that kept its parts, or a FAILED run whose
  next_action is RETRY. It obeys the queue/slot rules (it may wait in QUEUED). FINISHED -> UNSUPPORTED.
  An accepted Start returns the new run_id in its Reply; a duplicate Start for the same pending run returns the
  same run_id and creates no new run.
- After SOURCE_CHANGED only ConfirmRestart (bound to that run_id) starts over from 0; Start is refused.
- Cancel applies only to an active run; on a PAUSED or FAILED download it is UNSUPPORTED (no second terminal
  event). To drop its parts use Remove(delete_files=True).
- ChangeUrl is accepted only while no run is active (QUEUED, PAUSED, FAILED, CANCELLED with parts); during a run
  -> UNSUPPORTED (pause first). Its Reply carries an operation_id; the network check answers with UrlChecked of that id.

Events and order
- Every run event carries Envelope(download_id, run_id, seq); UrlChecked, Removed, RemoveFailed are not run events.
  seq rises by 1 per *published* event of a run.
  The adapter delivers a Start/ConfirmRestart Reply to the UI before any event of that run.
- The UI keeps (run_id, last seq) per download and drops events of other runs and any seq <= last seq.
- A run ends with exactly one terminal event and publishes nothing after it:
  Finished, Failed, or StateChanged(PAUSED / CANCELLED). FINISHED/FAILED have no separate StateChanged.
- PAUSED is published only after the workers stopped and the A9 checkpoint is written; CANCELLED only after the
  workers stopped and the requested cleanup finished. A cleanup failure keeps the files and ends in
  Failed(DISK_ERROR), never in a silent CANCELLED.
- Progress: at most one per download every 250 ms (monotonic clock); a newer snapshot replaces a pending one; other
  events are never held back by this limit; a pending Progress is dropped when the run ends (final numbers are in
  the terminal event). Waiting for budget or a retry backoff is shown in Progress, never as Failed.
- Secrets (cookies, Authorization, POST body, signed query strings) never appear in events, logs or the database;
  messages come from a code -> short text table, never from str(exception).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Union


class ErrorCode(str, Enum):
    SOURCE_CHANGED = 'source_changed'        # remote ETag/size/overlap mismatch on resume (A1, A2)
    RESUME_STATE_INVALID = 'resume_state_invalid'  # local A9 record broken/missing/mismatched; files kept
    TRANSIENT_NETWORK = 'transient_network'  # gave up after the A8 retries without progress
    PROTOCOL_ERROR = 'protocol_error'        # permanent, unclassified HTTP/protocol failure
    AUTH_REQUIRED = 'auth_required'          # 401/403 before any byte, no proof the link expired
    LINK_EXPIRED = 'link_expired'            # known signed link / session expiry; refresh from the browser
    WEB_PAGE = 'web_page'                    # HTML instead of the file (A11)
    NOT_FOUND = 'not_found'                  # 404 / 410
    CHECKSUM_MISMATCH = 'checksum_mismatch'  # server-announced or user hash differs (A10)
    BLOCKED_ADDRESS = 'blocked_address'      # private/loopback target refused (SSRF guard)
    DRM_PROTECTED = 'drm_protected'
    DISK_FULL = 'disk_full'
    DISK_ERROR = 'disk_error'                # allocate/write/fsync/rename/permission
    INVALID_ARGUMENT = 'invalid_argument'    # Reply only
    UNSUPPORTED = 'unsupported'              # Reply only: command not valid in the current state
    BUSY = 'busy'                            # Reply only: previous run still stopping; try again
    UNKNOWN_DOWNLOAD = 'unknown_download'    # Reply only
    INTERNAL_ERROR = 'internal_error'        # unexpected program error; never shown as a network error


class State(str, Enum):
    QUEUED = 'queued'
    PROBING = 'probing'
    DOWNLOADING = 'downloading'
    PAUSED = 'paused'
    VERIFYING = 'verifying'
    FINISHED = 'finished'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class NextAction(str, Enum):
    """What the user can do after Failed (not an automatic retry flag)."""
    RETRY = 'retry'                      # Start
    CONFIRM_RESTART = 'confirm_restart'  # ConfirmRestart (SOURCE_CHANGED)
    CHANGE_URL = 'change_url'            # ChangeUrl / fresh headers (LINK_EXPIRED, AUTH_REQUIRED)
    NONE = 'none'


class SegmentState(str, Enum):
    ACTIVE = 'active'
    WAITING_BUDGET = 'waiting_budget'    # A5: no permit for its origin yet
    BACKOFF = 'backoff'                  # A8: waiting before the next attempt
    DONE = 'done'


# ---- Commands (UI -> engine) ----

@dataclass(frozen=True)
class Add:
    url: str
    folder: str
    file_name: Optional[str] = None
    connections: int = 16
    speed_limit_bps: int = 0          # bytes per second; 0 = unlimited, negative = INVALID_ARGUMENT
    queue: str = 'Ana kuyruk'
    referer: Optional[str] = None
    headers_ref: Optional[str] = None  # opaque in-memory handle to secret headers; never the values
    overwrite: bool = False            # explicit user choice; publish only after full validation
    method: str = "GET"
    body: Optional[bytes] = field(default=None, repr=False)  # memory only; never in DB/events


@dataclass(frozen=True)
class AddMedia:
    """A yt-dlp video or audio download; media_adapter.py takes it, engine_adapter.py stays for direct files.
    Start/Pause/Cancel/Remove and every event work as for Add."""
    url: str
    folder: str
    height: Optional[int] = None      # video: exact height from the site's format list; None = best
    audio_codec: Optional[str] = None  # set = audio only: 'mp3' (converted), 'm4a' / 'opus' (the site's own audio)
    audio_bitrate: Optional[int] = None  # mp3 only, in kb/s (128/192/256/320)
    start_s: Optional[float] = None   # section start/end in seconds; both or neither
    end_s: Optional[float] = None
    connections: int = 8
    queue: str = 'Ana kuyruk'
    stream_kind: Optional[str] = None  # a stream found on a web page: 'hls' / 'dash' / 'file'; needs page_url
    page_url: Optional[str] = None     # the page it played on: its Referer/Origin go with every request
    entries: tuple = ()                # an audio list (YouTube Music album/playlist): one row, songs in turn
    numbered: bool = False             # album: "NN - Title" files in one folder
    title: Optional[str] = None        # the list's name for its folder and row
    file_name: Optional[str] = None    # optional output leaf name; never an absolute path
    subtitles: tuple = ()              # video: subtitle languages ('tr', 'en'…) embedded as switchable tracks (2.0.7)
    subtitle_tracks: tuple = ()        # stream: the player's own subtitle files as (url, label) pairs (2.0.8)
    separate_subtitles: bool = False   # 2.0.10: also save .srt sidecar file(s) next to the video


@dataclass(frozen=True)
class AddTorrent:
    source: str = field(repr=False)
    folder: str
    queue: str = 'Ana kuyruk'


@dataclass(frozen=True)
class SelectTorrent:
    download_id: int
    selected: tuple[int, ...]


@dataclass(frozen=True)
class TorrentFiles:
    env: Envelope
    files: tuple  # (stable file index, relative safe name, bytes); no trackers or native object.


@dataclass(frozen=True)
class Start:
    download_id: int


@dataclass(frozen=True)
class Pause:
    download_id: int


@dataclass(frozen=True)
class Cancel:
    download_id: int
    keep_parts: bool = False          # True: stop and keep the parts; a later Start resumes from them


@dataclass(frozen=True)
class Remove:
    download_id: int                  # stops the run first; then drops the record (Removed event)
    delete_files: bool = False        # also delete the finished file / parts


@dataclass(frozen=True)
class SetConnections:
    download_id: int
    connections: int                  # target worker count; applied at the next safe point, capped by A5


@dataclass(frozen=True)
class SetSpeedLimit:
    download_id: Optional[int]        # None = global
    bytes_per_sec: int                # 0 = unlimited


@dataclass(frozen=True)
class SetUploadLimit:
    download_id: Optional[int]        # torrent only; None = all torrents (2.0.2)
    bytes_per_sec: int                # 0 = unlimited


@dataclass(frozen=True)
class SetQueue:
    download_id: int
    queue: str                        # a configured queue name (N8 "move to queue", N10 deleting a queue)


@dataclass(frozen=True)
class ChangeUrl:
    download_id: int
    url: str                          # accepted now; checked on the network later -> UrlChecked
    headers_ref: Optional[str] = None  # fresh secret headers for the same task (A13)
    clear_headers: bool = False


@dataclass(frozen=True)
class ConfirmRestart:
    download_id: int
    run_id: int                       # the run that ended with SOURCE_CHANGED; start over from 0


Command = Union[Add, AddMedia, AddTorrent, SelectTorrent, Start, Pause, Cancel, Remove, SetConnections, SetSpeedLimit, SetUploadLimit, ChangeUrl, ConfirmRestart]


@dataclass(frozen=True)
class Reply:
    ok: bool
    download_id: Optional[int] = None
    run_id: Optional[int] = None      # set for an accepted Start / ConfirmRestart
    operation_id: Optional[int] = None  # set for an accepted ChangeUrl
    error_code: Optional[ErrorCode] = None


# ---- Events (engine -> UI) ----

@dataclass(frozen=True)
class Envelope:
    download_id: int
    run_id: int
    seq: int


@dataclass(frozen=True)
class Probed:
    """Published once per run after probing, and again whenever the name, size or resumability changes."""
    env: Envelope
    file_name: str
    size: Optional[int]               # None = unknown
    resumable: bool


@dataclass(frozen=True)
class Segment:
    segment_id: int                   # stable within a run; a split keeps the old id on one half (A4)
    start: int                        # half-open [start, end); start <= pos <= end
    pos: int
    end: Optional[int]                # None = single stream of unknown size
    state: SegmentState
    retry_in_s: Optional[float] = None  # set while BACKOFF


@dataclass(frozen=True)
class OriginUse:
    origin: str                       # 'https://host:port' only; no path, query or credentials
    limit: int                        # learned/initial budget shared by every download (A5)
    open_total: int                   # connections open to this origin across all downloads


@dataclass(frozen=True)
class Progress:
    """A consistent snapshot taken under the task's lock; list order is not an identity."""
    env: Envelope
    done_bytes: int                   # unique bytes written, active parts included; never the allocated size (A3)
    total_bytes: Optional[int]
    speed_bps: float
    eta_s: Optional[float]            # None = unknown or waiting
    connections_open: int             # this download's open sockets
    connections_target: int           # what SetConnections asked for
    segments: tuple[Segment, ...] = ()
    origins: tuple[OriginUse, ...] = ()


@dataclass(frozen=True)
class StateChanged:
    env: Envelope
    state: State
    done_bytes: Optional[int] = None   # terminal PAUSED / CANCELLED: final numbers (pending Progress is dropped)
    total_bytes: Optional[int] = None


@dataclass(frozen=True)
class UrlChecked:
    download_id: int
    operation_id: int                 # from the ChangeUrl Reply; not tied to a run (runs may be terminal)
    ok: bool                          # False: the old address stays; nothing unverified is stored
    code: Optional[ErrorCode] = None


@dataclass(frozen=True)
class Finished:
    """After the final file is atomically in place (and fsync/size/hash checks)."""
    env: Envelope
    path: str
    size: int
    seconds: float
    verified: bool                    # True only if a hash was actually compared; size alone is not enough


@dataclass(frozen=True)
class Failed:
    env: Envelope
    code: ErrorCode
    message: str                      # short Turkish text from the code table, no secrets
    next_action: NextAction


@dataclass(frozen=True)
class Removed:
    download_id: int                  # the record is gone; no Envelope (no run continues)
    files_deleted: bool


@dataclass(frozen=True)
class RemoveFailed:
    """Remove(delete_files=True) could not delete the files: nothing is half-removed, the record and every file stay.
    Not a run event (no Envelope); the download keeps its last state."""
    download_id: int
    code: ErrorCode                   # DISK_ERROR (in use / permission) or INTERNAL_ERROR
    message: str                      # short Turkish text from the code table, no paths beyond the file name


Event = Union[TorrentFiles, Probed, Progress, StateChanged, UrlChecked, Finished, Failed, Removed, RemoveFailed]


# ---- Initial load (app start) ----

@dataclass(frozen=True)
class DownloadView:
    """engine_adapter.snapshot() returns one per download; run_id/seq continue in later events."""
    download_id: int
    run_id: int
    seq: int
    state: State
    file_name: str
    folder: str
    url_host: str                     # host only, for display
    size: Optional[int]
    done_bytes: int
    queue: str
    error: Optional[ErrorCode] = None
    next_action: NextAction = NextAction.NONE
    torrent: bool = False             # 2.0.2: shown on the Torrent page, not in Kuyruk
    upload_bps: int = 0               # torrent payload upload rate
    peers: int = 0                    # connected peers
    peers_known: int = 0              # peers the swarm reported (connected + not connected)
