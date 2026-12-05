"""Picking images on Android.

The Qt file dialog cannot be used there: on MIUI/HyperOS the picked file never comes back (the
system loses the activity result), so ImagePickActivity (android/src) runs the system document
picker itself, copies the images into <data>/picked/ and writes a ready.txt marker. This class
watches that folder and emits the picked files, which the details page inserts into the notes.
"""

from pathlib import Path

from PySide6.QtCore import Property, QFileSystemWatcher, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from .reminders import is_android

PICK_DIR = "picked"
READY = "ready.txt"
PICK_URL = "ctod-pick://images"


class ImagePicker(QObject):
    """Opens the Android image picker; picked holds the files whose names are in picked/."""

    picked = Signal(list)  # local file names, in the order the picker returned them

    def __init__(self, data_dir, parent=None):
        super().__init__(parent)
        self._dir = Path(data_dir) / PICK_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self._watcher = QFileSystemWatcher([str(self._dir)], self)
        self._watcher.directoryChanged.connect(self._read)
        self.clear()

    def _get_available(self) -> bool:
        return is_android()

    available = Property(bool, _get_available, constant=True)

    @Slot()
    def open(self) -> None:
        QDesktopServices.openUrl(QUrl(PICK_URL))

    @Slot()
    def clear(self) -> None:
        """Drop images picked for an edit that was abandoned (or that could not be read)."""
        for path in self._dir.iterdir():
            try:
                path.unlink()
            except OSError:
                pass

    def _read(self, _path: str = "") -> None:
        """The picker writes ready.txt after copying the images: their files are complete then."""
        marker = self._dir / READY
        if not marker.exists():
            return
        try:
            marker.unlink()
        except OSError:
            return
        files = sorted(str(p) for p in self._dir.iterdir()
                       if p.is_file() and p.name != READY)
        if files:
            self.picked.emit(files)
