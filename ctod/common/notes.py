"""Notes with inline images and links.

Stored notes are plain text in which each image is one OBJECT character (U+FFFC); the todo's image
list holds the images in the same order. The editor (a QML TextArea) shows them as inline images,
so an image behaves like one character of the text and several can share a line.

Links on parts of the text are kept apart from it (Todo.notes_format), as JSON runs
[start, end, href] over the notes text (Python string indices). Plain notes have no runs. Runs
saved while notes had text sizes ([start, end, size, href]) still load; their size is ignored.
"""

import bisect
import html
import json
import re
from contextlib import contextmanager
from functools import lru_cache
from typing import Iterable, List, Sequence, Tuple, Union

import shiboken6
from PySide6.QtCore import QByteArray, QMimeData, QObject, QPointF, QUrl, Qt, Slot
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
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
LINK_COLOR = "#007AFF"
# Icons of links inserted at the notes cursor: a network address and other content (copied).
LINK_NETWORK_ICON = "\U0001F6DC"
LINK_COPY_ICON = "\U0001F517"
_NETWORK_PREFIX_RE = re.compile(r"^(?:https?://|www\.)", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
    r"(?::\d{1,5})?(?:[/?#]\S*)?$"
)

# (start, end, href)
Run = Tuple[int, int, str]


def parse_format(text: str) -> List[Run]:
    """The link runs of a notes format; [] for "" or anything malformed."""
    try:
        data = json.loads(text) if text else []
    except (TypeError, ValueError):
        return []
    runs = []
    for item in data if isinstance(data, list) else []:
        try:
            start, end, href = (item[0], item[1], item[-1]) if len(item) in (3, 4) else item
            start, end = int(start), int(end)
        except (TypeError, ValueError):
            continue
        if end > start and isinstance(href, str) and href:
            runs.append((start, end, href))
    return runs


def dump_format(runs: Iterable[Run]) -> str:
    """A notes format from link runs (adjacent equal runs merged); "" without any."""
    merged: List[Run] = []
    for start, end, href in sorted(runs):
        if end <= start or not href:
            continue
        if merged and merged[-1][1] == start and merged[-1][2] == href:
            merged[-1] = (merged[-1][0], end, href)
        else:
            merged.append((start, end, href))
    return json.dumps([list(r) for r in merged], ensure_ascii=False, separators=(",", ":")) if merged else ""


def segments(text: str, fmt: Union[str, Sequence[Run]]) -> List[Run]:
    """The text cut into pieces (start, end, href) of one link (or none) each, covering all of it;
    runs reaching past the text are cut off."""
    runs = parse_format(fmt) if isinstance(fmt, str) else list(fmt)
    n = len(text)
    cuts = {0, n}
    for start, end, _href in runs:
        cuts.update((min(max(start, 0), n), min(max(end, 0), n)))
    points = sorted(cuts)
    out = []
    for a, b in zip(points, points[1:]):
        href = ""
        for start, end, run_href in runs:
            if start <= a and b <= end:
                href = run_href
        out.append((a, b, href))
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

    return dump_format((shift(s), shift(e), href) for s, e, href in parse_format(fmt))


def normalize_url(text: str) -> str:
    """A link address as typed, with https:// added when it names no scheme."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" in text or text.lower().startswith(("mailto:", "tel:")):
        return text
    return "https://" + text


def is_network_address(text: str) -> bool:
    """Whether text is a network address: http://, https:// or www. followed by something, or
    a domain such as example.com / example.com/path."""
    text = (text or "").strip()
    if not text or any(ch.isspace() for ch in text):
        return False
    if _NETWORK_PREFIX_RE.match(text):
        return True
    return bool(_DOMAIN_RE.match(text))


def normalize_link(text: str) -> str:
    """The stored target of an inserted link: a network address gets https:// when it has no
    scheme, other content is kept as typed (e.g. text or a path to copy)."""
    text = (text or "").strip()
    if not text:
        return ""
    if is_network_address(text):
        return text if re.match(r"^https?://", text, re.IGNORECASE) else "https://" + text
    return text


def link_icon(text: str) -> str:
    """The icon of an inserted link: 🛜 for a network address, 🔗 for other content."""
    return LINK_NETWORK_ICON if is_network_address(text) else LINK_COPY_ICON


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


# Clipboard format of copied notes (notes, image URLs and links), so that pasting into another
# CToD note keeps the images and links.
CLIPBOARD_MIME = "application/x-ctod-notes"


def clipboard_text(notes: str) -> str:
    """Plain text for the clipboard: image markers left out, line separators as line breaks."""
    return notes.replace(OBJECT, "").replace("\u2028", "\n").replace("\u2029", "\n")


def clipboard_html(notes: str, images: Sequence[str] = (), fmt: str = "") -> str:
    """Notes as HTML for the clipboard, with their links and inline images (image URLs as given)."""
    notes = align_notes(notes, len(images))
    out: List[str] = []
    image = 0
    for start, end, href in segments(notes, fmt):
        parts = notes[start:end].split(OBJECT)
        for i, part in enumerate(parts):
            if part:
                escaped = html.escape(part).replace("\n", "<br>")
                out.append(f'<a href="{html.escape(href, quote=True)}">{escaped}</a>' if href else escaped)
            if i < len(parts) - 1:
                if image < len(images):
                    url = str(images[image])
                    if "://" not in url and not url.startswith(("file:", "content:", "qrc:")):
                        url = QUrl.fromLocalFile(url).toString()
                    out.append(f'<img src="{html.escape(url, quote=True)}">')
                image += 1
    return f'<div style="white-space:pre-wrap;">{"".join(out)}</div>'


def slice_notes(notes: str, images: Sequence[str], fmt: str = "",
                start: int = -1, end: int = -1) -> Tuple[str, List[str], str]:
    """The notes between start and end (character offsets in notes), with the images they
    contain and their links; the whole notes when start / end are negative or out of range."""
    notes = align_notes(notes or "", len(images))
    n = len(notes)
    if start < 0 or end < 0 or end > n or end <= start:
        return notes, list(images), fmt
    markers = [pos for pos, ch in enumerate(notes) if ch == OBJECT]
    part_images = [str(images[i]) for i, pos in enumerate(markers) if start <= pos < end and i < len(images)]
    runs = [(max(s, start) - start, min(e, end) - start, href)
            for s, e, href in parse_format(fmt) if min(e, end) > max(s, start)]
    return notes[start:end], part_images, dump_format(runs)


def copy_notes(notes: str, images: Sequence[str] = (), fmt: str = "",
               start: int = -1, end: int = -1, clipboard=None) -> bool:
    """Copies notes (or the part between start and end) to the clipboard: plain text, HTML with
    the images and links, and the app's own format so pasting into CToD keeps them."""
    part_notes, part_images, part_fmt = slice_notes(
        notes or "", [str(u) for u in images or []], fmt or "", start, end)
    if not part_notes and not part_images:
        return False
    clipboard = clipboard if clipboard is not None else QGuiApplication.clipboard()
    if clipboard is None:
        return False
    mime = QMimeData()
    mime.setText(clipboard_text(part_notes))
    mime.setHtml(clipboard_html(part_notes, part_images, part_fmt))
    payload = json.dumps({"notes": part_notes, "images": part_images, "format": part_fmt},
                         ensure_ascii=False)
    mime.setData(CLIPBOARD_MIME, QByteArray(payload.encode("utf-8")))
    clipboard.setMimeData(mime)
    return True


def clipboard_notes(clipboard=None) -> Tuple[str, List[str], str]:
    """(notes, images, format) that copy_notes put on the clipboard; ("", [], "") when the
    clipboard holds something else."""
    clipboard = clipboard if clipboard is not None else QGuiApplication.clipboard()
    if clipboard is None:
        return "", [], ""
    mime = clipboard.mimeData()
    if mime is None or not mime.hasFormat(CLIPBOARD_MIME):
        return "", [], ""
    try:
        data = json.loads(bytes(mime.data(CLIPBOARD_MIME)).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "", [], ""
    if not isinstance(data, dict) or not isinstance(data.get("notes"), str):
        return "", [], ""
    images = data.get("images")
    if not isinstance(images, list) or not all(isinstance(u, str) for u in images):
        images = []
    fmt = data.get("format")
    if not isinstance(fmt, str):
        fmt = ""
    return data["notes"], images, fmt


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


def _href(fmt: QTextCharFormat) -> str:
    """The link address of a text format, or ""."""
    return fmt.anchorHref() if fmt.isAnchor() else ""


def _text_format(href: str = "") -> QTextCharFormat:
    fmt = QTextCharFormat()
    _set_link(fmt, href)
    return fmt


def _insert_content(cursor: QTextCursor, document: QTextDocument, notes: str,
                    images: Sequence[str], fmt: str = "") -> None:
    """Inserts notes, their inline images and links at the cursor."""
    image = 0
    for start, end, href in segments(notes, fmt):
        text_format = _text_format(href)
        parts = notes[start:end].split(OBJECT)
        for i, part in enumerate(parts):
            if part:
                cursor.insertText(part, text_format)
            if i < len(parts) - 1:
                if image < len(images):
                    _insert_image(cursor, document, images[image])
                image += 1


def set_content(document: QTextDocument, notes: str, images: List[str], fmt: str = "") -> None:
    """Fill the document with the notes text, their inline images and their links."""
    notes = align_notes(notes, len(images))
    with _editing_links():
        undo = document.isUndoRedoEnabled()
        document.setUndoRedoEnabled(False)  # loading is not an edit
        document.clear()
        cursor = QTextCursor(document)
        _insert_content(cursor, document, notes, images, fmt)
        document.setUndoRedoEnabled(undo)
        _remember_document_links(document)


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
    """(notes, image URLs, link runs) of the document."""
    texts: List[str] = []
    images: List[str] = []
    runs: List[Run] = []
    length = 0

    def add(text: str, fmt: QTextCharFormat = None) -> None:
        nonlocal length
        if not text:
            return
        texts.append(text)
        href = _href(fmt) if fmt is not None else ""
        if href:
            runs.append((length, length + len(text), href))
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
    """The notes format (links) of the document's text, as returned by content()."""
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


def _change_formats(document: QTextDocument, start: int, end: int, change) -> None:
    """Apply change(format) to the text between start and end, as one edit (for undo)."""
    pieces = list(_fragments(document, start, end))
    cursor = QTextCursor(document)
    cursor.beginEditBlock()
    for a, b, fmt in pieces:
        change(fmt)
        cursor.setPosition(a)
        cursor.setPosition(b, QTextCursor.KeepAnchor)
        cursor.setCharFormat(fmt)
    cursor.endEditBlock()


def link_range(document: QTextDocument, pos: int) -> Tuple[int, int, str]:
    """(start, end, href) of the link at pos or just before it; href "" when there is none."""
    block = document.findBlock(pos)
    pieces = [(a, b, _href(fmt))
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
    """What the notes toolbar shows for a selection (or the cursor when start == end): the link
    there and its extent."""
    link_start, link_end, href = link_range(document, start)
    return {"href": href, "linkStart": link_start, "linkEnd": link_end}


# The last clean (notes, link runs) read for each notes document (keyed by its C++ address), so
# that links Qt copied onto text typed next to a link can be trimmed back.
_LINK_STATES = {}
# Edits made by this module (loading, links, pasting) trigger the editor's textChanged while the
# document is half changed; link normalization must leave those documents alone.
_LINK_EDIT_DEPTH = 0


@contextmanager
def _editing_links():
    global _LINK_EDIT_DEPTH
    _LINK_EDIT_DEPTH += 1
    try:
        yield
    finally:
        _LINK_EDIT_DEPTH -= 1


def _document_key(document: QTextDocument) -> int:
    return shiboken6.getCppPointer(document)[0]


def _remember_links(document: QTextDocument, notes: str, runs: Sequence[Run]) -> None:
    key = _document_key(document)
    _LINK_STATES.pop(key, None)
    _LINK_STATES[key] = (notes, list(runs))
    while len(_LINK_STATES) > 64:
        _LINK_STATES.pop(next(iter(_LINK_STATES)))


def _remember_document_links(document: QTextDocument) -> None:
    notes, _images, runs = _read(document)
    _remember_links(document, notes, runs)


def _merge_runs(runs: Iterable[Run]) -> List[Run]:
    merged: List[Run] = []
    for start, end, href in sorted(runs, key=lambda run: (run[0], run[1])):
        if end <= start or not href:
            continue
        if merged and merged[-1][1] == start and merged[-1][2] == href:
            merged[-1] = (merged[-1][0], end, href)
        else:
            merged.append((start, end, href))
    return merged


def _common_edit(old: str, new: str) -> Tuple[int, int, int]:
    """(prefix, end of the change in old, end of the change in new) between two texts."""
    old_length, new_length = len(old), len(new)
    prefix = 0
    limit = min(old_length, new_length)
    while prefix < limit and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    max_suffix = limit - prefix
    while suffix < max_suffix and old[old_length - 1 - suffix] == new[new_length - 1 - suffix]:
        suffix += 1
    return prefix, old_length - suffix, new_length - suffix


def _mapped_runs(runs: Sequence[Run], old_length: int, new_length: int,
                 prefix: int, old_end: int, new_end: int) -> List[Run]:
    """The link runs after old[prefix:old_end] became new[prefix:new_end]. Text typed at a link
    edge is left out of the link; text typed inside one stays in it."""
    delta = new_length - old_length
    mapped: List[Run] = []
    for start, end, href in runs:
        if end <= prefix:
            mapped.append((start, end, href))
        elif start >= old_end:
            mapped.append((start + delta, end + delta, href))
        else:
            if start < prefix:
                mapped.append((start, min(end, prefix), href))
            if old_end < end:
                mapped.append((max(start, old_end) + delta, end + delta, href))
            if start < prefix and old_end < end and new_end > prefix:
                mapped.append((prefix, new_end, href))
    return _merge_runs(mapped)


def _document_position(notes: str, index: int) -> int:
    """The QTextDocument position (UTF-16 code units) of a Python string index in notes."""
    return len(notes[:index].encode("utf-16-le")) // 2


def _clear_extra_links(document: QTextDocument, notes: str, raw: Sequence[Run],
                       expected: Sequence[Run]) -> None:
    """Clear link formatting from the parts of raw runs that are not in an expected run."""
    gaps: List[Tuple[int, int]] = []
    for start, end, href in raw:
        pos = start
        for exp_start, exp_end, exp_href in expected:
            if exp_end <= pos:
                continue
            if exp_start >= end:
                break
            if exp_href != href:
                continue
            if exp_start > pos:
                gaps.append((pos, min(exp_start, end)))
            pos = max(pos, exp_end)
            if pos >= end:
                break
        if pos < end:
            gaps.append((pos, end))
    if not gaps:
        return
    cursor = QTextCursor(document)
    cursor.joinPreviousEditBlock()
    for gap_start, gap_end in gaps:
        doc_start = _document_position(notes, gap_start)
        doc_end = _document_position(notes, gap_end)
        for start, end, fmt in list(_fragments(document, doc_start, doc_end)):
            _set_link(fmt, "")
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            cursor.setCharFormat(fmt)
    cursor.endEditBlock()


def _normalize_links(document: QTextDocument) -> None:
    """Undo link formatting that Qt copied onto text typed next to a link, keeping links added
    inside a link and formatting-only changes (link edits, undo / redo)."""
    if _LINK_EDIT_DEPTH:
        return
    raw_notes, _images, raw_runs = _read(document)
    key = _document_key(document)
    previous = _LINK_STATES.get(key)
    if previous is None:
        _remember_links(document, raw_notes, raw_runs)
        return
    old_notes, old_runs = previous
    if raw_notes == old_notes:
        if raw_runs != old_runs:
            _remember_links(document, raw_notes, raw_runs)
        return
    prefix, old_end, new_end = _common_edit(old_notes, raw_notes)
    expected = _mapped_runs(old_runs, len(old_notes), len(raw_notes), prefix, old_end, new_end)
    _clear_extra_links(document, raw_notes, raw_runs, expected)
    _remember_document_links(document)


def set_link(document: QTextDocument, start: int, end: int, href: str) -> None:
    """Link the selected text to href ("" removes the link); without a selection, the link at
    the cursor. Surrounding whitespace is left out of a new link."""
    if end <= start:
        start, end, current = link_range(document, start)
        if not current:
            return
    href = normalize_url(href)
    if href:
        start = max(0, min(start, document.characterCount() - 1))
        end = max(start, min(end, document.characterCount() - 1))
        while start < end and document.characterAt(start).isspace():
            start += 1
        while end > start and document.characterAt(end - 1).isspace():
            end -= 1
        if end <= start:
            return
    with _editing_links():
        _change_formats(document, start, end, lambda fmt: _set_link(fmt, href))
        _remember_document_links(document)


def insert_link(document: QTextDocument, start: int, end: int, href: str) -> str:
    """Insert an icon link at start (replacing text up to end): 🛜 for a network address, 🔗 for
    other content (keep it to copy). Returns the inserted icon, or "" when href is empty."""
    href = normalize_link(href)
    if not href:
        return ""
    icon = link_icon(href)
    with _editing_links():
        cursor = QTextCursor(document)
        last = document.characterCount() - 1
        cursor.setPosition(max(0, min(start, last)))
        cursor.setPosition(max(0, min(max(start, end), last)), QTextCursor.KeepAnchor)
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.insertText(icon, _text_format(href))
        cursor.endEditBlock()
        _remember_document_links(document)
    return icon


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

    @Slot(QObject, int, int, result=bool)
    def copySelection(self, quick_document, start, end) -> bool:
        """Copies the selected part of the editor's notes (text, images and links)."""
        document = _text_document(quick_document)
        notes, images, runs = _read(document)
        return copy_notes(notes, images, dump_format(runs), start, end)

    @Slot(str, "QVariantList", str, int, int, result=bool)
    def copyText(self, notes, images, fmt, start, end) -> bool:
        """Copies notes from a list row (start / end -1: all of them)."""
        return copy_notes(notes or "", [str(u) for u in images or []], fmt or "", start, end)

    @Slot(QObject, int, int, result=bool)
    def pasteNotes(self, quick_document, start, end) -> bool:
        """Pastes notes copied from CToD (with their images and links) into the editor,
        replacing the text between start and end; False when the clipboard holds no CToD notes
        (plain text, images from files or other apps are pasted by the TextArea as usual)."""
        notes, images, fmt = clipboard_notes()
        if not notes and not images:
            return False
        document = _text_document(quick_document)
        notes = align_notes(notes, len(images))
        with _editing_links():
            cursor = QTextCursor(document)
            last = document.characterCount() - 1
            cursor.setPosition(max(0, min(start, last)))
            cursor.setPosition(max(0, min(max(start, end), last)), QTextCursor.KeepAnchor)
            cursor.beginEditBlock()
            cursor.removeSelectedText()
            _insert_content(cursor, document, notes, images, fmt)
            cursor.endEditBlock()
            _remember_document_links(document)
        return True

    @Slot(QObject, result="QVariantMap")
    def content(self, quick_document) -> dict:
        """Notes and images of the editor; also repairs the format of text typed after images
        and links."""
        document = _text_document(quick_document)
        fix_text_formats(document)
        _normalize_links(document)
        notes, images, _runs = _read(document)
        return {"notes": notes, "images": images}

    @Slot(QObject, result=str)
    def format(self, quick_document) -> str:
        """The notes format (links) of the editor's text (see content())."""
        document = _text_document(quick_document)
        _normalize_links(document)
        return dump_format(_read(document)[2])

    @Slot(QObject, int, int, result="QVariantMap")
    def formatAt(self, quick_document, start, end) -> dict:
        return format_at(_text_document(quick_document), start, end)

    @Slot(QObject, int, int, str)
    def setLink(self, quick_document, start, end, href) -> None:
        set_link(_text_document(quick_document), start, end, href)

    @Slot(QObject, int, int, str, result=str)
    def insertLink(self, quick_document, start, end, href) -> str:
        return insert_link(_text_document(quick_document), start, end, href)

    @Slot(str, result=bool)
    def isNetworkAddress(self, text) -> bool:
        return is_network_address(text)

    @Slot(str)
    def copyPlainText(self, text) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text or "")

    @Slot(QObject, int, str)
    def insertPlainText(self, quick_document, start, text) -> None:
        """Insert unlinked text at start (used for typing right after a link)."""
        document = _text_document(quick_document)
        with _editing_links():
            cursor = QTextCursor(document)
            last = document.characterCount() - 1
            cursor.setPosition(max(0, min(start, last)))
            cursor.beginEditBlock()
            cursor.insertText(text, QTextCharFormat())
            cursor.endEditBlock()
            _remember_document_links(document)

    @Slot(QObject, float, float, result=str)
    def linkAt(self, quick_document, x, y) -> str:
        """Address of the link at document point (x, y), or ""."""
        return _text_document(quick_document).documentLayout().anchorAt(QPointF(x, y))

    @Slot(QObject, int, int, "QVariantList")
    def insertImages(self, quick_document, start, end, urls) -> None:
        """Insert images at `start`, replacing the text up to `end`."""
        document = _text_document(quick_document)
        with _editing_links():
            cursor = QTextCursor(document)
            last = document.characterCount() - 1
            cursor.setPosition(max(0, min(start, last)))
            cursor.setPosition(max(0, min(max(start, end), last)), QTextCursor.KeepAnchor)
            cursor.beginEditBlock()
            cursor.removeSelectedText()
            for url in urls or []:
                _insert_image(cursor, document, str(url))
            cursor.endEditBlock()
            _remember_document_links(document)

    @Slot(QObject, float, float, result=str)
    def imageAt(self, quick_document, x, y) -> str:
        return image_at(_text_document(quick_document), x, y)
