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
from .note_links import migrate_links
from .notes import (
    OBJECT,
    align_notes,
    display_size,
    drop_format_markers,
    drop_markers,
    segments,
)
from .storage import PRIORITY_NORMAL, REPEAT_LIMITS, Todo, TodoRepository

# Keys used by QML for a todo's editable fields (see get()/save()).
_FIELDS = ("title", "notes", "notesFormat", "dueDate", "dueTime", "urgent", "repeat", "repeatUnit",
           "repeatEvery", "priority", "location", "images", "diary", "address", "startTime", "endTime")
# Repeat units that run on a fixed schedule within the day (see TodoListModel.roll_repeats).
SHORT_UNITS = ("minute", "hour")
_STAMP = "%Y-%m-%d %H:%M"

# Only URL-safe ASCII, so adjacent CJK text is not swallowed into the link.
_URL_RE = re.compile(r"(?:https?://|www\.)[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?)'"
# Link target of an inline image in the expanded notes; followed by the image's index.
IMAGE_LINK = "ctod-image:"
PREVIEW_IMAGE_HEIGHT = 18

# (url, width, height) of an image shown inline in notes.
InlineImage = Tuple[str, int, int]


def _linkify(text: str, link_style: str = "") -> str:
    """HTML-escaped text with URLs turned into links."""
    parts = []
    pos = 0
    style = f' style="{link_style}"' if link_style else ""
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(_TRAILING_PUNCTUATION)
        href = url if url.lower().startswith("http") else "http://" + url
        parts.append(html.escape(text[pos:match.start()]))
        parts.append(f'<a href="{html.escape(href, quote=True)}"{style}>{html.escape(url)}</a>')
        pos = match.start() + len(url)
    parts.append(html.escape(text[pos:]))
    return "".join(parts)


def _with_images(text: str, images: Sequence[InlineImage], link_style: str, image_tag) -> str:
    parts = align_notes(text, len(images)).split(OBJECT)
    out = []
    for i, part in enumerate(parts):
        out.append(_linkify(part, link_style))
        if i < len(images):
            out.append(image_tag(i, *images[i]))
    return "".join(out)


def linkify(text: str, images: Sequence[InlineImage] = ()) -> str:
    """Notes as StyledText (used for the one-line preview): line breaks kept, URLs as links,
    images as small inline pictures."""
    def tag(_i, url, width, height):
        w = max(1, round(width * PREVIEW_IMAGE_HEIGHT / height))
        return (f'<img src="{html.escape(url, quote=True)}" width="{w}" '
                f'height="{PREVIEW_IMAGE_HEIGHT}" align="middle">')
    return _with_images(text, images, "", tag).replace("\n", "<br>")


def notes_rich_text(text: str, images: Sequence[InlineImage] = (), fmt: str = "") -> str:
    """Notes as RichText that keeps tabs, indentation and line breaks exactly as typed, with the
    images inline where they are in the text (each linked to IMAGE_LINK + index), and the links
    of fmt (see notes.parse_format); links are not coloured or underlined."""
    def tag(i, url, width, height):
        return (f'<a href="{IMAGE_LINK}{i}"><img src="{html.escape(url, quote=True)}" '
                f'width="{width}" height="{height}"></a>')
    text, fmt = migrate_links(text, fmt)
    # The list row shows its notes in this gray; links use the same text colour without underline.
    link_style = "color:#8E8E93;text-decoration:none;"
    if not fmt:
        body = _with_images(text, images, link_style, tag)
        return f'<div style="white-space:pre-wrap;">{body}</div>'
    text = align_notes(text, len(images))
    out = []
    image = 0
    for start, end, href in segments(text, fmt):
        parts = text[start:end].split(OBJECT)
        for i, part in enumerate(parts):
            if part and href:
                out.append(f'<a href="{html.escape(href, quote=True)}" '
                           f'style="{link_style}">{html.escape(part)}</a>')
            elif part:
                out.append(_linkify(part, link_style))
            if i < len(parts) - 1:
                if image < len(images):
                    out.append(tag(image, *images[image]))
                image += 1
    return f'<div style="white-space:pre-wrap;">{"".join(out)}</div>'


def start_time(todo: Todo) -> str:
    """"HH:MM" the todo starts on its day: the chosen time, or else when it was created if that was
    on its day (or it has none), or else 09:00 (e.g. created for a later day)."""
    if todo.start_time:
        return todo.start_time
    if not todo.due_date or todo.due_date == todo.created_at[:10]:
        return todo.created_at[11:16]
    return DAY_START


# Where a todo without a chosen time starts on a day other than the one it was created on, and
# when a todo carried over to today counts as created.
DAY_START = "09:00"


def delay_days(todo: Todo, today: date) -> int:
    """Days an uncompleted todo has been put off: since its day (the creation day without a date),
    or, for a repeating todo, the occurrences in a row it was not completed."""
    if todo.done or todo.carried:
        return 0
    if todo.repeat:
        return todo.missed_days
    start = todo.due_date or todo.created_at[:10]
    try:
        return max(0, (today - date.fromisoformat(start)).days)
    except ValueError:
        return 0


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


def _stamp(moment: datetime) -> str:
    return moment.strftime(_STAMP)


def _parse_stamp(text: str) -> datetime:
    return datetime.strptime(text, _STAMP)


class TodoListModel(QAbstractListModel):
    IdRole = Qt.UserRole + 1
    TitleRole = Qt.UserRole + 2
    NotesRole = Qt.UserRole + 3
    DoneRole = Qt.UserRole + 4
    DueDateRole = Qt.UserRole + 5
    DueTimeRole = Qt.UserRole + 6
    UrgentRole = Qt.UserRole + 7
    LocationRole = Qt.UserRole + 8
    NotesHtmlRole = Qt.UserRole + 9
    ImagesRole = Qt.UserRole + 10
    NotesRichRole = Qt.UserRole + 11
    RepeatRole = Qt.UserRole + 12
    PriorityRole = Qt.UserRole + 13
    CreatedDateRole = Qt.UserRole + 14
    MissedDaysRole = Qt.UserRole + 15
    CarriedRole = Qt.UserRole + 16
    DelayDaysRole = Qt.UserRole + 17
    DoneAtRole = Qt.UserRole + 18
    ReopenedAtRole = Qt.UserRole + 19
    CreatedAtRole = Qt.UserRole + 20
    RepeatUnitRole = Qt.UserRole + 21
    RepeatEveryRole = Qt.UserRole + 22
    RepeatAtRole = Qt.UserRole + 23
    DiaryRole = Qt.UserRole + 24
    AddressRole = Qt.UserRole + 25
    SortIndexRole = Qt.UserRole + 26
    # "HH:MM" the todo starts / ends on its day; without a chosen time, its creation time.
    StartTimeRole = Qt.UserRole + 27
    EndTimeRole = Qt.UserRole + 28
    # "YYYY-MM-DD HH:MM" the todo was last changed on the details page (its creation time if never).
    ModifiedAtRole = Qt.UserRole + 29
    # Whether the row shows its notes (remembered per todo; without a choice: when it has notes).
    ExpandedRole = Qt.UserRole + 30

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
        """Tasks on `day` ("YYYY-MM-DD"): how many there are ("total") and how many are done
        ("done"). Diary and address entries are not tasks."""
        total = done = 0
        for item in self._items:
            if item.due_date == day and not item.plain:
                total += 1
                done += 1 if item.done else 0
        return {"total": total, "done": done}

    def _get_due_days(self) -> Dict[str, bool]:
        """"YYYY-MM-DD" of every day with todos -> whether all of that day's todos are done.
        Diary and address entries are not tasks, so they do not count (see diaryDays)."""
        days: Dict[str, bool] = {}
        for item in self._items:
            if item.due_date and not item.plain:
                days[item.due_date] = days.get(item.due_date, True) and item.done
        return days

    dueDays = Property("QVariantMap", _get_due_days, notify=dueDaysChanged)

    def _get_diary_days(self) -> Dict[str, bool]:
        """"YYYY-MM-DD" of every day with diary entries."""
        return {item.due_date: True for item in self._items if item.due_date and item.diary}

    diaryDays = Property("QVariantMap", _get_diary_days, notify=dueDaysChanged)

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
        if role == self.NotesHtmlRole:
            return linkify(item.notes, self._inline_images(item))
        if role == self.ImagesRole:
            return self._image_urls(item)
        if role == self.NotesRichRole:
            return notes_rich_text(item.notes, self._inline_images(item), item.notes_format)
        if role == self.RepeatRole:
            return item.repeat
        if role == self.PriorityRole:
            return item.priority
        if role == self.CreatedDateRole:
            return item.created_at[:10]
        if role == self.MissedDaysRole:
            return item.missed_days
        if role == self.CarriedRole:
            return item.carried
        if role == self.DelayDaysRole:
            return delay_days(item, self._today)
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
        if role == self.DiaryRole:
            return item.diary
        if role == self.AddressRole:
            return item.address
        if role == self.SortIndexRole:
            return item.sort_index
        if role == self.StartTimeRole:
            return start_time(item)
        if role == self.EndTimeRole:
            return item.end_time or start_time(item)
        if role == self.ModifiedAtRole:
            return item.modified_at or item.created_at[:16].replace("T", " ")
        if role == self.ExpandedRole:
            return item.expanded if item.expanded is not None else bool(item.notes)
        return None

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
            self.NotesHtmlRole: QByteArray(b"notesHtml"),
            self.ImagesRole: QByteArray(b"images"),
            self.NotesRichRole: QByteArray(b"notesRich"),
            self.RepeatRole: QByteArray(b"repeat"),
            self.PriorityRole: QByteArray(b"priority"),
            self.CreatedDateRole: QByteArray(b"createdDate"),
            self.MissedDaysRole: QByteArray(b"missedDays"),
            self.CarriedRole: QByteArray(b"carried"),
            self.DelayDaysRole: QByteArray(b"delayDays"),
            self.DoneAtRole: QByteArray(b"doneAt"),
            self.ReopenedAtRole: QByteArray(b"reopenedAt"),
            self.CreatedAtRole: QByteArray(b"createdAt"),
            self.RepeatUnitRole: QByteArray(b"repeatUnit"),
            self.RepeatEveryRole: QByteArray(b"repeatEvery"),
            self.RepeatAtRole: QByteArray(b"repeatAt"),
            self.DiaryRole: QByteArray(b"diary"),
            self.AddressRole: QByteArray(b"address"),
            self.SortIndexRole: QByteArray(b"sortIndex"),
            self.StartTimeRole: QByteArray(b"startTime"),
            self.EndTimeRole: QByteArray(b"endTime"),
            self.ModifiedAtRole: QByteArray(b"modifiedAt"),
            self.ExpandedRole: QByteArray(b"expanded"),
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

    def move_row(self, from_row: int, to_row: int) -> bool:
        """Move a todo to another position (drag and drop); the order is saved."""
        if not (0 <= from_row < len(self._items)) or not (0 <= to_row < len(self._items)):
            return False
        if from_row == to_row:
            return True
        destination = to_row if to_row < from_row else to_row + 1
        if not self.beginMoveRows(QModelIndex(), from_row, from_row, QModelIndex(), destination):
            return False
        item = self._items.pop(from_row)
        self._items.insert(to_row, item)
        for index, todo in enumerate(self._items):
            todo.sort_index = index + 1
        self.endMoveRows()
        self._repo.set_positions([(todo.id, todo.sort_index) for todo in self._items])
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
            # Text sizes and links in the notes (see notes.parse_format).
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
            "priority": t.priority,
            "lastAlarm": t.last_alarm or "",
            "location": t.location,
            "images": self._image_urls(t),
            "diary": t.diary,
            "address": t.address,
            # The chosen times ("HH:MM"), or "" when none was chosen.
            "startTime": t.start_time or "",
            "endTime": t.end_time or "",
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
            "priority": int(values["priority"]) if values["priority"] is not None
            else old.priority if old else PRIORITY_NORMAL,
            "location": (values["location"] or "").strip(),
            "images": names,
            "diary": bool(values["diary"]),
            "address": bool(values["address"]),
            # The details page only offers today or later and times ahead (any in test mode).
            "start_time": values["startTime"] or None,
            "end_time": values["endTime"] or None,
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

    @Slot(int, int, result=bool)
    def setPriority(self, todo_id, priority):
        """PRIORITY_LOW (0), PRIORITY_NORMAL (1) or PRIORITY_URGENT (2)."""
        return self._user_change(todo_id, priority=priority)

    @Slot(int, bool, result=bool)
    def setExpanded(self, todo_id, expanded):
        """Remember whether the todo's row shows its notes in the list (see ExpandedRole). Allowed
        for locked todos too: it is how the row is shown, not a change of the todo."""
        row = self._row_of(todo_id)
        if row < 0 or not self._repo.set_expanded(todo_id, bool(expanded)):
            return False
        self._items[row] = self._repo.get(todo_id)
        idx = self.index(row)
        self.dataChanged.emit(idx, idx, [self.ExpandedRole])
        return True

    def _locked(self, todo: Todo) -> bool:
        """Completed on an earlier day (never in test mode), or a carried-over day: kept as a record,
        so it can no longer be changed, completed or reopened (only viewed, copied or deleted)."""
        if todo.carried:
            return True
        return (not self._test_mode and todo.done and bool(todo.due_date)
                and todo.due_date < self._today.isoformat())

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
                      images=t.images, repeat=t.repeat, priority=t.priority, repeat_unit=t.repeat_unit,
                      repeat_every=t.repeat_every, repeat_from=t.repeat_from, repeat_at=t.repeat_at,
                      diary=t.diary, address=t.address, start_time=t.start_time, end_time=t.end_time)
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
        task again. Keeps its notes (with copies of the images), location, priority and repeat rule,
        and its alarm time if that is still ahead. Returns the copy's id, or -1."""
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
            repeat=t.repeat, priority=t.priority, repeat_unit=t.repeat_unit, repeat_every=t.repeat_every,
            diary=t.diary, address=t.address, start_time=t.start_time, end_time=t.end_time))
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

    def _set_missed_days(self, todo_id: int, missed_days: int) -> None:
        row = self._row_of(todo_id)
        if row >= 0 and self._repo.set_missed_days(todo_id, missed_days):
            self._items[row] = self._repo.get(todo_id)
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [self.MissedDaysRole])

    @Slot(int, bool, result=bool)
    def setDone(self, todo_id, done):
        row = self._row_of(todo_id)
        if row < 0:
            return False
        if self._items[row].plain and done:
            return False  # a diary or address entry cannot be completed
        if self._items[row].done == bool(done):
            return True  # nothing to change; keeps the completion / reopening time
        if self._locked(self._items[row]):
            return False
        return self._set_done(todo_id, done, reopened=not done)

    def _set_done(self, todo_id: int, done: bool, day: Optional[date] = None,
                  done_at: Optional[str] = None, reopened: bool = False) -> bool:
        row = self._row_of(todo_id)
        if row < 0 or not self._repo.set_done(todo_id, done, day, done_at, reopened):
            return False
        old = self._items[row]
        self._items[row] = self._repo.get(todo_id)
        if old.done != done or old.reopened_at != self._items[row].reopened_at:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [self.DoneRole, self.DoneAtRole, self.ReopenedAtRole])
        return True

    def roll_repeats(self, today: Optional[date] = None, now: Optional[datetime] = None) -> int:
        """Start repeating todos afresh. Run at startup and every minute. Returns the number of todos
        changed.

        Every N days / every year:
        - Completed, with a date before today: moved to its next occurrence on or after today
          (counted from its period's day, see period_anchor, so days it was carried over do not
          shift the period), uncompleted, keeping its settings (alarm time, priority, ...). Its old
          day keeps a completed, non-repeating copy (with copies of its images).
        - Not completed, with a date before today: left to carry_over, which copies it (rule
          included) to the next day, day after day; when that day is one of its period's, the
          copy is that day's occurrence.
        - Without a date: uncompleted again once its period has passed since it was completed,
          leaving a completed copy on that day.
        Every N minutes / hours: at each point of its schedule (see _with_schedule) uncompleted
        again; missed occurrences grow by those that passed unless it was completed. No copies.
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
                # An uncompleted one is carried over to the next day instead (see carry_over).
                if item.due_date >= today_text or not item.done:
                    continue
                self._add_day_copy(item, item.due_date, done=True)
                anchor = period_anchor(item)
                next_day = date.fromisoformat(anchor)
                if next_day < today_date:
                    next_day, _ = next_occurrence(next_day, item.repeat_unit, item.repeat_every, today_date)
                if self._change(item.id, due_date=next_day.isoformat(), repeat_from=f"{anchor} 00:00"):
                    self._set_done(item.id, False)
                    self._set_missed_days(item.id, 0)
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
                self._set_missed_days(item.id, 0)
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
        ended = 1 if next_at - step >= start else 0
        missed = 0 if item.done else item.missed_days + ended + skipped
        next_at += (skipped + 1) * step
        changes = {"repeat_at": _stamp(next_at)}
        if item.due_time:  # the alarm rings at every point
            changes.update(due_date=next_at.date().isoformat(), due_time=next_at.strftime("%H:%M"))
        else:
            changes["due_date"] = (next_at - step).date().isoformat()
        if not self._change(item.id, **changes):
            return 0
        self._set_done(item.id, False)
        self._set_missed_days(item.id, missed)
        return 1

    def _set_today(self, today: date) -> None:
        """A new day changes every row's delay (and what the day filters accept)."""
        if today != self._today:
            self._today = today
            if self._items:
                self.dataChanged.emit(self.index(0), self.index(len(self._items) - 1), [self.DelayDaysRole])

    def today(self) -> date:
        return self._today

    def carry_over(self, today: Optional[date] = None) -> int:
        """Copy uncompleted todos of an earlier day to today. Run at startup and every minute.
        Returns the number of todos carried over.

        The copy keeps everything (notes with copies of the images, alarm time, location, repeat
        rule, ...) except its times: it counts as created today at DAY_START, not modified, and
        starts then (no chosen start / end). The earlier day keeps the todo as a carried-over,
        non-repeating record: it can no longer be completed or changed, only copied or deleted.
        A repeating todo (every N days / every year) is carried over the same way, day after day:
        the latest copy, with whatever was changed on it, carries the rule (and the period's day,
        see period_anchor) on, so on its period's days it is that day's occurrence. Minute / hour
        repeats keep to their schedule (see roll_repeats); diary and address entries cannot be
        completed.
        """
        today_text = (today or date.today()).isoformat()
        carried = 0
        for item in list(self._items):
            if (item.done or item.carried or item.plain or not item.due_date
                    or item.due_date >= today_text
                    or (item.repeat and item.repeat_unit in SHORT_UNITS)):
                continue
            names, failed = self._copy_images(item)
            notes = drop_markers(align_notes(item.notes, len(item.images)), failed)
            notes_format = drop_format_markers(align_notes(item.notes, len(item.images)),
                                               item.notes_format, failed)
            repeat = {}
            if item.repeat:
                repeat = dict(repeat=True, repeat_unit=item.repeat_unit, repeat_every=item.repeat_every,
                              repeat_from=f"{period_anchor(item)} 00:00")
            root = item.copied_from if item.copied_from is not None else item.id
            copy = self.add(item.title, notes, due_date=today_text, due_time=item.due_time,
                            urgent=item.urgent, location=item.location, images=names,
                            priority=item.priority, missed_days=item.missed_days,
                            notes_format=notes_format, copied_from=root, **repeat)
            if copy is None:
                self._delete_images(names)
                continue
            self._refresh(copy.id, self._repo.set_created(copy.id, f"{today_text}T{DAY_START}:00"))
            if item.repeat:
                self._change(item.id, repeat=False, repeat_from=None, repeat_at=None)
            self._refresh(item.id, self._repo.set_carried(item.id, True))
            carried += 1
        return carried

    def _refresh(self, todo_id: int, changed: bool = True) -> None:
        """Reload a todo the repository changed, and tell the views."""
        row = self._row_of(todo_id)
        if changed and row >= 0:
            self._items[row] = self._repo.get(todo_id)
            idx = self.index(row)
            self.dataChanged.emit(idx, idx)

    def _add_day_copy(self, item: Todo, day: str, done: bool) -> None:
        """Copy of a repeating todo left on a day: completed, or carried over (not completed)."""
        names, failed = self._copy_images(item)
        notes = drop_markers(align_notes(item.notes, len(item.images)), failed)
        copy = self.add(item.title, notes, due_date=day,
                        due_time=item.due_time if day == item.due_date else None,
                        urgent=item.urgent, location=item.location, images=names,
                        priority=item.priority, missed_days=item.missed_days, carried=not done,
                        diary=item.diary, address=item.address,
                        notes_format=drop_format_markers(align_notes(item.notes, len(item.images)),
                                                         item.notes_format, failed),
                        copied_from=item.copied_from if item.copied_from is not None else item.id,
                        # The day keeps its time slot (also without a chosen time).
                        start_time=start_time(item), end_time=item.end_time or start_time(item))
        if copy is None:
            self._delete_images(names)
        elif done:
            self._set_done(copy.id, True, date.fromisoformat(day), item.done_at)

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
        counts as created now (and is no longer a carried-over day)."""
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
    """Todos of one day (date "YYYY-MM-DD"), or all todos for "" (without carried-over days);
    completed ones only with showCompleted. The order is the manual one (drag and drop, see
    TodoListModel.move_row).

    addressView: the address list (••• -> More), which lists every address entry whatever its day
    (and nothing else); everywhere else address entries stay hidden, since they are not tasks.

    diaryView: the diary list (••• -> More), likewise every diary entry whatever its day (and
    nothing else), newest day first (then by the time the list shows, then newest created).
    hideDiary: no diary entries (the date view, since they have the diary list).

    filters (the ••• -> Filter menu of the date view): conditions from FILTERS; a todo is shown when
    it meets any of them, or all of them with matchAll. No conditions: everything.

    A flat filter instead of a QSortFilterProxyModel: that one passes a moved row on as a layout
    change, which makes QML views recreate every row (and drop the row being dragged); here a
    moved row stays a moved row, so the views keep their rows and animate the move."""

    showCompletedChanged = Signal()
    dateChanged = Signal()
    filtersChanged = Signal()
    matchAllChanged = Signal()
    addressViewChanged = Signal()
    diaryViewChanged = Signal()
    hideDiaryChanged = Signal()
    byTimeChanged = Signal()

    # "today", "earlier", "future" (by the todo's day; for a filter of all days, the date view
    # offers none of them), "uncompleted" (not completed yet), "delayed" (put off at least a day)
    # and "diary" (diary entries)
    FILTERS = ("today", "earlier", "future", "uncompleted", "delayed", "diary")

    def __init__(self, source: TodoListModel, parent=None):
        super().__init__(parent)
        self._show_completed = False
        self._date = ""
        self._filters: List[str] = []
        self._match_all = False
        self._address_view = False
        self._diary_view = False
        self._hide_diary = False
        self._by_time = False
        self._rows: List[int] = []  # the source rows shown, in _key order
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

    # --- keeping the rows in step with the source ---
    # The rows are kept ordered by _key: the manual order, by start time (manual order among
    # equal times) with byTime, or in the diary list newest day first (latest shown time, then
    # newest created among entries of a day).

    def _sorted(self) -> bool:
        return self._by_time or self._diary_view

    def _key(self, source_row: int) -> Tuple:
        source = self.sourceModel()
        index = source.index(source_row, 0)
        if self._diary_view:
            def number(stamp: str, digits: int) -> int:
                return int("".join(ch for ch in stamp if ch.isdigit()).ljust(digits, "0")[:digits])

            created = source.data(index, TodoListModel.CreatedAtRole)
            day = source.data(index, TodoListModel.DueDateRole) or created[:10]
            # The time the diary list shows: when it was written if that was on its day, else 00:00.
            shown = created[11:16] if created[:10] == day else "00:00"
            return (-number(day, 8), -number(shown, 4), -number(created, 12),
                    -source.data(index, TodoListModel.IdRole))
        if not self._by_time:
            return (source_row,)
        return (source.data(index, TodoListModel.StartTimeRole), source_row)

    def _position(self, rows: List[int], source_row: int) -> int:
        """Where source_row goes among rows (in _key order)."""
        if not self._sorted():
            return bisect.bisect_left(rows, source_row)
        return bisect.bisect_left([self._key(row) for row in rows], self._key(source_row))

    def _proxy_row(self, source_row: int) -> int:
        if self._sorted():
            try:
                return self._rows.index(source_row)
            except ValueError:
                return -1
        row = bisect.bisect_left(self._rows, source_row)
        return row if row < len(self._rows) and self._rows[row] == source_row else -1

    def _accepted_rows(self) -> List[int]:
        rows = [row for row in range(self.sourceModel().rowCount())
                if self.filterAcceptsRow(row, QModelIndex())]
        return sorted(rows, key=self._key) if self._sorted() else rows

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
        if self._sorted():
            # Only the order among equal keys can change: rare enough to show all rows anew.
            remapped = [moved(row) for row in self._rows]
            if remapped == sorted(remapped, key=self._key):
                self._rows = remapped
            else:
                self.beginResetModel()
                self._rows = sorted(remapped, key=self._key)
                self.endResetModel()
            return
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
                if self._sorted():
                    row = self._reposition(row)
                index = self.index(row, 0)
                self.dataChanged.emit(index, index, list(roles or []))

    def _reposition(self, row: int) -> int:
        """Moves a row whose start time changed to its new place; returns where it is now."""
        source_row = self._rows[row]
        rest = self._rows[:row] + self._rows[row + 1:]
        new_row = self._position(rest, source_row)
        if new_row != row:
            self.beginMoveRows(QModelIndex(), row, row, QModelIndex(),
                               new_row if new_row < row else new_row + 1)
            self._rows = rest[:new_row] + [source_row] + rest[new_row:]
            self.endMoveRows()
        return new_row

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

    def _get_filters(self) -> List[str]:
        return list(self._filters)

    def _set_filters(self, value) -> None:
        wanted = {str(key) for key in (value or [])}
        value = [key for key in self.FILTERS if key in wanted]  # unknown keys are ignored
        if value == self._filters:
            return
        self._refilter(lambda: setattr(self, "_filters", value))
        self.filtersChanged.emit()

    # The conditions of the Filter menu, in FILTERS order ([] for all todos).
    filters = Property(list, _get_filters, _set_filters, notify=filtersChanged)

    def _get_match_all(self) -> bool:
        return self._match_all

    def _set_match_all(self, value: bool) -> None:
        value = bool(value)
        if value == self._match_all:
            return
        self._refilter(lambda: setattr(self, "_match_all", value))
        self.matchAllChanged.emit()

    # With several filters: a todo must meet all of them (True) or any of them (False).
    matchAll = Property(bool, _get_match_all, _set_match_all, notify=matchAllChanged)

    @Slot(str)
    def filterOnly(self, key):
        """Show only the todos meeting this one condition ("" for all)."""
        self.filters = [key] if key else []

    def _get_address_view(self) -> bool:
        return self._address_view

    def _set_address_view(self, value: bool) -> None:
        value = bool(value)
        if value == self._address_view:
            return
        self._refilter(lambda: setattr(self, "_address_view", value))
        self.addressViewChanged.emit()

    addressView = Property(bool, _get_address_view, _set_address_view, notify=addressViewChanged)

    def _get_diary_view(self) -> bool:
        return self._diary_view

    def _set_diary_view(self, value: bool) -> None:
        value = bool(value)
        if value == self._diary_view:
            return
        # The order changes too (newest first), so the rows are shown anew.
        self.beginResetModel()
        self._diary_view = value
        self._rows = self._accepted_rows()
        self.endResetModel()
        self.diaryViewChanged.emit()

    diaryView = Property(bool, _get_diary_view, _set_diary_view, notify=diaryViewChanged)

    def _get_hide_diary(self) -> bool:
        return self._hide_diary

    def _set_hide_diary(self, value: bool) -> None:
        value = bool(value)
        if value == self._hide_diary:
            return
        self._refilter(lambda: setattr(self, "_hide_diary", value))
        self.hideDiaryChanged.emit()

    hideDiary = Property(bool, _get_hide_diary, _set_hide_diary, notify=hideDiaryChanged)

    def _get_by_time(self) -> bool:
        return self._by_time

    def _set_by_time(self, value: bool) -> None:
        value = bool(value)
        if value == self._by_time:
            return
        self.beginResetModel()
        self._by_time = value
        self._rows = self._accepted_rows()
        self.endResetModel()
        self.byTimeChanged.emit()

    # Rows by start time (the date view, like a day in a calendar) instead of the manual order.
    byTime = Property(bool, _get_by_time, _set_by_time, notify=byTimeChanged)

    def _meets(self, key: str, index) -> bool:
        source = self.sourceModel()
        if key == "diary":
            return bool(source.data(index, TodoListModel.DiaryRole))
        if key == "uncompleted":
            return not source.data(index, TodoListModel.DoneRole)
        if key == "delayed":
            # A diary is never put off (it shows no delay either).
            return (source.data(index, TodoListModel.DelayDaysRole) > 0
                    and not source.data(index, TodoListModel.DiaryRole))
        due = source.data(index, TodoListModel.DueDateRole)
        if not due:
            return False
        today = source.today().isoformat()
        return {"today": due == today, "earlier": due < today, "future": due > today}[key]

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
        diary = source.data(index, TodoListModel.DiaryRole)
        if self._address_view:
            # The address list shows every address entry, whatever its day (the filter menu does
            # not apply there).
            return bool(source.data(index, TodoListModel.AddressRole))
        if source.data(index, TodoListModel.AddressRole):
            return False  # address entries have a list of their own
        if self._diary_view:
            # Likewise the diary list: every diary entry, whatever its day.
            return bool(diary)
        if diary and self._hide_diary:
            return False
        met = {key: self._meets(key, index) for key in self._filters}
        if met and not (all(met.values()) if self._match_all else any(met.values())):
            return False
        if self._date:
            if source.data(index, TodoListModel.DueDateRole) != self._date:
                return False
        elif source.data(index, TodoListModel.CarriedRole):
            return False
        elif diary:
            # Without a day, only today's diary entries show: a diary never completes, so older
            # ones would pile up there forever. They show when the diary filter picks them (not
            # merely for being "earlier").
            due = source.data(index, TodoListModel.DueDateRole)
            if due not in ("", source.today().isoformat()) and not met.get("diary"):
                return False
        return self._show_completed or not source.data(index, TodoListModel.DoneRole)
