"""Windows batch removal without copying multi-GB download files.

Acquire deletion access to *every* file before marking any of them. Keep the
handles open until the database operation succeeds; on an error undo all marks
before closing. This protects ordinary sharing/permission/SQLite failures, not
power loss or process termination (Windows has no atomic multi-file unlink).
"""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import errno
import os
from pathlib import Path


def validate_file_parents(paths):
    for path in paths:
        for parent in Path(path).absolute().parents:
            if parent.is_symlink() or getattr(parent, 'is_junction', lambda: False)():
                raise OSError('Download parent is a reparse point')


def _api():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int,
                                                 wintypes.LPVOID, wintypes.DWORD)
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel


def _mark(kernel, handle, delete):
    # FILE_DISPOSITION_INFO uses BOOLEAN (one byte), not Win32 BOOL.
    # https://learn.microsoft.com/windows/win32/api/winbase/ns-winbase-file_disposition_info
    value = ctypes.c_ubyte(delete)
    if not kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(value), ctypes.sizeof(value)):
        raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def pending_delete(paths):
    """Commit deletion on normal exit; roll back on a body/permission error.

    Files only, no directory traversal. Missing files are harmless. Reparse
    points are opened themselves, never followed to another download target.
    """
    paths = tuple(paths)
    validate_file_parents(paths)
    if os.name != 'nt':
        raise OSError(errno.ENOTSUP, 'Toplu dosya kaldırma Windows gerektirir')
    kernel = _api()
    handles, marked = [], []
    try:
        for path in dict.fromkeys(paths):
            # DELETE; share READ only (exclude writers/renames); OPEN_EXISTING;
            # OPEN_REPARSE_POINT. No DELETE_ON_CLOSE: disposition must be undoable.
            handle = kernel.CreateFileW(str(path), 0x10000, 1, None, 3, 0x200000, None)
            if handle == ctypes.c_void_p(-1).value:
                error = ctypes.get_last_error()
                if error in (2, 3):
                    continue
                raise ctypes.WinError(error)
            handles.append(handle)
        for handle in handles:
            _mark(kernel, handle, True)
            marked.append(handle)
        yield
    except BaseException:
        for handle in reversed(marked):
            _mark(kernel, handle, False)
        raise
    finally:
        for handle in handles:
            kernel.CloseHandle(handle)
