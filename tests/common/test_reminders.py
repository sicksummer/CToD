from datetime import date, datetime, time, timedelta

import pytest

from ctod.common.model import TodoListModel
from ctod.common.reminders import Notifier, ReminderScheduler, reminder_time
from ctod.common.storage import Todo, TodoRepository

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)
DAY_AFTER = TODAY + timedelta(days=2)
NOW = datetime.combine(TODAY, time(12, 0))


def at(day, clock):
    hour, minute = (int(part) for part in clock.split(":"))
    return datetime.combine(day, time(hour, minute))


class FakeNotifier(Notifier):
    def __init__(self):
        self.scheduled = {}
        self.calls = []

    def schedule(self, todo, when):
        self.calls.append(("schedule", todo.id))
        self.scheduled[todo.id] = (when, todo.urgent)

    def cancel(self, todo_id):
        self.calls.append(("cancel", todo_id))
        self.scheduled.pop(todo_id, None)

    def cancel_all(self):
        self.calls.append(("cancel_all",))
        self.scheduled.clear()


@pytest.fixture
def setup(qapp):
    repo = TodoRepository()
    model = TodoListModel(repo)
    notifier = FakeNotifier()
    scheduler = ReminderScheduler(model, notifier, now=lambda: NOW)
    yield model, notifier, scheduler
    repo.close()


def todo(**kw):
    return Todo(1, "t", "", "", **kw)


def test_reminder_time():
    assert reminder_time(todo()) is None
    assert reminder_time(todo(due_date="2026-12-03")) is None  # a date alone is no alarm
    assert reminder_time(todo(due_date="2026-12-03", due_time="18:45")) == datetime(2026, 12, 3, 18, 45)


def test_add_update_done_remove_keep_schedule_in_sync(setup):
    model, notifier, _ = setup
    t = model.add("Doctor", due_date=TOMORROW.isoformat(), due_time="08:30", urgent=True)
    assert notifier.scheduled == {t.id: (at(TOMORROW, "08:30"), True)}

    model.update(t.id, "Doctor", due_date=DAY_AFTER.isoformat(), due_time="10:00")
    assert notifier.scheduled == {t.id: (at(DAY_AFTER, "10:00"), False)}

    model.setDone(t.id, True)
    assert notifier.scheduled == {}
    model.setDone(t.id, False)
    assert t.id in notifier.scheduled

    model.update(t.id, "Doctor", due_date=DAY_AFTER.isoformat())  # alarm turned off
    assert notifier.scheduled == {}

    model.update(t.id, "Doctor", due_date=(DAY_AFTER + timedelta(days=1)).isoformat(),
                 due_time="07:00")
    model.remove(t.id)
    assert notifier.scheduled == {}


def test_past_or_dateless_todos_are_not_scheduled(setup):
    model, notifier, _ = setup
    model.add("no date")
    model.add("past", due_date=(TODAY - timedelta(days=1)).isoformat(), due_time="11:59")
    assert notifier.scheduled == {}


def test_trash_cancels_and_restore_reschedules(setup):
    model, notifier, _ = setup
    t = model.add("x", due_date=TOMORROW.isoformat(), due_time="09:00")
    model.remove(t.id)
    assert notifier.scheduled == {}
    model.restore(t.id, False)
    assert notifier.scheduled == {t.id: (at(TOMORROW, "09:00"), False)}


def test_legacy_carried_over_days_are_not_reminded(setup):
    model, notifier, scheduler = setup
    carried = model.add("read", due_date=TOMORROW.isoformat(), due_time="20:00", repeat=True,
                        carried=True)
    live = model.add("live", due_date=TOMORROW.isoformat(), due_time="21:00")
    assert carried.carried is True
    # Only the live todo is reminded, not the day carried over by an older version.
    assert set(notifier.scheduled) == {live.id}
    assert notifier.scheduled[live.id][0] == at(TOMORROW, "21:00")
    scheduler.sync_all()
    assert set(notifier.scheduled) == {live.id}


def test_sync_all_replaces_everything(setup):
    model, notifier, scheduler = setup
    future = model.add("future", due_date=TOMORROW.isoformat(), due_time="09:00")
    model.add("date only", due_date=TOMORROW.isoformat())
    model.add("plain")
    notifier.scheduled[999] = (NOW, False)  # stale entry from an earlier run
    scheduler.sync_all()
    assert set(notifier.scheduled) == {future.id}


def test_notifier_errors_do_not_break_editing(setup):
    model, notifier, _ = setup

    def boom(*args):
        raise RuntimeError("backend down")

    notifier.schedule = boom
    assert model.add("x", due_date=TOMORROW.isoformat(), due_time="09:00") is not None
