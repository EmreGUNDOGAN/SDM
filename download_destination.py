"""Conflict decisions and atomic replacement, without deleting the old file."""
import os
from pathlib import Path

from utils import get_unique_filepath


def find_duplicates(database, path):
    path = Path(path).resolve()
    key = os.path.normcase(str(path))
    return tuple(row['id'] for row in database.get_all_downloads()
                 if os.path.normcase(str(Path(row['filepath']).resolve())) == key)


def resolve_conflict(path, choice):
    path = Path(path)
    if choice == 'cancel':
        return None
    if choice == 'rename':
        return get_unique_filepath(path.parent, path.name)
    if choice == 'overwrite':
        # Approval only. The original survives until publish_replacement().
        return path
    raise ValueError('Dosya çakışması seçimi geçersiz.')


def publish_replacement(staged, destination):
    if Path(staged).is_symlink() or Path(destination).is_symlink():
        raise ValueError('Bağlantı dosyası üzerine yazılmaz.')
    staged, destination = Path(staged).resolve(), Path(destination).resolve()
    if staged == destination or staged.parent != destination.parent or not staged.is_file():
        raise ValueError('Değiştirme dosyası aynı klasörde olmalı.')
    with staged.open('r+b') as handle:
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, destination)
