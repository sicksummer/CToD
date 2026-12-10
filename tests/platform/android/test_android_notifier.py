import json
from datetime import datetime

from ctod.common.storage import Todo
from ctod.platform.android.notifier import AndroidNotifier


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
