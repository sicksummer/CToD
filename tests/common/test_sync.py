import json

import pytest
from PySide6.QtCore import QObject, QSettings, Signal

from ctod.common.model import TodoListModel
from ctod.common.storage import TodoRepository
from ctod.common.sync import (
    HOST_SETTING,
    PORT_SETTING,
    TOKEN_SETTING,
    USER_SETTING,
    SyncService,
    build_base_url,
)
from ctod.common.sync_merge import (
    coerce_row,
    merge_rows,
    referenced_images,
    row_hash,
)


def row(row_id=1, **fields):
    base = {
        "id": row_id,
        "title": "t",
        "notes": "",
        "created_at": "2026-12-01T08:00:00",
        "done": False,
        "due_date": None,
        "due_time": None,
        "urgent": False,
        "location": "",
        "images": [],
        "repeat": False,
        "done_date": None,
        "deleted_at": None,
        "carried": False,
        "last_alarm": None,
        "done_at": None,
        "reopened_at": None,
        "repeat_unit": "day",
        "repeat_every": 1,
        "repeat_from": None,
        "repeat_at": None,
        "diary": False,
        "address": False,
        "sort_index": 1,
        "modified_at": None,
        "notes_format": "",
        "copied_from": None,
        "delay_times": 0,
    }
    base.update(fields)
    return coerce_row(base)


def ids(rows):
    return [r["id"] for r in rows]


def test_coerce_row_defaults_and_validation():
    minimal = coerce_row({"id": 1, "title": "a"})
    assert minimal["title"] == "a" and minimal["images"] == []
    assert "expanded" not in minimal
    assert "priority" not in minimal and "missed_days" not in minimal
    assert minimal["delay_times"] == 0 and minimal["achievable"] is True
    assert minimal["due_date"] == minimal["created_at"][:10]
    assert minimal["uuid"] and minimal["sort_index"] == 0
    for bad in [{"id": 0}, {"id": -1}, {"id": "x"}, {"id": 1, "images": "x"},
                {"id": 1, "images": [1]}, {"id": 1, "copied_from": 0}, {}]:
        with pytest.raises(ValueError):
            coerce_row(bad)
    assert coerce_row({"id": 1, "copied_from": ""})["copied_from"] is None


def test_row_hash_ignores_unset_copied_from_for_old_baselines():
    plain = row(1)
    without_key = {key: value for key, value in plain.items() if key != "copied_from"}
    assert row_hash(plain) == row_hash(without_key)
    assert row_hash(row(1, copied_from=2)) != row_hash(plain)
    assert row_hash(row(1, title="changed")) != row_hash(plain)


def test_referenced_images_skips_unsafe_names():
    rows = [row(1, images=["a.png", "../b.png", "c/d.png", "..", "", "e.jpg"])]
    assert referenced_images(rows) == {"a.png", "e.jpg"}


def test_merge_keeps_new_local_and_server_rows():
    local = [row(1, title="local")]
    assert ids(merge_rows(local, [], {})) == [1]
    server = [row(2, title="server")]
    result = merge_rows(local, server, {})
    assert ids(result) == [1, 2]
    assert {r["id"]: r["title"] for r in result} == {1: "local", 2: "server"}


def test_merge_only_one_side_changed():
    original = row(1, title="orig")
    baseline = {1: row_hash(original)}
    server_changed = row(1, title="server")
    assert merge_rows([original], [server_changed], baseline) == [server_changed]
    local_changed = row(1, title="local")
    assert merge_rows([local_changed], [original], baseline) == [local_changed]


def test_merge_conflict_keeps_server_id_and_adds_local_copy():
    original = row(1, title="orig")
    baseline = {1: row_hash(original)}
    server_changed = row(1, title="server")
    local_changed = row(1, title="local")
    result = merge_rows([local_changed], [server_changed], baseline, next_id_hint=5)
    assert ids(result) == [1, 5]
    assert result[0]["title"] == "server" and result[1]["title"] == "local"
    # Without a baseline, different rows with the same id conflict the same way.
    result = merge_rows([local_changed], [server_changed], {})
    assert ids(result) == [1, 2]
    # Equal content is not a conflict.
    assert ids(merge_rows([original], [original], {})) == [1]


def test_merge_deletions_and_edits():
    original = row(1)
    changed = row(1, title="changed")
    baseline = {1: row_hash(original)}
    # Deleted on the server, unchanged locally: stays deleted.
    assert merge_rows([original], [], baseline) == []
    # Deleted on the server, changed locally: the local change survives as a new row.
    assert ids(merge_rows([changed], [], baseline, next_id_hint=2)) == [2]
    # Deleted locally, unchanged on the server: stays deleted.
    assert merge_rows([], [original], baseline) == []
    # Deleted locally, changed on the server: the server row stays.
    assert merge_rows([], [changed], baseline) == [changed]
    # A server row never seen locally (no baseline) is kept.
    assert merge_rows([], [changed], {}) == [changed]


def test_collapse_generated_copies_with_different_ids_and_images():
    source = row(1, title="read", repeat=True, due_date="2026-12-02")
    baseline = {1: row_hash(source)}
    local_copy = row(10, title="read", due_date="2026-12-03", repeat=True, copied_from=1,
                     images=["a.png"], sort_index=2)
    server_copy = row(11, title="read", due_date="2026-12-03", repeat=True, copied_from=1,
                      images=["b.png"], sort_index=3)
    result = merge_rows([source, local_copy], [source, server_copy], baseline, next_id_hint=1)
    assert ids(result) == [1, 11]
    copy = result[1]
    assert (copy["copied_from"], copy["due_date"]) == (1, "2026-12-03")


def test_collapse_prefers_the_completed_or_edited_copy():
    source = row(1, title="read", repeat=True, due_date="2026-12-02")
    baseline = {1: row_hash(source)}
    local_copy = row(10, title="read edited", due_date="2026-12-03", repeat=True, copied_from=1,
                     modified_at="2026-12-03 08:00", done=True, done_at="2026-12-03 08:00")
    server_copy = row(11, title="read", due_date="2026-12-03", repeat=True, copied_from=1)
    result = merge_rows([source, local_copy], [source, server_copy], baseline)
    assert ids(result) == [1, 11]
    assert (result[1]["title"], result[1]["done"]) == ("read edited", True)


def test_unrelated_same_id_rows_are_not_merged():
    local_source = row(1, title="A")
    server_source = row(1, title="B")
    local_copy = row(8, title="A", due_date="2026-12-03", copied_from=1)
    server_copy = row(9, title="B", due_date="2026-12-03", copied_from=1)
    result = merge_rows([local_source, local_copy], [server_source, server_copy], {})
    assert 8 in ids(result) and 9 in ids(result)


def test_multi_day_copy_chain_keeps_the_root_id():
    source = row(1, title="read", repeat=True, due_date="2026-12-02")
    baseline = {1: row_hash(source)}
    local_day2 = row(10, title="read", due_date="2026-12-04", copied_from=1)
    server_day2 = row(11, title="read", due_date="2026-12-04", copied_from=1)
    result = merge_rows([source, local_day2], [source, server_day2], baseline)
    assert ids(result) == [1, 11]
    # The next day's copy from the app keeps pointing at the same root.
    next_day = row(12, title="read", due_date="2026-12-05", copied_from=1)
    result = merge_rows([source, local_day2, next_day], [source, server_day2], baseline)
    assert ids(result) == [1, 11, 12]


def test_repository_export_replace_and_next_id_hint(tmp_path):
    repo = TodoRepository()
    a = repo.add("a", "notes", due_date="2026-12-05", notes_format="")
    b = repo.add("b", notes="hello\U0001F517", notes_format='[[5,6,"x"]]')
    repo.set_done(b.id, True)
    c = repo.add("c")
    repo.trash(c.id)
    rows = repo.export_rows()
    assert ids(rows) == [a.id, b.id, c.id]
    assert rows[2]["deleted_at"] is not None
    assert rows[1]["notes_format"] == '[[5,6,"x"]]'
    assert "priority" not in rows[0]

    other = TodoRepository()
    other.replace_sync_rows(rows)
    assert other.export_rows() == rows
    assert other.next_id_hint() == repo.next_id_hint() == c.id + 1
    repo.delete(c.id)
    assert repo.next_id_hint() == c.id + 1  # the database still remembers the ids handed out
    repo.close()
    other.close()


def test_model_reload_after_repository_change(qapp, tmp_path):
    repo = TodoRepository()
    model = TodoListModel(repo)
    repo.add("added directly")
    assert model.rowCount() == 0
    reloaded = []
    model.trashChanged.connect(lambda: reloaded.append(True))
    model.reload()
    assert [t.title for t in model.todos()] == ["added directly"]
    assert reloaded == [True]
    repo.close()


@pytest.mark.parametrize("host, port, expected", [
    ("example.com", "8080", "http://example.com:8080"),
    (" example.com/ ", "8080", "http://example.com:8080"),
    ("http://example.com", "8080", "http://example.com:8080"),
    ("https://example.com", "", "https://example.com:443"),
    ("http://example.com:9000", "", "http://example.com:9000"),
    ("example.com", "abc", ""),
    ("example.com", "0", ""),
    ("example.com", "70000", ""),
    ("", "8080", ""),
    ("::1", "8080", "http://[::1]:8080"),
])
def test_build_base_url(host, port, expected):
    assert build_base_url(host, port) == expected


class FakeReply(QObject):
    finished = Signal()

    def deleteLater(self):
        pass


class FakeNetwork:
    def __init__(self):
        self.requests = []

    def post(self, request, payload):
        self.requests.append(request)
        return FakeReply()


def make_sync(tmp_path):
    repo = TodoRepository(str(tmp_path / "todos.db"))
    model = TodoListModel(repo)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    service = SyncService(repo, model, tmp_path, settings)
    return repo, service, settings


def test_sync_settings_are_saved_without_password(qapp, tmp_path):
    repo, service, settings = make_sync(tmp_path)
    requests = []

    def fake_request(method, path, body=None, raw=None, token=None, content_type="", handler=None):
        requests.append((method, path, body, token))

    service._request = fake_request
    try:
        service.login("example.com", "8080", "alice", "secret")
        assert requests == [("POST", "/api/v1/auth/token",
                             {"username": "alice", "password": "secret"}, "")]
        assert settings.value(HOST_SETTING) == "example.com"
        assert settings.value(PORT_SETTING) == "8080"
        assert settings.value(USER_SETTING) == "alice"
        for key in settings.allKeys():
            assert "secret" not in str(settings.value(key))
        # Invalid input still saves the host, port and username (but never a password or token).
        service.login("", "8080", "alice", "secret")
        assert service.lastError == "invalid_input"
    finally:
        service.shutdown()
        repo.close()


def test_sync_logout_keeps_host_port_user_and_clears_token(qapp, tmp_path):
    repo, service, settings = make_sync(tmp_path)
    settings.setValue(HOST_SETTING, "example.com")
    settings.setValue(PORT_SETTING, "8080")
    settings.setValue(USER_SETTING, "alice")
    settings.setValue(TOKEN_SETTING, "tok")
    service.shutdown()
    service = SyncService(repo, TodoListModel(repo), tmp_path, settings)
    network = FakeNetwork()
    service._network = network
    assert service.loggedIn is True and service.host == "example.com"
    assert (service.port, service.username) == ("8080", "alice")
    service.logout()
    assert not service.loggedIn
    assert settings.value(TOKEN_SETTING) == ""
    assert settings.value(HOST_SETTING) == "example.com"
    assert settings.value(PORT_SETTING) == "8080"
    assert settings.value(USER_SETTING) == "alice"
    assert len(network.requests) == 1
    service.shutdown()
    repo.close()


def test_baseline_is_kept_per_target(qapp, tmp_path):
    repo, service, settings = make_sync(tmp_path)
    try:
        service._host, service._port, service._username = "example.com", "8080", "alice"
        service._save_baseline([row(1), row(2)])
        saved = json.loads((tmp_path / "sync_baseline.json").read_text(encoding="utf-8"))
        assert saved["target"] == "alice@example.com:8080"
        assert all(isinstance(value, str) for value in saved["hashes"].values())
        assert service._load_baseline() == saved["hashes"]
        service._username = "bob"
        assert service._load_baseline() == {}
    finally:
        service.shutdown()
        repo.close()
