"""
utils.py - Utility functions and configuration management for SDM.
"""
from __future__ import annotations

import json
import copy
import mimetypes
import os
from pathlib import Path
import re
import urllib.parse
from typing import Any, Dict, Optional, Tuple

APP_NAME = "SDM"
CONFIG_DIR = Path(os.environ.get("SDM_DATA_DIR", str(Path.home() / ".sdm")))
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_DOWNLOAD_DIR = Path.home() / "Downloads"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "download_dir": str(DEFAULT_DOWNLOAD_DIR),
    "max_simultaneous_downloads": 3,
    "default_connections": 8,
    "speed_limit_kbs": 0,  # 0 means unlimited
    "torrent_upload_kbs": 0,  # 2.0.2: torrent upload cap, 0 means unlimited
    "clipboard_monitoring": False,  # 2.0.5: "Copy link address" must not open the add dialog
    "clipboard_reset_205": True,    # set once the 2.0.5 switch-off has been applied to an older profile
    "start_minimized": False,
    "notifications_enabled": True,
    "auto_start_downloads": True,
    "design": "atlas",
    "color_mode": "light",
    "language": "tr",
    "browser_capture": True,
    "auto_open_details": True,
    "completion_popup": True,
    "done_auto_close": True,
    "auto_scan": True,
    "excluded_sites": ['canva.com'],
    "capture_extensions": [],
    "excluded_extensions": [],
    "browser_bypass": "alt",
    "capture_paused_until": 0,
    "update_check_on_start": False,
    "completion_sound": False,
    "completion_sound_name": "droplet",
    "qt_look": "dark",
    "animations": True,
    "welcome_done": False,
    "history_keep_days": 0,
    "verify_after_download": True,
    "scheduled_start": '',
    "queues": [dict(name='Ana kuyruk',limit=3,enabled=False,days=list(range(7)),start='02:00',stop='07:00',once='',speed_limit_kbs=0)],
    "queue_end_action": "none",
    "limit_only_when_active": False,
    "idle_threshold_seconds": 120,
    "category_folders": {},
    "relax_mode": False,
    "relax_limit_kbs": 2048,
    "auto_extract": False,
    "extract_dir": '',
    "mini_hud": False,
    "hud_position": [],
    "hud_corner": "br",
    "done_position": [],
    "hud_text_size": "normal",
    "duplicate_warning": True,
    "preserve_server_date": False,
    "prevent_sleep": True,
    "quick_browser_video": False,
    "default_video_quality": "best",
    "separate_subtitles": False,
    "sponsorblock_mode": "off",
    "embed_chapters": True,
    "torrent_port": 0,
    "disk_check": True,
    "shutdown_after_queue": False,
    "visible_columns": ['filename', 'size', 'progress', 'speed', 'eta', 'status'],
    "yorunge_visible_columns": ['filename', 'progress', 'speed', 'eta', 'status'],
    "monitored_extensions": [
        "zip", "rar", "7z", "tar", "gz", "exe", "msi", "iso",
        "mp4", "mkv", "avi", "mov", "mp3", "flac", "wav",
        "pdf", "docx", "xlsx", "pptx", "png", "jpg", "jpeg", "webp"
    ]
}

CATEGORY_MAP = {
    "Belgeler": [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".csv", ".epub", ".rtf"],
    "Resimler": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".tiff", ".ico"],
    "Müzik": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".alac", ".opus"],
    "Video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".3gp"],
    "Arşivler": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".dmg"],
    "Programlar": [".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".apk", ".appimage", ".deb", ".rpm"],
}


def normalize_download_settings(data):
    """Validate owned settings without deleting another component's keys."""
    if not isinstance(data, dict):
        raise ValueError('Ayar dosyası geçersiz.')
    result = copy.deepcopy(data)
    from media_postprocess import validate_settings
    validate_settings(result)
    if 'history_keep_days' in result and (type(result['history_keep_days']) is not int
            or not 0 <= result['history_keep_days'] <= 36600):
        raise ValueError('Geçmiş saklama süresi geçersiz.')
    from sounds import SOUNDS
    sound = result.get('completion_sound_name', 'droplet')
    if not isinstance(sound, str) or sound not in SOUNDS:
        raise ValueError('Geçersiz tamamlanma sesi.')
    if 'qt_look' in result and result['qt_look'] not in ('dark', 'light', 'system'):
        raise ValueError('Geçersiz Qt görünüm ayarı.')
    for key in ('animations', 'welcome_done', 'completion_sound', 'verify_after_download',
                'prevent_sleep', 'quick_browser_video', 'separate_subtitles'):
        if key in result and type(result[key]) is not bool:
            raise ValueError('Geçersiz Qt tercih ayarı.')
    if 'default_video_quality' in result and result['default_video_quality'] not in ('best', '1080', '720'):
        raise ValueError('Geçersiz varsayılan video kalitesi.')
    if 'auto_extract' in result and type(result['auto_extract']) is not bool:
        raise ValueError('Geçersiz otomatik arşiv ayarı.')
    if 'extract_dir' in result and (not isinstance(result['extract_dir'], str) or '\0' in result['extract_dir']):
        raise ValueError('Geçersiz arşiv klasörü.')
    if 'preserve_server_date' in result and type(result['preserve_server_date']) is not bool:
        raise ValueError('Geçersiz sunucu tarihi ayarı.')
    if 'torrent_port' in result and (type(result['torrent_port']) is not int
            or result['torrent_port'] != 0 and not 49152 <= result['torrent_port'] <= 65535):
        raise ValueError('Geçersiz torrent bağlantı noktası.')
    if 'clipboard_reset_205' in result and type(result['clipboard_reset_205']) is not bool:
        raise ValueError('Geçersiz pano ayarı.')
    if 'queue_end_action' not in result and 'shutdown_after_queue' in result:
        if type(result['shutdown_after_queue']) is not bool:
            raise ValueError('Geçersiz kuyruk bitiş ayarı.')
        result['queue_end_action'] = 'shutdown' if result['shutdown_after_queue'] else 'none'
    if 'queue_end_action' in result and result['queue_end_action'] not in ('none','sleep','shutdown','lock'):
        raise ValueError('Geçersiz kuyruk bitiş eylemi.')
    if 'limit_only_when_active' in result and type(result['limit_only_when_active']) is not bool:
        raise ValueError('Geçersiz etkinlik ayarı.')
    if 'idle_threshold_seconds' in result and (type(result['idle_threshold_seconds']) is not int
            or not 1<=result['idle_threshold_seconds']<=86400):
        raise ValueError('Geçersiz boşta kalma süresi.')
    if 'queues' in result:
        from queue_rules import validate_queues
        result['queues'] = validate_queues(result['queues'])
    if 'category_folders' in result:
        folders = result['category_folders']
        if not isinstance(folders, dict):
            raise ValueError('Geçersiz kategori klasörleri.')
        for category, folder in folders.items():
            if (category not in (*CATEGORY_MAP, 'Diğer') or not isinstance(folder, str)
                    or '\0' in folder or folder and not Path(folder).expanduser().is_absolute()):
                raise ValueError('Geçersiz kategori klasörü.')
    return result


def download_folder_for(filename, settings, folder=None):
    """Explicit folder wins; otherwise route the file by its known category."""
    selected = folder or settings.get('category_folders', {}).get(get_category_by_extension(filename)) or settings['download_dir']
    return Path(selected).expanduser().absolute()


def ensure_config_dir() -> Path:
    """Ensure configuration directory exists."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return CONFIG_DIR


def load_settings() -> Dict[str, Any]:
    """Load settings from JSON config file or create default if not present."""
    ensure_config_dir()
    if not CONFIG_FILE.exists():
        save_settings(DEFAULT_SETTINGS)
        return copy.deepcopy(DEFAULT_SETTINGS)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data,dict):raise ValueError('Ayar dosyası geçersiz.')
    except (OSError,ValueError):
        return copy.deepcopy(DEFAULT_SETTINGS)
    # Migrate BEFORE adding defaults: defaults must not shadow old theme keys.
    from theme_catalog import migrate_settings
    original = data
    if 'clipboard_reset_205' not in data:
        # 2.0.5: clipboard capture is off by default; an older profile is switched off once, later choices stay.
        data = dict(data, clipboard_monitoring=False, clipboard_reset_205=True)
    try:
        migrated = normalize_download_settings(migrate_settings(data))
    except (ValueError, TypeError):
        return copy.deepcopy(DEFAULT_SETTINGS)
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    settings.update(migrated)
    if migrated != original and not save_settings(settings):
        raise OSError('Görünüm ayarı göçü kaydedilemedi.')
    return settings


def save_settings(settings: Dict[str, Any]) -> bool:
    """Save settings dictionary to JSON file."""
    import tempfile
    temporary = None
    try:
        ensure_config_dir()
        from theme_catalog import migrate_settings
        normalized = normalize_download_settings(migrate_settings(settings))
        fd,name = tempfile.mkstemp(prefix='.sdm-settings-',suffix='.tmp',dir=CONFIG_DIR)
        temporary = Path(name)
        with os.fdopen(fd,'w',encoding='utf-8') as output:
            json.dump(normalized,output,indent=4,ensure_ascii=False)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary,CONFIG_FILE)
        return True
    except Exception:
        return False
    finally:
        if temporary is not None:
            try:temporary.unlink(missing_ok=True)
            except OSError:pass


def format_bytes(size_bytes: Optional[int | float]) -> str:
    """Format bytes into human readable format (e.g., 12.34 MB)."""
    if size_bytes is None or size_bytes < 0:
        return "Bilinmiyor"
    if size_bytes == 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_idx = 0
    val = float(size_bytes)
    while val >= 1024.0 and unit_idx < len(units) - 1:
        val /= 1024.0
        unit_idx += 1
    if unit_idx == 0:
        return f"{int(val)} B"
    return f"{val:.2f} {units[unit_idx]}"


def format_speed(bytes_per_sec: Optional[int | float]) -> str:
    """Format download speed (e.g., 2.50 MB/s)."""
    if bytes_per_sec is None or bytes_per_sec <= 0:
        return "0 KB/s"
    return f"{format_bytes(bytes_per_sec)}/s"


def format_eta(seconds: Optional[int | float]) -> str:
    """Format estimated time remaining into HH:MM:SS or MM:SS."""
    if seconds is None or seconds < 0:
        return "Hesaplanıyor…"
    if seconds == float("inf"):
        return "∞"
    seconds = int(seconds)
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"~{hours} sa {minutes} dk"
    if minutes:
        return f"~{minutes} dk"
    return f"~{secs} sn"


def get_category_by_extension(filename: str) -> str:
    """Determine UI category name based on file extension."""
    ext = Path(filename).suffix.lower()
    for category, extensions in CATEGORY_MAP.items():
        if ext in extensions:
            return category
    return "Diğer"


def get_mime_type(filepath_or_name: str) -> str:
    """Guess MIME type from filename."""
    mime, _ = mimetypes.guess_type(filepath_or_name)
    return mime or "application/octet-stream"


def clean_filename(filename: str) -> str:
    """Remove illegal characters for Windows filenames."""
    filename = urllib.parse.unquote(filename)
    # Strip invalid characters: \ / : * ? " < > |
    filename = re.sub(r'[\\/*?:"<>|]', "_", filename)
    filename = filename.strip(" .")
    if not filename:
        filename = "download"
    return filename


def extract_filename_from_url(url: str, content_disposition: Optional[str] = None) -> str:
    """
    Extract or infer a filename from a URL or Content-Disposition header.
    """
    if content_disposition:
        # Match filename*=utf-8''... or filename="..."
        match_utf8 = re.search(r"filename\*\s*=\s*utf-8''([^;]+)", content_disposition, re.IGNORECASE)
        if match_utf8:
            return clean_filename(urllib.parse.unquote(match_utf8.group(1)))
        match_regular = re.search(r'filename\s*=\s*"?([^";]+)"?', content_disposition, re.IGNORECASE)
        if match_regular:
            return clean_filename(match_regular.group(1).strip())

    parsed = urllib.parse.urlparse(url)
    path = parsed.path.strip("/")
    if path:
        candidate = Path(path).name
        if candidate:
            return clean_filename(candidate)

    # In case path is empty, use hostname or default
    host = parsed.netloc.replace(":", "_")
    return clean_filename(f"download_{host}" if host else "download_file")


def get_unique_filepath(directory: Path | str, filename: str) -> Path:
    """
    Return unique file path if file already exists by appending (1), (2), etc.
    """
    dest_dir = Path(directory)
    dest_dir.mkdir(parents=True, exist_ok=True)
    clean_name = clean_filename(filename)
    p = dest_dir / clean_name
    if not p.exists():
        return p

    stem = p.stem
    suffix = p.suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def is_valid_url(url: str) -> bool:
    """Check if the string is a valid HTTP/HTTPS URL."""
    if not url or not isinstance(url, str):
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
