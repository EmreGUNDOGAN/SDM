"""Atomic resume metadata: v1 segment files and v2 sparse interval layouts.

The caller must fsync the corresponding data before publishing a snapshot.
Segment positions and source validators/digests are stored; URLs and request
credentials are never stored here. Older records without source remain readable.
"""
import json
import os
from pathlib import Path
from download_integrity import IntegrityError, stored_source


class ResumeStateError(ValueError):
    code = 'resume_state_invalid'


def checkpoint_path(target, download_id):
    target = Path(target)
    return target.with_name(f'{target.name}.sdm-{int(download_id)}.checkpoint')


def write_checkpoint(path, filesize, segments, version=1, source=None):
    temporary = path.with_name(path.name + '.tmp')
    try:
        with open(temporary, 'w', encoding='utf-8') as handle:
            record = {'version': version, 'filesize': filesize, 'segments': segments}
            if source is not None:
                record['source'] = source
            json.dump(record, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def resume_source(path):
    """Old records need size/overlap checks even without identity metadata."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not any(row['downloaded_bytes'] for row in data['segments']):
            return {}
        source = data.get('source') or {}
        if not isinstance(source, dict) or type(data['filesize']) is not int:
            raise ValueError()
        return stored_source(dict(source, size=data['filesize']))
    except IntegrityError:
        raise
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise ResumeStateError('Devam kaydı geçersiz; dosyalar korunuyor.') from None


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


def read_sparse_checkpoint(path, filesize):
    """Return validated v2 dynamic layout, None for v1/missing metadata.

    Cover the file exactly once, preserve IDs, and reject bools/overlaps/gaps.
    Unknown-sized single streams have one [0, unknown) interval.
    """
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('version') == 1:
            return None
        if data['version'] != 2 or type(data['filesize']) is not int or data['filesize'] < 0 or data['filesize'] != filesize:
            raise ValueError('size/version')
        rows = data['segments']
        if not isinstance(rows, list) or not 1 <= len(rows) <= 65536:
            raise ValueError('layout')
        ids, position = set(), 0
        for row in sorted(rows, key=lambda row: row['start_byte']):
            index, start, end, done = (row[key] for key in ('index', 'start_byte', 'end_byte', 'downloaded_bytes'))
            if (any(type(v) is not int for v in (index, start, end, done)) or index < 0
                    or index in ids or start != position or done < 0 or end < start):
                raise ValueError('layout/position')
            if filesize and done > end - start + 1:
                raise ValueError('position')
            ids.add(index)
            position = end + 1
        if filesize and position != filesize or not filesize and (len(rows) != 1 or rows[0]['start_byte'] != 0):
            raise ValueError('coverage')
        return rows
    except (ValueError, KeyError, TypeError, UnicodeError) as error:
        raise ResumeStateError('Devam kaydı geçersiz; dosyalar korunuyor.') from error
