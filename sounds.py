"""Optional, nonblocking Windows completion cue; never uses the system beep fallback."""
from pathlib import Path
import sys

SOUNDS = {'complete': 'complete.wav', 'droplet': 'complete-droplet.wav', 'pop': 'complete-pop.wav'}


def play_completion(settings):
    if settings.get('completion_sound') is not True:
        return False
    return play_sound(settings.get('completion_sound_name', 'droplet'))


def play_sound(name, preview=False):
    """`preview` (2.0.6, Ayarlar' sound choice): cut a cue that is still playing instead of waiting for it."""
    if not isinstance(name, str) or name not in SOUNDS:
        return False
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    path = root / 'assets' / 'sounds' / SOUNDS[name]
    if not path.is_file():
        return False
    try:
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
                           | (0 if preview else winsound.SND_NOSTOP))
        return True
    except (ImportError, OSError, RuntimeError):
        return False
