"""2.0.1 · SDM as the user's torrent app: `.torrent` files and `magnet:` links open the add dialog.

Everything lives under HKCU (no admin). Windows 10/11 protect the user's final choice (UserChoice), so a program
can register itself and ask, but only the user can pick it in Default apps; `register` opens that page when another
app still owns either type. The installer removes these keys on uninstall."""
import os
import sys
from urllib.parse import urlsplit

PROG_ID = 'SDM.Torrent'
APP_KEY = r'Software\SDM\Capabilities'
CLASSES = 'Software\\Classes\\'
FILE_CHOICE = r'Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.torrent\UserChoice'
LINK_CHOICE = r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\magnet\UserChoice'
MAX_LINK = 16 * 1024  # a magnet with many trackers is long, but never this long


def launch_target(args):
    """The one torrent source Windows passed on the command line, or None. Only a magnet link or an existing
    `.torrent` file is accepted; anything else stays an unsupported start option."""
    if len(args) != 1:
        return None
    text = args[0].strip()
    if text.startswith('magnet:?') and len(text) <= MAX_LINK and '\n' not in text and '\r' not in text:
        return text
    if text.lower().startswith('file:'):
        return None  # Windows passes a plain path for files; a file: URL here is not ours
    if text.lower().endswith('.torrent') and os.path.isfile(text):
        return os.path.abspath(text)
    return None


def available():
    """Only the installed (frozen) SDM.exe can be registered; a source checkout has no stable program path."""
    return sys.platform == 'win32' and bool(getattr(sys, 'frozen', False))


def _read(key, name=''):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def is_default():
    """True only when both `.torrent` and `magnet:` currently open SDM."""
    if sys.platform != 'win32':
        return False
    file_choice = _read(FILE_CHOICE, 'ProgId')
    link_choice = _read(LINK_CHOICE, 'ProgId')
    file_ok = file_choice == PROG_ID if file_choice else _read(CLASSES + '.torrent') == PROG_ID
    link_ok = link_choice == PROG_ID if link_choice else _command_is_ours(_read(CLASSES + r'magnet\shell\open\command'))
    return bool(file_ok and link_ok)


def _command_is_ours(command, exe=None):
    exe = os.path.normcase(os.path.abspath(exe or sys.executable))
    return bool(command) and os.path.normcase(command).startswith('"' + exe + '"')


def register(exe=None, open_settings=True):
    """Register SDM for `.torrent` and `magnet:`; returns True when SDM is now the default for both. When another
    app keeps the user's choice, Windows' Default apps page for SDM is opened (only the user may change it)."""
    import winreg
    exe = os.path.abspath(exe or sys.executable)
    command = f'"{exe}" "%1"'
    icon = f'"{exe}",0'

    def put(key, values):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            for name, value in values.items():
                winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)

    put(CLASSES + PROG_ID, {'': 'Torrent dosyası'})
    put(CLASSES + PROG_ID + r'\DefaultIcon', {'': icon})
    put(CLASSES + PROG_ID + r'\shell\open\command', {'': command})
    put(CLASSES + '.torrent', {'': PROG_ID, 'Content Type': 'application/x-bittorrent'})
    put(CLASSES + r'.torrent\OpenWithProgids', {PROG_ID: ''})
    put(CLASSES + 'magnet', {'': 'URL:Magnet bağlantısı', 'URL Protocol': ''})
    put(CLASSES + r'magnet\DefaultIcon', {'': icon})
    put(CLASSES + r'magnet\shell\open\command', {'': command})
    put(APP_KEY, {'ApplicationName': 'SDM', 'ApplicationDescription': 'SDM indirme yöneticisi'})
    put(APP_KEY + r'\FileAssociations', {'.torrent': PROG_ID})
    put(APP_KEY + r'\URLAssociations', {'magnet': PROG_ID})
    put(r'Software\RegisteredApplications', {'SDM': APP_KEY})
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    done = is_default()
    if not done and open_settings:
        os.startfile('ms-settings:defaultapps?registeredAppUser=SDM')
    return done
