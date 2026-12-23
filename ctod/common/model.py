import bisect
import dataclasses
import html
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QAbstractProxyModel,
    QByteArray,
    QModelIndex,
    Qt,
    Signal,
    Slot,
)

from .images import ImageStore
from .note_links import browser_link_spans, goto_url, migrate_links
from .notes import (
    OBJECT,
    align_notes,
    display_size,
    drop_format_markers,
    drop_markers,
    segments,
)
from .search import SEARCH_FIELDS, make_snippet, matches, normalize_query, plain_notes
from .storage import REPEAT_LIMITS, Todo, TodoRepository

# Keys used by QML for a todo's editable fields (see get()/save()).
_FIELDS = ("title", "notes", "notesFormat", "dueDate", "dueTime", "urgent", "repeat", "repeatUnit",
           "repeatEvery", "location", "images", "achievable")
# Repeat units that run on a fixed schedule within the day (see TodoListModel.roll_repeats).
SHORT_UNITS = ("minute", "hour")
_STAMP = "%Y-%m-%d %H:%M"

# Only URL-safe ASCII, so adjacent CJK text is not swallowed into the link.
_URL_RE = re.compile(r"(?:https?://|www\.)[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?)'"
# Link target of an inline image in the expanded notes; followed by the image's index.
IMAGE_LINK = "ctod-image:"

# (url, width, height) of an image shown inline in notes.
InlineImage = Tuple[str, int, int]


def _highlight_escaped(text: str, query: str = "") -> str:
    """HTML-escaped text with every case-insensitive occurrence of query highlighted."""
    raw = str(text or "")
    needle = str(query or "").strip()
    if not needle or not raw:
        return html.escape(raw)
    lower = raw.lower()
    target = needle.lower()
    parts = []
    pos = 0
    while True:
        index = lower.find(target, pos)
        if index < 0:
            break
        parts.append(html.escape(raw[pos:index]))
        parts.append(f'<span style="{_HIGHLIGHT_STYLE}">'
                     f'{html.escape(raw[index:index + len(needle)])}</span>')
        pos = index + len(needle)
    parts.append(html.escape(raw[pos:]))
    return "".join(parts)


_HIGHLIGHT_STYLE = "background-color:#FFE066;color:#1C1C1E;"


def _linkify(text: str, link_style: str = "", highlight: str = "") -> str:
    """HTML-escaped text with browser-openable addresses turned into links."""
    parts = []
    pos = 0
    style = f' style="{link_style}"' if link_style else ""
    for start, end, url in browser_link_spans(text):
        href = goto_url(url)
        parts.append(_highlight_escaped(text[pos:start], highlight))
        parts.append(f'<a href="{html.escape(href, quote=True)}"{style}>'
                     f'{_highlight_escaped(url, highlight)}</a>')
        pos = end
    parts.append(_highlight_escaped(text[pos:], highlight))
    return "".join(parts)


def _with_images(text: str, images: Sequence[InlineImage], link_style: str, image_tag,
                 highlight: str = "") -> str:
    parts = align_notes(text, len(images)).split(OBJECT)
    out = []
    for i, part in enumerate(parts):
        out.append(_linkify(part, link_style, highlight))
        if i < len(images):
            out.append(image_tag(i, *images[i]))
    return "".join(out)


def notes_rich_text(text: str, images: Sequence[InlineImage] = (), fmt: str = "",
                    highlight: str = "") -> str:
    """Notes as RichText that keeps tabs, indentation and line breaks exactly as typed, with the
    images inline where they are in the text (each linked to IMAGE_LINK + index), and the links
    of fmt (see notes.parse_format); links are not coloured or underlined. highlight wraps
    matching text in search highlights (visual only, not stored in the notes)."""
    def tag(i, url, width, height):
        return (f'<a href="{IMAGE_LINK}{i}"><img src="{html.escape(url, quote=True)}" '
                f'width="{width}" height="{height}"></a>')
    text, fmt = migrate_links(text, fmt)
    # Browser-openable addresses and link icons are blue without underline.
    link_style = "color:#007AFF;text-decoration:none;"
    if not fmt:
        body = _with_images(text, images, link_style, tag, highlight)
        return f'<div style="white-space:pre-wrap;">{body}</div>'
    text = align_notes(text, len(images))
    out = []
    image = 0
    for start, end, href in segments(text, fmt):
        parts = text[start:end].split(OBJECT)
        for i, part in enumerate(parts):
            if part and href:
                out.append(f'<a href="{html.escape(href, quote=True)}" '
                           f'style="{link_style}">{_highlight_escaped(part, highlight)}</a>')
            elif part:
                out.append(_linkify(part, link_style, highlight))
            if i < len(parts) - 1:
                if image < len(images):
                    out.append(tag(image, *images[image]))
                image += 1
    return f'<div style="white-space:pre-wrap;">{"".join(out)}</div>'


def repeat_step(unit: str, every: int) -> timedelta:
    """Interval of a minute / hour repeat."""
    return timedelta(minutes=every) if unit == "minute" else timedelta(hours=every)


def add_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February in a common year
        return day.replace(year=day.year + years, day=28)


def next_occurrence(day: date, unit: str, every: int, today: date) -> Tuple[date, int]:
    """For a todo repeating every `every` days (or every year) from `day`, which is before today:
    its first occurrence on or after today, and how many occurrences have passed (`day` included)."""
    if unit == "year":
        count = 1
        while add_years(day, count) < today:
            count += 1
        return add_years(day, count), count
    count = -(-(today - day).days // every)
    return day + timedelta(days=count * every), count


def period_anchor(todo: Todo) -> str:
    """"YYYY-MM-DD" an every-N-days / yearly todo's period counts from: kept in repeat_from
    ("YYYY-MM-DD 00:00"), or its day for todos from older versions."""
    return todo.repeat_from[:10] if todo.repeat_from else todo.due_date


def shown_until(todo: Todo, today: date) -> str:
    """"YYYY-MM-DD" of the last day the todo shows on; it shows on every day from its own date to
    this one. A todo that can be completed is carried over: it stays the same todo and shows from
    its date until the day it was completed, or until today while it is not (so an earlier day
    still shows it). Todos that cannot be completed, minute / hour repeats (which keep to their
    schedule), records carried over by older versions and future todos show on their date only."""
    if not todo.due_date:
        return ""
    if (not todo.achievable or todo.carried
            or (todo.repeat and todo.repeat_unit in SHORT_UNITS)):
        return todo.due_date
    end = (todo.done_date or todo.due_date) if todo.done else today.isoformat()
    return max(end, todo.due_date)


def shows_on(todo: Todo, day: str, today: date) -> bool:
    """Whether the todo shows on day "YYYY-MM-DD" (see shown_until)."""
    return bool(todo.due_date) and todo.due_date <= day <= shown_until(todo, today)


def delayed_days(todo: Todo, today: date) -> int:
    """How many days the todo was carried over: the days it shows on after its own date (see
    shown_until), plus the times an older version copied it to a later day (Todo.delay_times)."""
    last = shown_until(todo, today)
    days = (date.fromisoformat(last) - date.fromisoformat(todo.due_date)).days if last else 0
    return int(todo.delay_times or 0) + max(0, days)


def _stamp(moment: datetime) -> str:
    return moment.strftime(_STAMP)


def _parse_stamp(text: str) -> datetime:
    return datetime.strptime(text, _STAMP)


class TodoListModel(QAbstractListModel):
    dragStarted = Signal()
    dragFinished = Signal(bool)
    IdRole = Qt.UserRole + 1
    TitleRole = Qt.UserRole + 2
    NotesRole = Qt.UserRole + 3
    DoneRole = Qt.UserRole + 4
    DueDateRole = Qt.UserRole + 5
    DueTimeRole = Qt.UserRole + 6
    UrgentRole = Qt.UserRole + 7
    LocationRole = Qt.UserRole + 8
    ImagesRole = Qt.UserRole + 10
    NotesRichRole = Qt.UserRole + 11
    RepeatRole = Qt.UserRole + 12
    CreatedDateRole = Qt.UserRole + 14
    CarriedRole = Qt.UserRole + 16
    DoneAtRole = Qt.UserRole + 18
    ReopenedAtRole = Qt.UserRole + 19
    CreatedAtRole = Qt.UserRole + 20
    RepeatUnitRole = Qt.UserRole + 21
    RepeatEveryRole = Qt.UserRole + 22
    RepeatAtRole = Qt.UserRole + 23
    # Whether the todo can be completed (see Todo.achievable).
    AchievableRole = Qt.UserRole + 24
    # "YYYY-MM-DD" of the last day the todo shows on (see shown_until).
    LastDayRole = Qt.UserRole + 25
    SortIndexRole = Qt.UserRole + 26
    # "YYYY-MM-DD HH:MM" the todo was last changed on the details page (its creation time if never).
    ModifiedAtRole = Qt.UserRole + 29
    # Whether the row shows its notes (remembered per todo; without a choice: when it has notes).
    ExpandedRole = Qt.UserRole + 30
    # How many days the todo was carried over (see delayed_days).
    DelayTimesRole = Qt.UserRole + 31
    # Whether modified_at was actually recorded (it is empty until the todo changes).
    HasModifiedRole = Qt.UserRole + 32
    # Whether this event has an unresolved manual-sync conflict (shows the red ! icon).
    ConflictRole = Qt.UserRole + 33

    dueDaysChanged = Signal()
    trashChanged = Signal()
    testModeChanged = Signal()
    # The todos (or their data) changed: see revision and dayCounts.
    revisionChanged = Signal()

    def __init__(self, repo: TodoRepository, images: Optional[ImageStore] = None, parent=None):
        super().__init__(parent)
        self._repo = repo
        self._images = images
        self._items = repo.list()
        self._today = date.today()
        self._revision = 0
        self._drag_active = False
        self._drag_changed = False
        self._drag_start_order: List[Tuple[int, int]] = []
        self._conflict_uuids = set()
        # Test mode (About -> tap the version 5 times): todos on earlier days can be added and
        # completed ones there changed or reopened. Not saved: every start is in normal mode.
        self._test_mode = False
        for signal in (self.rowsInserted, self.rowsRemoved, self.dataChanged, self.modelReset):
            signal.connect(self.dueDaysChanged)
            signal.connect(self._bump_revision)

    def reload(self) -> None:
        """Read every todo from the repository again (after a sync replaced the rows)."""
        self.beginResetModel()
        self._items = self._repo.list()
        self.endResetModel()
        self.trashChanged.emit()

    def _get_test_mode(self) -> bool:
        return self._test_mode

    def _set_test_mode(self, on: bool) -> None:
        if bool(on) != self._test_mode:
            self._test_mode = bool(on)
            self.testModeChanged.emit()

    testMode = Property(bool, _get_test_mode, _set_test_mode, notify=testModeChanged)

    def _bump_revision(self, *_args) -> None:
        self._revision += 1
        self.revisionChanged.emit()

    def _get_revision(self) -> int:
        return self._revision

    # Changes with every edit of a todo: a QML binding that reads an @Slot result through it is
    # evaluated again (see dayCounts).
    revision = Property(int, _get_revision, notify=revisionChanged)

    @Slot(str, result="QVariantMap")
    def dayCounts(self, day):
        """Tasks shown on `day` ("YYYY-MM-DD", see shown_until): how many there are ("total") and
        how many are done ("done"). Todos that cannot be completed are not tasks."""
        total = done = 0
        for item in self._items:
            if item.achievable and shows_on(item, day, self._today):
                total += 1
                done += 1 if item.done else 0
        return {"total": total, "done": done}

    @Slot(str, result="QVariantList")
    @Slot(str, "QVariantList", result="QVariantList")
    def search(self, query, fields=SEARCH_FIELDS):
        """Todos with `query` (case-insensitive) in any of `fields` (see search.SEARCH_FIELDS:
        title, notes, address), in list order. Matches are highlighted in those fields only."""
        if not normalize_query(query):
            return []
        results = []
        query_text = normalize_query(query)
        in_title, in_notes, in_address = (query_text if field in fields else ""
                                          for field in SEARCH_FIELDS)
        for item in self._items:
            if not matches(query, item.title, item.notes, item.location, fields):
                continue
            results.append({
                "todoId": item.id,
                "title": item.title,
                "titleHtml": _highlight_escaped(item.title, in_title),
                "notesSnippet": make_snippet(item.notes, query),
                "notesText": plain_notes(item.notes),
                "hasNotes": bool(item.notes),
                "notesRich": notes_rich_text(item.notes, self._inline_images(item),
                                             item.notes_format, highlight=in_notes),
                "dueDate": item.due_date or "",
                "dueTime": item.due_time or "",
                "location": item.location or "",
                "locationHtml": _highlight_escaped(item.location or "", in_address),
                "repeat": bool(item.repeat),
                "repeatUnit": item.repeat_unit,
                "repeatEvery": int(item.repeat_every),
                "repeatAt": item.repeat_at or "",
                "achievable": bool(item.achievable),
                "plain": bool(item.plain),
                "locked": bool(self._locked(item)),
                "done": bool(item.done),
                "createdAt": item.created_at[:16].replace("T", " "),
                "modifiedAt": item.modified_at or "",
                "hasModified": bool(item.modified_at),
                "doneAt": (item.done_at or item.done_date or "") if item.done else "",
                "delayTimes": delayed_days(item, self._today),
                "uuid": item.uuid,
                # The rest of the date view's row data (see data()), for the search rows.
                "notes": align_notes(item.notes, len(item.images)),
                "images": self._image_urls(item),
                "carried": bool(item.carried),
                "reopenedAt": "" if item.done else (item.reopened_at or ""),
                "conflict": item.uuid in self._conflict_uuids,
            })
        return results

    def _get_due_days(self) -> Dict[str, bool]:
        """"YYYY-MM-DD" of every day with todos (each day a todo shows on, see shown_until) ->
        whether all of that day's todos are done. Todos that cannot be completed do not count."""
        days: Dict[str, bool] = {}
        for item in self._items:
            if not item.due_date or not item.achievable:
                continue
            day = date.fromisoformat(item.due_date)
            last = date.fromisoformat(shown_until(item, self._today))
            while day <= last:
                key = day.isoformat()
                days[key] = days.get(key, True) and item.done
                day += timedelta(days=1)
        return days

    dueDays = Property("QVariantMap", _get_due_days, notify=dueDaysChanged)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        item = self._items[index.row()]
        if role == self.IdRole:
            return item.id
        if role in (self.TitleRole, Qt.DisplayRole):
            return item.title
        if role == self.NotesRole:
            return align_notes(item.notes, len(item.images))
        if role == self.DoneRole:
            return item.done
        if role == self.DueDateRole:
            return item.due_date or ""
        if role == self.DueTimeRole:
            return item.due_time or ""
        if role == self.UrgentRole:
            return item.urgent
        if role == self.LocationRole:
            return item.location
        if role == self.ImagesRole:
            return self._image_urls(item)
        if role == self.NotesRichRole:
            return notes_rich_text(item.notes, self._inline_images(item), item.notes_format)
        if role == self.RepeatRole:
            return item.repeat
        if role == self.CreatedDateRole:
            return item.created_at[:10]
        if role == self.CarriedRole:
            return item.carried
        if role == self.DoneAtRole:
            # Todos completed before the time was recorded only know the day.
            return (item.done_at or item.done_date or "") if item.done else ""
        if role == self.ReopenedAtRole:
            return "" if item.done else (item.reopened_at or "")
        if role == self.CreatedAtRole:
            return item.created_at[:16].replace("T", " ")  # "YYYY-MM-DD HH:MM"
        if role == self.RepeatUnitRole:
            return item.repeat_unit
        if role == self.RepeatEveryRole:
            return item.repeat_every
        if role == self.RepeatAtRole:
            return item.repeat_at or ""
        if role == self.AchievableRole:
            return item.achievable
        if role == self.LastDayRole:
            return shown_until(item, self._today)
        if role == self.SortIndexRole:
            return item.sort_index
        if role == self.ModifiedAtRole:
            return item.modified_at or item.created_at[:16].replace("T", " ")
        if role == self.ExpandedRole:
            return item.expanded if item.expanded is not None else bool(item.notes)
        if role == self.DelayTimesRole:
            return delayed_days(item, self._today)
        if role == self.HasModifiedRole:
            return bool(item.modified_at)
        if role == self.ConflictRole:
            return item.uuid in self._conflict_uuids
        return None

    def set_conflict_uuids(self, uuids) -> None:
        """Marks/unmarks events with an unresolved sync conflict (ConflictRole)."""
        new = {str(value) for value in (uuids or []) if value}
        if new == self._conflict_uuids:
            return
        old = self._conflict_uuids
        self._conflict_uuids = new
        for row, item in enumerate(self._items):
            if item.uuid in old or item.uuid in new:
                index = self.index(row)
                self.dataChanged.emit(index, index, [self.ConflictRole])

    def roleNames(self):
        return {
            self.IdRole: QByteArray(b"todoId"),
            self.TitleRole: QByteArray(b"title"),
            self.NotesRole: QByteArray(b"notes"),
            self.DoneRole: QByteArray(b"done"),
            self.DueDateRole: QByteArray(b"dueDate"),
            self.DueTimeRole: QByteArray(b"dueTime"),
            self.UrgentRole: QByteArray(b"urgent"),
            self.LocationRole: QByteArray(b"location"),
            self.ImagesRole: QByteArray(b"images"),
            self.NotesRichRole: QByteArray(b"notesRich"),
            self.RepeatRole: QByteArray(b"repeat"),
            self.CreatedDateRole: QByteArray(b"createdDate"),
            self.CarriedRole: QByteArray(b"carried"),
            self.DoneAtRole: QByteArray(b"doneAt"),
            self.ReopenedAtRole: QByteArray(b"reopenedAt"),
            self.CreatedAtRole: QByteArray(b"createdAt"),
            self.RepeatUnitRole: QByteArray(b"repeatUnit"),
            self.RepeatEveryRole: QByteArray(b"repeatEvery"),
            self.RepeatAtRole: QByteArray(b"repeatAt"),
            self.AchievableRole: QByteArray(b"achievable"),
            self.LastDayRole: QByteArray(b"lastDay"),
            self.SortIndexRole: QByteArray(b"sortIndex"),
            self.ModifiedAtRole: QByteArray(b"modifiedAt"),
            self.ExpandedRole: QByteArray(b"expanded"),
            self.DelayTimesRole: QByteArray(b"delayTimes"),
            self.HasModifiedRole: QByteArray(b"hasModified"),
            self.ConflictRole: QByteArray(b"conflict"),
        }

    def _image_urls(self, todo: Todo) -> List[str]:
        if self._images is None:
            return []
        return [self._images.url(name) for name in todo.images]

    def _inline_images(self, todo: Todo) -> List[InlineImage]:
        if self._images is None:
            return []
        return [(self._images.url(name), *display_size(str(self._images.path(name))))
                for name in todo.images]

    def _delete_images(self, names) -> None:
        if self._images is not None:
            self._images.delete(names)

    def todo_at(self, row: int) -> Optional[Todo]:
        return self._items[row] if 0 <= row < len(self._items) else None

    def todos(self):
        return list(self._items)

    def _row_of(self, todo_id: int) -> int:
        for row, item in enumerate(self._items):
            if item.id == todo_id:
                return row
        return -1

    def row_of(self, todo_id: int) -> int:
        """Row of the todo with this id, or -1."""
        return self._row_of(todo_id)

    def begin_drag(self) -> None:
        """A row was picked up: sync waits until it is dropped (see end_drag)."""
        if self._drag_active:
            return
        self._drag_active = True
        self._drag_changed = False
        self._drag_start_order = [(item.id, item.sort_index) for item in self._items]
        self.dragStarted.emit()

    def end_drag(self) -> None:
        """The dragged row was dropped: sync the final order once."""
        if not self._drag_active:
            return
        self._drag_active = False
        changed = self._drag_changed
        self._drag_changed = False
        self._drag_start_order = []
        self.dragFinished.emit(changed)

    def restore_drag_order(self) -> None:
        """Restore the full order saved by begin_drag (used when the visible order is unchanged)."""
        if not self._drag_active or not self._drag_start_order:
            return
        target = list(self._drag_start_order)
        target_ids = [todo_id for todo_id, _ in target]
        if [item.id for item in self._items] == target_ids:
            self._drag_changed = False
            return
        by_id = {item.id: item for item in self._items}
        if len(by_id) != len(target_ids) or any(todo_id not in by_id for todo_id in target_ids):
            return
        for index, todo_id in enumerate(target_ids):
            current = next(i for i, item in enumerate(self._items) if item.id == todo_id)
            if current != index:
                self.move_row(current, index)
        positions = {todo_id: pos for todo_id, pos in target}
        for item in self._items:
            if item.id in positions:
                item.sort_index = positions[item.id]
        self._repo.set_positions([(item.id, item.sort_index) for item in self._items])
        self._drag_changed = False

    def drag_active(self) -> bool:
        return self._drag_active

    def move_row(self, from_row: int, to_row: int) -> bool:
        """Move a todo to another position (drag and drop); the order is saved."""
        if not (0 <= from_row < len(self._items)) or not (0 <= to_row < len(self._items)):
            return False
        if from_row == to_row:
            return True
        destination = to_row if to_row < from_row else to_row + 1
        if not self.beginMoveRows(QModelIndex(), from_row, from_row, QModelIndex(), destination):
            return False
        if self._drag_active:
            self._drag_changed = True
        item = self._items.pop(from_row)
        self._items.insert(to_row, item)
        for index, todo in enumerate(self._items):
            todo.sort_index = index + 1
        self._repo.set_positions([(todo.id, todo.sort_index) for todo in self._items])
        self.endMoveRows()
        return True

    def add(self, title, notes="", **fields) -> Optional[Todo]:
        try:
            todo = self._repo.add(title, notes, **fields)
        except ValueError:
            return None
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append(todo)
        self.endInsertRows()
        return todo

    def update(self, todo_id, title, notes="", **fields) -> bool:
        row = self._row_of(todo_id)
        if row < 0:
            return False
        try:
            if not self._repo.update(todo_id, title, notes, **fields):
                return False
        except ValueError:
            return False
        self._items[row] = self._repo.get(todo_id)
        idx = self.index(row)
        self.dataChanged.emit(idx, idx)
        return True

    @Slot(int, result="QVariantMap")
    def get(self, todo_id):
        """Editable fields of a todo for the details page; empty map if not found."""
        row = self._row_of(todo_id)
        if row < 0:
            return {}
        t = self._items[row]
        return {
            "title": t.title,
            "notes": align_notes(t.notes, len(t.images)),
            # Links in the notes (see notes.parse_format).
            "notesFormat": t.notes_format,
            "dueDate": t.due_date or "",
            "dueTime": t.due_time or "",
            "urgent": t.urgent,
            "repeat": t.repeat,
            "repeatUnit": t.repeat_unit,
            "repeatEvery": t.repeat_every,
            # Next point of a minute / hour repeat ("YYYY-MM-DD HH:MM"), or "".
            "repeatAt": t.repeat_at or "",
            "locked": self._locked(t),
            "lastAlarm": t.last_alarm or "",
            "location": t.location,
            "images": self._image_urls(t),
            "achievable": t.achievable,
            "uuid": t.uuid,
            "createdAt": t.created_at[:16].replace("T", " "),
        }

    def _store_images(self, urls, keep_names=()) -> Tuple[List[str], List[str], List[int]]:
        """File names for the given image URLs, importing new files.

        A file already in the store is reused only when it is one of the todo's own images
        (keep_names); images taken from another todo (e.g. pasted notes) are copied, so deleting
        or changing one todo cannot remove the other's image.

        Returns (names, imported, failed): failed are the indices of the URLs that were skipped.
        """
        names, imported, failed = [], [], []
        if self._images is None:
            return names, imported, list(range(len(urls or [])))
        keep = set(keep_names)
        for index, url in enumerate(urls or []):
            name = self._images.stored_name(url)
            if name is not None and name in keep:
                names.append(name)
                continue
            try:
                name = self._images.import_file(url)
            except (OSError, ValueError):
                failed.append(index)  # unreadable or unsupported file: skip it
                continue
            imported.append(name)
            names.append(name)
        return names, imported, failed

    @Slot(int, "QVariantMap", result=int)
    def save(self, todo_id, data):
        """Add (todo_id < 0) or update a todo from the details page. Returns its id, or -1.

        Notes mark each image's place with an OBJECT character, in the order of data["images"].
        """
        values = {key: data.get(key) for key in _FIELDS}
        row = self._row_of(todo_id)
        if todo_id >= 0 and (row < 0 or self._locked(self._items[row])):
            return -1
        old = self._items[row] if row >= 0 else None
        old_images = old.images if old else []
        names, imported, failed = self._store_images(values["images"], old_images)
        notes = align_notes(drop_markers(values["notes"] or "", failed), len(names))
        # Without a format (callers that do not know it) the stored one is kept.
        notes_format = (None if values["notesFormat"] is None
                        else drop_format_markers(values["notes"] or "", values["notesFormat"] or "", failed))
        fields = {
            "due_date": values["dueDate"] or None,
            "due_time": values["dueTime"] or None,
            "urgent": bool(values["urgent"]),
            "repeat": bool(values["repeat"]),
            "repeat_unit": values["repeatUnit"] or (old.repeat_unit if old else "day"),
            "repeat_every": int(values["repeatEvery"] or (old.repeat_every if old else 1)),
            "location": (values["location"] or "").strip(),
            "images": names,
            # Unchanged when the caller does not say (new todos can be completed).
            "achievable": (bool(values["achievable"]) if values["achievable"] is not None
                           else old.achievable if old else True),
        }
        if fields["repeat_unit"] == "year":
            fields["repeat_every"] = 1
        try:
            fields = self._with_schedule(old, fields, data.get("repeatStart") or None)
        except ValueError:
            self._delete_images(imported)
            return -1
        if todo_id < 0:
            todo = self.add(values["title"] or "", notes, notes_format=notes_format or "", **fields)
            saved_id = todo.id if todo else -1
        else:
            ok = self.update(todo_id, values["title"] or "", notes, notes_format=notes_format, **fields)
            saved_id = todo_id if ok else -1
            if ok:
                self._mark_modified(old)
        if saved_id < 0:
            self._delete_images(imported)
        else:
            self._delete_images(set(old_images) - set(names))
        return saved_id

    def _mark_modified(self, old: Todo) -> None:
        """Records the modification time (Todo.modified_at) when a save changed the todo."""
        row = self._row_of(old.id)
        if row < 0:
            return
        new = self._items[row]
        if dataclasses.replace(new, modified_at=None) == dataclasses.replace(old, modified_at=None):
            return  # saved without changes
        if self._repo.set_modified(old.id):
            self._items[row] = self._repo.get(old.id)
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [self.ModifiedAtRole])

    @Slot(int, str, str, bool, result=bool)
    def setReminder(self, todo_id, due_date, due_time, urgent):
        """Change only the date, time and urgency of a todo ("" clears the date or time)."""
        return self._user_change(todo_id, due_date=due_date or None, due_time=due_time or None,
                                 urgent=bool(urgent))

    @Slot(int, bool, result=bool)
    def setRepeat(self, todo_id, repeat):
        """Turn repeat on (with the todo's last repeat rule, daily by default) or off."""
        return self._user_change(todo_id, repeat=bool(repeat))

    @Slot(int, str, int, str, result=bool)
    def setRepeatRule(self, todo_id, unit, every, start=""):
        """Repeat every `every` "minute"s, "hour"s or "day"s, or every "year" (every is then 1);
        unit "" turns repeat off. Minute / hour repeats start at `start` ("YYYY-MM-DD HH:MM", in the
        future; "" keeps the current schedule, see _with_schedule)."""
        if not unit:
            return self._user_change(todo_id, repeat=False)
        return self._user_change(todo_id, start=start or None, repeat=True, repeat_unit=unit,
                                 repeat_every=1 if unit == "year" else every)

    @Slot(int, bool, result=bool)
    def setExpanded(self, todo_id, expanded):
        """Remember whether the todo's row shows its notes in the list (see ExpandedRole). Allowed
        for locked todos too: it is how the row is shown, not a change of the todo. Kept on this
        device only: it is not synced to the server, and does not trigger a sync (see
        SyncService._on_data_changed)."""
        row = self._row_of(todo_id)
        if row < 0 or not self._repo.set_expanded(todo_id, bool(expanded)):
            return False
        self._items[row] = self._repo.get(todo_id)
        idx = self.index(row)
        self.dataChanged.emit(idx, idx, [self.ExpandedRole])
        return True

    def _locked(self, todo: Todo) -> bool:
        """Completed on an earlier day (never in test mode), or a day carried over by an older
        version: kept as a record, so it can no longer be changed, completed or reopened (only
        viewed, copied or deleted)."""
        if todo.carried:
            return True
        done_day = todo.done_date or todo.due_date
        return (not self._test_mode and todo.done and bool(done_day)
                and done_day < self._today.isoformat())

    def _user_change(self, todo_id: int, start: Optional[str] = None, **changes) -> bool:
        """A change made by the user: not for locked todos; may (re)start a minute / hour repeat's
        schedule."""
        row = self._row_of(todo_id)
        if row < 0 or self._locked(self._items[row]):
            return False
        try:
            return self._change(todo_id, schedule=True, start=start, **changes)
        except ValueError:
            return False

    def _change(self, todo_id: int, schedule: bool = False, start: Optional[str] = None, **changes) -> bool:
        """Update some fields of a todo, keeping the others. schedule: changes from the user, which
        may (re)start a minute / hour repeat's schedule (see _with_schedule)."""
        row = self._row_of(todo_id)
        if row < 0:
            return False
        t = self._items[row]
        fields = dict(due_date=t.due_date, due_time=t.due_time, urgent=t.urgent, location=t.location,
                      images=t.images, repeat=t.repeat, repeat_unit=t.repeat_unit,
                      repeat_every=t.repeat_every, repeat_from=t.repeat_from, repeat_at=t.repeat_at,
                      achievable=t.achievable)
        fields.update(changes)
        if schedule:
            fields = self._with_schedule(t, fields, start)
        return self.update(todo_id, t.title, t.notes, **fields)

    def _with_schedule(self, old: Optional[Todo], fields: Dict, start: Optional[str] = None) -> Dict:
        """Schedule of a minute / hour repeat, as fields for the repository.

        It starts at `start` ("YYYY-MM-DD HH:MM", must be in the future: ValueError otherwise), which
        is also its first point. Without a start (or with the current next point) the schedule is
        kept, unless the rule changes or the alarm is set to a new time: then it starts at the alarm
        when that is in the future, otherwise one interval from now. A todo with an alarm keeps the
        alarm at the next point. Other todos have no schedule.
        """
        fields = dict(fields)
        unit, every = fields.get("repeat_unit", "day"), int(fields.get("repeat_every", 1))
        if not fields.get("repeat"):
            fields["repeat_from"] = fields["repeat_at"] = None
            return fields
        if unit not in SHORT_UNITS:
            # Every N days / every year: the period counts from a day (see period_anchor), kept
            # while the rule and the todo's day stay (a carried-over day keeps its period); a new
            # rule or day starts the period afresh.
            fields["repeat_at"] = None
            keep = (old is not None and old.repeat and old.repeat_from is not None
                    and (old.repeat_unit, old.repeat_every) == (unit, every)
                    and fields.get("due_date") == old.due_date)
            fields["repeat_from"] = (old.repeat_from if keep
                                     else f"{fields['due_date']} 00:00" if fields.get("due_date") else None)
            return fields
        now = datetime.now().replace(second=0, microsecond=0)
        due = None
        if fields.get("due_date") and fields.get("due_time"):
            due = datetime.fromisoformat(f"{fields['due_date']}T{fields['due_time']}")
        same_rule = (old is not None and old.repeat and old.repeat_at is not None
                     and (old.repeat_unit, old.repeat_every) == (unit, every))
        if start is not None and not (same_rule and start == old.repeat_at):
            first = _parse_stamp(start)
            if first <= now:
                raise ValueError(f"start time has passed: {start}")
            first_at = last_from = first
        else:
            alarm_moved = old is None or (fields.get("due_date"), fields.get("due_time")) != (old.due_date, old.due_time)
            if same_rule and not (alarm_moved and due is not None):
                fields["repeat_from"], fields["repeat_at"] = old.repeat_from, old.repeat_at
                return fields
            if due is not None and due > now:
                last_from = first_at = due
            else:
                last_from, first_at = now, now + repeat_step(unit, every)
        fields["repeat_from"], fields["repeat_at"] = _stamp(last_from), _stamp(first_at)
        if due is not None:
            fields["due_date"], fields["due_time"] = first_at.date().isoformat(), first_at.strftime("%H:%M")
        else:
            fields["due_date"] = last_from.date().isoformat()
        return fields

    @Slot(int, str, result=int)
    def copyTo(self, todo_id, day):
        """Copy of a todo on `day` ("YYYY-MM-DD", today or later), not completed; e.g. to do a past
        task again. Keeps its notes (with copies of the images), location and repeat rule, and its
        alarm time if that is still ahead. Returns the copy's id, or -1."""
        row = self._row_of(todo_id)
        try:
            target = date.fromisoformat(day)
        except (TypeError, ValueError):
            return -1
        if row < 0 or target < self._today:
            return -1
        t = self._items[row]
        due_time = t.due_time
        if due_time and datetime.fromisoformat(f"{day}T{due_time}") <= datetime.now():
            due_time = None
        names, failed = self._copy_images(t)
        notes = drop_markers(align_notes(t.notes, len(t.images)), failed)
        notes_format = drop_format_markers(align_notes(t.notes, len(t.images)), t.notes_format, failed)
        fields = self._with_schedule(None, dict(
            due_date=day, due_time=due_time, urgent=t.urgent, location=t.location, images=names,
            repeat=t.repeat, repeat_unit=t.repeat_unit, repeat_every=t.repeat_every,
            achievable=t.achievable))
        copy = self.add(t.title, notes, notes_format=notes_format, **fields)
        if copy is None:
            self._delete_images(names)
            return -1
        return copy.id

    def _copy_images(self, todo: Todo) -> Tuple[List[str], List[int]]:
        """New files with the todo's images; returns their names and the indices that failed."""
        names, failed = [], []
        for index, name in enumerate(todo.images):
            try:
                names.append(self._images.import_file(str(self._images.path(name))))
            except (AttributeError, OSError, ValueError):
                failed.append(index)  # no image store, or the file is gone
        return names, failed

    @Slot(int, bool, result=bool)
    def setDone(self, todo_id, done):
        row = self._row_of(todo_id)
        if row < 0:
            return False
        if self._items[row].plain and done:
            return False  # a todo that cannot be completed
        if self._items[row].done == bool(done):
            return True  # nothing to change; keeps the completion / reopening time
        if self._locked(self._items[row]):
            return False
        # Completing or reopening is a change to the todo, so it also updates the Modified time.
        return self._set_done(todo_id, done, reopened=not done, mark_modified=True)

    def _set_done(self, todo_id: int, done: bool, day: Optional[date] = None,
                  done_at: Optional[str] = None, reopened: bool = False,
                  mark_modified: bool = False) -> bool:
        row = self._row_of(todo_id)
        if row < 0 or not self._repo.set_done(todo_id, done, day, done_at, reopened):
            return False
        if mark_modified:
            self._repo.set_modified(todo_id)
        old = self._items[row]
        self._items[row] = self._repo.get(todo_id)
        roles = []
        if old.done != done or old.reopened_at != self._items[row].reopened_at:
            roles = [self.DoneRole, self.DoneAtRole, self.ReopenedAtRole]
        if old.delay_times != self._items[row].delay_times:
            roles.append(self.DelayTimesRole)
        if mark_modified and old.modified_at != self._items[row].modified_at:
            roles.extend([self.ModifiedAtRole, self.HasModifiedRole])
        if roles:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, roles)
        return True

    def roll_repeats(self, today: Optional[date] = None, now: Optional[datetime] = None) -> int:
        """Start repeating todos afresh. Run at startup and every minute. Returns the number of todos
        changed.

        Every N days / every year:
        - Completed, on a day before today (and not before its own date): moved to its next
          occurrence after the day it was completed (counted from its period's day, see
          period_anchor, so the days it was carried over do not shift the period), uncompleted,
          keeping its settings (alarm time, ...). The completed occurrence stays as a completed,
          non-repeating copy (with copies of its images) from its date to the day it was completed.
        - Not completed: stays the same todo, shown day after day until it is completed (see
          shown_until); on its period's days it is that day's occurrence.
        - Without a date: uncompleted again once its period has passed since it was completed,
          leaving a completed copy on that day.
        Every N minutes / hours: at each point of its schedule (see _with_schedule) uncompleted
        again. No copies.
        """
        today_date = today or date.today()
        today_text = today_date.isoformat()
        self._set_today(today_date)
        changed = 0
        for item in list(self._items):
            if not item.repeat or item.carried:
                continue
            if item.repeat_unit in SHORT_UNITS:
                changed += self._roll_short(item, now or datetime.now())
            elif item.due_date:
                if not item.done:
                    continue
                last = max(item.done_date or item.due_date, item.due_date)
                if last >= today_text:
                    continue
                self._add_day_copy(item, item.due_date, done=True)
                anchor = period_anchor(item)
                after = date.fromisoformat(last) + timedelta(days=1)
                next_day = date.fromisoformat(anchor)
                if next_day < after:
                    next_day, _ = next_occurrence(next_day, item.repeat_unit, item.repeat_every, after)
                if self._change(item.id, due_date=next_day.isoformat(), repeat_from=f"{anchor} 00:00"):
                    self._set_done(item.id, False)
                    changed += 1
            elif item.done:
                if item.done_date:  # older versions did not record the day
                    done_day = date.fromisoformat(item.done_date)
                    due_again = (add_years(done_day, 1) if item.repeat_unit == "year"
                                 else done_day + timedelta(days=item.repeat_every))
                    if due_again > today_date:
                        continue
                    self._add_day_copy(item, item.done_date, done=True)
                self._set_done(item.id, False)
                changed += 1
        return changed

    def _roll_short(self, item: Todo, now: datetime) -> int:
        """A minute / hour repeat reaching the next point of its schedule; returns 1 if changed."""
        if item.repeat_at is None:  # no schedule yet (e.g. set up by an older version)
            return int(self._change(item.id, schedule=True))
        next_at = _parse_stamp(item.repeat_at)
        if now < next_at:
            return 0
        step = repeat_step(item.repeat_unit, item.repeat_every)
        skipped = (now - next_at) // step
        start = _parse_stamp(item.repeat_from) if item.repeat_from else next_at - step
        # The occurrence ending now counts only if it had started (the schedule may begin at a
        # future alarm).
        next_at += (skipped + 1) * step
        changes = {"repeat_at": _stamp(next_at)}
        if item.due_time:  # the alarm rings at every point
            changes.update(due_date=next_at.date().isoformat(), due_time=next_at.strftime("%H:%M"))
        else:
            changes["due_date"] = (next_at - step).date().isoformat()
        if not self._change(item.id, **changes):
            return 0
        self._set_done(item.id, False)
        return 1

    def _set_today(self, today: date) -> None:
        """Remember the current day (used for locked records and date views). A new day changes
        where uncompleted todos show (see shown_until) and their delays, so every row is updated."""
        if today != self._today:
            self._today = today
            if self._items:
                self.dataChanged.emit(self.index(0), self.index(len(self._items) - 1),
                                      [self.LastDayRole, self.DelayTimesRole])

    def today(self) -> date:
        return self._today

    def _refresh(self, todo_id: int, changed: bool = True) -> None:
        """Reload a todo the repository changed, and tell the views."""
        row = self._row_of(todo_id)
        if changed and row >= 0:
            self._items[row] = self._repo.get(todo_id)
            idx = self.index(row)
            self.dataChanged.emit(idx, idx)

    def _add_day_copy(self, item: Todo, day: str, done: bool) -> None:
        """Completed, non-repeating copy of a repeating todo's occurrence: from its date `day` to
        the day it was completed (the repeating todo then moves on, see roll_repeats)."""
        names, failed = self._copy_images(item)
        notes = drop_markers(align_notes(item.notes, len(item.images)), failed)
        copy = self.add(item.title, notes, due_date=day,
                        due_time=item.due_time if day == item.due_date else None,
                        urgent=item.urgent, location=item.location, images=names, carried=not done,
                        achievable=item.achievable,
                        notes_format=drop_format_markers(align_notes(item.notes, len(item.images)),
                                                         item.notes_format, failed),
                        copied_from=item.copied_from if item.copied_from is not None else item.id)
        if copy is None:
            self._delete_images(names)
        elif done:
            done_day = max(item.done_date or day, day)
            self._set_done(copy.id, True, date.fromisoformat(done_day), item.done_at)
            stamp = item.modified_at or item.done_at or item.done_date
            if stamp:
                self._refresh(copy.id, self._repo.set_modified(copy.id, stamp))

    @Slot(int, result=bool)
    def remove(self, todo_id):
        """Move to the trash (see restore() and emptyTrash())."""
        row = self._row_of(todo_id)
        if row < 0 or not self._repo.trash(todo_id):
            return False
        self.beginRemoveRows(QModelIndex(), row, row)
        del self._items[row]
        self.endRemoveRows()
        self.trashChanged.emit()
        return True

    @Slot(int, bool, result=bool)
    def restore(self, todo_id, to_today):
        """Take a todo out of the trash: on its own date, as it was, or moved to today, where it
        counts as created now (and is no longer a day carried over by an older version)."""
        due_date = date.today().isoformat() if to_today else None
        if not self._repo.restore(todo_id, due_date):
            return False
        if to_today:
            self._repo.set_created(todo_id)
            self._repo.set_carried(todo_id, False)
        todo = self._repo.get(todo_id)
        # Back at its place in the (id ordered) list.
        row = next((i for i, item in enumerate(self._items) if item.id > todo_id), len(self._items))
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.insert(row, todo)
        self.endInsertRows()
        self.trashChanged.emit()
        return True

    @Slot(result=int)
    def emptyTrash(self):
        """Permanently delete the todos in the trash and their images."""
        removed = self._repo.empty_trash()
        for todo in removed:
            self._delete_images(todo.images)
        if removed:
            self.trashChanged.emit()
        return len(removed)


class TrashModel(QAbstractListModel):
    """Todos in the trash (most recently deleted first), for the trash page."""

    IdRole = Qt.UserRole + 1
    TitleRole = Qt.UserRole + 2
    DueDateRole = Qt.UserRole + 3
    DueTimeRole = Qt.UserRole + 4
    DoneRole = Qt.UserRole + 5
    DeletedAtRole = Qt.UserRole + 6

    countChanged = Signal()

    def __init__(self, todos: TodoListModel, repo: TodoRepository, parent=None):
        super().__init__(parent)
        self._repo = repo
        self._items = repo.list_deleted()
        todos.trashChanged.connect(self.reload)

    def _get_count(self) -> int:
        return len(self._items)

    count = Property(int, _get_count, notify=countChanged)

    def reload(self) -> None:
        self.beginResetModel()
        self._items = self._repo.list_deleted()
        self.endResetModel()
        self.countChanged.emit()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        item = self._items[index.row()]
        if role == self.IdRole:
            return item.id
        if role in (self.TitleRole, Qt.DisplayRole):
            return item.title
        if role == self.DueDateRole:
            return item.due_date or ""
        if role == self.DueTimeRole:
            return item.due_time or ""
        if role == self.DoneRole:
            return item.done
        if role == self.DeletedAtRole:
            return item.deleted_at or ""
        return None

    def roleNames(self):
        return {
            self.IdRole: QByteArray(b"todoId"),
            self.TitleRole: QByteArray(b"title"),
            self.DueDateRole: QByteArray(b"dueDate"),
            self.DueTimeRole: QByteArray(b"dueTime"),
            self.DoneRole: QByteArray(b"done"),
            self.DeletedAtRole: QByteArray(b"deletedAt"),
        }


class TodoFilterModel(QAbstractProxyModel):
    """Todos shown on one day (date "YYYY-MM-DD"; a todo shows on every day from its date until
    it is completed, see shown_until), or all todos for "" (without days carried over by older
    versions); completed ones only with showCompleted. The order is the manual one (drag and
    drop, see TodoListModel.move_row).

    A flat filter instead of a QSortFilterProxyModel: that one passes a moved row on as a layout
    change, which makes QML views recreate every row (and drop the row being dragged); here a
    moved row stays a moved row, so the views keep their rows and animate the move."""

    showCompletedChanged = Signal()
    dateChanged = Signal()

    def __init__(self, source: TodoListModel, parent=None):
        super().__init__(parent)
        self._show_completed = False
        self._date = ""
        self._rows: List[int] = []  # the source rows shown, in the manual order
        self._drag_visible_ids: Optional[List[int]] = None
        self.setSourceModel(source)
        self._rows = self._accepted_rows()
        source.rowsInserted.connect(self._source_rows_inserted)
        source.rowsAboutToBeRemoved.connect(self._source_rows_about_to_be_removed)
        source.rowsRemoved.connect(self._source_rows_removed)
        source.rowsMoved.connect(self._source_rows_moved)
        source.dataChanged.connect(self._source_data_changed)
        source.modelReset.connect(self._source_reset)
        source.layoutChanged.connect(self._source_reset)

    # --- QAbstractProxyModel ---

    def index(self, row, column=0, parent=QModelIndex()):
        if parent.isValid() or not (0 <= row < len(self._rows)) or column != 0:
            return QModelIndex()
        return self.createIndex(row, column)

    def parent(self, index=QModelIndex()):
        return QModelIndex()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 1

    def hasChildren(self, parent=QModelIndex()):
        return not parent.isValid() and bool(self._rows)

    def sibling(self, row, column, index):
        return self.index(row, column)

    def mapToSource(self, proxy_index):
        if not proxy_index.isValid() or not (0 <= proxy_index.row() < len(self._rows)):
            return QModelIndex()
        return self.sourceModel().index(self._rows[proxy_index.row()], 0)

    def mapFromSource(self, source_index):
        if not source_index.isValid():
            return QModelIndex()
        row = self._proxy_row(source_index.row())
        return self.createIndex(row, 0) if row >= 0 else QModelIndex()

    # --- keeping the rows in step with the source (in the manual order) ---

    def _position(self, rows: List[int], source_row: int) -> int:
        """Where source_row goes among rows."""
        return bisect.bisect_left(rows, source_row)

    def _proxy_row(self, source_row: int) -> int:
        row = bisect.bisect_left(self._rows, source_row)
        return row if row < len(self._rows) and self._rows[row] == source_row else -1

    def _accepted_rows(self) -> List[int]:
        return [row for row in range(self.sourceModel().rowCount())
                if self.filterAcceptsRow(row, QModelIndex())]

    def _insert(self, source_row: int) -> None:
        row = self._position(self._rows, source_row)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.insert(row, source_row)
        self.endInsertRows()

    def _remove(self, row: int) -> None:
        self.beginRemoveRows(QModelIndex(), row, row)
        del self._rows[row]
        self.endRemoveRows()

    def _source_rows_inserted(self, parent, first, last) -> None:
        count = last - first + 1
        self._rows = [row + count if row >= first else row for row in self._rows]
        for source_row in range(first, last + 1):
            if self.filterAcceptsRow(source_row, QModelIndex()):
                self._insert(source_row)

    def _source_rows_about_to_be_removed(self, parent, first, last) -> None:
        for row in reversed(range(len(self._rows))):
            if first <= self._rows[row] <= last:
                self._remove(row)

    def _source_rows_removed(self, parent, first, last) -> None:
        count = last - first + 1
        self._rows = [row - count if row > last else row for row in self._rows]

    def _source_rows_moved(self, parent, start, end, destination, dest_row) -> None:
        count = end - start + 1
        new_start = dest_row if dest_row < start else dest_row - count

        def moved(row: int) -> int:
            if start <= row <= end:
                return row - start + new_start
            if dest_row <= row < start:
                return row + count
            if end < row < dest_row:
                return row - count
            return row

        block = [row for row, source_row in enumerate(self._rows) if start <= source_row <= end]
        new_rows = sorted(moved(row) for row in self._rows)
        if block:
            # The moved rows are next to each other here too; the others keep their order, so the
            # block lands after the `before` other rows that now come ahead of it.
            before = sum(1 for row in new_rows if row < new_start)
            first, last = block[0], block[-1]
            if before != first:
                target = before if before < first else before + len(block)
                self.beginMoveRows(QModelIndex(), first, last, QModelIndex(), target)
                self._rows = new_rows
                self.endMoveRows()
                return
        self._rows = new_rows

    def _source_data_changed(self, top_left, bottom_right, roles=()) -> None:
        for source_row in range(top_left.row(), bottom_right.row() + 1):
            row = self._proxy_row(source_row)
            accepted = self.filterAcceptsRow(source_row, QModelIndex())
            if row >= 0 and not accepted:
                self._remove(row)
            elif row < 0 and accepted:
                self._insert(source_row)
            elif row >= 0:
                index = self.index(row, 0)
                self.dataChanged.emit(index, index, list(roles or []))

    def _source_reset(self, *args) -> None:
        self.beginResetModel()
        self._rows = self._accepted_rows()
        self.endResetModel()

    def _refilter(self, apply) -> None:
        """Change a filter setting; rows leave and enter one by one (the views keep the rest)."""
        apply()
        accepted = set(self._accepted_rows())
        for row in reversed(range(len(self._rows))):
            if self._rows[row] not in accepted:
                self._remove(row)
        shown = set(self._rows)
        for source_row in sorted(accepted - shown):
            self._insert(source_row)

    def _get_show_completed(self) -> bool:
        return self._show_completed

    def _set_show_completed(self, value: bool) -> None:
        if value == self._show_completed:
            return
        self._refilter(lambda: setattr(self, "_show_completed", value))
        self.showCompletedChanged.emit()

    showCompleted = Property(
        bool, _get_show_completed, _set_show_completed, notify=showCompletedChanged
    )

    def _get_date(self) -> str:
        return self._date

    def _set_date(self, value: str) -> None:
        value = value or ""
        if value == self._date:
            return
        self._refilter(lambda: setattr(self, "_date", value))
        self.dateChanged.emit()

    date = Property(str, _get_date, _set_date, notify=dateChanged)

    @Slot()
    def beginDrag(self):
        """A row was picked up in this view: do not sync the intermediate order."""
        source = self.sourceModel()
        if source is not None:
            self._drag_visible_ids = [
                source.data(source.index(row, 0), TodoListModel.IdRole)
                for row in self._rows
            ]
            source.begin_drag()

    @Slot()
    def endDrag(self):
        """The dragged row was dropped: sync the final order once."""
        source = self.sourceModel()
        if source is None:
            return
        if self._drag_visible_ids is not None:
            current_ids = [
                source.data(source.index(row, 0), TodoListModel.IdRole)
                for row in self._rows
            ]
            if current_ids == self._drag_visible_ids:
                source.restore_drag_order()
            self._drag_visible_ids = None
        source.end_drag()

    @Slot(int, int, result=bool)
    def moveRow(self, from_row, to_row):
        """Move a row of this view to another position (drag and drop); the order is saved."""
        if not (0 <= from_row < self.rowCount()) or not (0 <= to_row < self.rowCount()):
            return False
        source = self.sourceModel()
        from_source = self.mapToSource(self.index(from_row, 0)).row()
        to_source = self.mapToSource(self.index(to_row, 0)).row()
        return source.move_row(from_source, to_source)

    @Slot(int, int, result=bool)
    def moveTodoToRow(self, todo_id, to_row):
        """Move a todo (by id) to row `to_row` of this view (drag and drop); the order is saved."""
        source = self.sourceModel()
        from_row = source.row_of(todo_id)
        if from_row < 0 or not (0 <= to_row < self.rowCount()):
            return False
        if self.mapFromSource(source.index(from_row, 0)).row() < 0:
            return False  # not in this view
        to_source = self.mapToSource(self.index(to_row, 0)).row()
        return source.move_row(from_row, to_source)

    def filterAcceptsRow(self, source_row, source_parent):
        source = self.sourceModel()
        index = source.index(source_row, 0, source_parent)
        if self._date:
            # Every day of the todo's span: its date, and the days it was carried over to.
            due = source.data(index, TodoListModel.DueDateRole)
            if not due or not due <= self._date <= source.data(index, TodoListModel.LastDayRole):
                return False
        elif source.data(index, TodoListModel.CarriedRole):
            return False
        return self._show_completed or not source.data(index, TodoListModel.DoneRole)
