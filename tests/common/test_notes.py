import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QImage, QTextCursor, QTextDocument, QTextImageFormat

from ctod.common.notes import OBJECT, NotesEditor, align_notes, display_size, drop_markers, image_at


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
