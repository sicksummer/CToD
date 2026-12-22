import re
import sqlite3
from datetime import date

import pytest

from ctod.common.storage import TodoRepository
from ctod.common.sync_merge import legacy_uuid


@pytest.fixture
def repo(tmp_path):
    r = TodoRepository(str(tmp_path / "todos.db"))
    yield r
    r.close()


def test_add_and_list(repo):
    a = repo.add("  Buy milk  ", "2L")
    b = repo.add("Call Bob")
    assert a.title == "Buy milk"
    assert [(t.id, t.title, t.notes) for t in repo.list()] == [
        (a.id, "Buy milk", "2L"),
        (b.id, "Call Bob", ""),
    ]


def test_update(repo):
    t = repo.add("old")
    assert repo.update(t.id, "new", "n") is True
    got = repo.get(t.id)
    assert (got.title, got.notes) == ("new", "n")
    assert repo.update(9999, "x") is False


def test_delete(repo):
    t = repo.add("x")
    assert repo.delete(t.id) is True
    assert repo.list() == []
    assert repo.delete(t.id) is False


@pytest.mark.parametrize("title", ["", "   ", None])
def test_empty_title_rejected(repo, title):
    with pytest.raises(ValueError):
        repo.add(title)
    t = repo.add("ok")
    with pytest.raises(ValueError):
        repo.update(t.id, title)
    assert repo.get(t.id).title == "ok"


def test_persists_across_connections(tmp_path):
    path = str(tmp_path / "todos.db")
    r1 = TodoRepository(path)
    r1.add("persist me")
    r1.close()
    r2 = TodoRepository(path)
    assert [t.title for t in r2.list()] == ["persist me"]
    r2.close()


def test_set_done_remembers_the_day(repo):
    a = repo.add("a")
    assert a.done is False
    assert repo.set_done(a.id, True, date(2026, 12, 3)) is True
    assert (repo.get(a.id).done, repo.get(a.id).done_date) == (True, "2026-12-03")
    assert repo.set_done(a.id, False) is True
    assert (repo.get(a.id).done, repo.get(a.id).done_date) == (False, None)
    assert repo.set_done(9999, True) is False


def test_set_done_records_completion_and_reopening_times(repo):
    a = repo.add("a")
    repo.set_done(a.id, True)
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", repo.get(a.id).done_at)
    repo.set_done(a.id, True, date(2026, 12, 2), done_at="2026-12-02 07:15")  # a copy keeps the original
    assert repo.get(a.id).done_at == "2026-12-02 07:15"

    repo.set_done(a.id, False, reopened=True)
    got = repo.get(a.id)
    assert got.done_at is None and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", got.reopened_at)
    repo.set_done(a.id, True)
    assert repo.get(a.id).reopened_at == got.reopened_at  # kept while completed
    repo.set_done(a.id, False)  # not reopened by the user, e.g. a repeating todo's new day
    assert repo.get(a.id).reopened_at is None


def test_trash_restore_and_empty(repo):
    a = repo.add("a", due_date="2026-11-20")
    b = repo.add("b")
    assert repo.trash(a.id) is True
    assert repo.trash(a.id) is False  # already in the trash
    assert [t.id for t in repo.list()] == [b.id]
    assert [t.id for t in repo.list_deleted()] == [a.id] and repo.get(a.id).deleted_at
    assert repo.restore(a.id) is True
    assert repo.get(a.id).due_date == "2026-11-20" and repo.get(a.id).deleted_at is None
    assert repo.restore(a.id) is False
    repo.trash(a.id)
    assert repo.restore(a.id, "2026-12-03") is True
    assert repo.get(a.id).due_date == "2026-12-03"
    repo.trash(a.id)
    repo.trash(b.id)
    assert {t.id for t in repo.empty_trash()} == {a.id, b.id}
    assert repo.list() == [] and repo.list_deleted() == []


def test_repeat_and_last_alarm(repo):
    t = repo.add("x", due_date="2026-12-03", due_time="08:30")
    assert (t.repeat, t.last_alarm, t.carried) == (False, "08:30", False)
    assert repo.update(t.id, "x", due_date="2026-12-03", repeat=True) is True
    got = repo.get(t.id)
    assert (got.repeat, got.due_time, got.last_alarm) == (True, None, "08:30")
    carried = repo.add("y", carried=True)
    assert carried.carried is True


def test_migrates_db_without_done_column(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
        " notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)"
    )
    conn.execute("INSERT INTO todos (title, created_at) VALUES ('old', '2026-01-01T00:00:00')")
    conn.commit()
    conn.close()

    r = TodoRepository(path)
    (todo,) = r.list()
    assert (todo.title, todo.done) == ("old", False)
    assert (todo.repeat, todo.deleted_at, todo.last_alarm) == (False, None, None)
    assert (todo.done_at, todo.reopened_at) == (None, None)
    # A todo without a date gets its creation day (it shows on its day).
    assert (todo.due_date, todo.due_time, todo.urgent, todo.location, todo.images) == (
        "2026-01-01", None, False, "", []
    )
    assert todo.achievable is True and todo.uuid
    assert (todo.diary, todo.address) == (False, False)
    assert r.set_done(todo.id, True) is True
    assert r.update(todo.id, "old", due_date="2026-12-03", due_time="09:15", urgent=True,
                    location="Home") is True
    r.close()


def test_due_fields_round_trip_and_validation(repo):
    t = repo.add("Doctor", due_date="2026-12-03", due_time="08:30", urgent=True, location="Clinic")
    got = repo.get(t.id)
    assert (got.due_date, got.due_time, got.urgent, got.location) == (
        "2026-12-03", "08:30", True, "Clinic"
    )
    assert repo.update(t.id, "Doctor", due_date="2026-12-04") is True
    assert (repo.get(t.id).due_date, repo.get(t.id).due_time) == ("2026-12-04", None)

    for bad in [dict(due_date="2026-13-01"), dict(due_date="2026-12-03", due_time="24:00"),
                dict(due_time="09:00")]:
        with pytest.raises(ValueError):
            repo.add("x", **bad)


def test_migration_keeps_alarm_times(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
        " notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, due_date TEXT, due_time TEXT,"
        " urgent INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute("INSERT INTO todos (title, created_at, due_date, due_time, urgent)"
                 " VALUES ('u', '2026-01-01T00:00:00', '2026-12-03', '07:15', 1)")
    conn.execute("INSERT INTO todos (title, created_at) VALUES ('n', '2026-01-01T00:00:00')")
    conn.commit()
    conn.close()
    r = TodoRepository(path)
    u, n = r.list()
    assert (u.last_alarm, u.urgent) == ("07:15", True)
    assert (n.last_alarm, n.urgent) == (None, False)
    r.close()

def test_diary_entries_are_records_that_cannot_be_completed(repo):
    t = repo.add("my day", diary=True)
    got = repo.get(t.id)
    assert (got.diary, got.achievable, got.plain) == (False, False, True)
    assert repo.set_done(t.id, True) is False
    assert repo.get(t.id).done is False


def test_turning_a_todo_into_a_record_clears_its_completion(repo):
    t = repo.add("call", due_date="2026-12-05")
    assert repo.set_done(t.id, True) is True
    assert repo.update(t.id, "call", due_date="2026-12-05", diary=True) is True
    got = repo.get(t.id)
    assert (got.diary, got.achievable, got.plain) == (False, False, True)
    assert (got.done, got.done_date, got.done_at) == (False, None, None)


def test_record_has_no_alarm_or_repeat(repo):
    t = repo.add("day", due_date="2026-12-05", due_time="08:30", urgent=True, repeat=True,
                 repeat_unit="day", repeat_every=2, diary=True)
    got = repo.get(t.id)
    assert (got.achievable, got.plain) == (False, True)
    assert (got.due_date, got.due_time) == ("2026-12-05", None)
    assert (got.repeat, got.repeat_unit, got.repeat_every) == (False, "day", 1)
    assert (got.urgent, got.last_alarm) == (False, None)


def test_legacy_diary_rows_are_normalized_when_the_database_is_opened(tmp_path):
    path = str(tmp_path / "todos.db")
    r = TodoRepository(path)
    t = r.add("day", due_date="2026-12-05")
    r.close()
    con = sqlite3.connect(path)
    con.execute("UPDATE todos SET diary = 1, due_time = '08:30', repeat = 1, repeat_unit = 'hour',"
                " repeat_every = 3, urgent = 1, last_alarm = '08:30' WHERE id = ?", (t.id,))
    con.commit()
    con.close()

    r2 = TodoRepository(path)
    got = r2.get(t.id)
    r2.close()
    assert (got.due_time, got.diary, got.achievable, got.plain) == (None, False, False, True)
    assert got.due_date == "2026-12-05"
    assert (got.repeat, got.repeat_unit, got.repeat_every) == (False, "day", 1)
    assert (got.urgent, got.last_alarm) == (False, None)


def test_records_cannot_be_completed_and_have_no_schedule(repo):
    t = repo.add("Office", location="Main Street 1", due_date="2026-12-05", due_time="08:30",
                 repeat=True, repeat_every=2, address=True)
    got = repo.get(t.id)
    assert (got.address, got.achievable, got.plain, got.location) == (
        False, False, True, "Main Street 1")
    assert (got.due_date, got.due_time) == ("2026-12-05", None)
    assert (got.repeat, got.repeat_every) == (False, 1)
    assert repo.set_done(t.id, True) is False
    assert repo.get(t.id).done is False

    assert repo.update(t.id, "Office", location="Other Street 2", due_date="2026-12-05",
                       address=True) is True
    got = repo.get(t.id)
    assert (got.address, got.achievable, got.location) == (
        False, False, "Other Street 2")


def test_a_record_keeps_its_type(repo):
    t = repo.add("Office", location="Main Street 1", address=True)
    # Not even an update without the flag turns it back into a task.
    assert repo.update(t.id, "Office", due_date="2026-12-05", due_time="08:00") is True
    got = repo.get(t.id)
    assert (got.address, got.achievable, got.plain, got.due_date) == (
        False, False, True, "2026-12-05")
    assert got.due_time is None  # still a record: no alarm


def test_legacy_diary_and_address_flags_become_plain_records(repo):
    for kwargs in ({"diary": True}, {"address": True}):
        got = repo.get(repo.add("x", **kwargs).id)
        assert (got.diary, got.address, got.achievable, got.plain) == (
            False, False, False, True)


def test_migration_gives_old_rows_a_date_uuid_and_achievable(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
                 " notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO todos (title, created_at) VALUES ('old', '2026-01-02T08:15:00')")
    conn.commit()
    conn.close()
    repo = TodoRepository(str(path))
    (todo,) = repo.list()
    assert todo.due_date == "2026-01-02"
    assert todo.uuid == legacy_uuid(todo.id, "2026-01-02T08:15:00")
    assert (todo.achievable, todo.diary, todo.address) == (True, False, False)
    repo.close()


def test_modified_at_and_expanded_columns(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
                 " notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO todos (title, created_at) VALUES ('old', '2026-01-02T08:15:00')")
    conn.commit()
    conn.close()
    repo = TodoRepository(path)
    (todo,) = repo.list()
    assert (todo.modified_at, todo.expanded) == (None, None)
    repo.set_modified(todo.id, "2026-01-03 09:00")
    repo.set_expanded(todo.id, False)
    got = repo.get(todo.id)
    assert (got.modified_at, got.expanded) == ("2026-01-03 09:00", False)
    repo.set_expanded(todo.id, True)
    assert repo.get(todo.id).expanded is True
    repo.set_expanded(todo.id, None)
    assert repo.get(todo.id).expanded is None
    repo.close()


def test_set_created_clears_modified_time_and_set_carried(repo):
    t = repo.add("a", due_date="2026-12-01")
    repo.set_modified(t.id, "2026-12-02 10:00")
    assert repo.set_created(t.id, "2026-12-03T09:00:00") is True
    got = repo.get(t.id)
    assert (got.created_at, got.modified_at) == ("2026-12-03T09:00:00", None)
    assert repo.set_created(t.id) is True
    assert repo.get(t.id).created_at[:10] == date.today().isoformat()
    assert repo.set_carried(t.id, True) is True and repo.get(t.id).carried is True
    assert repo.set_carried(t.id, False) is True and repo.get(t.id).carried is False
    assert repo.set_created(9999, "2026-12-03T09:00:00") is False
    assert repo.set_carried(9999, True) is False


def test_update_keeps_notes_format_when_not_given(repo):
    t = repo.add("a", "hello\U0001F517", notes_format='[[5,6,"x"]]')
    assert repo.get(t.id).notes_format == '[[5,6,"x"]]'
    assert repo.update(t.id, "b", notes_format=None) is True
    assert repo.get(t.id).notes_format == '[[5,6,"x"]]'
    assert repo.update(t.id, "c", "text", notes_format="") is True
    assert repo.get(t.id).notes_format == ""


def test_old_text_links_are_migrated_on_open_add_and_update(tmp_path):
    path = str(tmp_path / "old.db")
    r = TodoRepository(path)
    t = r.add("x", "hello")
    r._conn.execute("UPDATE todos SET notes = ?, notes_format = ? WHERE id = ?",
                    ("hello", '[[0,5,"https://example.com"]]', t.id))
    r._conn.commit()
    r.close()

    r = TodoRepository(path)
    got = r.get(t.id)
    assert got.notes == "hello\U0001F517"
    assert got.notes_format == '[[5,6,"https://example.com"]]'
    added = r.add("y", "secret", notes_format='[[0,6,"secret"]]')
    assert r.get(added.id).notes == "secret\U0001F517"
    assert r.get(added.id).notes_format == '[[6,7,"secret"]]'
    assert r.update(added.id, "z", "abc", notes_format='[[0,3,"x"]]') is True
    assert r.get(added.id).notes == "abc\U0001F517"
    assert r.get(added.id).notes_format == '[[3,4,"x"]]'
    r.close()
