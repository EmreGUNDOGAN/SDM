"""Render the approved E11 brand assets into assets/brand/ (no window, deterministic):
sdm.ico (16–256), mark PNGs per size and variant, Inno Setup wizard BMPs (1× and 2×), extension icons.
Run: python tools/make_brand.py (no window opens; the native platform is needed for system fonts) — the files are adopted by the 2.0.0 entry PR."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from ui import brand, theme  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / 'assets' / 'brand'
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(img):
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, 'PNG')
    return bytes(buf.data())


def write_ico(path, images):
    """Vista+ ICO with PNG-compressed entries (sizes ≥ 256 stored as 0)."""
    blobs = [png_bytes(img) for img in images]
    head = struct.pack('<HHH', 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b''
    for img, blob in zip(images, blobs):
        w = img.width() if img.width() < 256 else 0
        entries += struct.pack('<BBBBHHII', w, w, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(head + entries + b''.join(blobs))


def main():
    app = QGuiApplication(sys.argv)  # noqa: F841 — fonts and painting need it
    theme.load_fonts()
    OUT.mkdir(parents=True, exist_ok=True)
    write_ico(OUT / 'sdm.ico', [brand.mark_image(n) for n in ICO_SIZES])
    for variant in brand.VARIANTS:
        for n in ICO_SIZES:
            brand.mark_image(n, variant).save(str(OUT / f'mark-{variant}-{n}.png'))
    for n in (16, 32, 48, 128):
        brand.mark_image(n).save(str(OUT / f'extension-{n}.png'))
    for scale in (1, 2):
        suffix = '' if scale == 1 else '@2x'
        brand.wizard_image(scale).save(str(OUT / f'wizard{suffix}.bmp'))
        brand.wizard_small(scale).save(str(OUT / f'wizard-small{suffix}.bmp'))
    print(f'brand assets: {len(list(OUT.iterdir()))} files in {OUT.name}/')


if __name__ == '__main__':
    main()
