# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = []
datas += [('assets/logo.png', 'assets')]
datas += [('assets/sdm.ico', 'assets')]
datas += [('assets/icons', 'assets/icons')]
datas += [('assets/fonts', 'assets/fonts')]
datas += [('assets/brand', 'assets/brand')]
datas += [('assets/sounds', 'assets/sounds')]
datas += [('notices/Prism-LICENSE.txt', 'notices')]
datas += [('notices/libtorrent-LICENSE.txt', 'notices')]
from pathlib import Path
# Runtime tools only; CI helpers, caches and local reports are never bundled.
datas += [(str(path),'tools') for path in Path('tools').iterdir()
          if path.is_file() and (path.suffix.lower() in ('.exe','.dll','.txt','.md') or path.name=='LICENSE')]
binaries = []
hiddenimports = ['plyer.platforms.win.notification']
hiddenimports += ['torrent_engine', 'site_scan', 'curl_import', 'download_destination']
hiddenimports += ['media_postprocess', 'torrent_adapter', 'sounds']
tmp_ret = collect_all('yt_dlp')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('yt_dlp_ejs')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', '_tkinter', 'ttkbootstrap', 'tkinterdnd2', 'pystray'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SDM',
    icon='assets/sdm.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='SDM',
)
