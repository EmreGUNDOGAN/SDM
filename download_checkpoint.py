"""Atomic resume metadata for the existing per-segment HTTP files.

The caller must fsync the corresponding data before publishing a snapshot.
Only segment positions are stored here; URLs and request credentials are not.
"""
import json
import os
from pathlib import Path


class ResumeStateError(ValueError):
    code = 'resume_state_invalid'


def checkpoint_path(target, download_id):
    target = Path(target)
    return target.with_name(f'{target.name}.sdm-{int(download_id)}.checkpoint')


def write_checkpoint(path, filesize, segments):
    temporary = path.with_name(path.name + '.tmp')
    try:
        with open(temporary, 'w', encoding='utf-8') as handle:
            json.dump({'version': 1, 'filesize': filesize, 'segments': segments}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_checkpoint(path, filesize, segments):
    """Return durable positions, or None for pre-checkpoint legacy downloads.

    Invalid/mismatched metadata must not fall back to trusting file lengths.
    A changed layout needs an explicit migration, rather than silently mixing parts.
    """
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['version'] != 1 or data['filesize'] != filesize:
            raise ValueError('version/size')
        rows = data['segments']
        if not isinstance(rows, list) or len(rows) != len(segments):
            raise ValueError('layout')
        positions = []
        for row, segment in zip(rows, segments):
            if (row['index'], row['start_byte'], row['end_byte']) != (
                    segment.index, segment.start_byte, segment.end_byte):
                raise ValueError('layout')
            received = row['downloaded_bytes']
            if type(received) is not int or received < 0 or (
                    filesize > 0 and received > segment.total_bytes):
                raise ValueError('position')
            positions.append(received)
        return positions
    except (ValueError, KeyError, TypeError, UnicodeError) as error:
        raise ResumeStateError('İndirme devam kaydı geçersiz veya parça düzeni değişmiş; '
                         'dosyalar korunuyor.') from error
