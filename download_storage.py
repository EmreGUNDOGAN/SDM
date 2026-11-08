"""A3 single sparse data file; checkpoint publication remains the commit point."""
import ctypes
import json
import os
from pathlib import Path

from download_checkpoint import ResumeStateError, checkpoint_path, read_sparse_checkpoint


def data_path(target):
    target = Path(target)
    return target.with_name(target.name + '.sdmpart')


def recoverable_final(target, download_id):
    """Only allow a crash between the atomic rename and checkpoint cleanup."""
    target = Path(target)
    if data_path(target).exists() or not target.is_file():
        return False
    try:
        path = checkpoint_path(target, download_id)
        size = json.loads(path.read_text(encoding='utf-8'))['filesize']
        rows = read_sparse_checkpoint(path, size)
        return (type(size) is int and size > 0 and target.stat().st_size == size and rows is not None
                and all(row['downloaded_bytes'] == row['end_byte']+1-row['start_byte'] for row in rows))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def mark_sparse(handle):
    if os.name == 'nt':
        import msvcrt
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        control = kernel.DeviceIoControl
        control.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                            ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
        control.restype = wintypes.BOOL
        returned = wintypes.DWORD()
        if not control(msvcrt.get_osfhandle(handle.fileno()), 0x900C4,
                       None, 0, None, 0, ctypes.byref(returned), None):
            raise ctypes.WinError(ctypes.get_last_error())


class SparseData:
    def __init__(self, target):
        self.path = data_path(target)
        self.handle = None

    def open(self, size, existing=False):
        # Never truncate before validating an existing checkpoint. A sparse
        # logical length is allocation, not downloaded/durable progress.
        self.handle = open(self.path, 'r+b' if existing else 'x+b', buffering=0)
        try:
            if not existing:
                mark_sparse(self.handle)
                if size:
                    self.handle.truncate(size)
            elif size and self.path.stat().st_size != size:
                raise ResumeStateError('Devam dosyası boyutu geçersiz; dosyalar korunuyor.')
        except BaseException:
            self.close()
            raise

    def write(self, offset, data):
        # The task lock owns seek/write + position updates + fsync/checkpoint.
        self.handle.seek(offset)
        if self.handle.write(data) != len(data):
            raise OSError('İndirme diske tam yazılamadı.')

    def sync(self):
        self.handle.flush()
        os.fsync(self.handle.fileno())

    def close(self):
        if self.handle is not None:
            self.handle.close()
            self.handle = None
