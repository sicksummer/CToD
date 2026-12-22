import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
)

from ctod.common.note_links import LINK_ICON
from ctod.common.notes import (
    AUTO_LINK_PROPERTY,
    OBJECT,
    NotesEditor,
    _mapped_runs,
    align_notes,
    clipboard_html,
    clipboard_notes,
    clipboard_text,
    copy_notes,
    display_size,
    drop_markers,
    image_at,
    link_range,
    slice_notes,
)


def test_notes_editor_auto_colors_addresses_without_saving_them_as_links(qapp):
    doc = QTextDocument()
    editor = NotesEditor()
    editor.load(doc, "see example.com and 192.168.1.5:8080/x", [], "")
    cursor = QTextCursor(doc)
    cursor.setPosition(5)
    fmt = cursor.charFormat()
    assert fmt.property(AUTO_LINK_PROPERTY) == "example.com"
    assert fmt.foreground().color() == QColor("#007AFF")
    assert editor.format(doc) == ""
    assert editor.content(doc)["notes"] == "see example.com and 192.168.1.5:8080/x"
    # An explicit link icon is still a normal saved link.
    editor.load(doc, "a" + LINK_ICON, [], '[[1,2,"https://example.org"]]')
    assert editor.format(doc) == '[[1,2,"https://example.org"]]'


def test_notes_editor_link_at_detects_auto_browser_addresses(qapp):
    doc = QTextDocument()
    doc.setTextWidth(400)
    editor = NotesEditor()
    editor.load(doc, "go example.com:8080/x now", [], "")
    doc.documentLayout().documentChanged(0, 0, doc.characterCount())
    block = doc.begin()
    line = block.layout().lineAt(0)
    assert line.isValid()
    origin = doc.documentLayout().blockBoundingRect(block).topLeft()
    def point(pos):
        return origin.x() + line.cursorToX(pos)[0], origin.y() + line.y() + line.height() / 2
    x, y = point(6)
    assert editor.linkAt(doc, x, y) == "example.com:8080/x"
    x, y = point(1)
    assert editor.linkAt(doc, x, y) == ""


def _clipboard_works():
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return False
    clipboard.setText("ctod-clipboard-probe")
    return clipboard.text() == "ctod-clipboard-probe"


@pytest.mark.parametrize("notes, count, expected", [
    ("a\ufffcb", 1, "a\ufffcb"),
    ("a", 2, "a\n\ufffc\ufffc"),
    ("", 1, "\ufffc"),
    ("a\ufffcb\ufffcc", 1, "a\ufffcbc"),
])
def test_align_notes(notes, count, expected):
    assert align_notes(notes, count) == expected


def test_drop_markers():
    assert drop_markers("a\ufffcb\ufffcc\ufffc", [1]) == "a\ufffcbc\ufffc"


@pytest.fixture
def images(qapp, tmp_path):
    urls = []
    for name, size in [("wide.png", (240, 60)), ("tall.png", (50, 200))]:
        image = QImage(*size, QImage.Format_RGB32)
        image.fill(QColor("red"))
        image.save(str(tmp_path / name))
        urls.append(QUrl.fromLocalFile(str(tmp_path / name)).toString())
    return urls


def test_display_size_fits_box(images, tmp_path):
    assert display_size(str(tmp_path / "wide.png")) == (120, 30)
    assert display_size(str(tmp_path / "tall.png")) == (22, 90)


def test_editor_round_trip_and_insert(images):
    editor, document = NotesEditor(), QTextDocument()
    notes = "第一行\n\t缩进 \ufffc\ufffc 中间\n尾"
    editor.load(document, notes, images)
    assert editor.content(document) == {"notes": notes, "images": images}

    # Inserting replaces the selection ("中间") with the images, in order.
    start = notes.index("中间")
    editor.insertImages(document, start, start + 2, [images[1], images[0]])
    assert editor.content(document) == {
        "notes": "第一行\n\t缩进 \ufffc\ufffc \ufffc\ufffc\n尾",
        "images": images + [images[1], images[0]],
    }
    # Pasted object characters that are not images are dropped.
    editor.load(document, "x" + OBJECT, [])
    assert editor.content(document)["notes"] == "x"


def test_text_typed_after_an_image_is_kept(images):
    editor, document = NotesEditor(), QTextDocument()
    editor.load(document, "a\ufffc", images[:1])
    cursor = QTextCursor(document)
    cursor.setPosition(2)
    # In the TextArea, text typed right after an image gets the image's character format.
    fmt = QTextImageFormat()
    fmt.setName(images[0])
    cursor.insertText("bc", fmt)
    assert editor.content(document) == {"notes": "a\ufffcbc", "images": images[:1]}
    # ...and gets a plain format back, so that it is drawn.
    cursor.setPosition(4)
    assert not cursor.charFormat().isImageFormat()


def test_image_at(images):
    document = QTextDocument()
    document.setTextWidth(400)
    NotesEditor().load(document, "ab\ufffc", images[:1])
    document.documentLayout().documentSize()  # lay out
    block = document.begin()
    layout = block.layout()
    line = layout.lineAt(0)
    left = line.cursorToX(2)[0]
    assert image_at(document, left + 60, line.y() + line.height() - 10) == images[0]
    assert image_at(document, left - 5, line.y() + line.height() - 10) == ""

def test_image_at_outside_the_text_is_empty(images):
    document = QTextDocument()
    document.setTextWidth(400)
    NotesEditor().load(document, "ab\ufffc", images[:1])
    document.documentLayout().documentSize()  # lay out
    # Far below the last line: the hit test lands on the end of the block, where the line lookup
    # used to return a line pointing nowhere (and y() then crashed on the device).
    assert image_at(document, 200, 2000) == ""


def editor_with(notes="", images=(), fmt=""):
    editor, document = NotesEditor(), QTextDocument()
    editor.load(document, notes, list(images), fmt)
    return editor, document


def test_editor_load_formats_and_migrates_links():
    editor, document = editor_with("a" + LINK_ICON + "b", [], '[[1,2,"example.com"]]')
    assert editor.content(document) == {"notes": "a" + LINK_ICON + "b", "images": []}
    assert editor.format(document) == '[[1,2,"example.com"]]'

    old, old_document = editor_with("click", [], '[[0,5,"https://example.com"]]')
    assert old.content(old_document)["notes"] == "click" + LINK_ICON
    assert old.format(old_document) == '[[5,6,"https://example.com"]]'
    assert old.gotoUrl("example.com") == "https://example.com"
    assert old.isNetworkAddress("example.com") is True


def test_set_link_trims_selection_and_removes_without_selection():
    editor, document = editor_with("  hello world  ")
    editor.setLink(document, 0, document.characterCount() - 1, "example.com")
    assert editor.format(document) == '[[2,13,"https://example.com"]]'
    assert link_range(document, 5) == (2, 13, "https://example.com")
    assert editor.formatAt(document, 5, 5) == {
        "href": "https://example.com", "linkStart": 2, "linkEnd": 13}
    # A cursor outside the link removes nothing; inside the link it removes it.
    editor.setLink(document, 0, 0, "")
    assert editor.format(document) == '[[2,13,"https://example.com"]]'
    editor.setLink(document, 5, 5, "")
    assert editor.format(document) == ""


def test_set_link_ignores_whitespace_only_selection():
    editor, document = editor_with("   \n ")
    editor.setLink(document, 0, document.characterCount() - 1, "x")
    assert editor.format(document) == ""
    # No selection outside a link adds nothing.
    editor, document = editor_with("plain")
    editor.setLink(document, 2, 2, "x")
    assert editor.format(document) == ""


def test_set_link_changes_are_undone_and_redone():
    editor, document = editor_with("hello")
    editor.setLink(document, 0, 5, "x")
    assert editor.format(document) == '[[0,5,"https://x"]]'
    document.undo()
    assert editor.format(document) == ""
    document.redo()
    assert editor.format(document) == '[[0,5,"https://x"]]'


def test_insert_link_replaces_selection_and_uses_python_indices_after_emoji():
    editor, document = editor_with("hello world")
    assert editor.insertLink(document, 0, 5, "example.com") == LINK_ICON
    assert editor.content(document)["notes"] == LINK_ICON + " world"
    assert editor.format(document) == '[[0,1,"example.com"]]'
    assert editor.insertLink(document, 0, 0, "  ") == ""

    editor, document = editor_with("abc")
    assert editor.insertLink(document, 0, 1, "  content  ") == LINK_ICON
    assert editor.content(document)["notes"] == LINK_ICON + "bc"
    assert editor.format(document) == '[[0,1,"content"]]'

    editor, document = editor_with("\U0001F600")
    end = document.characterCount() - 1
    editor.insertLink(document, end, end, "x")
    assert editor.content(document)["notes"] == "\U0001F600" + LINK_ICON
    assert editor.format(document) == '[[1,2,"x"]]'

    editor, document = editor_with("\U0001F600")
    editor.insertLink(document, 0, 0, "y")
    assert editor.content(document)["notes"] == LINK_ICON + "\U0001F600"
    assert editor.format(document) == '[[0,1,"y"]]'


def test_insert_plain_text_stays_out_of_the_link():
    editor, document = editor_with("a" + LINK_ICON + "b", [], '[[1,2,"x"]]')
    editor.insertPlainText(document, 3, " plain")  # after the icon (2 UTF-16 units)
    assert editor.content(document)["notes"] == "a" + LINK_ICON + " plainb"
    assert editor.format(document) == '[[1,2,"x"]]'


def test_normalize_links_removes_inherited_anchor_at_the_link_edge():
    editor, document = editor_with("a" + LINK_ICON + "b", [], '[[1,2,"x"]]')
    cursor = QTextCursor(document)
    cursor.setPosition(3)  # just after the link icon (1 + 2 UTF-16 units)
    inherited = QTextCharFormat()
    inherited.setAnchor(True)
    inherited.setAnchorHref("x")
    cursor.insertText("X", inherited)
    assert editor.format(document) == '[[1,2,"x"]]'
    assert editor.content(document)["notes"] == "a" + LINK_ICON + "Xb"


def test_normalize_links_keeps_text_typed_inside_a_link():
    editor, document = editor_with("hello")
    editor.setLink(document, 0, 5, "x")
    cursor = QTextCursor(document)
    cursor.setPosition(2)
    fmt = QTextCharFormat()
    fmt.setAnchor(True)
    fmt.setAnchorHref("https://x")
    cursor.insertText("X", fmt)
    assert editor.format(document) == '[[0,6,"https://x"]]'
    assert editor.content(document)["notes"] == "heXllo"


def test_mapped_runs_typing_and_deleting_around_links():
    # "abcde" with a link on "cde" (2..5): typing at its end leaves the text out.
    assert _mapped_runs([(2, 5, "x")], 5, 6, 5, 5, 6) == [(2, 5, "x")]
    # Typing at its start shifts the link right without including the typed text.
    assert _mapped_runs([(2, 5, "x")], 5, 6, 2, 2, 3) == [(3, 6, "x")]
    # Typing inside keeps the new text in the link.
    assert _mapped_runs([(2, 5, "x")], 5, 6, 3, 3, 4) == [(2, 6, "x")]
    # Deleting inside a link keeps the remaining link.
    assert _mapped_runs([(0, 5, "x")], 5, 3, 2, 4, 2) == [(0, 3, "x")]


def test_copy_and_paste_notes_with_links_images_and_replace_selection(qapp, images):
    if not _clipboard_works():
        pytest.skip("system clipboard is unavailable in this session")
    editor = NotesEditor()
    source = QTextDocument()
    editor.load(source, "ab\ufffccd", [images[0]])
    editor.setLink(source, 0, 2, "x")
    length = source.characterCount() - 1
    assert editor.copySelection(source, 0, length) is True
    notes, copied_images, fmt = clipboard_notes()
    assert notes == "ab\ufffccd"
    assert copied_images == [images[0]]
    assert fmt == '[[0,2,"https://x"]]'
    mime = QGuiApplication.clipboard().mimeData()
    assert mime.text() == "abcd"
    assert "ab" in clipboard_html(notes, copied_images, fmt)

    target = QTextDocument()
    editor.load(target, "old", [])
    assert editor.pasteNotes(target, 0, 3) is True
    assert editor.content(target) == {"notes": "ab\ufffccd", "images": [images[0]]}
    assert editor.format(target) == '[[0,2,"https://x"]]'


def test_copy_plain_text_slot(qapp):
    if not _clipboard_works():
        pytest.skip("system clipboard is unavailable in this session")
    NotesEditor().copyPlainText("copied text")
    assert QGuiApplication.clipboard().text() == "copied text"


def test_clipboard_helpers_escape_and_slice():
    notes = "a\ufffc<&" + LINK_ICON
    images = ["C:\\tmp\\pic 1.png"]
    fmt = '[[4,5,"x"]]'  # the link icon is at Python index 4
    html = clipboard_html(notes, images, fmt)
    assert "a" in html and "&lt;&amp;" in html
    assert '<a href="x">' + LINK_ICON + "</a>" in html
    assert '<img src="' + QUrl.fromLocalFile(images[0]).toString() + '">' in html
    assert clipboard_text(notes) == "a<&" + LINK_ICON

    part, part_images, part_fmt = slice_notes(notes, images, fmt, 0, 2)
    assert (part, part_images, part_fmt) == ("a\ufffc", images, "")
    part, part_images, part_fmt = slice_notes(notes, images, fmt, 1, 5)
    assert part == "\ufffc<&" + LINK_ICON and part_images == images
    assert part_fmt == '[[3,4,"x"]]'
    for start, end in [(-1, -1), (0, 99), (4, 2), (2, 2)]:
        assert slice_notes(notes, images, fmt, start, end) == (notes, images, fmt)


def test_copy_notes_returns_false_when_there_is_nothing_to_copy():
    assert copy_notes("", [], "", clipboard=object()) is False

