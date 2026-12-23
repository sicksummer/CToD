"""Matching todos by title and notes for the search dialog."""

from .notes import OBJECT


def normalize_query(query: str) -> str:
    return str(query or "").strip()


def plain_notes(notes: str) -> str:
    return str(notes or "").replace(OBJECT, "")


def matches(query: str, title: str, notes: str) -> bool:
    needle = normalize_query(query).lower()
    if not needle:
        return False
    return needle in str(title or "").lower() or needle in plain_notes(notes).lower()


# The search's tag filter (an event is listed when it has any of the checked tags), in the order
# the dialog shows them. The web frontend has the same list (web/js/search.js). "inTitle" depends on
# the query (see title_matches); the others on the todo only (see event_tags).
SEARCH_TAGS = ("inTitle", "achievable", "unachievable", "today", "previous", "future", "completed",
               "notCompleted", "location", "repeat", "alarm", "notes", "images")


def title_matches(query: str, title: str) -> bool:
    """Whether the query is in the title itself (the "inTitle" tag: checked alone, only title
    matches are listed)."""
    needle = normalize_query(query).lower()
    return bool(needle) and needle in str(title or "").lower()


def event_tags(todo, today: str, last_day: str) -> list:
    """The SEARCH_TAGS a todo has. today: "YYYY-MM-DD"; last_day: the last day it shows on (see
    model.shown_until), so an uncompleted todo carried over to today is also "today". Repeat and
    alarm count only for a todo that can be completed (one that cannot has neither)."""
    tags = ["achievable" if todo.achievable else "unachievable"]
    due = todo.due_date or ""
    if due and due <= today <= (last_day or due):
        tags.append("today")
    if due and due < today:
        tags.append("previous")
    if due > today:
        tags.append("future")
    tags.append("completed" if todo.done else "notCompleted")
    if todo.location:
        tags.append("location")
    if todo.achievable and todo.repeat:
        tags.append("repeat")
    if todo.achievable and due and todo.due_time:
        tags.append("alarm")
    if plain_notes(todo.notes).strip():
        tags.append("notes")
    if todo.images:
        tags.append("images")
    return tags


def make_snippet(text: str, query: str, length: int = 80, context: int = 30) -> str:
    plain = " ".join(plain_notes(text).split())
    if not plain:
        return ""
    needle = normalize_query(query).lower()
    index = plain.lower().find(needle) if needle else -1
    if index < 0:
        return plain if len(plain) <= length else plain[:length].rstrip() + "…"
    start = max(0, index - context)
    end = min(len(plain), index + len(needle) + context)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(plain) else ""
    return prefix + plain[start:end] + suffix
