"""2.0.5 Kara kutu: a download that cannot be opened until the local antivirus says it is clean.

Three locks (user-approved 12 Nov 2026):
1. the file is written as `<name>.karakutu` from the start, so a double click runs nothing;
2. an NTFS deny-execute entry for Everyone, so renaming it back by hand still cannot run it;
3. Mark of the Web (Zone.Identifier, internet zone), so Windows warns on the first open after release.

Not scanned clean within HOURS of finishing -> deleted for good. Records live in `blackbox.json` next to the
settings; an unreadable record file never releases anything (nothing is treated as clean).
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile

from file_tools import NO_WINDOW
from utils import ensure_config_dir, get_unique_filepath

SUFFIX = '.karakutu'
HOURS = 6
EVERYONE = '*S-1-1-0'
ZONE = '[ZoneTransfer]\r\nZoneId=3\r\n'


def locked_name(name):
    return name + SUFFIX


def real_name(name):
    return name[:-len(SUFFIX)] if name.endswith(SUFFIX) else name


def _store():
    return ensure_config_dir() / 'blackbox.json'


def load():
    """{download_id: record}; a damaged file raises (callers keep everything locked and do not overwrite it)."""
    try:
        data = json.loads(_store().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise OSError('Kara kutu kaydı okunamadı.')
    if not isinstance(data, dict):
        raise OSError('Kara kutu kaydı geçersiz.')
    return {int(k): v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get('path'), str)}


def _save(records):
    folder = ensure_config_dir()
    fd, name = tempfile.mkstemp(prefix='.sdm-blackbox-', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump({str(k): v for k, v in records.items()}, out, indent=2, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, _store())
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def add(did, path=''):
    """Called when the download is created; the deadline starts when it finishes (`finished`)."""
    records = load()
    records[did] = dict(path=str(path), deadline=None, state='downloading')
    _save(records)


def update(did, **values):
    records = load()
    if did in records:
        records[did].update(values)
        _save(records)
    return records.get(did)


def forget(did):
    records = load()
    if records.pop(did, None) is not None:
        _save(records)


def deadline_from(now=None):
    return ((now or datetime.now(timezone.utc)) + timedelta(hours=HOURS)).isoformat()


def left_seconds(record, now=None):
    if not record or not record.get('deadline'):
        return None
    end = datetime.fromisoformat(record['deadline'])
    return max(0, int((end - (now or datetime.now(timezone.utc))).total_seconds()))


def expired(now=None):
    return [did for did, r in load().items() if r.get('deadline') and left_seconds(r, now) == 0]


def _icacls(*args):
    result = subprocess.run(['icacls', *args], capture_output=True, timeout=60, creationflags=NO_WINDOW)
    if result.returncode != 0:
        raise OSError('Dosya izni değiştirilemedi.')


def lock(path):
    """Lock 2 and 3 on the finished `.karakutu` file."""
    path = Path(path)
    with open(f'{path}:Zone.Identifier', 'w', encoding='ascii', newline='') as stream:
        stream.write(ZONE)
    _icacls(str(path), '/deny', f'{EVERYONE}:(X)')


def unlock(path):
    _icacls(str(path), '/remove:d', EVERYONE)


def release(path):
    """Clean scan: lift the execute ban and give the file its real name (a free one). Returns the new path."""
    path = Path(path)
    unlock(path)
    target = get_unique_filepath(path.parent, real_name(path.name))
    os.replace(path, target)   # the Zone.Identifier stream moves with the file: Windows still warns once
    return target


def destroy(path):
    """Permanent delete of exactly this file; a reparse-point parent is refused, a missing file is fine."""
    from file_removal import validate_file_parents
    path = Path(path)
    validate_file_parents([path])
    if path.is_symlink() or path.is_dir():
        raise OSError('Kara kutu yalnız kendi dosyasını siler.')
    try:
        path.unlink()
    except FileNotFoundError:
        pass
