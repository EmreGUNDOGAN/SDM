"""Kargo Terminali tokens (approved canvas TzKcRozycVq6KoKStJTMCY). Components never use raw hex."""
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

DARK = {
    'bg': '#0C100F', 'rail': '#101513', 'card': '#161E1B', 'card2': '#1B3028', 'line': '#29342F',
    'tx': '#F0F5F2', 'tx2': '#C2CBC6', 'tx3': '#9FAEA7',
    'mint': '#5FC395', 'mint_tx': '#7DD9AE', 'coral': '#E8614D', 'coral_tx': '#F08A78', 'amber': '#F2B84B',
    'acc': '#63DFAD', 'acc_tx': '#63DFAD', 'on_acc': '#07281B', 'track': '#232B28',
    'pop': '#1A2220',  # 2.0.4 taslak A4: raised window surface, clearly lighter than the app
}
LIGHT = {
    'bg': '#F1F4F3', 'rail': '#E7ECEA', 'card': '#FFFFFF', 'card2': '#F6F8F7', 'line': '#DAE2DF',
    'tx': '#101614', 'tx2': '#36413D', 'tx3': '#5A6762',
    'mint': '#1F8A5B', 'mint_tx': '#17734B', 'coral': '#C2412D', 'coral_tx': '#A83522', 'amber': '#9A6200',
    'acc': '#1F63D6', 'acc_tx': '#1A55B8', 'on_acc': '#FFFFFF', 'track': '#E3E9E6',
    'pop': '#FFFFFF',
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


USER_ANIMATIONS = True  # E1 Görünüm › Animasyonlar; off wins over Windows


def animations_enabled() -> bool:
    """Respect Windows 'Show animations' (SPI_GETCLIENTAREAANIMATION) and the user's own switch."""
    if not USER_ANIMATIONS:
        return False
    if sys.platform != 'win32':
        return True
    on = ctypes.c_bool(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def faded(hex_color, alpha=0.45):
    """Board `.btn[disabled]{opacity:.45}` as an rgba colour (QSS has no opacity)."""
    h = hex_color.lstrip('#')
    return f'rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})'


def qss() -> str:
    c = C
    dark = c['bg'] == DARK['bg']
    # 2.0.11: QSS qlineargradient stops MUST be 100% opaque — rgba(255,255,255,0.05) makes the top 25% of
    # modals, drawers and cards 95% transparent so underlying widgets bleed through! Pre-blend over card/pop instead.
    sheen = (f"qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1E2321, stop:0.28 {c['card']}, stop:1 {c['card']})"
             if dark else
             f"qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFFFFF, stop:1 {c['card']})")
    pop_bg = (f"qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #282F2D, stop:0.22 {c['pop']}, stop:1 {c['pop']})"
              if dark else c['pop'])
    return f"""
    QWidget#root {{ background: {c['bg']}; }}
    QCheckBox {{ color: {c['tx']}; spacing: 8px; }}
    QLineEdit#searchBox {{ background: {c['rail']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 7px 10px; }}
    QLineEdit#searchBox:focus {{ border-color: {c['acc']}; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {faded(c['tx3'], 0.42)}; border-radius: 4px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {c['tx3']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QLabel {{ color: {c['tx']}; background: transparent; }}
    QFrame#qrow QLabel#nm, QFrame#qrow QLabel#site, QPushButton, QToolButton, QCheckBox, QListWidget, QComboBox {{
        font-family: "Segoe UI", sans-serif;
    }}
    QLabel[role="lbl"] {{ color: {c['tx3']}; font-size: 9.5px; font-weight: 800; letter-spacing: 1.5px; }}
    QLabel[role="muted"] {{ color: {c['tx3']}; }}
    QFrame#rail {{ background: {c['rail']}; border-right: 1px solid {c['line']}; }}
    QFrame[role="tile"] {{ background: {sheen}; border: 1px solid {c['line']}; border-radius: 14px; }}
    QFrame[role="tile"]:hover {{ border-color: {faded(c['tx'], 0.14 if dark else 0.18)}; }}
    QFrame#top {{ border-bottom: 1px solid {c['line']}; }}
    QFrame#pasteWrap {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 21px; }}
    QFrame#pasteWrap:focus-within {{ border-color: {c['acc']}; }}
    QLineEdit#paste {{ background: transparent; color: {c['tx']}; border: 0; font-size: 13px; min-height: 34px;
        selection-background-color: {c['acc']}; }}
    QToolButton#ib {{ color: {c['tx']}; background: transparent; border: 1px solid transparent; border-radius: 9px; }}
    QToolButton#ib:hover {{ background: {c['card2']}; border-color: {c['line']}; }}
    QFrame#table {{ background: {sheen}; border: 1px solid {c['line']}; border-radius: 14px; }}
    QFrame#hrow {{ background: transparent; }}
    QLabel#kind {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 9px; }}
    QLabel#nm {{ font-size: 13px; font-weight: 600; }}
    QLabel#site {{ font-size: 11px; color: {c['tx3']}; }}
    QLabel#countCap {{ font-size: 10.5px; color: {c['tx3']}; font-weight: 600; }}
    QLabel#ks {{ font-size: 11px; color: {c['tx3']}; }}
    QLabel#foot {{ font-size: 11.5px; color: {c['tx3']}; }}
    QLabel#sleepPill {{ background: {faded(c['acc'], 0.14)}; color: {c['acc_tx']}; border: 1px solid {faded(c['acc'], 0.34)};
        border-radius: 10px; padding: 2px 9px; font-size: 10.5px; font-weight: 700; }}
    QPushButton#retryAllBtn {{ background: {faded(c['coral'], 0.14)}; color: {c['coral_tx']};
        border: 1px solid {faded(c['coral'], 0.38)}; border-radius: 15px; min-height: 30px; padding: 0 12px; font-size: 12px; font-weight: 700; }}
    QPushButton#retryAllBtn:hover {{ background: {c['coral']}; color: #FFFFFF; border-color: {c['coral']}; }}
    QLabel#newBadge {{ background: {faded(c['mint'], 0.15)}; color: {c['mint_tx']}; border: 1px solid {faded(c['mint'], 0.35)};
        border-radius: 8px; padding: 1px 6px; font-size: 9.5px; font-weight: 800; }}
    QFrame#bulkBar {{ background: {pop_bg}; border: 1.5px solid {faded(c['acc'], 0.45)}; border-radius: 14px; }}
    QFrame#legendRow {{ border-radius: 7px; background: transparent; }}
    QFrame#legendRow:hover {{ background: {c['card2']}; }}
    QLabel#legendName {{ font-size: 12px; color: {c['tx2']}; }}
    QFrame#typeBox {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 11px; }}
    QFrame#typeBox:hover {{ border-color: {c['tx3']}; }}
    QFrame#okRow {{ border-top: 1px solid {c['line']}; }}
    QLabel#pillOk {{ background: rgba(95,195,149,0.14); border-radius: 9px; padding: 2px 8px; font-size: 10.5px; }}
    QPushButton {{ background: {c['card2']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 17px;
        padding: 0 14px; min-height: 34px; font-weight: 600; }}
    QPushButton:hover {{ border-color: {faded(c['acc'], 0.55)}; background: {c['card']}; }}
    QPushButton[primary="true"] {{ background: {c['acc']}; color: {c['on_acc']}; border-color: {c['acc']}; }}
    QPushButton[primary="true"]:hover {{ background: {c['acc_tx']}; border-color: {c['acc_tx']}; }}
    QPushButton:disabled {{ color: {c['tx3']}; border-color: {c['line']}; }}
    QPushButton[primary="true"]:disabled {{ background: {faded(c['acc'])}; color: {faded(c['on_acc'])}; border-color: transparent; }}
    QPushButton[tab="true"] {{ min-height: 30px; border-radius: 8px; padding: 0 9px; color: {c['tx2']}; border: none; background: transparent; }}
    QPushButton[tab="true"]:hover {{ background: {c['card2']}; color: {c['tx']}; }}
    QPushButton[tab="true"]:checked {{ background: {faded(c['acc'], 0.15)}; color: {c['acc_tx']}; }}
    QToolButton#railItem {{ color: {c['tx3']}; background: transparent; border: 0; border-radius: 12px;
        font-size: 10px; font-weight: 600; padding: 6px 0; }}
    QToolButton#railItem:hover {{ background: {c['card']}; color: {c['tx']}; border-color: {c['line']}; }}
    QToolButton#railItem:checked {{ background: {faded(c['mint'], 0.15)}; color: {c['mint_tx']}; border-color: {faded(c['mint'], 0.34)}; }}
    QScrollArea {{ background: transparent; border: 0; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 7px; margin: 4px 2px 4px 0; }}
    QScrollBar::handle:vertical {{ background: {faded(c['tx3'], 0.35)}; border-radius: 3px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {faded(c['tx2'], 0.55)}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; height: 0; border: 0; }}
    QFrame#qrow {{ border-top: 1px solid {c['line']}; border-left: 3px solid transparent; background: transparent; }}
    QFrame#qrow:hover {{ background: {c['card2']}; border-left-color: {c['acc']}; }}
    QFrame#qrow[err="true"] {{ border-left-color: {c['coral']}; }}
    QPushButton#secBtn {{ text-align: left; border: 1px solid transparent; border-radius: 11px; min-height: 38px; padding: 0 12px;
        color: {c['tx2']}; background: transparent; }}
    QPushButton#secBtn:hover {{ background: {c['card']}; color: {c['tx']}; }}
    QPushButton#secBtn:checked {{ background: {c['card']}; color: {c['tx']}; border-color: {faded(c['acc'], 0.35)}; border-left: 3px solid {c['acc']}; }}
    QFrame#seg {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 17px; }}
    QFrame#hudScreen {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 10px; }}
    QPushButton#hudCorner {{ min-height: 0; padding: 0; background: transparent; border: 1px dashed {c['tx3']};
        border-radius: 6px; }}
    QPushButton#hudCorner:hover {{ border: 1px solid {c['mint']}; }}
    QPushButton#hudCorner:checked {{ border: 2px solid {c['mint']}; background: {faded(c['mint'], 0.24)}; }}
    QPushButton#hudCorner:disabled {{ border-color: {c['line']}; background: transparent; }}
    QPushButton#segBtn {{ border: 0; min-height: 28px; border-radius: 14px; padding: 0 11px; color: {c['tx3']};
        background: transparent; font-size: 11.5px; font-weight: 700; }}
    QPushButton#segBtn:hover {{ color: {c['tx']}; }}
    QPushButton#segBtn:checked {{ background: {faded(c['mint'], 0.16)}; color: {c['mint_tx']}; }}
    QFrame#setrow {{ border-top: 1px solid {c['line']}; }}
    QFrame#savebar {{ background: {pop_bg}; border: 1.5px solid {faded(c['mint'], 0.45)}; border-radius: 14px; }}
    QLabel#saveText {{ color: {c['tx']}; font-weight: 700; }}
    QPushButton#saveGhost {{ background: transparent; color: {c['tx2']}; border: 1px solid {c['line']}; }}
    QPushButton#saveGhost:hover {{ color: {c['tx']}; background: {c['card2']}; }}
    QFrame#trk {{ border-top: 1px solid {c['line']}; background: transparent; }}
    QFrame#trk:hover {{ background: {c['card2']}; }}
    QLabel#tn {{ font-size: 13px; font-weight: 600; }}
    QLabel#ta {{ font-size: 11px; color: {c['tx3']}; }}
    QLabel#album {{ font-size: 26px; font-weight: 800; }}
    QLabel#patVar {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 6px; padding: 3px 7px; }}
    QFrame#scanCard {{ background: {sheen}; border: 1.5px solid {c['line']}; border-radius: 13px; }}
    QFrame#scanCard:hover {{ border-color: {faded(c['acc'], 0.50)}; }}
    QFrame#scanCard[on="true"] {{ border: 1.5px solid {c['acc']}; background: {faded(c['acc'], 0.08)}; }}
    QLabel#scanThumb {{ background: {c['card2']}; border: 0; border-top-left-radius: 12px;
        border-top-right-radius: 12px; border-bottom: 1px solid {c['line']}; color: {c['tx3']}; font-size: 11px;
        font-weight: 600; }}
    QLabel#scanName {{ font-size: 12.5px; font-weight: 600; }}
    QLabel#scanMeta {{ font-size: 11px; color: {c['tx3']}; }}
    QLabel#scanTag {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 6px; color: {c['tx2']};
        padding: 2px 6px; }}
    QFrame#doneWin {{ background: {pop_bg}; border: 1.5px solid {c['mint']}; border-radius: 17px; }}
    QFrame#doneWin QLabel {{ background: transparent; }}
    QFrame#warnBox {{ border: 1px solid rgba(242,184,75,0.5); border-radius: 10px; background: transparent; }}
    QPushButton#ghostBtn {{ background: transparent; border-color: transparent; color: {c['tx2']}; }}
    QPushButton#ghostBtn:hover {{ background: {c['card2']}; color: {c['tx']}; }}
    QMenu#trayMenu {{ background: {c['pop']}; border: 1px solid {c['line']}; border-radius: 14px; padding: 6px;
        color: {c['tx']}; font-size: 13px; }}
    QMenu#trayMenu::item {{ min-height: 36px; padding: 0 12px 0 12px; border-radius: 8px; }}
    QMenu#trayMenu::item:selected {{ background: {c['card2']}; color: {c['acc_tx']}; }}
    QMenu#trayMenu::separator {{ height: 1px; background: {c['line']}; margin: 4px 6px; }}
    QMenu#trayMenu::indicator {{ width: 7px; height: 7px; border-radius: 3px; margin-left: 4px; }}
    QMenu#trayMenu::indicator:checked {{ background: {c['acc']}; }}
    QWidget#trayHead {{ border-bottom: 1px solid {c['line']}; background: transparent; }}
    QWidget#scrim {{ background: rgba(0,0,0,0.72); }}
    QFrame#modal {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 15px; }}
    QFrame#modal QListWidget, QFrame#modal QComboBox {{ background: {c['bg']}; color: {c['tx']}; border: 1px solid {c['line']}; padding: 6px; border-radius: 8px; }}
    QFrame#modal QListWidget::item {{ padding: 8px; border-bottom: 1px solid {c['line']}; }}
    QFrame#modal QListWidget::item:hover, QFrame#modal QListWidget::item:selected {{ background: {c['card2']}; color: {c['acc_tx']}; }}
    QFrame#modal QComboBox QAbstractItemView {{ background: {c['card']}; color: {c['tx']}; selection-background-color: {c['card2']}; }}
    QFrame#modal QLabel {{ background: transparent; }}
    QFrame#modalFoot {{ border-top: 1px solid {c['line']}; background: transparent; }}
    QFrame#previewCard {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QLineEdit#inp {{ background: {c['card2']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 10px;
        min-height: 36px; padding: 0 12px; font-size: 13px; selection-background-color: {c['acc']}; }}
    QLineEdit#inp:hover {{ border-color: {c['tx3']}; }}
    QLineEdit#inp:focus {{ border-color: {c['acc']}; }}
    QFrame#fileTile {{ background: {faded(c['acc'], 0.14)}; border: 1px solid {faded(c['acc'], 0.35)}; border-radius: 14px; }}
    QFrame#fact {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QPushButton#linkBtn {{ background: transparent; border: none; color: {c['tx2']}; text-decoration: underline;
        padding: 0 4px; min-height: 30px; }}
    QPushButton#linkBtn:hover {{ color: {c['tx']}; }}
    QFrame#qcard {{ background: {c['card2']}; border: 1.5px solid {c['line']}; border-radius: 12px; }}
    QFrame#qcard:hover {{ border-color: {c['tx3']}; }}
    QFrame#qcard[on="true"] {{ border: 1.5px solid {c['acc']}; background: rgba(106,168,255,0.12); }}
    QLabel#qsub {{ font-size: 11px; color: {c['tx3']}; }}
    QLabel#bestTag {{ font-size: 9px; font-weight: 800; letter-spacing: 1px; color: {c['mint_tx']}; }}
    QPushButton#startBtn {{ min-height: 42px; padding: 0 20px; font-size: 13.5px; }}
    QPushButton#startBtn[amber="true"] {{ background: {c['amber']}; border-color: {c['amber']}; color: #1A1405; }}
    QFrame#fileTile[amber="true"] {{ background: {faded(c['amber'], 0.1)}; border-color: {faded(c['amber'], 0.5)}; }}
    QLabel#h1 {{ font-size: 22px; font-weight: 700; }}
    QLabel#axis {{ font-size: 10.5px; color: {c['tx3']}; }}
    QFrame#siteRow {{ border-radius: 8px; background: transparent; }}
    QFrame#siteRow:hover {{ background: {c['card2']}; }}
    QFrame#rec {{ background: transparent; }}
    QFrame#searchWrap {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 19px; }}
    QFrame#searchWrap:focus-within {{ border-color: {c['acc']}; }}
    QLineEdit#search {{ background: transparent; border: 0; color: {c['tx']}; min-height: 34px; }}
    QFrame#drawer {{ background: {sheen}; border-left: 1px solid {faded(c['acc'], 0.36)}; }}
    QFrame#dsec {{ border-top: 1px solid {c['line']}; background: transparent; }}
    QFrame#drawerFoot {{ border-top: 1px solid {c['line']}; background: {c['card']}; }}
    QPushButton#ibPush {{ background: transparent; border: 1px solid transparent; border-radius: 9px; min-height: 0;
        padding: 0; }}
    QPushButton#ibPush:hover {{ background: {c['card2']}; border-color: {c['line']}; }}
    QPushButton#dangerBtn {{ color: {c['coral_tx']}; border-color: {c['coral']}; }}
    QPushButton#dangerFill {{ background: {c['coral']}; color: #1A0603; border-color: {c['coral']}; }}
    QFrame#doneWin[tone="amber"] {{ border-color: {c['amber']}; }}
    QFrame#doneWin[tone="coral"] {{ border-color: {c['coral']}; }}
    QFrame#bbBox {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 11px; }}
    QFrame#bbBox[tone="amber"] {{ border-color: {faded(c['amber'], 0.4)}; background: {faded(c['amber'], 0.06)}; }}
    QFrame#bbBox[tone="mint"] {{ border-color: {faded(c['mint'], 0.5)}; background: {faded(c['mint'], 0.07)}; }}
    QFrame#bbBox[tone="coral"] {{ border-color: {faded(c['coral'], 0.5)}; background: {faded(c['coral'], 0.07)}; }}
    QFrame#bbTimer {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 10px; }}
    QFrame#choice {{ background: {c['card2']}; border: 1.5px solid {c['line']}; border-radius: 11px; }}
    QFrame#choice:hover {{ border-color: {c['tx3']}; }}
    QFrame#choice[on="true"] {{ border-color: {c['acc']}; background: {faded(c['acc'], 0.08)}; }}
    QFrame#choice[on="true"][danger="true"] {{ border-color: {c['coral']}; background: {faded(c['coral'], 0.09)}; }}
    QRadioButton#choiceRadio {{ color: {c['tx']}; font-size: 13.5px; font-weight: 600; spacing: 10px; background: transparent; }}
    QRadioButton#choiceRadio:disabled {{ color: {c['tx3']}; }}
    QRadioButton#choiceRadio::indicator {{ width: 14px; height: 14px; border-radius: 9px; border: 2px solid {c['tx3']}; }}
    QRadioButton#choiceRadio::indicator:checked {{ border-color: {c['acc']};
        background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {c['acc']}, stop:0.55 {c['acc']}, stop:0.6 transparent); }}
    QFrame#choice[danger="true"] QRadioButton#choiceRadio::indicator:checked {{ border-color: {c['coral']};
        background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {c['coral']}, stop:0.55 {c['coral']}, stop:0.6 transparent); }}
    QLabel#whyLine {{ color: {c['tx3']}; background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 8px;
        padding: 6px 8px; }}
    QFrame#offBanner {{ border: 1px solid rgba(242,184,75,0.55); border-radius: 12px; background: rgba(242,184,75,0.08); }}
    QFrame#diskBar {{ background: {c['track']}; border-radius: 4px; }}
    QFrame#diskFill {{ background: {c['amber']}; border-radius: 4px; }}
    QFrame#dropZone {{ background: transparent; border: 0; }}
    QPushButton#pathLink {{ background: transparent; border: 0; min-height: 0; padding: 0; color: {c['tx3']};
        text-align: left; }}
    QPushButton#pathLink:hover {{ color: {c['acc_tx']}; }}
    QLabel#holdHint {{ color: {c['tx3']}; background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 9px;
        padding: 2px 8px; font-size: 10.5px; }}
    QFrame#factsRow {{ border-bottom: 1px solid {c['line']}; background: transparent; }}
    QFrame#factCell {{ border-left: 1px solid {c['line']}; background: transparent; }}
    QFrame#factFirst {{ background: transparent; }}
    QFrame#scanCard2 {{ background: {c['card2']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QFrame#scanCard2[tone="mint"] {{ border-color: rgba(95,195,149,0.55); background: rgba(95,195,149,0.08); }}
    QFrame#scanCard2[tone="coral"] {{ border-color: rgba(232,97,77,0.65); background: rgba(232,97,77,0.09); }}
    QFrame#scanCard2[tone="amber"] {{ border-color: rgba(242,184,75,0.55); background: rgba(242,184,75,0.08); }}
    QFrame#scanCard2 QLabel {{ background: transparent; }}
    QLabel#shieldBox {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 10px; }}
    QCheckBox#smallCheck {{ color: {c['tx3']}; font-size: 12px; spacing: 8px; background: transparent; }}
    QCheckBox#smallCheck:hover {{ color: {c['tx2']}; }}
    QCheckBox#smallCheck::indicator {{ width: 14px; height: 14px; border-radius: 5px; border: 1.5px solid {c['tx3']}; }}
    QCheckBox#smallCheck::indicator:checked {{ background: {c['acc']}; border-color: {c['acc']}; }}
    QFrame#qrow[sel="true"] {{ background: rgba(106,168,255,0.10); border-left-color: {c['acc']}; }}
    QToolButton#rowAct {{ background: transparent; border: 1px solid transparent; border-radius: 9px; }}
    QToolButton#rowAct:hover {{ background: {c['card']}; border-color: {c['line']}; }}
    QFrame#histRow {{ background: transparent; border-top: 1px solid {c['line']}; }}
    QFrame#histRow[first="true"] {{ border-top: 0; }}
    QFrame#histRow:hover {{ background: {c['card2']}; }}
    QLabel#histName {{ font-size: 13px; font-weight: 600; }}
    QFrame#histRow[gone="true"] QLabel#histName {{ color: {c['tx3']}; text-decoration: line-through; }}
    QPushButton#smallBtn {{ min-height: 28px; border-radius: 14px; padding: 0 12px; font-size: 12px; }}
    QToolButton#ib[danger="true"]:hover {{ border-color: {c['coral']}; }}
    QLabel#noneTile {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 12px;
        color: {c['tx3']}; }}
    QFrame#toast {{ background: {pop_bg}; border: 1px solid {faded(c['mint'], 0.45)}; border-radius: 12px; }}
    QLabel#okc {{ background: rgba(95,195,149,0.20); border-radius: 12px; }}
    QFrame#welcomeWin {{ background: {c['card']}; }}
    QFrame#welcomeWin QLabel {{ background: transparent; }}
    QFrame#welcomeLeft {{ background: {c['rail']}; border-right: 1px solid {c['line']}; }}
    QLabel#paneTitle {{ font-size: 22px; font-weight: 700; }}
    QFrame#plainRow {{ border: 0; background: transparent; }}
    QPushButton#dayPill {{ min-width: 44px; min-height: 34px; border-radius: 17px; padding: 0 8px; color: {c['tx2']};
        background: transparent; }}
    QPushButton#dayPill:checked {{ background: {c['acc']}; border-color: {c['acc']}; color: {c['on_acc']}; }}
    QLineEdit#timeInp {{ background: {c['card2']}; color: {c['tx']}; border: 1px solid {c['line']}; border-radius: 10px;
        padding: 6px 12px; selection-background-color: {c['acc']}; }}
    QLineEdit#timeInp:focus {{ border-color: {c['acc']}; }}
    QFrame#toolBtn {{ background: transparent; border: 1px solid transparent; border-radius: 12px; }}
    QFrame#toolBtn:hover, QFrame#toolBtn:focus {{ background: {c['card']}; }}
    QFrame#toolBtn[on="true"] {{ background: {c['card']}; border-color: {c['acc']}; }}
    QFrame#toolBtn QLabel {{ background: transparent; }}
    QPlainTextEdit#linksBox {{ background: {c['card2']}; color: {c['tx']}; border: 1px solid {c['line']};
        border-radius: 10px; padding: 8px; font-family: '{MONO}'; font-size: 12px; }}
    """
