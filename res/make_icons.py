"""Builds the app icon from res/wawaj.png; run again after changing it:

    python res/make_icons.py

- res/wawaj.ico: Windows executable icon (pysidedeploy.spec), several sizes.
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage

RES = Path(__file__).resolve().parent
SOURCE = RES / "wawaj.png"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def scaled_png(image: QImage, size: int) -> bytes:
    scaled = image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    scaled = scaled.convertToFormat(QImage.Format_ARGB32)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    scaled.save(buffer, "PNG")
    return bytes(data)


def write_ico(image: QImage, path: Path) -> None:
    """An .ico with PNG-compressed images (supported since Windows Vista)."""
    images = [scaled_png(image, size) for size in ICO_SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, data in zip(ICO_SIZES, images):
        side = size if size < 256 else 0  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(images))


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (image scaling)
    image = QImage(str(SOURCE))
    if image.isNull():
        print(f"cannot read {SOURCE}", file=sys.stderr)
        return 1
    write_ico(image, RES / "wawaj.ico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
