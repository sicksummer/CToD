"""Builds the app icons from res/wawaj.png; run again after changing it:

    python res/make_icons.py

- res/wawaj.ico: Windows executable icon (pysidedeploy.spec), several sizes.
- res/ios/Assets.xcassets: iOS app icon (a single 1024 x 1024 image) to add to the Xcode project.
- res/android/icon.png: Android launcher icon (512 x 512), used by deploy.sh (android target).
"""

import json
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage

RES = Path(__file__).resolve().parent
SOURCE = RES / "wawaj.png"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
ANDROID_ICON_SIZE = 512


def scaled_png(image: QImage, size: int, alpha: bool = True) -> bytes:
    scaled = image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    # iOS app icons must not have an alpha channel.
    scaled = scaled.convertToFormat(QImage.Format_ARGB32 if alpha else QImage.Format_RGB32)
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


def write_android_icon(image: QImage, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(scaled_png(image, ANDROID_ICON_SIZE))


def write_ios_assets(image: QImage, folder: Path) -> None:
    info = {"author": "xcode", "version": 1}
    icon_set = folder / "Assets.xcassets" / "AppIcon.appiconset"
    icon_set.mkdir(parents=True, exist_ok=True)
    (folder / "Assets.xcassets" / "Contents.json").write_text(json.dumps({"info": info}, indent=2) + "\n")
    (icon_set / "AppIcon.png").write_bytes(scaled_png(image, 1024, alpha=False))
    contents = {"images": [{"filename": "AppIcon.png", "idiom": "universal", "platform": "ios",
                            "size": "1024x1024"}], "info": info}
    (icon_set / "Contents.json").write_text(json.dumps(contents, indent=2) + "\n")


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (image scaling)
    image = QImage(str(SOURCE))
    if image.isNull():
        print(f"cannot read {SOURCE}", file=sys.stderr)
        return 1
    write_ico(image, RES / "wawaj.ico")
    write_ios_assets(image, RES / "ios")
    write_android_icon(image, RES / "android" / "icon.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
