"""Kargo Terminali tokens (approved canvas TzKcRozycVq6KoKStJTMCY). Components never use raw hex."""
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

DARK = {
    'bg': '#0B0E0D', 'rail': '#090C0B', 'card': '#121715', 'card2': '#171D1B', 'line': '#1F2724',
    'tx': '#EEF2EF', 'tx2': '#C2CBC6', 'tx3': '#8C9892',
    'mint': '#5FC395', 'mint_tx': '#7DD9AE', 'coral': '#E8614D', 'coral_tx': '#F08A78', 'amber': '#F2B84B',
    'acc': '#6AA8FF', 'acc_tx': '#8DBBFF', 'on_acc': '#06101F', 'track': '#232B28',
}
LIGHT = {
    'bg': '#F1F4F3', 'rail': '#E7ECEA', 'card': '#FFFFFF', 'card2': '#F6F8F7', 'line': '#DAE2DF',
    'tx': '#101614', 'tx2': '#36413D', 'tx3': '#5A6762',
    'mint': '#1F8A5B', 'mint_tx': '#17734B', 'coral': '#C2412D', 'coral_tx': '#A83522', 'amber': '#9A6200',
    'acc': '#1F63D6', 'acc_tx': '#1A55B8', 'on_acc': '#FFFFFF', 'track': '#E3E9E6',
}
C = dict(DARK)

FONTS = Path(__file__).resolve().parent.parent / 'extension' / 'fonts'
MONO = 'JetBrains Mono'


def use(mode: str):
    C.clear()
    C.update(LIGHT if mode == 'light' else DARK)


def load_fonts():
    for name in ('JetBrainsMono-Regular.ttf', 'JetBrainsMono-Bold.ttf'):
        QFontDatabase.addApplicationFont(str(FONTS / name))


def base_font() -> QFont:
    f = QFont('Segoe UI Variable Text')
    if not QFontDatabase.hasFamily(f.family()):
        f = QFont('Segoe UI')
    f.setPixelSize(13)
    return f


def mono(px: int, bold: bool = False) -> QFont:
    f = QFont(MONO)
    f.setPixelSize(px)
    f.setBold(bold)
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def animations_enabled() -> bool:
    """Respect Windows 'Show animations' (SPI_GETCLIENTAREAANIMATION)."""
    if sys.platform != 'win32':
        return True
    on = ctypes.c_bool(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def qss() -> str:
    c = C
    return f"""
    QWidget#root {{ background: {c['bg']}; }}
    QLabel {{ color: {c['tx']}; background: transparent; }}
    QLabel[role="lbl"] {{ color: {c['tx3']}; font-size: 10px; font-weight: 800; letter-spacing: 1.4px; }}
    QLabel[role="muted"] {{ color: {c['tx3']}; }}
    QFrame#rail {{ background: {c['rail']}; border-right: 1px solid {c['line']}; }}
    QFrame[role="tile"] {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QFrame#top {{ border-bottom: 1px solid {c['line']}; }}
    QLineEdit#paste {{ background: {c['card']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 21px;
        padding: 0 14px; min-height: 40px; selection-background-color: {c['acc']}; }}
    QLineEdit#paste:focus {{ border-color: {c['acc']}; }}
    QPushButton {{ background: {c['card']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 17px;
        padding: 0 14px; min-height: 34px; font-weight: 600; }}
    QPushButton:hover {{ border-color: {c['tx3']}; }}
    QPushButton[primary="true"] {{ background: {c['acc']}; color: {c['on_acc']}; border-color: {c['acc']}; }}
    QPushButton[tab="true"] {{ min-height: 30px; border-radius: 15px; color: {c['tx2']}; }}
    QPushButton[tab="true"]:checked {{ background: {c['tx']}; color: {c['bg']}; border-color: {c['tx']}; }}
    QToolButton#railItem {{ color: {c['tx3']}; background: transparent; border: 0; border-radius: 12px;
        font-size: 10px; font-weight: 600; padding: 6px 0; }}
    QToolButton#railItem:hover {{ background: {c['card']}; color: {c['tx']}; }}
    QToolButton#railItem:checked {{ background: rgba(95,195,149,0.16); color: {c['mint_tx']}; }}
    QScrollArea {{ background: transparent; border: 0; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QFrame#qrow {{ border-bottom: 1px solid {c['line']}; background: transparent; }}
    QFrame#qrow:hover {{ background: {c['card2']}; }}
    QPushButton#secBtn {{ text-align: left; border: 0; border-radius: 10px; min-height: 38px; padding: 0 12px;
        color: {c['tx2']}; background: transparent; }}
    QPushButton#secBtn:hover {{ background: {c['card']}; color: {c['tx']}; }}
    QPushButton#secBtn:checked {{ background: {c['card']}; color: {c['tx']}; border-left: 3px solid {c['acc']}; }}
    QFrame#seg {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 17px; }}
    QPushButton#segBtn {{ border: 0; min-height: 28px; border-radius: 14px; padding: 0 11px; color: {c['tx3']};
        background: transparent; font-size: 11.5px; font-weight: 700; }}
    QPushButton#segBtn:checked {{ background: {c['card2']}; color: {c['tx']}; }}
    QFrame#setrow {{ border-top: 1px solid {c['line']}; }}
    QFrame#savebar {{ background: {c['tx']}; border-radius: 14px; }}
    QLabel#saveText {{ color: {c['bg']}; font-weight: 600; }}
    QPushButton#saveGhost {{ background: transparent; color: {c['bg']}; border-color: transparent; }}
    QToolButton#rowAct {{ background: transparent; border: 1px solid transparent; border-radius: 9px; }}
    QToolButton#rowAct:hover {{ background: {c['card']}; border-color: {c['line']}; }}
    """
