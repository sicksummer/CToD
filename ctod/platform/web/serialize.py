"""JSON-compatible views of todos for the web API."""

from typing import Dict, List

from ctod.common.model import delayed_days, shown_until, start_time
from ctod.common.notes import align_notes
from ctod.common.storage import Todo

from .contexts import UserContext


def image_url(name: str) -> str:
    return "/api/v1/images/" + name


def _stamp(todo: Todo) -> str:
    return todo.created_at[:16].replace("T", " ")


def todo_dto(ctx: UserContext, todo: Todo) -> Dict:
    notes = align_notes(todo.notes, len(todo.images))
    start = start_time(todo)
    images: List[str] = [image_url(name) for name in todo.images]
    return {
        "id": todo.id,
        "title": todo.title,
        "notes": notes,
        "notesFormat": todo.notes_format or "",
        "dueDate": todo.due_date or "",
        "dueTime": todo.due_time or "",
        "urgent": bool(todo.urgent),
        "repeat": bool(todo.repeat),
        "repeatUnit": todo.repeat_unit,
        "repeatEvery": int(todo.repeat_every),
        "repeatFrom": todo.repeat_from or "",
        "repeatAt": todo.repeat_at or "",
        "location": todo.location or "",
        "images": images,
        "uuid": todo.uuid,
        "achievable": bool(todo.achievable),
        "plain": bool(todo.plain),
        # The last day the todo shows on (from dueDate; see model.shown_until).
        "lastDay": shown_until(todo, ctx.model.today()),
        "startTime": start,
        "endTime": todo.end_time or start,
        "chosenStartTime": todo.start_time or "",
        "chosenEndTime": todo.end_time or "",
        "lastAlarm": todo.last_alarm or "",
        "createdAt": _stamp(todo),
        "modifiedAt": (todo.modified_at or _stamp(todo)),
        "hasModified": bool(todo.modified_at),
        "delayTimes": delayed_days(todo, ctx.model.today()),
        "done": bool(todo.done),
        "doneDate": todo.done_date or "",
        "doneAt": (todo.done_at or todo.done_date or "") if todo.done else "",
        "reopenedAt": ("" if todo.done else (todo.reopened_at or "")),
        "carried": bool(todo.carried),
        "expanded": (todo.expanded if todo.expanded is not None else bool(todo.notes)),
        "hasNotes": bool(todo.notes),
        "locked": bool(ctx.model._locked(todo)),
        "sortIndex": int(todo.sort_index),
        "deletedAt": todo.deleted_at or "",
    }


def detail_dto(ctx: UserContext, todo: Todo) -> Dict:
    return {
        "id": todo.id,
        "title": todo.title,
        "notes": align_notes(todo.notes, len(todo.images)),
        "notesFormat": todo.notes_format or "",
        "dueDate": todo.due_date or "",
        "dueTime": todo.due_time or "",
        "urgent": bool(todo.urgent),
        "repeat": bool(todo.repeat),
        "repeatUnit": todo.repeat_unit,
        "repeatEvery": int(todo.repeat_every),
        "repeatAt": todo.repeat_at or "",
        "locked": bool(ctx.model._locked(todo)),
        "lastAlarm": todo.last_alarm or "",
        "location": todo.location or "",
        "images": [image_url(name) for name in todo.images],
        "uuid": todo.uuid,
        "achievable": bool(todo.achievable),
        "startTime": todo.start_time or "",
        "endTime": todo.end_time or "",
        "carried": bool(todo.carried),
        "createdAt": _stamp(todo),
    }


def trash_dto(ctx: UserContext, todo: Todo) -> Dict:
    data = todo_dto(ctx, todo)
    data["deletedAt"] = todo.deleted_at or ""
    return data


def state_dto(ctx: UserContext, include_trash: bool = True) -> Dict:
    todos = [todo_dto(ctx, todo) for todo in ctx.model.todos()]
    data = {
        "revision": ctx.revision,
        "today": ctx.model.today().isoformat(),
        "todos": todos,
    }
    if include_trash:
        deleted = ctx.repo.list_deleted()
        data["trash"] = [trash_dto(ctx, todo) for todo in deleted]
    return data
