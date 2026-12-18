import re
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QModelIndex

from ctod.common.note_links import LINK_ICON
from ctod.common.model import (
    DAY_START,
    TodoFilterModel,
    TodoListModel,
    TrashModel,
    period_anchor,
    start_time,
)
from ctod.common.storage import Todo, TodoRepository


@pytest.fixture
def model(qapp):
    repo = TodoRepository()
    repo.add("existing", "note")
    m = TodoListModel(repo)
    yield m
    repo.close()


def titles(m):
    return [m.data(m.index(r), TodoListModel.TitleRole) for r in range(m.rowCount())]


def ids(m):
    return [m.data(m.index(r, 0), TodoListModel.IdRole) for r in range(m.rowCount())]


def by_title(m, title):
    return [t for t in m._repo.list() if t.title == title]


def shown(proxy):
    return [proxy.data(proxy.index(r, 0), TodoListModel.TitleRole) for r in range(proxy.rowCount())]


TODAY = date(2026, 12, 3)


def test_loads_existing_rows_and_roles(model):
    assert model.rowCount() == 1
    idx = model.index(0)
    assert model.data(idx, TodoListModel.TitleRole) == "existing"
    assert model.data(idx, TodoListModel.NotesRole) == "note"
    assert isinstance(model.data(idx, TodoListModel.IdRole), int)
    assert {bytes(v) for v in model.roleNames().values()} == {
        b"todoId", b"title", b"notes", b"done", b"dueDate", b"dueTime", b"urgent", b"location",
        b"images", b"notesRich", b"repeat", b"createdDate", b"carried", b"doneAt", b"reopenedAt",
        b"createdAt", b"repeatUnit", b"repeatEvery", b"repeatAt", b"diary", b"address",
        b"sortIndex", b"startTime", b"endTime", b"modifiedAt", b"expanded",
    }


def test_add_inserts_row(model):
    inserted = []
    model.rowsInserted.connect(lambda _p, first, last: inserted.append((first, last)))
    assert model.add("new", "").title == "new"
    assert inserted == [(1, 1)]
    assert titles(model) == ["existing", "new"]


def test_add_empty_title_rejected(model):
    assert model.add("  ", "") is None
    assert model.rowCount() == 1


def test_save_and_get_round_trip(model):
    data = {"title": " Doctor ", "notes": "n", "dueDate": "2026-12-03", "dueTime": "08:30",
            "urgent": True, "location": " Clinic "}
    new_id = model.save(-1, data)
    assert new_id > 0
    assert model.get(new_id) == {
        "title": "Doctor", "notes": "n", "notesFormat": "",
        "dueDate": "2026-12-03", "dueTime": "08:30", "urgent": True,
        "repeat": False, "repeatUnit": "day", "repeatEvery": 1, "repeatAt": "",
        "locked": False, "lastAlarm": "08:30", "location": "Clinic", "images": [],
        "diary": False, "address": False, "startTime": "", "endTime": "",
    }
    row = ids(model).index(new_id)
    assert model.data(model.index(row), TodoListModel.DueTimeRole) == "08:30"

    cleared = {"title": "Doctor", "notes": "", "dueDate": "", "dueTime": "", "urgent": False,
               "repeat": True, "repeatUnit": "day", "repeatEvery": 2, "location": "",
               "images": [], "diary": False, "address": False, "startTime": "",
               "endTime": ""}
    assert model.save(new_id, cleared) == new_id
    # The last alarm time is remembered after the alarm is turned off.
    assert model.get(new_id) == {
        "title": "Doctor", "notes": "", "notesFormat": "",
        "dueDate": "", "dueTime": "", "urgent": False, "repeat": True,
        "repeatUnit": "day", "repeatEvery": 2, "repeatAt": "",
        "locked": False, "lastAlarm": "08:30", "location": "", "images": [],
        "diary": False, "address": False, "startTime": "", "endTime": "",
    }


def test_save_rejects_invalid_data(model):
    assert model.save(-1, {"title": "", "dueDate": ""}) == -1
    assert model.save(-1, {"title": "x", "dueDate": "", "dueTime": "09:00"}) == -1
    assert model.save(9999, {"title": "x"}) == -1
    assert model.get(9999) == {}
    assert model.rowCount() == 1


def test_set_reminder_changes_only_reminder_fields(model):
    todo_id = model.save(-1, {"title": "Call", "notes": "n", "dueDate": "", "dueTime": "",
                              "urgent": False, "location": "Office"})
    changed = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append(tl.row()))
    assert model.setReminder(todo_id, "2026-12-24", "18:30", True) is True
    assert changed == [ids(model).index(todo_id)]
    assert model.get(todo_id) == {
        "title": "Call", "notes": "n", "notesFormat": "",
        "dueDate": "2026-12-24", "dueTime": "18:30", "urgent": True,
        "repeat": False, "repeatUnit": "day", "repeatEvery": 1, "repeatAt": "",
        "locked": False, "lastAlarm": "18:30", "location": "Office", "images": [],
        "diary": False, "address": False, "startTime": "", "endTime": "",
    }
    assert model.setReminder(todo_id, "", "", False) is True
    assert model.get(todo_id)["dueDate"] == "" and model.get(todo_id)["urgent"] is False
    assert model.get(todo_id)["lastAlarm"] == "18:30"
    assert model.setReminder(todo_id, "", "18:30", False) is False  # time needs a date
    assert model.setReminder(9999, "2026-12-24", "", False) is False


def test_update_emits_data_changed(model):
    todo_id = model.data(model.index(0), TodoListModel.IdRole)
    changed = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append((tl.row(), br.row())))
    assert model.update(todo_id, "renamed", "n2") is True
    assert changed == [(0, 0)]
    assert model.data(model.index(0), TodoListModel.NotesRole) == "n2"
    assert titles(model) == ["renamed"]


def test_update_invalid(model):
    todo_id = model.data(model.index(0), TodoListModel.IdRole)
    assert model.update(9999, "x", "") is False
    assert model.update(todo_id, "", "") is False
    assert titles(model) == ["existing"]


def test_remove(model):
    model.add("second", "")
    first_id = model.data(model.index(0), TodoListModel.IdRole)
    removed = []
    model.rowsRemoved.connect(lambda _p, first, last: removed.append((first, last)))
    assert model.remove(first_id) is True
    assert removed == [(0, 0)]
    assert titles(model) == ["second"]
    assert model.remove(first_id) is False


def test_invalid_index_returns_none(model):
    assert model.data(QModelIndex(), TodoListModel.TitleRole) is None
    assert model.data(model.index(5), TodoListModel.TitleRole) is None


def test_set_done_updates_role(model):
    todo_id = ids(model)[0]
    changed = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append(tl.row()))
    assert model.setDone(todo_id, True) is True
    assert model.data(model.index(0), TodoListModel.DoneRole) is True
    assert changed == [0]
    assert model.setDone(todo_id, True) is True  # no change, no extra signal
    assert changed == [0]
    assert model.setDone(todo_id, False) is True
    assert changed == [0, 0]
    assert model.setDone(9999, True) is False


def test_filter_hides_completed_until_shown(model):
    model.add("b", "")
    first, second = ids(model)
    proxy = TodoFilterModel(model)
    model.setDone(first, True)
    assert ids(proxy) == [second]

    proxy.showCompleted = True
    assert ids(proxy) == [first, second]
    model.setDone(first, False)
    proxy.showCompleted = False
    assert ids(proxy) == [first, second]
    assert proxy.roleNames() == model.roleNames()


def test_remove_moves_to_trash_and_restore(model):
    trash = TrashModel(model, model._repo)
    todo_id = model.save(-1, {"title": "dated", "dueDate": "2026-11-20", "dueTime": "08:00"})
    other = ids(model)[0]
    assert model.remove(todo_id) is True
    assert ids(model) == [other] and trash.count == 1
    assert trash.data(trash.index(0), TrashModel.TitleRole) == "dated"

    assert model.restore(todo_id, False) is True
    assert ids(model) == [other, todo_id] and trash.count == 0
    assert model.get(todo_id)["dueDate"] == "2026-11-20"
    assert model.restore(todo_id, False) is False  # not in the trash

    model.remove(todo_id)
    assert model.restore(todo_id, True) is True
    assert model.get(todo_id)["dueDate"] == date.today().isoformat()
    assert model.get(todo_id)["dueTime"] == "08:00"


def test_empty_trash(model):
    trash = TrashModel(model, model._repo)
    a = model.save(-1, {"title": "a"})
    model.remove(a)
    model.remove(ids(model)[0])
    assert model.emptyTrash() == 2
    assert trash.count == 0 and model.rowCount() == 0
    assert model.emptyTrash() == 0


def test_set_repeat_keeps_other_fields(model):
    todo_id = model.save(-1, {"title": "t", "dueDate": "2026-12-24", "dueTime": "18:30",
                              "location": "Office"})
    assert model.setRepeat(todo_id, True) is True
    got = model.get(todo_id)
    assert (got["repeat"], got["dueTime"], got["location"]) == (True, "18:30", "Office")
    assert model.setReminder(todo_id, "2026-12-25", "", False) is True
    assert (model.get(todo_id)["repeat"], model.get(todo_id)["dueTime"]) == (True, "")


def test_roll_repeats_completed_day(model):
    todo_id = model.save(-1, {"title": "run", "dueDate": "2026-12-02", "dueTime": "07:00",
                              "repeat": True})
    model.setDone(todo_id, True)
    assert model.roll_repeats(TODAY) == 1
    moved, copy = sorted(by_title(model, "run"), key=lambda t: t.id)
    assert (moved.due_date, moved.due_time, moved.done, moved.repeat) == (
        "2026-12-03", "07:00", False, True)
    assert (copy.due_date, copy.done, copy.repeat, copy.carried) == ("2026-12-02", True, False, False)
    assert model.roll_repeats(TODAY) == 0


def test_uncompleted_repeating_days_are_carried_over(model):
    todo_id = model.save(-1, {"title": "read", "dueDate": "2026-11-30", "repeat": True})
    assert model.roll_repeats(TODAY) == 0
    assert model._repo.get(todo_id).due_date == "2026-11-30"  # roll_repeats leaves it to carry_over
    assert model.carry_over(TODAY) == 1
    original = model._repo.get(todo_id)
    copy = next(t for t in by_title(model, "read") if t.id != todo_id)
    assert (original.due_date, original.carried, original.done, original.repeat) == (
        "2026-11-30", True, False, False)
    assert (copy.due_date, copy.done, copy.repeat, copy.repeat_unit) == (
        "2026-12-03", False, True, "day")
    assert period_anchor(copy) == "2026-11-30"  # the copy carries the period's day
    assert model.roll_repeats(TODAY) == 0 and model.carry_over(TODAY) == 0  # nothing twice


def test_repeating_todo_day_by_day_and_period_days(model):
    todo_id = model.save(-1, {"title": "E0", "dueDate": "2026-12-01", "repeat": True,
                              "repeatUnit": "day", "repeatEvery": 3})
    for day in (date(2026, 12, 2), date(2026, 12, 3)):
        model.roll_repeats(day)
        model.carry_over(day)
    live = [t for t in model.todos() if not t.carried and t.title == "E0"]
    assert len(live) == 1
    assert (live[0].due_date, live[0].repeat, period_anchor(live[0])) == (
        "2026-12-03", True, "2026-12-01")
    # The period day keeps the carried copy: Dec 4 is the next period day after Dec 1.
    model.setDone(live[0].id, True)
    assert model.roll_repeats(date(2026, 12, 4)) == 1
    assert model._repo.get(live[0].id).due_date == "2026-12-04"
    assert model._repo.get(live[0].id).done is False
    assert period_anchor(model._repo.get(live[0].id)) == "2026-12-01"
    assert len([t for t in by_title(model, "E0") if t.done]) == 1


def test_yearly_repeat_on_february_29(model):
    todo_id = model.save(-1, {"title": "leap", "dueDate": "2024-02-29", "repeat": True,
                              "repeatUnit": "year", "repeatEvery": 1})
    model.setDone(todo_id, True)
    assert model.roll_repeats(date(2025, 2, 28)) == 1
    moved = model._repo.get(todo_id)
    assert (moved.due_date, moved.done, period_anchor(moved)) == ("2025-02-28", False, "2024-02-29")


def test_roll_repeats_without_date(model):
    todo_id = model.save(-1, {"title": "water", "repeat": True})
    model.setDone(todo_id, True)
    assert model.roll_repeats(date.today()) == 0  # completed today: waits for tomorrow
    assert model.roll_repeats(date.today() + timedelta(days=1)) == 1
    current, copy = sorted(by_title(model, "water"), key=lambda t: t.id)
    assert (current.done, current.due_date) == (False, None)
    assert (copy.done, copy.due_date) == (True, date.today().isoformat())


def test_period_anchor_is_kept_and_reset(model):
    todo_id = model.save(-1, {"title": "e", "dueDate": "2026-12-01", "repeat": True,
                              "repeatUnit": "day", "repeatEvery": 3})
    assert period_anchor(model._repo.get(todo_id)) == "2026-12-01"
    model.carry_over(TODAY)
    copy = next(t for t in by_title(model, "e") if t.id != todo_id)
    assert period_anchor(copy) == "2026-12-01"
    data = model.get(copy.id)
    data["title"] = "edited"  # only another field: the period keeps its first day
    assert model.save(copy.id, data) == copy.id
    assert period_anchor(model._repo.get(copy.id)) == "2026-12-01"
    data = model.get(copy.id)
    data["repeatEvery"] = 2  # a new rule restarts the period on the todo's day
    assert model.save(copy.id, data) == copy.id
    assert period_anchor(model._repo.get(copy.id)) == "2026-12-03"
    data = model.get(copy.id)
    data["dueDate"] = "2026-12-05"
    assert model.save(copy.id, data) == copy.id
    assert period_anchor(model._repo.get(copy.id)) == "2026-12-05"


def test_filter_by_day_hides_carried_in_list(model):
    model.save(-1, {"title": "read", "dueDate": "2026-12-02", "repeat": True})
    model.roll_repeats(TODAY)
    model.carry_over(TODAY)
    everything = TodoFilterModel(model)
    day = TodoFilterModel(model)
    day.showCompleted = True
    day.date = "2026-12-02"
    assert shown(everything) == ["existing", "read"]  # not the carried-over day
    assert shown(day) == ["read"]
    assert day.data(day.index(0, 0), TodoListModel.CarriedRole) is True


def test_rows_are_in_the_manual_order(model):
    low = model.save(-1, {"title": "low"})
    urgent = model.save(-1, {"title": "urgent"})
    existing = ids(model)[0]
    proxy = TodoFilterModel(model)
    # New todos go to the end.
    assert ids(proxy) == [existing, low, urgent]
    assert model.move_row(proxy.mapToSource(proxy.index(2, 0)).row(),
                          proxy.mapToSource(proxy.index(0, 0)).row()) is True
    assert ids(proxy) == [urgent, existing, low]


def test_drag_and_drop_order_is_saved(model):
    first = ids(model)[0]
    a = model.save(-1, {"title": "a"})
    b = model.save(-1, {"title": "b"})
    proxy = TodoFilterModel(model)
    assert ids(proxy) == [first, a, b]

    # Dragging "b" onto the first row (as the delegate does: by id, to a row of the view).
    assert proxy.moveTodoToRow(b, 0) is True
    assert ids(proxy) == [b, first, a]
    # The order is stored, so a new model reads the same one.
    again = TodoListModel(model._repo)
    assert ids(again) == [b, first, a]
    assert [t.sort_index for t in again.todos()] == [1, 2, 3]

    assert proxy.moveTodoToRow(b, 2) is True
    assert ids(proxy) == [first, a, b]
    assert proxy.moveTodoToRow(9999, 0) is False
    assert proxy.moveTodoToRow(b, 9) is False


def test_drag_in_a_filtered_view_moves_the_dragged_todo(model):
    first = ids(model)[0]
    a, b, c = (model.save(-1, {"title": t}) for t in "abc")
    model.setDone(a, True)  # hidden from the view, so its rows differ from the model's
    proxy = TodoFilterModel(model)
    assert ids(proxy) == [first, b, c]
    moved, layouts = [], []
    proxy.rowsMoved.connect(lambda _p, start, end, _d, dest: moved.append((start, end, dest)))
    proxy.layoutChanged.connect(lambda *args: layouts.append(args))

    assert proxy.moveTodoToRow(c, 0) is True
    assert ids(proxy) == [c, first, b]
    assert ids(model) == [c, first, a, b]
    # A row move, so QML views keep their rows (and the one being dragged), not a layout change.
    assert moved == [(2, 2, 0)] and layouts == []

    assert proxy.moveTodoToRow(c, 2) is True
    assert ids(proxy) == [first, b, c]
    assert moved[-1] == (0, 0, 3)
    # Moving the hidden todo changes nothing in the view, which still maps to the right rows.
    assert model.move_row(ids(model).index(a), 0) is True
    assert len(moved) == 2 and ids(proxy) == [first, b, c]
    model.setDone(a, False)
    assert ids(proxy) == [a, first, b, c]


def test_due_days_marks_days(model):
    a = model.save(-1, {"title": "a", "dueDate": "2026-12-03"})
    model.save(-1, {"title": "b", "dueDate": "2026-12-03"})
    c = model.save(-1, {"title": "c", "dueDate": "2026-12-04"})
    model.setDone(a, True)
    model.setDone(c, True)
    assert model.dueDays == {"2026-12-03": False, "2026-12-04": True}


def test_start_and_end_times(model):
    day = date.today().isoformat()
    timed = model.save(-1, {"title": "meeting", "dueDate": day, "startTime": "09:00",
                            "endTime": "10:30"})
    untimed = model.save(-1, {"title": "call", "dueDate": day})
    assert (model.get(timed)["startTime"], model.get(timed)["endTime"]) == ("09:00", "10:30")
    assert (model.get(untimed)["startTime"], model.get(untimed)["endTime"]) == ("", "")
    role = lambda todo_id, r: model.data(model.index(ids(model).index(todo_id)), r)
    assert (role(timed, TodoListModel.StartTimeRole), role(timed, TodoListModel.EndTimeRole)) == ("09:00", "10:30")
    # Without a chosen time it starts and ends when it was created.
    created = model._repo.get(untimed).created_at[11:16]
    assert role(untimed, TodoListModel.StartTimeRole) == role(untimed, TodoListModel.EndTimeRole) == created
    # An end before the start is refused; other changes keep the times.
    assert model.save(timed, {"title": "meeting", "dueDate": day, "startTime": "11:00",
                              "endTime": "10:00"}) == -1
    assert model.setRepeat(timed, True) is True
    assert model.get(timed)["startTime"] == "09:00"
    copy = model.copyTo(timed, "2099-01-01")
    assert (model.get(copy)["startTime"], model.get(copy)["endTime"]) == ("09:00", "10:30")


def test_start_time_rule():
    assert start_time(Todo(1, "t", "", "2026-12-01T08:15:00")) == "08:15"
    future = Todo(1, "t", "", "2026-12-01T08:15:00", due_date="2026-12-05")
    assert start_time(future) == DAY_START
    chosen = Todo(1, "t", "", "2026-12-01T08:15:00", due_date="2026-12-05", start_time="12:00")
    assert start_time(chosen) == "12:00"


def test_completion_reopening_and_creation_times(model):
    todo_id = model.save(-1, {"title": "t"})
    index = model.index(1)
    get = lambda role: model.data(index, role)
    assert get(TodoListModel.CreatedAtRole) == model._repo.get(todo_id).created_at[:16].replace("T", " ")
    assert (get(TodoListModel.DoneAtRole), get(TodoListModel.ReopenedAtRole)) == ("", "")

    model.setDone(todo_id, True)
    done_at = get(TodoListModel.DoneAtRole)
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", done_at)
    model.save(todo_id, {"title": "edited"})
    assert get(TodoListModel.DoneAtRole) == done_at

    model.setDone(todo_id, False)
    reopened = get(TodoListModel.ReopenedAtRole)
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", reopened) and get(TodoListModel.DoneAtRole) == ""
    model.setDone(todo_id, False)  # already open: keeps the time
    assert get(TodoListModel.ReopenedAtRole) == reopened
    model.setDone(todo_id, True)
    assert get(TodoListModel.ReopenedAtRole) == ""  # completed: only the completion time counts


def test_legacy_completed_todo_shows_its_day(model):
    todo_id = ids(model)[0]
    model._repo._conn.execute("UPDATE todos SET done = 1, done_date = '2026-01-02' WHERE id = ?", (todo_id,))
    m = TodoListModel(model._repo)
    assert m.data(m.index(0), TodoListModel.DoneAtRole) == "2026-01-02"


def test_roll_repeats_keeps_completion_time_and_clears_reopening(model):
    done_id = model.save(-1, {"title": "run", "dueDate": "2026-12-02", "repeat": True})
    model._repo.set_done(done_id, True, date(2026, 12, 2), "2026-12-02 07:15")
    reopened_id = model.save(-1, {"title": "read", "dueDate": "2026-12-02", "repeat": True})
    model.setDone(reopened_id, True)
    model.setDone(reopened_id, False)
    m = TodoListModel(model._repo)
    m.roll_repeats(TODAY)
    copy = next(t for t in by_title(m, "run") if t.id != done_id)
    assert (copy.done, copy.done_at) == (True, "2026-12-02 07:15")
    assert m._repo.get(done_id).done_at is None
    assert m._repo.get(reopened_id).reopened_at is None


def test_diary_is_a_todo_that_cannot_be_completed(model):
    model.save(-1, {"title": "journal", "dueDate": "2026-12-04", "diary": True})
    todo_id = ids(model)[1]
    assert model.data(model.index(1), TodoListModel.DiaryRole) is True
    assert model.get(todo_id)["diary"] is True
    assert model.setDone(todo_id, True) is False
    assert model.data(model.index(1), TodoListModel.DoneRole) is False
    # Changes that do not touch the flag keep it (they go through update()).
    assert model.setReminder(todo_id, "2026-12-04", "08:00", False) is True
    assert model.setRepeat(todo_id, True) is True
    got = model.get(todo_id)
    assert got["diary"] is True
    # ... but a diary has no alarm or repeat rule.
    assert (got["dueTime"], got["repeat"]) == ("", False)


def test_saving_a_diary_drops_alarm_and_repeat(model):
    todo_id = model.save(-1, {"title": "day", "dueDate": "2026-12-04", "dueTime": "08:30",
                              "repeat": True, "repeatUnit": "day", "repeatEvery": 2,
                              "diary": True})
    got = model.get(todo_id)
    assert (got["dueDate"], got["dueTime"]) == ("2026-12-04", "")
    assert (got["repeat"], got["repeatEvery"]) == (False, 1)


def test_saving_a_todo_as_diary_clears_its_completion(model):
    todo_id = model.save(-1, {"title": "x", "dueDate": "2099-01-01"})
    assert model.setDone(todo_id, True) is True
    data = model.get(todo_id)
    data["diary"] = True
    assert model.save(todo_id, data) == todo_id
    row = ids(model).index(todo_id)
    assert model.get(todo_id)["diary"] is True
    assert model.data(model.index(row), TodoListModel.DoneRole) is False


def test_diary_view_orders_by_day_and_time(model):
    old = model.save(-1, {"title": "old", "dueDate": "2026-12-01", "diary": True})
    journal = model.save(-1, {"title": "journal", "dueDate": "2026-12-10", "diary": True})
    later = model.save(-1, {"title": "later", "dueDate": "2026-12-10", "diary": True})
    model.save(-1, {"title": "task"})
    model._repo.set_created(old, "2026-12-01T07:30:00")
    model._repo.set_created(journal, "2026-12-10T08:15:00")
    model._repo.set_created(later, "2026-12-10T09:45:00")
    m = TodoListModel(model._repo)
    proxy = TodoFilterModel(m)
    proxy.diaryView = True
    assert shown(proxy) == ["later", "journal", "old"]
    # Entries written on another day than their diary day show 00:00, so that day's newest
    # written entry is not ordered by when it was written.
    model._repo.set_created(later, "2026-12-11T09:45:00")  # moved to a later day, shows 00:00
    model._repo.set_created(journal, "2026-12-10T23:00:00")
    m.reload()
    assert shown(proxy) == ["journal", "later", "old"]
    # Changing the diary day moves the row to its new place.
    data = m.get(old)
    data["dueDate"] = "2026-12-20"
    assert m.save(old, data) == old
    assert shown(proxy) == ["old", "journal", "later"]
    # Diary entries are not tasks: they do not make the day's dot red.
    assert "2026-12-10" not in m.dueDays


def test_hide_diary_and_address_views(model):
    model.save(-1, {"title": "journal", "dueDate": "2026-12-03", "diary": True})
    model.save(-1, {"title": "office", "dueDate": "2026-12-03", "address": True})
    model.save(-1, {"title": "task", "dueDate": "2026-12-03"})
    view = TodoFilterModel(model)
    view.date = "2026-12-03"
    view.hideDiary = True
    assert shown(view) == ["task"]
    view.hideDiary = False
    assert shown(view) == ["journal", "task"]
    addresses = TodoFilterModel(model)
    addresses.addressView = True
    assert shown(addresses) == ["office"]


def test_day_counts_for_the_progress_bar(model):
    model.roll_repeats(TODAY)  # today is 2026-12-03 for the model
    first = model.save(-1, {"title": "a", "dueDate": "2026-12-03"})
    model.save(-1, {"title": "b", "dueDate": "2026-12-03"})
    model.save(-1, {"title": "later", "dueDate": "2026-12-04"})
    model.save(-1, {"title": "journal", "dueDate": "2026-12-03", "diary": True})
    model.save(-1, {"title": "office", "dueDate": "2026-12-03", "address": True})
    # A diary or address entry is not a task, and an undated todo is on no day.
    assert model.dayCounts("2026-12-03") == {"total": 2, "done": 0}
    model.setDone(first, True)
    assert model.dayCounts("2026-12-03") == {"total": 2, "done": 1}
    assert model.dayCounts("2026-12-04") == {"total": 1, "done": 0}
    assert model.dayCounts("2026-01-01") == {"total": 0, "done": 0}

    # A change bumps revision, so QML counts again.
    revision = model.revision
    model.save(-1, {"title": "c", "dueDate": "2026-12-03"})
    assert model.revision > revision
    assert model.dayCounts("2026-12-03") == {"total": 3, "done": 1}


def test_address_entries_only_show_in_the_address_view(model):
    model.roll_repeats(TODAY)
    model.save(-1, {"title": "office", "dueDate": "2026-12-03", "location": "Main Street 1",
                    "address": True})
    model.save(-1, {"title": "old office", "dueDate": "2026-11-01", "address": True})
    model.save(-1, {"title": "task", "dueDate": "2026-12-03"})

    listing = TodoFilterModel(model)
    day = TodoFilterModel(model)
    day.showCompleted = True
    day.date = "2026-12-03"
    assert shown(listing) == ["existing", "task"]
    assert shown(day) == ["task"]

    addresses = TodoFilterModel(model)
    addresses.addressView = True
    assert shown(addresses) == ["office", "old office"]
    addresses.addressView = False
    assert shown(addresses) == ["existing", "task"]


def test_an_address_entry_is_a_record_that_cannot_be_completed(model):
    todo_id = model.save(-1, {"title": "Office", "dueDate": "2026-12-04", "dueTime": "08:30",
                              "repeat": True, "location": "Main Street 1", "address": True})
    got = model.get(todo_id)
    assert (got["address"], got["diary"], got["location"]) == (True, False, "Main Street 1")
    # No alarm or repeat rule; the date stays.
    assert (got["dueDate"], got["dueTime"], got["repeat"]) == ("2026-12-04", "", False)
    assert model.data(model.index(1), TodoListModel.AddressRole) is True
    assert model.setDone(todo_id, True) is False
    # Changes that do not touch the flag keep it (they go through update()).
    assert model.setRepeat(todo_id, True) is True
    assert model.get(todo_id)["address"] is True
    # An address entry keeps its type: saving without the flag does not turn it back into a task.
    data = model.get(todo_id)
    data.pop("address")
    assert model.save(todo_id, data) == todo_id
    assert model.get(todo_id)["address"] is True
    # Address entries are not tasks: they do not even mark their day in the calendar.
    assert model.dueDays == {}


def test_expanded_role_follows_notes_and_remembers_a_choice(model):
    with_notes = model.save(-1, {"title": "n", "notes": "note"})
    without = model.save(-1, {"title": "p"})
    row = lambda todo_id: model.index(ids(model).index(todo_id))
    assert model.data(row(with_notes), TodoListModel.ExpandedRole) is True
    assert model.data(row(without), TodoListModel.ExpandedRole) is False
    assert model.setExpanded(without, True) is True
    assert model.data(row(without), TodoListModel.ExpandedRole) is True
    assert model.setExpanded(with_notes, False) is True
    assert model.data(row(with_notes), TodoListModel.ExpandedRole) is False
    assert model._repo.get(with_notes).expanded is False


def test_expanded_can_change_on_a_locked_record_without_touching_modified_at(model):
    todo_id = model.save(-1, {"title": "old", "dueDate": "2020-01-01", "notes": "note"})
    model.setDone(todo_id, True)
    assert model._locked(model._repo.get(todo_id))
    assert model._repo.get(todo_id).modified_at is None
    assert model.setExpanded(todo_id, False) is True
    assert model._repo.get(todo_id).expanded is False
    assert model._repo.get(todo_id).modified_at is None


def test_save_and_copy_keep_or_reset_expanded(model):
    todo_id = model.save(-1, {"title": "t", "notes": "n"})
    assert model.setExpanded(todo_id, False) is True
    data = model.get(todo_id)
    data["title"] = "changed"
    assert model.save(todo_id, data) == todo_id
    assert model._repo.get(todo_id).expanded is False
    copy = model.copyTo(todo_id, "2099-01-01")
    assert model._repo.get(copy).expanded is None


def test_save_records_modified_time_only_when_changed(model):
    todo_id = model.save(-1, {"title": "t", "notes": "n"})
    assert model._repo.get(todo_id).modified_at is None
    assert model.save(todo_id, model.get(todo_id)) == todo_id  # nothing changed
    assert model._repo.get(todo_id).modified_at is None
    data = model.get(todo_id)
    data["title"] = "changed"
    assert model.save(todo_id, data) == todo_id
    assert model._repo.get(todo_id).modified_at is not None


def test_modified_at_role_falls_back_to_creation_time(model):
    todo_id = model.save(-1, {"title": "t"})
    row = model.index(ids(model).index(todo_id))
    created = model._repo.get(todo_id).created_at[:16].replace("T", " ")
    assert model.data(row, TodoListModel.ModifiedAtRole) == created
    model._repo.set_modified(todo_id, "2030-01-02 03:04")
    m = TodoListModel(model._repo)
    assert m.data(m.index(1), TodoListModel.ModifiedAtRole) == "2030-01-02 03:04"


def test_save_copy_and_carry_keep_notes_format(model):
    notes = "a" + LINK_ICON + "b"
    todo_id = model.save(-1, {"title": "n", "notes": notes, "notesFormat": '[[1,2,"x"]]',
                              "dueDate": "2026-12-01"})
    got = model.get(todo_id)
    assert (got["notes"], got["notesFormat"]) == (notes, '[[1,2,"x"]]')
    # A save without notesFormat keeps the stored format.
    data = model.get(todo_id)
    data.pop("notesFormat")
    data["title"] = "edited"
    assert model.save(todo_id, data) == todo_id
    assert model.get(todo_id)["notesFormat"] == '[[1,2,"x"]]'
    copy = model.copyTo(todo_id, "2099-01-01")
    assert model.get(copy)["notesFormat"] == '[[1,2,"x"]]'
    assert model.carry_over(TODAY) == 1
    carried_copy = next(t for t in by_title(model, "edited") if t.id not in (todo_id, copy))
    assert carried_copy.notes_format == '[[1,2,"x"]]'


def test_carry_over_copies_fields_and_marks_original(model):
    todo_id = model.save(-1, {"title": "old", "notes": "note", "dueDate": "2026-12-01",
                              "dueTime": "10:00", "location": "Home", "startTime": "08:00",
                              "endTime": "09:00"})
    assert model.carry_over(TODAY) == 1
    original = model._repo.get(todo_id)
    copy = next(t for t in by_title(model, "old") if t.id != todo_id)
    assert (original.carried, original.due_date, original.start_time, original.end_time) == (
        True, "2026-12-01", "08:00", "09:00")
    assert (copy.due_date, copy.due_time, copy.location, copy.notes) == (
        "2026-12-03", "10:00", "Home", "note")
    assert copy.created_at == "2026-12-03T09:00:00"
    assert (copy.modified_at, copy.start_time, copy.end_time) == (None, None, None)
    assert start_time(copy) == DAY_START
    assert model.carry_over(TODAY) == 0
    # A carried-over record is locked: it cannot be completed or saved.
    assert model.setDone(todo_id, True) is False
    assert model.save(todo_id, {"title": "changed"}) == -1


def test_carry_over_skips_completed_diary_address_future_and_short_repeats(model):
    done = model.save(-1, {"title": "done", "dueDate": "2026-12-01"})
    model.setDone(done, True)
    model.save(-1, {"title": "diary", "dueDate": "2026-12-01", "diary": True})
    model.save(-1, {"title": "address", "dueDate": "2026-12-01", "address": True})
    model.save(-1, {"title": "future", "dueDate": "2026-12-04"})
    model._repo.add("short", due_date="2026-12-01", due_time="10:00", repeat=True,
                    repeat_unit="hour", repeat_every=1)
    model.reload()
    assert model.carry_over(TODAY) == 0


def test_restore_carried_record_keeps_original_or_moves_to_today(model):
    todo_id = model.save(-1, {"title": "old", "dueDate": "2026-12-01"})
    model._repo.set_created(todo_id, "2020-01-01T08:00:00")
    model.reload()
    model.carry_over(TODAY)
    model.remove(todo_id)
    assert model.restore(todo_id, False) is True
    restored = model._repo.get(todo_id)
    assert (restored.carried, restored.due_date, restored.modified_at) == (
        True, "2026-12-01", None)
    before = restored.created_at
    model.remove(todo_id)
    assert model.restore(todo_id, True) is True
    restored = model._repo.get(todo_id)
    assert (restored.due_date, restored.carried) == (date.today().isoformat(), False)
    assert restored.created_at[:10] == date.today().isoformat()
    assert restored.modified_at is None
    assert restored.created_at != before
