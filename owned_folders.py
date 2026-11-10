"""Remember directories created for generated download paths; remove only the same, empty directories.

User-selected base folders are never owned. Identity checks reject replacement,
symlink/junction traversal, and corrupt records. No recursive file deletion.
"""
import json
import os
from pathlib import Path
import tempfile
import threading

LOCK = threading.RLock()


def _path(path):
    return Path(os.path.abspath(path))


def _safe(base, path):
    if path == base or not path.is_relative_to(base):
        return False
    current = path
    while True:
        if current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
            return False
        if current.exists() and not current.is_dir():
            return False
        if current == base:
            return True
        current = current.parent


class OwnedFolders:
    def __init__(self, ledger):
        self.ledger = Path(ledger)

    def _read(self):
        try:
            value = json.loads(self.ledger.read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, value):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix='owned-', suffix='.tmp', dir=self.ledger.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as out:
                json.dump(value, out, ensure_ascii=False)
                out.flush()
                os.fsync(out.fileno())
            os.replace(name, self.ledger)
        finally:
            Path(name).unlink(missing_ok=True)

    def create(self, base, directory):
        self.create_many(base, (directory,))

    def create_many(self, base, directories):
        base = _path(base)
        directories = {_path(directory) for directory in directories}- {base}
        if not directories:
            return
        if not base.is_dir() or any(not _safe(base, directory) for directory in directories):
            raise ValueError('Unsafe generated download directory')
        with LOCK:
            records = self._read()
            missing = set()
            for directory in directories:
                current = directory
                while current != base and not current.exists():
                    missing.add(current)
                    current = current.parent
            changed = False
            for current in sorted(missing, key=lambda p: len(p.parts)):
                try:
                    current.mkdir()
                except FileExistsError:
                    if not _safe(base, current):
                        raise ValueError('Download directory changed during creation')
                    continue  # another creator owns it
                if not _safe(base, current):
                    raise ValueError('Download directory changed during creation')
                st = current.stat(follow_symlinks=False)
                if st.st_ino:
                    records[str(current)] = [str(base), st.st_dev, st.st_ino]
                    changed = True
            if changed:
                self._write(records)

    def cleanup(self, directory):
        current = _path(directory)
        with LOCK:
            records = self._read()
            changed = False
            while str(current) in records:
                try:
                    base, dev, ino = records[str(current)]
                    if not _safe(_path(base), current):
                        break
                    st = current.stat(follow_symlinks=False)
                    if (st.st_dev, st.st_ino) != (dev, ino):
                        break
                    current.rmdir()  # atomic empty-directory check; unrelated files always win
                except (OSError, ValueError, TypeError):
                    break
                del records[str(current)]
                changed = True
                current = current.parent
            if changed:
                self._write(records)


def store():
    from utils import ensure_config_dir
    return OwnedFolders(ensure_config_dir()/'owned-download-folders.json')


def cleanup_files(paths):
    try:
        ledger = store()
    except OSError:
        return
    for parent in {Path(path).parent for path in paths}:
        try:
            ledger.cleanup(parent)
        except OSError:
            pass  # files were already removed; inability to tidy an empty folder is not a file-delete failure
