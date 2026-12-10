"""Pasting images from the clipboard into a todo's notes."""

import uuid
from pathlib import Path
from typing import List

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QGuiApplication

from .images import IMAGE_SUFFIXES


class ImagePaster(QObject):
    """paste(): image file URLs for the clipboard content, or [] to paste it as text.

    Copied image files are used as they are; image data (screenshots, "Copy image") is saved as a
    PNG in `directory`. The details page copies the files into the image store when saving.
    """

    def __init__(self, directory: Path, clipboard=None, parent=None):
        super().__init__(parent)
        self._dir = Path(directory)
        self._clipboard = clipboard

    def _get_clipboard(self):
        return self._clipboard if self._clipboard is not None else QGuiApplication.clipboard()

    @Slot(result="QVariantList")
    def paste(self) -> List[str]:
        clipboard = self._get_clipboard()
        mime = clipboard.mimeData()
        if mime is None:
            return []
        if mime.hasUrls():
            # Android file managers put content:// URIs on the clipboard instead of local paths.
            urls = [url for url in mime.urls()
                    if (url.isLocalFile()
                        and Path(url.toLocalFile()).suffix.lower() in IMAGE_SUFFIXES)
                    or url.scheme() == "content"]
            if urls:
                return [url.toString() for url in urls]
        # Office apps put a picture of copied text on the clipboard too: text wins.
        if mime.hasText() and mime.text().strip():
            return []
        if not mime.hasImage():
            return []
        image = clipboard.image()
        if image.isNull():
            return []
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / (uuid.uuid4().hex + ".png")
        if not image.save(str(path), "PNG"):
            return []
        return [QUrl.fromLocalFile(str(path)).toString()]
