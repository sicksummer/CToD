"""Notes with inline images, text sizes and links.

Stored notes are plain text in which each image is one OBJECT character (U+FFFC); the todo's image
list holds the images in the same order. The editor (a QML TextArea) shows them as inline images,
so an image behaves like one character of the text and several can share a line.

Text sizes and links are kept apart from the text (Todo.notes_format), as JSON runs
[start, end, size, href] over the notes text (Python string indices): size "large" (headings),
"small" (comments) or "" (normal), href the link's address or "". Plain notes have no runs.
"""

import bisect
import json
from functools import lru_cache
from typing import Iterable, List, Sequence, Tuple, Union

import shiboken6
from PySide6.QtCore import QObject, QPointF, QUrl, Qt, Slot
from PySide6.QtGui import (
    QColor,
    QImage,
    QImageReader,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
)
# Importing QtQuick registers QQuickTextDocument; without it, a TextArea's textDocument
# reaches the slots below as a plain QObject.
from PySide6.QtQuick import QQuickTextDocument

OBJECT = "\ufffc"
# Images are shown at most this large in notes (keeping their aspect ratio).
MAX_WIDTH = 120
MAX_HEIGHT = 90
# Text sizes relative to the normal notes text.
SIZE_RATIOS = {"small": 0.85, "large": 1.4}
LINK_COLOR = "#007AFF"
# Marks a size set in the editor, so it reads back by name whatever the font.
_SIZE_PROPERTY = QTextFormat.Property.UserProperty + 1

# (start, end, size, href)
Run = Tuple[int, int, str, str]


def parse_format(text: str) -> List[Run]:
    """The runs of a notes format; [] for "" or anything malformed."""
    try:
        data = json.loads(text) if text else []
    except (TypeError, ValueError):
        return []
    runs = []
    for item in data if isinstance(data, list) else []:
        try:
            start, end, size, href = item
            start, end = int(start), int(end)
        except (TypeError, ValueError):
            continue
        size = size if size in SIZE_RATIOS else ""
        href = href if isinstance(href, str) else ""
        if end > start and (size or href):
            runs.append((start, end, size, href))
    return runs


def dump_format(runs: Iterable[Run]) -> str:
    """A notes format from runs (adjacent equal runs merged); "" without any."""
    merged: List[Run] = []
    for start, end, size, href in sorted(runs):
        if end <= start or not (size or href):
            continue
        if merged and merged[-1][1] == start and merged[-1][2:] == (size, href):
            merged[-1] = (merged[-1][0], end, size, href)
        else:
            merged.append((start, end, size, href))
    return json.dumps([list(r) for r in merged], ensure_ascii=False, separators=(",", ":")) if merged else ""


def segments(text: str, fmt: Union[str, Sequence[Run]]) -> List[Run]:
    """The text cut into pieces (start, end, size, href) of one size and link each, covering all
    of it; runs reaching past the text are cut off."""
    runs = parse_format(fmt) if isinstance(fmt, str) else list(fmt)
    n = len(text)
    cuts = {0, n}
    for start, end, _size, _href in runs:
        cuts.update((min(max(start, 0), n), min(max(end, 0), n)))
    points = sorted(cuts)
    out = []
    for a, b in zip(points, points[1:]):
        size = href = ""
        for start, end, run_size, run_href in runs:
            if start <= a and b <= end:
                size, href = run_size or size, run_href or href
        out.append((a, b, size, href))
    return out


def drop_format_markers(notes: str, fmt: str, indices: Iterable[int]) -> str:
    """The format of the notes after drop_markers(notes, indices): runs moved back over the
    removed image markers."""
    drop = set(indices)
    if not drop or not fmt:
        return fmt
    markers = [pos for pos, ch in enumerate(notes) if ch == OBJECT]
    removed = [pos for i, pos in enumerate(markers) if i in drop]

    def shift(pos: int) -> int:
        return pos - bisect.bisect_left(removed, pos)

    return dump_format((shift(s), shift(e), size, href) for s, e, size, href in parse_format(fmt))


def normalize_url(text: str) -> str:
    """A link address as typed, with https:// added when it names no scheme."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" in text or text.lower().startswith(("mailto:", "tel:")):
        return text
    return "https://" + text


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


def _set_size(fmt: QTextCharFormat, document: QTextDocument, size: str) -> None:
    for prop in (_SIZE_PROPERTY, QTextFormat.Property.FontPointSize, QTextFormat.Property.FontPixelSize):
        fmt.clearProperty(prop)
    if size not in SIZE_RATIOS:
        return
    base, ratio = document.defaultFont(), SIZE_RATIOS[size]
    if base.pixelSize() > 0:
        fmt.setProperty(QTextFormat.Property.FontPixelSize, max(1, round(base.pixelSize() * ratio)))
    else:
        fmt.setFontPointSize(base.pointSizeF() * ratio)
    fmt.setProperty(_SIZE_PROPERTY, size)


def _set_link(fmt: QTextCharFormat, href: str) -> None:
    if href:
        fmt.setAnchor(True)
        fmt.setAnchorHref(href)
        fmt.setForeground(QColor(LINK_COLOR))
        fmt.setFontUnderline(True)
    else:
        for prop in (QTextFormat.Property.IsAnchor, QTextFormat.Property.AnchorHref,
                     QTextFormat.Property.ForegroundBrush, QTextFormat.Property.TextUnderlineStyle):
            fmt.clearProperty(prop)


def _attributes(fmt: QTextCharFormat) -> Tuple[str, str]:
    """(size, href) of a text format."""
    size = fmt.property(_SIZE_PROPERTY)
    return (size if size in SIZE_RATIOS else "", fmt.anchorHref() if fmt.isAnchor() else "")


def _text_format(document: QTextDocument, size: str = "", href: str = "") -> QTextCharFormat:
    fmt = QTextCharFormat()
    _set_size(fmt, document, size)
    _set_link(fmt, href)
    return fmt


def set_content(document: QTextDocument, notes: str, images: List[str], fmt: str = "") -> None:
    """Fill the document with the notes text, their inline images and their sizes and links."""
    notes = align_notes(notes, len(images))
    undo = document.isUndoRedoEnabled()
    document.setUndoRedoEnabled(False)  # loading is not an edit
    document.clear()
    cursor = QTextCursor(document)
    image = 0
    for start, end, size, href in segments(notes, fmt):
        text_format = _text_format(document, size, href)
        parts = notes[start:end].split(OBJECT)
        for i, part in enumerate(parts):
            if part:
                cursor.insertText(part, text_format)
            if i < len(parts) - 1:
                if image < len(images):
                    _insert_image(cursor, document, images[image])
                image += 1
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


def _read(document: QTextDocument) -> Tuple[str, List[str], List[Run]]:
    """(notes, image URLs, size and link runs) of the document."""
    texts: List[str] = []
    images: List[str] = []
    runs: List[Run] = []
    length = 0

    def add(text: str, fmt: QTextCharFormat = None) -> None:
        nonlocal length
        if not text:
            return
        texts.append(text)
        if fmt is not None:
            size, href = _attributes(fmt)
            if size or href:
                runs.append((length, length + len(text), size, href))
        length += len(text)

    block = document.begin()
    while block.isValid():
        if block != document.begin():
            add("\n")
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
                            add(OBJECT)
                            images.append(name)
                        else:
                            add("\n" if ch == "\u2028" else ch)
                else:
                    add(text.replace(OBJECT, "").replace("\u2028", "\n"), fmt)
            it += 1
        block = block.next()
    return "".join(texts), images, runs


def content(document: QTextDocument) -> Tuple[str, List[str]]:
    """(notes, image URLs) of the document. Object characters that are not images are dropped."""
    notes, images, _runs = _read(document)
    return notes, images


def content_format(document: QTextDocument) -> str:
    """The notes format (sizes and links) of the document's text, as returned by content()."""
    return dump_format(_read(document)[2])


def _fragments(document: QTextDocument, start: int, end: int):
    """(start, end, format) of the text fragments (not images) overlapping [start, end)."""
    block = document.findBlock(start)
    while block.isValid() and block.position() <= end:
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid() and not fragment.charFormat().isImageFormat():
                a = max(start, fragment.position())
                b = min(end, fragment.position() + fragment.length())
                if a < b:
                    yield a, b, fragment.charFormat()
            it += 1
        block = block.next()


def _change_formats(document: QTextDocument, start: int, end: int, change, empty_block=None) -> None:
    """Apply change(format) to the text between start and end, as one edit (for undo). With
    empty_block, that block's own format changes too (what is typed into it next)."""
    pieces = list(_fragments(document, start, end))
    cursor = QTextCursor(document)
    cursor.beginEditBlock()
    for a, b, fmt in pieces:
        change(fmt)
        cursor.setPosition(a)
        cursor.setPosition(b, QTextCursor.KeepAnchor)
        cursor.setCharFormat(fmt)
    if empty_block is not None:
        cursor.setPosition(empty_block.position())
        fmt = empty_block.charFormat()
        change(fmt)
        cursor.setBlockCharFormat(fmt)
    cursor.endEditBlock()


def _format_at(document: QTextDocument, pos: int) -> QTextCharFormat:
    """Format of the character at pos (the block's format past its end)."""
    block = document.findBlock(pos)
    it = block.begin()
    while not it.atEnd():
        fragment = it.fragment()
        if fragment.isValid() and fragment.position() <= pos < fragment.position() + fragment.length():
            return fragment.charFormat()
        it += 1
    return block.charFormat()


def link_range(document: QTextDocument, pos: int) -> Tuple[int, int, str]:
    """(start, end, href) of the link at pos or just before it; href "" when there is none."""
    block = document.findBlock(pos)
    pieces = [(a, b, _attributes(fmt)[1])
              for a, b, fmt in _fragments(document, block.position(), block.position() + block.length())]
    for index, (a, b, href) in enumerate(pieces):
        if href and (a <= pos < b or b == pos):
            first = last = index
            while first > 0 and pieces[first - 1][2] == href and pieces[first - 1][1] == pieces[first][0]:
                first -= 1
            while (last + 1 < len(pieces) and pieces[last + 1][2] == href
                   and pieces[last + 1][0] == pieces[last][1]):
                last += 1
            return pieces[first][0], pieces[last][1], href
    return pos, pos, ""


def format_at(document: QTextDocument, start: int, end: int) -> dict:
    """What the notes toolbar shows for a selection (or the cursor when start == end): its size
    ("" normal), its link and that link's extent."""
    block = document.findBlock(start)
    if end > start or start == block.position():
        pos = start  # the selection's first character, or the first one of the line
    else:
        pos = start - 1  # what typing here continues
    size, _href = _attributes(_format_at(document, pos))
    link_start, link_end, href = link_range(document, start)
    return {"size": size, "href": href, "linkStart": link_start, "linkEnd": link_end}


def set_size(document: QTextDocument, start: int, end: int, size: str) -> None:
    """Text size of the selected text; without a selection, of the whole line (a heading)."""
    empty_block = None
    if end <= start:
        block = document.findBlock(start)
        start, end = block.position(), block.position() + block.length() - 1
        empty_block = block
    _change_formats(document, start, end, lambda fmt: _set_size(fmt, document, size), empty_block)


def set_link(document: QTextDocument, start: int, end: int, href: str) -> None:
    """Link the selected text to href ("" removes the link); without a selection, the link at
    the cursor."""
    if end <= start:
        start, end, current = link_range(document, start)
        if not current:
            return
    href = normalize_url(href)
    _change_formats(document, start, end, lambda fmt: _set_link(fmt, href))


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
    @Slot(QObject, str, "QVariantList", str)
    def load(self, quick_document, notes, images, fmt="") -> None:
        set_content(_text_document(quick_document), notes or "", [str(u) for u in images or []],
                    fmt or "")

    @Slot(QObject, result="QVariantMap")
    def content(self, quick_document) -> dict:
        """Notes and images of the editor; also repairs the format of text typed after images."""
        document = _text_document(quick_document)
        fix_text_formats(document)
        notes, images = content(document)
        return {"notes": notes, "images": images}

    @Slot(QObject, result=str)
    def format(self, quick_document) -> str:
        """The notes format (sizes and links) of the editor's text (see content())."""
        return content_format(_text_document(quick_document))

    @Slot(QObject, int, int, result="QVariantMap")
    def formatAt(self, quick_document, start, end) -> dict:
        return format_at(_text_document(quick_document), start, end)

    @Slot(QObject, int, int, str)
    def setSize(self, quick_document, start, end, size) -> None:
        set_size(_text_document(quick_document), start, end, size)

    @Slot(QObject, int, int, str)
    def setLink(self, quick_document, start, end, href) -> None:
        set_link(_text_document(quick_document), start, end, href)

    @Slot(QObject, float, float, result=str)
    def linkAt(self, quick_document, x, y) -> str:
        """Address of the link at document point (x, y), or ""."""
        return _text_document(quick_document).documentLayout().anchorAt(QPointF(x, y))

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
