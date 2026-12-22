from datetime import date

import pytest
from PySide6.QtCore import QSettings

from ctod.common.model import TodoListModel
from ctod.common.notes import text_index
from ctod.common.patterns import (
    MAX_PATTERN_LENGTH,
    PatternStore,
    dedupe_patterns,
    merge_synced_patterns,
    normalize_pattern,
)
from ctod.common.search import make_snippet, matches, normalize_query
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
