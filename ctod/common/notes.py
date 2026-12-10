"""Notes with inline images.

Stored notes are plain text in which each image is one OBJECT character (U+FFFC); the todo's image
list holds the images in the same order. The editor (a QML TextArea) shows them as inline images,
so an image behaves like one character of the text and several can share a line.
"""

from functools import lru_cache
from typing import Iterable, List, Tuple

import shiboken6
from PySide6.QtCore import QObject, QPointF, QUrl, Qt, Slot
from PySide6.QtGui import (
    QImage,
    QImageReader,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
)
# Importing QtQuick registers QQuickTextDocument; without it, a TextArea's textDocument
# reaches the slots below as a plain QObject.
from PySide6.QtQuick import QQuickTextDocument

OBJECT = "\ufffc"
# Images are shown at most this large in notes (keeping their aspect ratio).
MAX_WIDTH = 120
MAX_HEIGHT = 90


def align_notes(notes: str, count: int) -> str:
    """Notes with exactly `count` image markers: extra markers are dropped from the end and
    missing ones (e.g. images saved before images were inline) are appended on a new line."""
    have = notes.count(OBJECT)
    if have > count:
        parts = notes.split(OBJECT)
        notes = OBJECT.join(parts[:count + 1]) + "".join(parts[count + 1:])
    elif have < count:
        separator = "\n" if notes and not notes.endswith("\n") else ""
        notes += separator + OBJECT * (count - have)
    return notes


def drop_markers(notes: str, indices: Iterable[int]) -> str:
    """Notes without the image markers at the given (0-based) image indices."""
    drop = set(indices)
    if not drop:
        return notes
    parts = notes.split(OBJECT)
    out = [parts[0]]
    for i, part in enumerate(parts[1:]):
        if i not in drop:
            out.append(OBJECT)
        out.append(part)
    return "".join(out)


def plain_text(notes: str) -> str:
    """Notes without image markers (for notifications)."""
    return notes.replace(OBJECT, "").strip()


@lru_cache(maxsize=1024)
def _image_size(path: str) -> Tuple[int, int]:
    size = QImageReader(path).size()
    return (size.width(), size.height()) if size.isValid() and not size.isEmpty() else (0, 0)


def display_size(path: str, max_width: int = MAX_WIDTH, max_height: int = MAX_HEIGHT) -> Tuple[int, int]:
    """Size an image is shown at in notes; a square of max_height if it cannot be read."""
    width, height = _image_size(path)
    if not width:
        return max_height, max_height
    scale = min(1.0, max_width / width, max_height / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _local_path(url: str) -> str:
    return QUrl(url).toLocalFile() if url.startswith("file:") else url


def _text_document(quick_document) -> QTextDocument:
    """The QTextDocument of a TextArea's textDocument (or the document itself)."""
    if isinstance(quick_document, QTextDocument):
        return quick_document
    if not isinstance(quick_document, QQuickTextDocument):
        if not quick_document.inherits("QQuickTextDocument"):
            raise TypeError(f"not a text document: {quick_document!r}")
        quick_document = shiboken6.wrapInstance(shiboken6.getCppPointer(quick_document)[0],
                                                QQuickTextDocument)
    return quick_document.textDocument()


def _insert_image(cursor: QTextCursor, document: QTextDocument, url: str) -> None:
    url = str(url)
    if "://" not in url and not url.startswith(("file:", "content:", "qrc:")):
        # A plain path (an image picked on Android and not saved yet): name it as a URL, so that
        # the full-size viewer and the repository can use it like any other image.
        url = QUrl.fromLocalFile(url).toString()
    path = _local_path(url)
    width, height = display_size(path)
    image = QImage(path)
    if not image.isNull():
        # Pre-scaled (2x for high-DPI screens) so the editor does not load full-size photos.
        image = image.scaled(width * 2, height * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        document.addResource(QTextDocument.ImageResource, QUrl(url), image)
    fmt = QTextImageFormat()
    fmt.setName(url)
    fmt.setWidth(width)
    fmt.setHeight(height)
    cursor.insertImage(fmt)


def set_content(document: QTextDocument, notes: str, images: List[str]) -> None:
    """Fill the document with the notes text and their inline images."""
    notes = align_notes(notes, len(images))
    undo = document.isUndoRedoEnabled()
    document.setUndoRedoEnabled(False)  # loading is not an edit
    document.clear()
    cursor = QTextCursor(document)
    parts = notes.split(OBJECT)
    for i, part in enumerate(parts):
        if part:
            cursor.insertText(part)
        if i < len(images):
            _insert_image(cursor, document, images[i])
    document.setUndoRedoEnabled(undo)


def fix_text_formats(document: QTextDocument) -> None:
    """Give text typed right after an image (which inherits the image's format and is then not
    drawn) a plain character format again. Merged into the edit that caused it, for undo."""
    runs = []
    block = document.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid() and fragment.charFormat().isImageFormat():
                start = None
                text = fragment.text()
                for i, ch in enumerate(text + OBJECT):
                    if ch != OBJECT and start is None:
                        start = i
                    elif ch == OBJECT and start is not None:
                        runs.append((fragment.position() + start, fragment.position() + i))
                        start = None
            it += 1
        block = block.next()
    if not runs:
        return
    cursor = QTextCursor(document)
    cursor.joinPreviousEditBlock()
    for start, end in runs:
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cursor.setCharFormat(QTextCharFormat())
    cursor.endEditBlock()


def content(document: QTextDocument) -> Tuple[str, List[str]]:
    """(notes, image URLs) of the document. Object characters that are not images are dropped."""
    texts, images = [], []
    block = document.begin()
    while block.isValid():
        if block != document.begin():
            texts.append("\n")
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                text = fragment.text()
                if fmt.isImageFormat():
                    # Text typed right after an image inherits its format: keep those characters.
                    name = fmt.toImageFormat().name()
                    for ch in text:
                        if ch == OBJECT:
                            texts.append(OBJECT)
                            images.append(name)
                        else:
                            texts.append("\n" if ch == "\u2028" else ch)
                else:
                    texts.append(text.replace(OBJECT, "").replace("\u2028", "\n"))
            it += 1
        block = block.next()
    return "".join(texts), images


def image_at(document: QTextDocument, x: float, y: float) -> str:
    """URL of the image at document point (x, y), or ""."""
    layout = document.documentLayout()
    pos = layout.hitTest(QPointF(x, y), Qt.FuzzyHit)
    for candidate in (pos, pos - 1):
        if candidate < 0 or document.characterAt(candidate) != OBJECT:
            continue
        cursor = QTextCursor(document)
        cursor.setPosition(candidate)
        cursor.setPosition(candidate + 1, QTextCursor.KeepAnchor)
        fmt = cursor.charFormat()
        if not fmt.isImageFormat():
            continue
        block = document.findBlock(candidate)
        text_layout = block.layout()
        if text_layout is None:  # not laid out yet
            continue
        rel = candidate - block.position()
        # lineForTextPosition() happily returns a QTextLine pointing nowhere (its y() then
        # crashes), so look the line up in the layout instead.
        line = None
        for i in range(text_layout.lineCount()):
            candidate_line = text_layout.lineAt(i)
            if (candidate_line.isValid()
                    and candidate_line.textStart() <= rel <= candidate_line.textStart() + candidate_line.textLength()):
                line = candidate_line
                break
        if line is None:
            continue
        # The block's rect is in document coordinates and already includes its layout's position.
        origin = layout.blockBoundingRect(block).topLeft()
        left = origin.x() + line.cursorToX(rel)[0]
        right = origin.x() + line.cursorToX(rel + 1)[0]
        top = origin.y() + line.y()
        if min(left, right) <= x <= max(left, right) and top <= y <= top + line.height():
            return fmt.toImageFormat().name()
    return ""


class NotesEditor(QObject):
    """Slots for the details page's notes TextArea (passed as its textDocument)."""

    @Slot(QObject, str, "QVariantList")
    def load(self, quick_document, notes, images) -> None:
        set_content(_text_document(quick_document), notes or "", [str(u) for u in images or []])

    @Slot(QObject, result="QVariantMap")
    def content(self, quick_document) -> dict:
        """Notes and images of the editor; also repairs the format of text typed after images."""
        document = _text_document(quick_document)
        fix_text_formats(document)
        notes, images = content(document)
        return {"notes": notes, "images": images}

    @Slot(QObject, int, int, "QVariantList")
    def insertImages(self, quick_document, start, end, urls) -> None:
        """Insert images at `start`, replacing the text up to `end`."""
        document = _text_document(quick_document)
        cursor = QTextCursor(document)
        last = document.characterCount() - 1
        cursor.setPosition(max(0, min(start, last)))
        cursor.setPosition(max(0, min(max(start, end), last)), QTextCursor.KeepAnchor)
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        for url in urls or []:
            _insert_image(cursor, document, str(url))
        cursor.endEditBlock()

    @Slot(QObject, float, float, result=str)
    def imageAt(self, quick_document, x, y) -> str:
        return image_at(_text_document(quick_document), x, y)
