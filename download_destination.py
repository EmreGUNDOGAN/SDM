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


def publish_new(staged, destination):
    """Atomic no-clobber publication on the destination filesystem."""
    staged, destination = Path(staged), Path(destination)
    if staged.is_symlink() or not staged.is_file() or staged.parent.resolve() != destination.parent.resolve():
        raise ValueError('Yayın dosyası hedefle aynı klasörde olmalı.')
    if os.name == 'nt':
        os.rename(staged, destination)  # Windows rename fails atomically when destination exists.
    else:
        os.link(staged, destination)  # POSIX rename would clobber; link creates exclusively.
        staged.unlink()


def publish_video(source, destination, stopped=lambda: False):
    """Cross-volume copy stays private until size, fsync and no-clobber publication."""
    import shutil
    import tempfile
    source, destination = Path(source), Path(destination)
    size=source.stat().st_size
    fd,name=tempfile.mkstemp(prefix='.sdm-publish-',suffix='.tmp',dir=destination.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,'wb') as output, source.open('rb') as incoming:
            class Reader:
                def read(self,length=-1):
                    if stopped():raise InterruptedError('Video yayını iptal edildi.')
                    return incoming.read(length)
            shutil.copyfileobj(Reader(),output,1024*1024)
            output.flush()
            if output.tell()!=size or source.stat().st_size!=size:
                raise OSError('Video çıktı boyutu doğrulanamadı.')
            os.fsync(output.fileno())
        shutil.copystat(source,temporary)
        if stopped():raise InterruptedError('Video yayını iptal edildi.')
        while True:
            try:
                publish_new(temporary,destination)
                return destination
            except FileExistsError:
                destination=get_unique_filepath(destination.parent,destination.name)
    finally:
        temporary.unlink(missing_ok=True)
