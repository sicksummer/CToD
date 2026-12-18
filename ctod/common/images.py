import shutil
import uuid
from pathlib import Path
from typing import Iterable, Optional

from PySide6.QtCore import QUrl

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


def _local_path(url_or_path: str) -> Path:
    if url_or_path.startswith("file:"):
        return Path(QUrl(url_or_path).toLocalFile())
    return Path(url_or_path)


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
        path = _local_path(url_or_path)
        if path.parent.resolve() == self._dir.resolve() and path.exists():
            return path.name
        return None

    def import_file(self, url_or_path: str) -> str:
        """Copy an image into the store and return its new file name."""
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

    def delete(self, names: Iterable[str]) -> None:
        for name in names:
            try:
                self.path(name).unlink()
            except FileNotFoundError:
                pass
