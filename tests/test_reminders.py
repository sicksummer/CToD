import contextlib
import json
import sys
from datetime import date, datetime

import pytest

from todo.model import TodoListModel
from todo.reminders import (AndroidNotifier, Notifier, ReminderScheduler, _register_app_id,
                            create_notifier, is_android, reminder_time)
from todo.storage import Todo, TodoRepository

NOW = datetime(2026, 12, 2, 12, 0)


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
    t = model.add("Doctor", due_date="2026-12-03", due_time="08:30", urgent=True)
    assert notifier.scheduled == {t.id: (datetime(2026, 12, 3, 8, 30), True)}

    model.update(t.id, "Doctor", due_date="2026-12-04", due_time="10:00")
    assert notifier.scheduled == {t.id: (datetime(2026, 12, 4, 10, 0), False)}

    model.setDone(t.id, True)
    assert notifier.scheduled == {}
    model.setDone(t.id, False)
    assert t.id in notifier.scheduled

    model.update(t.id, "Doctor", due_date="2026-12-04")  # alarm turned off
    assert notifier.scheduled == {}

    model.update(t.id, "Doctor", due_date="2026-12-05", due_time="07:00")
    model.remove(t.id)
    assert notifier.scheduled == {}


def test_past_or_dateless_todos_are_not_scheduled(setup):
    model, notifier, _ = setup
    model.add("no date")
    model.add("past", due_date="2026-12-02", due_time="11:59")
    assert notifier.scheduled == {}


def test_trash_cancels_and_restore_reschedules(setup):
    model, notifier, _ = setup
    t = model.add("x", due_date="2026-12-03", due_time="09:00")
    model.remove(t.id)
    assert notifier.scheduled == {}
    model.restore(t.id, False)
    assert notifier.scheduled == {t.id: (datetime(2026, 12, 3, 9, 0), False)}


def test_carried_over_days_are_not_reminded(setup):
    model, notifier, _ = setup
    t = model.add("read", due_date="2026-12-03", due_time="20:00", repeat=True)
    model.roll_repeats(date(2026, 12, 4))
    carried = [x for x in model.todos() if x.carried]
    assert len(carried) == 1 and carried[0].due_date == "2026-12-03"
    assert set(notifier.scheduled) == {t.id}
    assert notifier.scheduled[t.id][0] == datetime(2026, 12, 4, 20, 0)


def test_sync_all_replaces_everything(setup):
    model, notifier, scheduler = setup
    future = model.add("future", due_date="2026-12-03", due_time="09:00")
    model.add("date only", due_date="2026-12-03")
    model.add("plain")
    notifier.scheduled[999] = (NOW, False)  # stale entry from an earlier run
    scheduler.sync_all()
    assert set(notifier.scheduled) == {future.id}


def test_android_notifier_writes_the_schedule(tmp_path):
    notifier = AndroidNotifier(tmp_path)
    todo = Todo(id=7, title="Doctor", notes="note", created_at="2026-12-02T10:00",
                due_date="2026-12-03", due_time="08:30", location="Clinic")
    notifier.schedule(todo, datetime(2026, 12, 3, 8, 30))
    entries = json.loads((tmp_path / "reminders.json").read_text(encoding="utf-8"))
    assert entries == [{
        "id": 7,
        "time": int(datetime(2026, 12, 3, 8, 30).timestamp() * 1000),
        "title": "Doctor",
        "body": "2026-12-03 08:30\nClinic\nnote",
    }]
    # Written through a temporary file, so nothing but reminders.json is left behind.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["reminders.json"]


def test_android_notifier_cancels_entries(tmp_path):
    notifier = AndroidNotifier(tmp_path)
    a = Todo(id=1, title="a", notes="", created_at="2026-12-02T10:00")
    b = Todo(id=2, title="b", notes="", created_at="2026-12-02T10:00")
    when = datetime(2026, 12, 3, 8, 30)
    notifier.schedule(a, when)
    notifier.schedule(b, when)
    notifier.cancel(1)
    assert [e["id"] for e in json.loads((tmp_path / "reminders.json").read_text())] == [2]
    notifier.cancel_all()
    assert json.loads((tmp_path / "reminders.json").read_text()) == []


def test_is_android_needs_the_p4a_environment(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("ANDROID_ARGUMENT", raising=False)
    assert not is_android()
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/user/0/org.ctod.ctod/files/app")
    assert is_android()


def test_is_android_uses_the_platform_name_of_newer_python(monkeypatch):
    # CPython 3.13+ reports "android" (PEP 738), without the p4a environment variables.
    monkeypatch.setattr(sys, "platform", "android")
    monkeypatch.delenv("ANDROID_ARGUMENT", raising=False)
    assert is_android()


def test_create_notifier_is_the_android_notifier_on_android(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "android")
    assert isinstance(create_notifier(data_dir=tmp_path), AndroidNotifier)


def test_create_notifier_needs_a_data_folder_on_android(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/user/0/org.ctod.ctod/files/app")
    assert type(create_notifier()).__name__ == Notifier.__name__


def test_notifier_errors_do_not_break_editing(setup):
    model, notifier, _ = setup

    def boom(*args):
        raise RuntimeError("backend down")

    notifier.schedule = boom
    assert model.add("x", due_date="2026-12-03", due_time="09:00") is not None


class FakeRegistry:
    """The parts of winreg used to register the app ID."""
    HKEY_CURRENT_USER, REG_SZ = "HKCU", 1

    def __init__(self):
        self.values = {}

    def CreateKey(self, root, path):
        assert (root, path) == ("HKCU", r"Software\Classes\AppUserModelId\CToD.CToD")
        return contextlib.nullcontext("key")

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_app_id_registration_sets_and_clears_the_icon(monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    _register_app_id(r"C:\data\icon.png")
    assert registry.values == {"DisplayName": "CToD", "IconUri": r"C:\data\icon.png"}
    _register_app_id()
    _register_app_id()
    assert registry.values == {"DisplayName": "CToD"}
