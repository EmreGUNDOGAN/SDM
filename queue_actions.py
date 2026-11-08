"""Queue completion actions. Qt owns the warning window and calls tick/cancel.

Nothing is armed or executed on import, and no background timer is started.
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import threading
import time

COUNTDOWN_SECONDS = 60
ACTIONS = ('none', 'sleep', 'shutdown', 'lock')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
IS_WINDOWS = os.name == 'nt'


def _sleep():
    """Enable the already assigned shutdown privilege, restoring it afterwards."""
    class Luid(ctypes.Structure):
        _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]
    class Privileges(ctypes.Structure):
        _fields_ = [('count', wintypes.DWORD), ('luid', Luid), ('attributes', wintypes.DWORD)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    power = ctypes.WinDLL('powrprof', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(Luid)]
    advapi.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL,
        ctypes.POINTER(Privileges), wintypes.DWORD, ctypes.POINTER(Privileges), ctypes.POINTER(wintypes.DWORD)]
    power.SetSuspendState.argtypes = [ctypes.c_ubyte]*3
    power.SetSuspendState.restype = ctypes.c_ubyte
    token, old, length = wintypes.HANDLE(), Privileges(), wintypes.DWORD()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x20 | 0x08, ctypes.byref(token)):
        raise OSError('Eylem izni alınamadı.')
    changed = False
    try:
        new = Privileges()
        new.count, new.attributes = 1, 2
        if not advapi.LookupPrivilegeValueW(None, 'SeShutdownPrivilege', ctypes.byref(new.luid)):
            raise OSError('Eylem izni alınamadı.')
        ctypes.set_last_error(0)
        if (not advapi.AdjustTokenPrivileges(token, False, ctypes.byref(new), ctypes.sizeof(old),
                                             ctypes.byref(old), ctypes.byref(length))
                or ctypes.get_last_error()):
            raise OSError('Eylem izni alınamadı.')
        changed = True
        if not power.SetSuspendState(False, False, False):
            raise OSError('Uyku isteği kabul edilmedi.')
    finally:
        if changed:
            advapi.AdjustTokenPrivileges(token, False, ctypes.byref(old), 0, None, None)
        kernel.CloseHandle(token)


def execute_action(action):
    """Return (accepted, static message); never expose raw OS exception text."""
    if action not in ACTIONS:
        return False, 'Geçersiz kuyruk bitiş eylemi.'
    if action == 'none':
        return True, 'Kuyruk tamamlandı; eylem seçilmedi.'
    if not IS_WINDOWS:
        return False, 'Bu eylem Windows gerektirir.'
    try:
        if action == 'shutdown':
            command = Path(os.environ.get('SystemRoot', 'C:/Windows'))/'System32'/'shutdown.exe'
            result = subprocess.run([str(command), '/s', '/t', '0'], capture_output=True,
                                    timeout=15, creationflags=NO_WINDOW)
            if result.returncode:
                raise OSError()
        elif action == 'lock':
            user = ctypes.WinDLL('user32', use_last_error=True)
            user.LockWorkStation.restype = wintypes.BOOL
            if not user.LockWorkStation():
                raise OSError()
        else:
            _sleep()
        return True, 'Kuyruk bitiş eylemi Windows’a iletildi.'
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False, 'Kuyruk bitiş eylemi uygulanamadı; Windows izinlerini kontrol edin.'


class Countdown:
    """Cancelable single-shot 60 s state, driven by Qt's own timer."""
    def __init__(self, execute=execute_action, clock=time.monotonic):
        self.execute, self.clock = execute, clock
        self.lock = threading.Lock()
        self.action, self.deadline = 'none', None

    def arm(self, action):
        if action not in ACTIONS:
            raise ValueError('Geçersiz kuyruk bitiş eylemi.')
        with self.lock:
            self.action = action
            self.deadline = self.clock()+COUNTDOWN_SECONDS if action != 'none' else None

    def cancel(self):
        with self.lock:
            self.deadline, self.action = None, 'none'

    def remaining(self):
        with self.lock:
            return None if self.deadline is None else max(0., self.deadline-self.clock())

    def tick(self):
        with self.lock:
            if self.deadline is None or self.clock() < self.deadline:
                return None
            action = self.action
            self.deadline, self.action = None, 'none'
        return self.execute(action)
