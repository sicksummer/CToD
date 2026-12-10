import pytest
from PySide6.QtCore import QUrl

from ctod.common.images import ImageStore, _format_suffix
from ctod.common.model import TodoListModel, linkify, notes_rich_text
from ctod.common.storage import TodoRepository


@pytest.mark.parametrize(
    "notes, expected",
    [
        ("plain <b>&", "plain &lt;b&gt;&amp;"),
        ("a\nb", "a<br>b"),
        ("see https://example.com/x?a=1&b=2.", 'see <a href="https://example.com/x?a=1&amp;b=2">'
                                               'https://example.com/x?a=1&amp;b=2</a>.'),
        ("见www.qt.io说明", '见<a href="http://www.qt.io">www.qt.io</a>说明'),
    ],
)
def test_linkify(notes, expected):
    assert linkify(notes) == expected


def test_notes_rich_text_keeps_whitespace_and_links():
    rich = notes_rich_text("步骤:\n\t1. 打开 https://qt.io\n    2. <done>")
    assert rich.startswith('<div style="white-space:pre-wrap;">') and rich.endswith("</div>")
    # Tabs, leading spaces and newlines are kept verbatim; pre-wrap renders them like the editor.
    assert "\n\t1. 打开 " in rich and "\n    2. &lt;done&gt;" in rich
    assert '<a href="https://qt.io" style="color:#007AFF;">https://qt.io</a>' in rich


@pytest.mark.parametrize("format_name, suffix", [("png", ".png"), ("JPEG", ".jpg"),
                                                 ("webp", ".webp"), ("svg", None)])
def test_image_format_suffixes(format_name, suffix):
    assert _format_suffix(format_name) == suffix


def test_content_uri_is_not_a_stored_file(tmp_path):
    store = ImageStore(tmp_path / "images")
    assert store.stored_name("content://media/external/images/media/42") is None


def test_images_are_inline_where_they_are_in_the_notes():
    images = [("file:///a.png", 120, 60), ("file:///b.png", 40, 90)]
    rich = notes_rich_text("x\ufffc\ufffc y", images)
    assert ('x<a href="ctod-image:0"><img src="file:///a.png" width="120" height="60"></a>'
            '<a href="ctod-image:1"><img src="file:///b.png" width="40" height="90"></a> y') in rich
    # One-line preview: small pictures in the text; images saved without a place go at the end.
    assert linkify("a", images[:1]) == 'a<br><img src="file:///a.png" width="36" height="18" align="middle">'


@pytest.fixture
def env(qapp, tmp_path):
    repo = TodoRepository()
    store = ImageStore(tmp_path / "images")
    model = TodoListModel(repo, store)
    src = tmp_path / "photo.PNG"
    src.write_bytes(b"\x89PNG fake")
    yield model, store, src
    repo.close()


def stored_files(store_dir):
    return sorted(p.name for p in store_dir.glob("*")) if store_dir.exists() else []


def test_save_imports_and_keeps_images(env, tmp_path):
    model, store, src = env
    url = QUrl.fromLocalFile(str(src)).toString()
    todo_id = model.save(-1, {"title": "t", "images": [url]})
    (name,) = stored_files(tmp_path / "images")
    assert name.endswith(".png")
    assert model.get(todo_id)["images"] == [store.url(name)]
    assert src.exists()  # original untouched

    # Saving again with the stored URL keeps the same file instead of copying it again.
    model.save(todo_id, {"title": "t", "images": model.get(todo_id)["images"]})
    assert stored_files(tmp_path / "images") == [name]


def test_removed_images_are_deleted(env, tmp_path):
    model, _, src = env
    a = model.save(-1, {"title": "a", "images": [str(src)]})
    b = model.save(-1, {"title": "b", "images": [str(src)]})
    c = model.save(-1, {"title": "c", "images": [str(src)]})
    assert len(stored_files(tmp_path / "images")) == 3

    model.save(a, {"title": "a", "images": []})
    assert len(stored_files(tmp_path / "images")) == 2
    model.remove(b)  # in the trash: its image is kept so it can be restored
    model.remove(c)
    assert len(stored_files(tmp_path / "images")) == 2
    assert model.emptyTrash() == 2
    assert stored_files(tmp_path / "images") == []


def test_failed_save_and_bad_files_leave_nothing_behind(env, tmp_path):
    model, _, src = env
    (tmp_path / "doc.txt").write_text("x")
    assert model.save(-1, {"title": "", "images": [str(src)]}) == -1
    todo_id = model.save(-1, {"title": "t", "images": [str(tmp_path / "doc.txt"),
                                                       str(tmp_path / "missing.png")]})
    assert model.get(todo_id)["images"] == []
    assert stored_files(tmp_path / "images") == []


def test_image_places_in_notes_follow_the_saved_images(env, tmp_path):
    model, store, src = env
    todo_id = model.save(-1, {"title": "t", "notes": "a\ufffcb\ufffcc\ufffc",
                              "images": [str(src), str(tmp_path / "missing.png"), str(src)]})
    saved = model.get(todo_id)
    # The skipped image's place is dropped with it.
    assert saved["notes"] == "a\ufffcbc\ufffc" and len(saved["images"]) == 2

    # Images saved before they were placed in the text are shown after it.
    legacy = model.add("old", "text", images=[store.import_file(str(src))])
    assert model.get(legacy.id)["notes"] == "text\n\ufffc"
