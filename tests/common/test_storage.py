import re
import sqlite3
from datetime import date

import pytest

from ctod.common.storage import TodoRepository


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


def test_priority_repeat_and_last_alarm(repo):
    t = repo.add("x", due_date="2026-12-03", due_time="08:30")
    assert (t.priority, t.repeat, t.last_alarm, t.missed_days, t.carried) == (1, False, "08:30", 0, False)
    assert repo.update(t.id, "x", due_date="2026-12-03", priority=2, repeat=True) is True
    got = repo.get(t.id)
    assert (got.priority, got.repeat, got.due_time, got.last_alarm) == (2, True, None, "08:30")
    assert repo.set_missed_days(t.id, 3) and repo.get(t.id).missed_days == 3
    with pytest.raises(ValueError):
        repo.update(t.id, "x", priority=7)
    carried = repo.add("y", carried=True, missed_days=2)
    assert (carried.carried, carried.missed_days) == (True, 2)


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
    assert (todo.priority, todo.repeat, todo.deleted_at, todo.last_alarm) == (1, False, None, None)
    assert (todo.done_at, todo.reopened_at) == (None, None)
    assert (todo.due_date, todo.due_time, todo.urgent, todo.location, todo.images) == (
        None, None, False, "", []
    )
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


def test_migration_maps_urgent_to_priority_and_keeps_alarm_times(tmp_path):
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
    assert (u.priority, u.last_alarm) == (2, "07:15")
    assert (n.priority, n.last_alarm) == (1, None)
    r.close()

def test_diary_entries_cannot_be_completed(repo):
    t = repo.add("my day", diary=True)
    assert repo.get(t.id).diary is True
    assert repo.set_done(t.id, True) is False
    assert repo.get(t.id).done is False


def test_turning_a_todo_into_a_diary_clears_its_completion(repo):
    t = repo.add("call", due_date="2026-12-05")
    assert repo.set_done(t.id, True) is True
    assert repo.update(t.id, "call", due_date="2026-12-05", diary=True) is True
    got = repo.get(t.id)
    assert (got.diary, got.done, got.done_date, got.done_at) == (True, False, None, None)

def test_diary_has_no_alarm_repeat_or_priority(repo):
    t = repo.add("day", due_date="2026-12-05", due_time="08:30", urgent=True, repeat=True,
                 repeat_unit="day", repeat_every=2, priority=2, diary=True)
    got = repo.get(t.id)
    assert (got.due_date, got.due_time) == ("2026-12-05", None)
    assert (got.repeat, got.repeat_unit, got.repeat_every) == (False, "day", 1)
    assert (got.priority, got.urgent, got.last_alarm) == (1, False, None)


def test_diary_rows_are_normalized_when_the_database_is_opened(tmp_path):
    path = str(tmp_path / "todos.db")
    r = TodoRepository(path)
    t = r.add("day", due_date="2026-12-05")
    r.close()
    con = sqlite3.connect(path)
    con.execute("UPDATE todos SET diary = 1, due_time = '08:30', repeat = 1, repeat_unit = 'hour',"
                " repeat_every = 3, priority = 2, urgent = 1, last_alarm = '08:30' WHERE id = ?", (t.id,))
    con.commit()
    con.close()

    r2 = TodoRepository(path)
    got = r2.get(t.id)
    r2.close()
    assert (got.due_time, got.diary) == (None, True)
    assert (got.repeat, got.repeat_unit, got.repeat_every) == (False, "day", 1)
    assert (got.priority, got.urgent, got.last_alarm) == (1, False, None)


def test_address_entries_cannot_be_completed_and_have_no_schedule(repo):
    t = repo.add("Office", location="Main Street 1", due_date="2026-12-05", due_time="08:30",
                 repeat=True, repeat_every=2, priority=2, address=True)
    got = repo.get(t.id)
    assert (got.address, got.plain, got.location) == (True, True, "Main Street 1")
    assert (got.due_date, got.due_time) == ("2026-12-05", None)
    assert (got.repeat, got.repeat_every, got.priority) == (False, 1, 1)
    assert repo.set_done(t.id, True) is False
    assert repo.get(t.id).done is False

    assert repo.update(t.id, "Office", location="Other Street 2", due_date="2026-12-05",
                       address=True) is True
    got = repo.get(t.id)
    assert (got.address, got.location) == (True, "Other Street 2")


def test_an_address_entry_keeps_its_type(repo):
    t = repo.add("Office", location="Main Street 1", address=True)
    # Not even an update without the flag turns it back into a task.
    assert repo.update(t.id, "Office", due_date="2026-12-05", due_time="08:00") is True
    got = repo.get(t.id)
    assert (got.address, got.plain, got.due_date) == (True, True, "2026-12-05")
    assert (got.due_time, got.priority) == (None, 1)  # still an address entry: no alarm or priority


def test_a_diary_entry_is_not_an_address_entry(repo):
    t = repo.add("day", diary=True)
    got = repo.get(t.id)
    assert (got.diary, got.address, got.plain) == (True, False, True)


def test_start_and_end_time_round_trip_and_validation(repo):
    t = repo.add("meeting", due_date="2026-12-10", start_time="09:00", end_time="10:30")
    assert (t.start_time, t.end_time) == ("09:00", "10:30")
    # A start alone ends at once; none is fine (the todo then counts from its creation time).
    assert repo.update(t.id, "meeting", due_date="2026-12-10", start_time="11:00") is True
    assert (repo.get(t.id).start_time, repo.get(t.id).end_time) == ("11:00", "11:00")
    assert repo.update(t.id, "meeting", due_date="2026-12-10") is True
    assert (repo.get(t.id).start_time, repo.get(t.id).end_time) == (None, None)
    for start, end in [("10:00", "09:59"), ("9:00", None), (None, "10:00"), ("24:00", None)]:
        with pytest.raises(ValueError):
            repo.add("bad", start_time=start, end_time=end)


def test_migration_adds_start_and_end_time(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
                 " notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO todos (title, created_at) VALUES ('old', '2026-01-02T08:15:00')")
    conn.commit()
    conn.close()
    repo = TodoRepository(str(path))
    (todo,) = repo.list()
    assert (todo.start_time, todo.end_time) == (None, None)
    repo.close()
