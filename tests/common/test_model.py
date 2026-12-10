import re

import pytest
from PySide6.QtCore import QModelIndex

from datetime import date, timedelta

from ctod.common.model import TodoFilterModel, TodoListModel, TrashModel, delay_days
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


def test_loads_existing_rows_and_roles(model):
    assert model.rowCount() == 1
    idx = model.index(0)
    assert model.data(idx, TodoListModel.TitleRole) == "existing"
    assert model.data(idx, TodoListModel.NotesRole) == "note"
    assert isinstance(model.data(idx, TodoListModel.IdRole), int)
    assert {bytes(v) for v in model.roleNames().values()} == {
        b"todoId", b"title", b"notes", b"done", b"dueDate", b"dueTime", b"urgent", b"location",
        b"notesHtml", b"images", b"notesRich", b"repeat", b"priority", b"createdDate",
        b"missedDays", b"carried", b"delayDays", b"doneAt", b"reopenedAt", b"createdAt",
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
    assert model.get(new_id) == {"title": "Doctor", "notes": "n", "dueDate": "2026-12-03",
                                 "dueTime": "08:30", "urgent": True, "repeat": False, "priority": 1,
                                 "lastAlarm": "08:30", "location": "Clinic", "images": []}
    row = ids(model).index(new_id)
    assert model.data(model.index(row), TodoListModel.DueTimeRole) == "08:30"

    cleared = {"title": "Doctor", "notes": "", "dueDate": "", "dueTime": "", "urgent": False,
               "repeat": True, "priority": 0, "location": "", "images": []}
    assert model.save(new_id, cleared) == new_id
    # The last alarm time is remembered after the alarm is turned off.
    assert model.get(new_id) == dict(cleared, lastAlarm="08:30")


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
    assert model.get(todo_id) == {"title": "Call", "notes": "n", "dueDate": "2026-12-24",
                                  "dueTime": "18:30", "urgent": True, "repeat": False,
                                  "priority": 1, "lastAlarm": "18:30", "location": "Office",
                                  "images": []}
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


def ids(m):
    return [m.data(m.index(r, 0), TodoListModel.IdRole) for r in range(m.rowCount())]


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

TODAY = date(2026, 12, 3)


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


def test_set_repeat_and_priority_keep_other_fields(model):
    todo_id = model.save(-1, {"title": "t", "dueDate": "2026-12-24", "dueTime": "18:30",
                              "location": "Office", "priority": 2})
    assert model.setRepeat(todo_id, True) is True
    assert model.setPriority(todo_id, 0) is True
    got = model.get(todo_id)
    assert (got["repeat"], got["priority"], got["dueTime"], got["location"]) == (True, 0, "18:30", "Office")
    assert model.setReminder(todo_id, "2026-12-25", "", False) is True
    assert (model.get(todo_id)["priority"], model.get(todo_id)["repeat"]) == (0, True)
    assert model.setPriority(todo_id, 5) is False
    assert model.setPriority(9999, 1) is False


def by_title(m, title):
    return [t for t in m._repo.list() if t.title == title]


def test_roll_repeats_completed_day(model):
    todo_id = model.save(-1, {"title": "run", "dueDate": "2026-12-02", "dueTime": "07:00",
                              "repeat": True, "priority": 2})
    model.setDone(todo_id, True)
    assert model.roll_repeats(TODAY) == 1
    moved, copy = sorted(by_title(model, "run"), key=lambda t: t.id)
    assert (moved.due_date, moved.due_time, moved.done, moved.repeat, moved.priority, moved.missed_days) == (
        "2026-12-03", "07:00", False, True, 2, 0)
    assert (copy.due_date, copy.done, copy.repeat, copy.carried) == ("2026-12-02", True, False, False)
    assert model.roll_repeats(TODAY) == 0


def test_roll_repeats_missed_days_are_carried(model):
    todo_id = model.save(-1, {"title": "read", "dueDate": "2026-11-30", "repeat": True})
    assert model.roll_repeats(TODAY) == 1
    moved, carried = sorted(by_title(model, "read"), key=lambda t: t.id)
    assert (moved.due_date, moved.missed_days, moved.done) == ("2026-12-03", 3, False)
    assert (carried.due_date, carried.carried, carried.done, carried.repeat) == ("2026-11-30", True, False, False)
    model.roll_repeats(TODAY + timedelta(days=1))
    assert model._repo.get(todo_id).missed_days == 4


def test_roll_repeats_without_date(model):
    todo_id = model.save(-1, {"title": "water", "repeat": True})
    model.setDone(todo_id, True)
    assert model.roll_repeats(date.today()) == 0  # completed today: waits for tomorrow
    assert model.roll_repeats(date.today() + timedelta(days=1)) == 1
    current, copy = sorted(by_title(model, "water"), key=lambda t: t.id)
    assert (current.done, current.due_date) == (False, None)
    assert (copy.done, copy.due_date) == (True, date.today().isoformat())


def test_filter_by_day_hides_carried_in_list(model):
    model.save(-1, {"title": "read", "dueDate": "2026-12-02", "repeat": True})
    model.roll_repeats(TODAY)
    everything = TodoFilterModel(model)
    day = TodoFilterModel(model)
    day.showCompleted = True
    day.date = "2026-12-02"
    titles_of = lambda f: [f.data(f.index(r, 0), TodoListModel.TitleRole) for r in range(f.rowCount())]
    assert titles_of(everything) == ["existing", "read"]  # not the carried-over day
    assert titles_of(day) == ["read"]
    assert day.data(day.index(0, 0), TodoListModel.CarriedRole) is True


def test_rows_are_in_the_manual_order(model):
    low = model.save(-1, {"title": "low", "priority": 0})
    urgent = model.save(-1, {"title": "urgent", "priority": 2})
    existing = ids(model)[0]
    proxy = TodoFilterModel(model)
    # New todos go to the end, whatever their priority.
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


@pytest.mark.parametrize("fields, expected", [
    (dict(due_date="2026-12-01"), 2),
    (dict(due_date="2026-12-03"), 0),  # created earlier, but due today: counts from its day
    (dict(due_date="2026-12-05"), 0),
    (dict(), 3),  # no date: since the creation day
    (dict(due_date="2026-12-01", done=True), 0),
    (dict(due_date="2026-12-01", carried=True), 0),
    (dict(due_date="2026-12-01", repeat=True, missed_days=4), 4),
])
def test_delay_days(fields, expected):
    todo = Todo(1, "t", "", "2026-11-30T08:00:00", **fields)
    assert delay_days(todo, TODAY) == expected


def test_new_day_updates_delay(model):
    model.save(-1, {"title": "t", "dueDate": date.today().isoformat()})
    roles = []
    model.dataChanged.connect(lambda tl, br, r: roles.extend(r))
    model.roll_repeats(date.today() + timedelta(days=2))
    assert TodoListModel.DelayDaysRole in roles
    assert model.data(model.index(1), TodoListModel.DelayDaysRole) == 2


def test_filter_by_time(model):
    model.roll_repeats(TODAY)
    earlier = model.save(-1, {"title": "earlier", "dueDate": "2026-12-01"})
    today = model.save(-1, {"title": "today", "dueDate": "2026-12-03"})
    future = model.save(-1, {"title": "future", "dueDate": "2026-12-05"})
    proxy = TodoFilterModel(model)
    expected = {"today": [today], "earlier": [earlier], "future": [future], "delayed": [earlier]}
    for value, wanted in expected.items():
        proxy.filterOnly(value)
        assert proxy.filters == [value]
        assert ids(proxy) == wanted, value
    proxy.filters = ["bogus"]
    assert proxy.filters == []
    assert ids(proxy) == [ids(model)[0], earlier, today, future]


def test_filter_by_several_conditions(model):
    model.roll_repeats(TODAY)
    earlier = model.save(-1, {"title": "earlier", "dueDate": "2026-12-01"})
    today = model.save(-1, {"title": "today", "dueDate": "2026-12-03"})
    future = model.save(-1, {"title": "future", "dueDate": "2026-12-05"})
    journal = model.save(-1, {"title": "journal", "dueDate": "2026-12-03", "diary": True})
    proxy = TodoFilterModel(model)

    # Any of them (the default); the order of the keys does not matter.
    proxy.filters = ["future", "today", "today", "bogus"]
    assert proxy.filters == ["today", "future"]
    assert ids(proxy) == [today, future, journal]
    proxy.filters = ["today", "delayed"]
    assert ids(proxy) == [earlier, today, journal]

    # All of them.
    proxy.matchAll = True
    assert ids(proxy) == []
    proxy.filters = ["today", "diary"]
    assert ids(proxy) == [journal]
    proxy.matchAll = False
    assert ids(proxy) == [today, journal]

    proxy.filterOnly("")
    assert proxy.filters == [] and proxy.rowCount() == 5


def test_filter_in_the_date_view(model):
    model.roll_repeats(TODAY)  # today is 2026-12-03 for the model
    late = model.save(-1, {"title": "late", "dueDate": "2026-12-01"})
    done = model.save(-1, {"title": "done", "dueDate": "2026-12-01"})
    journal = model.save(-1, {"title": "journal", "dueDate": "2026-12-01", "diary": True})
    model.save(-1, {"title": "other day", "dueDate": "2026-11-30"})
    model.setDone(done, True)
    day = TodoFilterModel(model)
    day.showCompleted = True
    day.date = "2026-12-01"
    assert ids(day) == [late, done, journal]

    # Conditions apply within the day; the day's diary is not "delayed", nor is a completed todo.
    day.filterOnly("uncompleted")
    assert day.filters == ["uncompleted"]
    assert ids(day) == [late, journal]
    day.filterOnly("diary")
    assert ids(day) == [journal]
    day.filterOnly("delayed")
    assert ids(day) == [late]
    day.filters = ["diary", "uncompleted"]
    day.matchAll = True
    assert ids(day) == [journal]
    # Completing a todo takes it out of the uncompleted ones.
    day.filterOnly("uncompleted")
    model.setDone(late, True)
    assert ids(day) == [journal]


def test_start_and_end_times(model):
    timed = model.save(-1, {"title": "meeting", "dueDate": "2026-12-10", "startTime": "09:00",
                            "endTime": "10:30"})
    untimed = model.save(-1, {"title": "call", "dueDate": "2026-12-10"})
    assert (model.get(timed)["startTime"], model.get(timed)["endTime"]) == ("09:00", "10:30")
    assert (model.get(untimed)["startTime"], model.get(untimed)["endTime"]) == ("", "")
    role = lambda todo_id, r: model.data(model.index(ids(model).index(todo_id)), r)
    assert (role(timed, TodoListModel.StartTimeRole), role(timed, TodoListModel.EndTimeRole)) == ("09:00", "10:30")
    # Without a chosen time it starts and ends when it was created.
    created = model._repo.get(untimed).created_at[11:16]
    assert role(untimed, TodoListModel.StartTimeRole) == role(untimed, TodoListModel.EndTimeRole) == created
    # An end before the start is refused; other changes keep the times.
    assert model.save(timed, {"title": "meeting", "dueDate": "2026-12-10", "startTime": "11:00",
                              "endTime": "10:00"}) == -1
    assert model.setPriority(timed, 2) is True
    assert model.get(timed)["startTime"] == "09:00"
    copy = model.copyTo(timed, "2099-01-01")
    assert (model.get(copy)["startTime"], model.get(copy)["endTime"]) == ("09:00", "10:30")


def test_date_view_orders_by_time(model):
    day = lambda: {"dueDate": "2026-12-10"}
    late = model.save(-1, {"title": "late", **day(), "startTime": "18:00"})
    early = model.save(-1, {"title": "early", **day(), "startTime": "08:00", "endTime": "09:00"})
    also_early = model.save(-1, {"title": "also early", **day(), "startTime": "08:00"})
    listing = TodoFilterModel(model)
    view = TodoFilterModel(model)
    view.date = "2026-12-10"
    view.byTime = True
    # Equal times keep the manual order; the list view keeps the manual order altogether.
    assert ids(view) == [early, also_early, late]
    assert ids(listing)[1:] == [late, early, also_early]

    moved, resets = [], []
    view.rowsMoved.connect(lambda _p, start, end, _d, dest: moved.append((start, dest)))
    view.modelReset.connect(lambda: resets.append(True))
    # A new time moves the row (no reset, so the view animates it); a new todo goes in its place.
    model.save(late, {"title": "late", **day(), "startTime": "07:00"})
    assert ids(view) == [late, early, also_early]
    assert moved == [(2, 0)] and resets == []
    noon = model.save(-1, {"title": "noon", **day(), "startTime": "12:00"})
    assert ids(view) == [late, early, also_early, noon]
    # Dragging in the list view only changes the order among equal times.
    assert listing.moveTodoToRow(also_early, 1) is True
    assert ids(view) == [late, also_early, early, noon]
    view.byTime = False
    assert ids(view) == [also_early, late, early, noon]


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
    assert model.setPriority(todo_id, 2) is True
    assert model.setReminder(todo_id, "2026-12-04", "08:00", False) is True
    assert model.setRepeat(todo_id, True) is True
    got = model.get(todo_id)
    assert got["diary"] is True
    # ... but a diary has no alarm, repeat rule or priority.
    assert (got["dueTime"], got["repeat"], got["priority"]) == ("", False, 1)


def test_saving_a_diary_drops_alarm_repeat_and_priority(model):
    todo_id = model.save(-1, {"title": "day", "dueDate": "2026-12-04", "dueTime": "08:30",
                              "repeat": True, "repeatUnit": "day", "repeatEvery": 2,
                              "priority": 2, "diary": True})
    got = model.get(todo_id)
    assert (got["dueDate"], got["dueTime"]) == ("2026-12-04", "")
    assert (got["repeat"], got["repeatEvery"], got["priority"]) == (False, 1, 1)


def test_saving_a_todo_as_diary_clears_its_completion(model):
    todo_id = model.save(-1, {"title": "x", "dueDate": "2099-01-01"})
    assert model.setDone(todo_id, True) is True
    data = model.get(todo_id)
    data["diary"] = True
    assert model.save(todo_id, data) == todo_id
    row = ids(model).index(todo_id)
    assert model.get(todo_id)["diary"] is True
    assert model.data(model.index(row), TodoListModel.DoneRole) is False


def test_diary_days_and_diary_filter(model):
    model.save(-1, {"title": "journal", "dueDate": "2026-12-10", "diary": True})
    model.save(-1, {"title": "task", "dueDate": "2026-12-10"})
    model.save(-1, {"title": "undated diary", "diary": True})
    assert model.diaryDays == {"2026-12-10": True}
    # Diary entries are not tasks: they do not make the day's dot red.
    assert model.dueDays == {"2026-12-10": False}

    proxy = TodoFilterModel(model)
    proxy.filterOnly("diary")
    assert [proxy.data(proxy.index(r, 0), TodoListModel.TitleRole)
            for r in range(proxy.rowCount())] == ["journal", "undated diary"]

def test_list_view_shows_only_todays_diary(model):
    model.roll_repeats(TODAY)  # today is 2026-12-03 for the model
    model.save(-1, {"title": "today diary", "dueDate": "2026-12-03", "diary": True})
    model.save(-1, {"title": "old diary", "dueDate": "2026-12-01", "diary": True})
    model.save(-1, {"title": "old task", "dueDate": "2026-12-01"})

    proxy = TodoFilterModel(model)
    shown = lambda: [proxy.data(proxy.index(r, 0), TodoListModel.TitleRole)
                     for r in range(proxy.rowCount())]
    assert shown() == ["existing", "today diary", "old task"]

    # Browsing the journal: the diary filter lists them all, whatever their day.
    proxy.filterOnly("diary")
    assert shown() == ["today diary", "old diary"]
    # Older diaries are not shown merely for being earlier, only when the diary filter picks them.
    proxy.filters = ["earlier"]
    assert shown() == ["old task"]
    proxy.filters = ["earlier", "diary"]
    assert shown() == ["today diary", "old diary", "old task"]

    # The date view still shows that day's diary.
    proxy.filterOnly("")
    proxy.date = "2026-12-01"
    assert shown() == ["old diary", "old task"]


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

    def shown(proxy):
        return [proxy.data(proxy.index(r, 0), TodoListModel.TitleRole) for r in range(proxy.rowCount())]

    listing = TodoFilterModel(model)
    day = TodoFilterModel(model)
    day.showCompleted = True
    day.date = "2026-12-03"
    assert shown(listing) == ["existing", "task"]
    assert shown(day) == ["task"]

    addresses = TodoFilterModel(model)
    addresses.addressView = True
    assert shown(addresses) == ["office", "old office"]
    # The filter menu does not apply to the address view.
    listing.filterOnly("today")
    assert shown(addresses) == ["office", "old office"]
    addresses.addressView = False
    assert shown(addresses) == ["existing", "task"]


def test_an_address_entry_is_a_record_that_cannot_be_completed(model):
    todo_id = model.save(-1, {"title": "Office", "dueDate": "2026-12-04", "dueTime": "08:30",
                              "repeat": True, "priority": 2, "location": "Main Street 1",
                              "address": True})
    got = model.get(todo_id)
    assert (got["address"], got["diary"], got["location"]) == (True, False, "Main Street 1")
    # No alarm, repeat rule or priority; the date stays.
    assert (got["dueDate"], got["dueTime"], got["repeat"], got["priority"]) == ("2026-12-04", "", False, 1)
    assert model.data(model.index(1), TodoListModel.AddressRole) is True
    assert model.setDone(todo_id, True) is False
    # Changes that do not touch the flag keep it (they go through update()).
    assert model.setPriority(todo_id, 2) is True
    assert model.get(todo_id)["address"] is True
    # An address entry keeps its type: saving without the flag does not turn it back into a task.
    data = model.get(todo_id)
    data.pop("address")
    assert model.save(todo_id, data) == todo_id
    assert model.get(todo_id)["address"] is True
    # Address entries are not tasks: they do not even mark their day in the calendar.
    assert model.dueDays == {}
