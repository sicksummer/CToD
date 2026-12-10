import shutil
import uuid
from pathlib import Path
from typing import Iterable, Optional

from PySide6.QtCore import QBuffer, QFile, QIODevice, QUrl
from PySide6.QtGui import QImageReader

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
# QImageReader reports "jpeg", not "jpg".
_FORMAT_SUFFIXES = {"png": ".png", "jpeg": ".jpg", "jpg": ".jpg",
                    "gif": ".gif", "bmp": ".bmp", "webp": ".webp"}


def _content_url(value: str) -> bool:
    return value.startswith("content:")


def _local_path(url_or_path: str) -> Path:
    if url_or_path.startswith("file:"):
        return Path(QUrl(url_or_path).toLocalFile())
    return Path(url_or_path)


def _format_suffix(format_name: str) -> Optional[str]:
    return _FORMAT_SUFFIXES.get(format_name.lower())


class ImageStore:
    """Image attachments of todos, copied into the app data folder and referenced by file name."""

    def __init__(self, directory: Path):
        self._dir = Path(directory)

    def path(self, name: str) -> Path:
        return self._dir / name

    def url(self, name: str) -> str:
        return QUrl.fromLocalFile(str(self.path(name))).toString()

    def stored_name(self, url_or_path: str) -> Optional[str]:
        """File name if the image is already in the store, else None."""
        if _content_url(url_or_path):
            return None
        path = _local_path(url_or_path)
        if path.parent.resolve() == self._dir.resolve() and path.exists():
            return path.name
        return None

    def import_file(self, url_or_path: str) -> str:
        """Copy an image into the store and return its new file name."""
        if _content_url(url_or_path):
            return self._import_content_url(url_or_path)
        src = _local_path(url_or_path)
        suffix = src.suffix.lower()
        if suffix not in IMAGE_SUFFIXES:
            raise ValueError(f"not a supported image: {src.name}")
        if not src.is_file():
            raise ValueError(f"image not found: {src}")
        self._dir.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex + suffix
        shutil.copyfile(src, self.path(name))
        return name

    def _import_content_url(self, url: str) -> str:
        """Copy an Android content:// URI (returned by the native file dialog)."""
        src = QFile(url)
        if not src.open(QIODevice.ReadOnly):
            raise ValueError(f"image not found: {url}")
        try:
            data = src.readAll()
        finally:
            src.close()
        if len(data) == 0:
            raise ValueError(f"image not found: {url}")
        buffer = QBuffer(data)
        if not buffer.open(QIODevice.ReadOnly):
            raise ValueError(f"cannot read image: {url}")
        reader = QImageReader(buffer)
        suffix = _format_suffix(bytes(reader.format()).decode("ascii", "ignore"))
        if suffix is None:
            raise ValueError(f"not a supported image: {QUrl(url).fileName() or url}")
        self._dir.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex + suffix
        self.path(name).write_bytes(bytes(data))
        return name

    def delete(self, names: Iterable[str]) -> None:
        for name in names:
            try:
                self.path(name).unlink()
            except FileNotFoundError:
                pass
