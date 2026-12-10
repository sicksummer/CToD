"""Reminder notifications for todos with an alarm.

A todo's alarm is on when it has a time: it is reminded at due_date + due_time,
unless it is done or the time has passed. A date alone (every new todo has one) does not remind. Platform notifiers schedule the
notification with the OS, so it fires even when the app is not running (see ctod.platform).
"""

import logging
from datetime import date, datetime, time
from typing import Callable, Optional

from PySide6.QtCore import QModelIndex, QObject

from .notes import plain_text
from .storage import Todo

log = logging.getLogger(__name__)


def reminder_time(todo: Todo) -> Optional[datetime]:
    if not todo.due_date or not todo.due_time:
        return None
    return datetime.combine(date.fromisoformat(todo.due_date), time.fromisoformat(todo.due_time))


class Notifier:
    """Schedules OS notifications; this base class does nothing (unsupported platform)."""

    def schedule(self, todo: Todo, when: datetime) -> None:
        pass

    def cancel(self, todo_id: int) -> None:
        pass

    def cancel_all(self) -> None:
        pass


def notification_tag(todo_id: int) -> str:
    return f"todo-{todo_id}"


def notification_body(todo: Todo, when: datetime) -> str:
    parts = [when.strftime("%Y-%m-%d %H:%M")]
    if todo.location:
        parts.append(todo.location)
    notes = plain_text(todo.notes)
    if notes:
        parts.append(notes)
    return "\n".join(parts)


class ReminderScheduler(QObject):
    """Keeps OS notifications in sync with the todo list model."""

    def __init__(self, model, notifier: Notifier, now: Callable[[], datetime] = datetime.now,
                 parent=None):
        super().__init__(parent)
        self._model = model
        self._notifier = notifier
        self._now = now
        model.rowsInserted.connect(self._on_rows_changed)
        model.dataChanged.connect(self._on_data_changed)
        model.rowsAboutToBeRemoved.connect(self._on_rows_removed)

    def sync_all(self) -> None:
        """Replace all scheduled notifications (e.g. at startup)."""
        self._call(self._notifier.cancel_all)
        for todo in self._model.todos():
            self.sync(todo, cancel_first=False)

    def sync(self, todo: Todo, cancel_first: bool = True) -> None:
        when = reminder_time(todo)
        # A carried-over day of a repeating todo is not reminded (the todo itself moved on).
        if when is not None and not todo.done and not todo.carried and when > self._now():
            self._call(self._notifier.schedule, todo, when)
        elif cancel_first:
            self._call(self._notifier.cancel, todo.id)

    def _on_rows_changed(self, parent: QModelIndex, first: int, last: int) -> None:
        for row in range(first, last + 1):
            self.sync(self._model.todo_at(row))

    def _on_data_changed(self, top_left: QModelIndex, bottom_right: QModelIndex, roles=()) -> None:
        self._on_rows_changed(QModelIndex(), top_left.row(), bottom_right.row())

    def _on_rows_removed(self, parent: QModelIndex, first: int, last: int) -> None:
        for row in range(first, last + 1):
            self._call(self._notifier.cancel, self._model.todo_at(row).id)

    @staticmethod
    def _call(fn, *args) -> None:
        # A failing notification backend must never break editing todos.
        try:
            fn(*args)
        except Exception:
            log.exception("reminder update failed")
