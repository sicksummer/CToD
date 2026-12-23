from datetime import date, timedelta

import pytest
from PySide6.QtCore import QSettings

from ctod.common.images import ImageStore
from ctod.common.model import TodoListModel, _highlight_escaped, notes_rich_text
from ctod.common.notes import OBJECT, text_index
from ctod.common.patterns import (
    MAX_PATTERN_LENGTH,
    PatternStore,
    dedupe_patterns,
    merge_synced_patterns,
    normalize_pattern,
)
from ctod.common.search import SEARCH_FIELDS, make_snippet, matches, normalize_query
from ctod.common.storage import TodoRepository
from ctod.common.sync import SyncService


def test_pattern_validation_dedupe_three_way_merge_and_store(tmp_path, qapp):
    assert normalize_pattern("  fixed\r\ntext  ") == "  fixed\ntext  "
    with pytest.raises(ValueError):
        normalize_pattern("   ")
    with pytest.raises(ValueError):
        normalize_pattern("x" * (MAX_PATTERN_LENGTH + 1))
    assert dedupe_patterns(["a", "b", "a"]) == ["a", "b"]
    assert merge_synced_patterns(["a", "b"], ["a"], ["a"]) == (["a", "b"], True)
    assert merge_synced_patterns(["a"], ["a", "b"], ["a"]) == (["a", "b"], False)
    assert merge_synced_patterns(["a", "b"], ["a", "c"], ["a"]) == (["a", "b", "c"], True)

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    store = PatternStore(settings)
    changes = []
    store.changed.connect(lambda: changes.append(1))
    assert store.addPattern("one") is True
    assert store.addPattern("two") is True
    assert store.addPattern("   ") is False
    assert store.patterns == ["one", "two"]
    assert store.updatePattern(1, "changed") is True
    assert store.patterns == ["one", "changed"]
    assert store.removePattern(0) is True
    assert store.patterns == ["changed"]
    assert len(changes) == 4
    assert PatternStore(QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)).patterns == ["changed"]


def test_search_matches_title_and_notes_with_snippet_and_history_fields(qapp):
    repo = TodoRepository()
    today = date.today().isoformat()
    todo_id = repo.add("Buy Coffee", notes="line one\nfind the needle here", due_date=today).id
    model = TodoListModel(repo)
    assert normalize_query("  coffee ") == "coffee"
    assert matches("needle", "x", "A NEEDLE") is True
    assert matches("", "x", "y") is False
    assert "needle" in make_snippet("x" * 50 + " needle " + "y" * 50, "needle")
    results = model.search("needle")
    assert len(results) == 1
    result = results[0]
    assert result["todoId"] == todo_id and result["title"] == "Buy Coffee"
    assert "needle" in result["notesSnippet"]
    for key in ("dueDate", "done", "createdAt", "modifiedAt", "doneAt", "delayTimes"):
        assert key in result
    model.setDone(todo_id, True)
    assert model.search("coffee")[0]["done"] is True
    repo.close()


HIGHLIGHT_OPEN = '<span style="background-color:#FFE066;color:#1C1C1E;">'


def test_highlight_escaped_escapes_html_and_highlights_every_occurrence():
    assert _highlight_escaped("<A & needle NEEDLE>", "needle") == (
        f"&lt;A &amp; {HIGHLIGHT_OPEN}needle</span> "
        f"{HIGHLIGHT_OPEN}NEEDLE</span>&gt;")
    assert _highlight_escaped("<a>", "x") == "&lt;a&gt;"
    assert _highlight_escaped("<a>", "") == "&lt;a&gt;"
    assert _highlight_escaped("plain", "  miss  ") == "plain"
    assert _highlight_escaped("a<a>&b", "a") == (
        f"{HIGHLIGHT_OPEN}a</span>&lt;{HIGHLIGHT_OPEN}a</span>&gt;&amp;b")
    assert _highlight_escaped("", "needle") == ""


def test_notes_rich_text_highlights_escaped_text_links_and_keeps_images():
    rich = notes_rich_text("see <tag> Needle\nneedle", highlight="needle")
    assert "see &lt;tag&gt;" in rich
    assert "<tag>" not in rich
    assert rich.count(HIGHLIGHT_OPEN) == 2
    assert f"{HIGHLIGHT_OPEN}Needle</span>" in rich
    assert f"{HIGHLIGHT_OPEN}needle</span>" in rich
    assert "white-space:pre-wrap" in rich

    linked = notes_rich_text("go https://example.com/needle and needle", highlight="needle")
    assert 'href="https://example.com/needle"' in linked
    assert linked.count(HIGHLIGHT_OPEN) == 2
    assert f'{HIGHLIGHT_OPEN}needle</span></a>' in linked

    images = [("file:///a.png", 120, 60)]
    with_image = notes_rich_text("needle " + OBJECT, images, highlight="needle")
    assert f"{HIGHLIGHT_OPEN}needle</span>" in with_image
    assert '<a href="ctod-image:0"><img src="file:///a.png" width="120" height="60"></a>' in with_image


def test_search_fields_select_where_to_look_and_highlight_only_those_fields(qapp):
    assert SEARCH_FIELDS == ("title", "notes", "address")
    assert matches("key", "key title", "", "") is True
    assert matches("key", "", "key note", "") is True
    assert matches("key", "", "", "key street") is True
    assert matches("key", "title", "note", "street") is False
    assert matches("key", "", "", "Key Street", ["address"]) is True
    assert matches("key", "", "", "Key Street", ["title", "notes"]) is False
    assert matches("key", "title", "key", "street", []) is False
    assert matches("needle", "x", "nee" + OBJECT + "dle") is True
    assert matches("  ", "a", "b", "c") is False

    repo = TodoRepository()
    today = date.today().isoformat()
    title_only = repo.add("keyword alpha", due_date=today).id
    notes_only = repo.add("Beta", notes="keyword in notes", due_date=today).id
    address_only = repo.add("Gamma", location="keyword street", due_date=today).id
    all_fields = repo.add("keyword title", notes="keyword note", location="keyword place",
                          due_date=today).id
    model = TodoListModel(repo)
    try:
        def search(fields=SEARCH_FIELDS):
            return {item["todoId"]: item for item in model.search("keyword", fields)}

        everything = search()
        assert set(everything) == {title_only, notes_only, address_only, all_fields}
        assert HIGHLIGHT_OPEN in everything[title_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in everything[title_only]["notesRich"]
        assert HIGHLIGHT_OPEN not in everything[title_only]["locationHtml"]
        assert HIGHLIGHT_OPEN in everything[notes_only]["notesRich"]
        assert HIGHLIGHT_OPEN not in everything[notes_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in everything[notes_only]["locationHtml"]
        assert HIGHLIGHT_OPEN in everything[address_only]["locationHtml"]
        assert HIGHLIGHT_OPEN not in everything[address_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in everything[address_only]["notesRich"]
        for key in ("titleHtml", "notesRich", "locationHtml"):
            assert HIGHLIGHT_OPEN in everything[all_fields][key], key

        titles = search(["title"])
        assert set(titles) == {title_only, all_fields}
        assert HIGHLIGHT_OPEN in titles[title_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in titles[all_fields]["notesRich"]
        assert HIGHLIGHT_OPEN not in titles[all_fields]["locationHtml"]
        assert HIGHLIGHT_OPEN not in titles[title_only]["locationHtml"]

        notes = search(["notes"])
        assert set(notes) == {notes_only, all_fields}
        assert HIGHLIGHT_OPEN in notes[notes_only]["notesRich"]
        assert HIGHLIGHT_OPEN not in notes[notes_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in notes[all_fields]["titleHtml"]
        assert HIGHLIGHT_OPEN not in notes[all_fields]["locationHtml"]

        addresses = search(["address"])
        assert set(addresses) == {address_only, all_fields}
        assert HIGHLIGHT_OPEN in addresses[address_only]["locationHtml"]
        assert HIGHLIGHT_OPEN not in addresses[address_only]["titleHtml"]
        assert HIGHLIGHT_OPEN not in addresses[all_fields]["titleHtml"]
        assert HIGHLIGHT_OPEN not in addresses[all_fields]["notesRich"]

        assert model.search("keyword", []) == []
    finally:
        repo.close()


def test_model_search_returns_full_event_data_and_uuid_is_not_searchable(qapp, tmp_path):
    repo = TodoRepository()
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    (images_dir / "a.png").write_bytes(b"png")
    store = ImageStore(images_dir)
    today = date.today().isoformat()
    rich = repo.add(
        "Needle Title", "first line\nneedle in notes" + OBJECT, due_date=today,
        due_time="10:15", location="Needle Street 12", repeat=True, repeat_unit="day",
        repeat_every=2, images=["a.png"])
    repo.set_modified(rich.id, today + " 09:30")
    carried = repo.add("Carried needle", due_date=today, carried=True)
    conflict = repo.add("Conflict needle", due_date=today)
    reopened = repo.add("Reopened needle", due_date=today)
    repo.set_done(reopened.id, True)
    repo.set_done(reopened.id, False, reopened=True)
    done = repo.add("Done needle", due_date=today)
    repo.set_done(done.id, True, today=date.today() - timedelta(days=1),
                  done_at=(date.today() - timedelta(days=1)).isoformat() + " 08:00")
    model = TodoListModel(repo, store)
    model.set_conflict_uuids([conflict.uuid])
    try:
        results = {item["todoId"]: item for item in model.search("needle")}
        assert set(results) == {rich.id, carried.id, conflict.id, reopened.id, done.id}
        item = results[rich.id]
        for key in ("titleHtml", "notesSnippet", "notesText", "hasNotes", "notesRich",
                    "dueTime", "location", "locationHtml", "repeat", "repeatUnit",
                    "repeatEvery", "repeatAt", "achievable", "plain", "locked", "done",
                    "createdAt", "modifiedAt", "hasModified", "doneAt", "delayTimes",
                    "uuid", "notes", "images", "carried", "reopenedAt", "conflict"):
            assert key in item, key
        assert item["uuid"] == rich.uuid
        assert item["dueTime"] == "10:15" and item["location"] == "Needle Street 12"
        assert item["repeat"] is True and item["repeatUnit"] == "day" and item["repeatEvery"] == 2
        assert item["hasModified"] is True and item["modifiedAt"].endswith("09:30")
        assert item["hasNotes"] is True and item["notesText"].startswith("first line")
        assert item["notes"].count(OBJECT) == 1
        assert item["images"] and item["images"][0].endswith("/a.png")
        assert "<img " in item["notesRich"] and "file://" in item["notesRich"]
        assert item["notesRich"].count(HIGHLIGHT_OPEN) == 1
        assert item["titleHtml"].count(HIGHLIGHT_OPEN) == 1
        assert item["locationHtml"].count(HIGHLIGHT_OPEN) == 1
        assert item["carried"] is False and item["conflict"] is False
        assert item["reopenedAt"] == "" and item["doneAt"] == ""
        assert results[carried.id]["carried"] is True
        assert results[conflict.id]["conflict"] is True
        assert results[reopened.id]["reopenedAt"]
        assert results[done.id]["done"] is True
        assert results[done.id]["locked"] is True
        assert results[done.id]["doneAt"]
        assert model.search(rich.uuid) == []
        assert model.search(rich.uuid[:8]) == []
    finally:
        repo.close()


def test_text_index_maps_utf16_positions_and_handles_surrogates():
    text = "a📌b🔴c"
    assert text_index(text, 0) == 0
    assert text_index(text, 1) == 1
    assert text_index(text, 2) == 1  # inside a surrogate pair -> its character start
    assert text_index(text, 3) == 2
    assert text_index(text, -1) == -1


def test_sync_order_result_helper_ignores_pure_additions_and_detects_reorder(qapp, tmp_path):
    def rows(*pairs):
        return [{"id": row_id, "sort_index": index + 1, "deleted_at": None}
                for index, row_id in enumerate(pairs)]
    assert SyncService._order_has_changed(rows(1, 2), [1, 2]) is False
    assert SyncService._order_has_changed(rows(2, 1), [1, 2]) is True
    assert SyncService._order_has_changed(rows(1, 2, 3), [1, 2]) is False
    assert SyncService._order_has_changed(rows(3, 1, 2), [1, 2]) is True

    repo = TodoRepository()
    model = TodoListModel(repo)
    service = SyncService(repo, model, tmp_path, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    service._sent_rows = []
    service._last_changed = []
    service._load_baseline = lambda: {}
    counts = service._sync_result_counts(rows(1), [])
    assert counts == (1, 0, 0, 0, 0, 0, 0, False)
    service.shutdown()
    repo.close()


def test_repository_preserves_local_expanded_when_replacing_sync_rows(qapp):
    repo = TodoRepository()
    todo = repo.add("task", notes="note")
    repo.set_expanded(todo.id, True)
    rows = repo.export_rows()
    rows[0]["title"] = "changed"
    repo.replace_sync_rows(rows)
    saved = repo.get(todo.id)
    assert saved.title == "changed" and repo.get(todo.id).expanded is True
    repo.close()
