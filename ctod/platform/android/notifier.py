"""Reminders on Android, through the Java code in java/ (see AndroidNotifier)."""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from ...common.reminders import Notifier, notification_body
from ...common.storage import Todo

log = logging.getLogger(__name__)


class AndroidNotifier(Notifier):
    """Reminders on Android, through the Java code in java/.

    The schedule is mirrored to ``reminders.json`` in the app data folder (the same folder as
    the database, which is the app's files dir). The activity turns every entry into an
    AlarmManager alarm and ReminderReceiver posts the notification when an alarm fires, so
    reminders also arrive while the app is not running.
    """

    FILE_NAME = "reminders.json"

    def __init__(self, directory: Path):
        self._path = Path(directory) / self.FILE_NAME
        # todo id -> (epoch milliseconds, title, body)
        self._entries = {}

    def schedule(self, todo: Todo, when: datetime) -> None:
        self._entries[todo.id] = (int(when.timestamp() * 1000), todo.title,
                                  notification_body(todo, when))
        self._write()

    def cancel(self, todo_id: int) -> None:
        if self._entries.pop(todo_id, None) is not None:
            self._write()

    def cancel_all(self) -> None:
        if self._entries:
            self._entries.clear()
        self._write()

    def _write(self) -> None:
        items = [{"id": todo_id, "time": when, "title": title, "body": body}
                 for todo_id, (when, title, body) in self._entries.items()]
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # Rename so the file watcher on the Java side never sees a half-written file.
            temporary = self._path.with_name(self._path.name + ".tmp")
            temporary.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError:
            log.exception("cannot write the reminder schedule")
