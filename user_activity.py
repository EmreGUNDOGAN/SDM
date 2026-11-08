"""Current Windows session's idle time; failure keeps limits in force."""
import ctypes
from ctypes import wintypes
import os
IS_WINDOWS = os.name == 'nt'


def idle_seconds():
    if not IS_WINDOWS:
        return None
    class LastInputInfo(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
    try:
        user = ctypes.WinDLL('user32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        user.GetLastInputInfo.argtypes = [ctypes.POINTER(LastInputInfo)]
        user.GetLastInputInfo.restype = wintypes.BOOL
        kernel.GetTickCount.restype = wintypes.DWORD
        info = LastInputInfo()
        info.cbSize = ctypes.sizeof(info)
        if not user.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((kernel.GetTickCount()-info.dwTime) & 0xffffffff)/1000.
    except (OSError, AttributeError):
        return None
