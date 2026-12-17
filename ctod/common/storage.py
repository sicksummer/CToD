import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional, Sequence, Tuple

from .note_links import migrate_links
from .sync_merge import SYNC_FIELDS, coerce_row

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


@dataclass
class Todo:
    id: int
    title: str
    notes: str
    created_at: str
    done: bool = False
    due_date: Optional[str] = None  # "YYYY-MM-DD"
    due_time: Optional[str] = None  # "HH:MM", only together with due_date
    urgent: bool = False
    location: str = ""
    images: List[str] = field(default_factory=list)  # file names in the ImageStore
    repeat: bool = False  # daily
    done_date: Optional[str] = None  # "YYYY-MM-DD" the todo was completed
    deleted_at: Optional[str] = None  # set while the todo is in the trash
    priority: int = 1  # PRIORITY_LOW / PRIORITY_NORMAL / PRIORITY_URGENT
    missed_days: int = 0  # repeating todos: days in a row they were not completed
    # An uncompleted day that moved on: a repeating todo's past day, or an earlier todo that was
    # carried over to a later day (see TodoListModel.carry_over); kept as a record only.
    carried: bool = False
    last_alarm: Optional[str] = None  # "HH:MM" of the latest alarm, kept when the alarm is turned off
    done_at: Optional[str] = None  # "YYYY-MM-DD HH:MM" the todo was completed (set automatically)
    reopened_at: Optional[str] = None  # "YYYY-MM-DD HH:MM" a completed todo was marked not done again
    repeat_unit: str = "day"  # with repeat: "minute", "hour", "day" or "year"
    repeat_every: int = 1  # repeat every this many units (always 1 for "year")
    # Minute / hour repeats run on a fixed schedule from repeat_from ("YYYY-MM-DD HH:MM");
    # repeat_at is its next point, when the todo starts afresh. Every N days / every year:
    # repeat_from is the day their period counts from ("YYYY-MM-DD 00:00"), no repeat_at.
    repeat_from: Optional[str] = None
    repeat_at: Optional[str] = None
    diary: bool = False  # a diary entry: like a todo, but it cannot be completed
    address: bool = False  # an address entry: a place, also never completed
    sort_index: int = 0  # position in the manually ordered list (drag and drop)
    # When the todo takes place on its day ("HH:MM", start <= end); None: not chosen, it then
    # counts from its creation time (see TodoListModel's StartTimeRole).
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    # "YYYY-MM-DD HH:MM" the todo was last changed on the details page; None: never since it was
    # created.
    modified_at: Optional[str] = None
    # Whether the row shows its notes in the list: True shown, False collapsed, None not chosen yet
    # (then the row shows its notes only when it has some).
    expanded: Optional[bool] = None
    # Links on parts of the notes: JSON runs over the notes text (see notes.parse_format); "" for
    # plain notes.
    notes_format: str = ""
    # Root id of the original todo a day rollover generated this row from (see
    # TodoListModel.carry_over and the repeating-todo day copies); None for todos created by the
    # user. Kept along a multi-day carry chain so sync can pair the copies the app and the server
    # both made for the same day.
    copied_from: Optional[int] = None
    @property
    def plain(self) -> bool:
        """A diary or address entry: a record rather than a task, so it has no alarm, repeat rule
        or priority and cannot be completed."""
        return self.diary or self.address


_COLUMNS = ("id, title, notes, created_at, done, due_date, due_time, urgent, location, images, repeat,"
            " done_date, deleted_at, priority, missed_days, carried, last_alarm, done_at, reopened_at,"
            " repeat_unit, repeat_every, repeat_from, repeat_at, diary, address, sort_index, start_time,"
            " end_time, modified_at, expanded, notes_format, copied_from")

# Columns added after the first release, with their definitions for ALTER TABLE.
_ADDED_COLUMNS = {
    "done": "INTEGER NOT NULL DEFAULT 0",
    "due_date": "TEXT",
    "due_time": "TEXT",
    "urgent": "INTEGER NOT NULL DEFAULT 0",
    "location": "TEXT NOT NULL DEFAULT ''",
    "images": "TEXT NOT NULL DEFAULT '[]'",
    "repeat": "INTEGER NOT NULL DEFAULT 0",
    "done_date": "TEXT",
    "deleted_at": "TEXT",
    "priority": "INTEGER NOT NULL DEFAULT 1",
    "missed_days": "INTEGER NOT NULL DEFAULT 0",
    "carried": "INTEGER NOT NULL DEFAULT 0",
    "last_alarm": "TEXT",
    "done_at": "TEXT",
    "reopened_at": "TEXT",
    "repeat_unit": "TEXT NOT NULL DEFAULT 'day'",
    "repeat_every": "INTEGER NOT NULL DEFAULT 1",
    "repeat_from": "TEXT",
    "repeat_at": "TEXT",
    "diary": "INTEGER NOT NULL DEFAULT 0",
    "address": "INTEGER NOT NULL DEFAULT 0",
    "sort_index": "INTEGER NOT NULL DEFAULT 0",
    "start_time": "TEXT",
    "end_time": "TEXT",
    "modified_at": "TEXT",
    "expanded": "INTEGER",
    "notes_format": "TEXT NOT NULL DEFAULT ''",
    "copied_from": "INTEGER",
}

PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_URGENT = 0, 1, 2
# Largest "every" of each repeat unit.
REPEAT_LIMITS = {"minute": 59, "hour": 23, "day": 365, "year": 1}
_STAMP_RE = re.compile(r"^\d{4}-\d\d-\d\d (?:[01]\d|2[0-3]):[0-5]\d$")


class TodoRepository:
    def __init__(self, db_path: str = ":memory:"):
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )"""
        )
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(todos)")}
        for name, definition in _ADDED_COLUMNS.items():
            if name not in columns:
                self._conn.execute(f"ALTER TABLE todos ADD COLUMN {name} {definition}")
                if name == "priority":
                    # Todos marked urgent before priorities existed.
                    self._conn.execute("UPDATE todos SET priority = ? WHERE urgent = 1", (PRIORITY_URGENT,))
                elif name == "last_alarm":
                    self._conn.execute("UPDATE todos SET last_alarm = due_time")
        # A diary or address entry has no alarm, repeat rule or priority (and cannot be completed).
        self._conn.execute(
            "UPDATE todos SET due_time = NULL, urgent = 0, repeat = 0, repeat_unit = 'day',"
            " repeat_every = 1, repeat_from = NULL, repeat_at = NULL, last_alarm = NULL, priority = ?,"
            " done = 0, done_date = NULL, done_at = NULL"
            " WHERE diary = 1 OR address = 1", (PRIORITY_NORMAL,))
        # Todos created before the manual order existed keep the order they were created in.
        self._conn.execute("UPDATE todos SET sort_index = id WHERE sort_index = 0")
        # Links on selected text (older data) become their text plus a link icon.
        self._migrate_note_links()
        self._conn.commit()

    def _migrate_note_links(self) -> None:
        """Convert old text links in stored notes into link icons after the text (see
        notes.migrate_links); links that already are an icon stay unchanged."""
        rows = self._conn.execute(
            "SELECT id, notes, notes_format FROM todos WHERE notes_format != ''"
        ).fetchall()
        updates = []
        for row in rows:
            notes, fmt = migrate_links(row["notes"] or "", row["notes_format"] or "")
            if notes != (row["notes"] or "") or fmt != (row["notes_format"] or ""):
                updates.append((notes, fmt, row["id"]))
        if updates:
            self._conn.executemany(
                "UPDATE todos SET notes = ?, notes_format = ? WHERE id = ?", updates)

    @staticmethod
    def _clean_title(title: str) -> str:
        title = (title or "").strip()
        if not title:
            raise ValueError("title must not be empty")
        return title

    @staticmethod
    def _clean_due(due_date: Optional[str], due_time: Optional[str]):
        due_date = due_date or None
        due_time = due_time or None
        if due_date is not None:
            date.fromisoformat(due_date)  # raises ValueError if malformed
        if due_time is not None:
            if due_date is None:
                raise ValueError("due_time requires due_date")
            if not _TIME_RE.match(due_time):
                raise ValueError(f"invalid time: {due_time!r}")
        return due_date, due_time

    @staticmethod
    def _clean_priority(priority) -> int:
        priority = int(priority)
        if priority not in (PRIORITY_LOW, PRIORITY_NORMAL, PRIORITY_URGENT):
            raise ValueError(f"invalid priority: {priority!r}")
        return priority

    @staticmethod
    def _clean_span(start_time: Optional[str], end_time: Optional[str]):
        """Start and end time ("HH:MM"): both or neither; an end alone is invalid, a start alone
        ends at once."""
        start_time = start_time or None
        end_time = end_time or None
        if start_time is None:
            if end_time is not None:
                raise ValueError("end_time requires start_time")
            return None, None
        end_time = end_time or start_time
        for value in (start_time, end_time):
            if not _TIME_RE.match(value):
                raise ValueError(f"invalid time: {value!r}")
        if end_time < start_time:
            raise ValueError(f"end {end_time} before start {start_time}")
        return start_time, end_time

    @staticmethod
    def _clean_repeat(unit: str, every, repeat_from: Optional[str], repeat_at: Optional[str]):
        if unit not in REPEAT_LIMITS:
            raise ValueError(f"invalid repeat unit: {unit!r}")
        every = int(every)
        if not 1 <= every <= REPEAT_LIMITS[unit]:
            raise ValueError(f"invalid repeat interval: {every!r} {unit}")
        for stamp in (repeat_from, repeat_at):
            if stamp is not None and not _STAMP_RE.match(stamp):
                raise ValueError(f"invalid time: {stamp!r}")
        return unit, every, repeat_from or None, repeat_at or None

    @staticmethod
    def _clean_plain(plain: bool, due_time: Optional[str], urgent: bool, repeat: bool,
                     repeat_unit: str, repeat_every: int, repeat_from: Optional[str],
                     repeat_at: Optional[str], priority: int):
        """A diary or address entry has no alarm (time), repeat rule or priority."""
        if not plain:
            return due_time, urgent, repeat, repeat_unit, repeat_every, repeat_from, repeat_at, priority
        return None, False, False, "day", 1, None, None, PRIORITY_NORMAL

    @staticmethod
    def _to_todo(row: sqlite3.Row) -> Todo:
        return Todo(
            row["id"],
            row["title"],
            row["notes"],
            row["created_at"],
            bool(row["done"]),
            row["due_date"],
            row["due_time"],
            bool(row["urgent"]),
            row["location"] or "",
            json.loads(row["images"] or "[]"),
            bool(row["repeat"]),
            row["done_date"],
            row["deleted_at"],
            row["priority"],
            row["missed_days"],
            bool(row["carried"]),
            row["last_alarm"],
            row["done_at"],
            row["reopened_at"],
            row["repeat_unit"],
            row["repeat_every"],
            row["repeat_from"],
            row["repeat_at"],
            bool(row["diary"]),
            bool(row["address"]),
            row["sort_index"],
            start_time=row["start_time"],
            end_time=row["end_time"],
            modified_at=row["modified_at"],
            expanded=None if row["expanded"] is None else bool(row["expanded"]),
            notes_format=row["notes_format"] or "",
            copied_from=row["copied_from"],
        )

    def list(self) -> List[Todo]:
        """Todos that are not in the trash, in their manual order."""
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM todos WHERE deleted_at IS NULL ORDER BY sort_index, id"
        ).fetchall()
        return [self._to_todo(r) for r in rows]

    def export_rows(self) -> List[dict]:
        """Every row (including the trash) as sync row dicts, ordered by id."""
        rows = self._conn.execute(f"SELECT {_COLUMNS} FROM todos ORDER BY id").fetchall()
        out: List[dict] = []
        for row in rows:
            data = {name: row[name] for name in SYNC_FIELDS if name != "images"}
            data["id"] = row["id"]
            data["images"] = json.loads(row["images"] or "[]")
            for name in ("done", "urgent", "repeat", "carried", "diary", "address"):
                data[name] = bool(row[name])
            data["expanded"] = None if row["expanded"] is None else bool(row["expanded"])
            out.append(coerce_row(data))
        return out

    def next_id_hint(self) -> int:
        """An id above every present row and every id the database has already handed out."""
        max_id = self._conn.execute("SELECT COALESCE(MAX(id), 0) FROM todos").fetchone()[0]
        try:
            seq = self._conn.execute(
                "SELECT seq FROM sqlite_sequence WHERE name = 'todos'").fetchone()
            seq = seq[0] if seq is not None else 0
        except sqlite3.OperationalError:
            seq = 0
        return max(int(max_id), int(seq or 0)) + 1

    def replace_sync_rows(self, rows: Sequence[dict]) -> None:
        """Replace every row (including the trash) with the given sync rows."""
        normalized = [coerce_row(row) for row in rows]
        columns = ("id",) + SYNC_FIELDS
        placeholders = ", ".join("?" for _ in columns)
        insert = f"INSERT INTO todos ({', '.join(columns)}) VALUES ({placeholders})"
        with self._conn:
            self._conn.execute("DELETE FROM todos")
            for row in normalized:
                values = [row["id"]]
                for name in SYNC_FIELDS:
                    value = row[name]
                    if name == "images":
                        value = json.dumps(value)
                    elif name in ("done", "urgent", "repeat", "carried", "diary", "address"):
                        value = 1 if value else 0
                    elif name == "expanded":
                        value = None if value is None else 1 if value else 0
                    values.append(value)
                self._conn.execute(insert, values)

    def list_deleted(self) -> List[Todo]:
        """Todos in the trash, most recently deleted first."""
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM todos WHERE deleted_at IS NOT NULL"
            " ORDER BY deleted_at DESC, id DESC"
        ).fetchall()
        return [self._to_todo(r) for r in rows]

    def get(self, todo_id: int) -> Optional[Todo]:
        row = self._conn.execute(
            f"SELECT {_COLUMNS} FROM todos WHERE id = ?", (todo_id,)
        ).fetchone()
        return self._to_todo(row) if row else None

    def add(
        self,
        title: str,
        notes: str = "",
        due_date: Optional[str] = None,
        due_time: Optional[str] = None,
        urgent: bool = False,
        location: str = "",
        images: Sequence[str] = (),
        repeat: bool = False,
        priority: int = PRIORITY_NORMAL,
        missed_days: int = 0,
        carried: bool = False,
        repeat_unit: str = "day",
        repeat_every: int = 1,
        repeat_from: Optional[str] = None,
        repeat_at: Optional[str] = None,
        diary: bool = False,
        address: bool = False,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        notes_format: str = "",
        copied_from: Optional[int] = None,
    ) -> Todo:
        title = self._clean_title(title)
        due_date, due_time = self._clean_due(due_date, due_time)
        start_time, end_time = self._clean_span(start_time, end_time)
        repeat_unit, repeat_every, repeat_from, repeat_at = self._clean_repeat(
            repeat_unit, repeat_every, repeat_from, repeat_at)
        due_time, urgent, repeat, repeat_unit, repeat_every, repeat_from, repeat_at, priority = (
            self._clean_plain(diary or address, due_time, urgent, repeat, repeat_unit, repeat_every,
                              repeat_from, repeat_at, priority))
        created_at = datetime.now().isoformat(timespec="seconds")
        # A new todo goes to the end of the manual order.
        sort_index = self._conn.execute(
            "SELECT COALESCE(MAX(sort_index), 0) + 1 FROM todos").fetchone()[0]
        notes, notes_format = migrate_links(notes or "", notes_format or "")
        cur = self._conn.execute(
            "INSERT INTO todos (title, notes, created_at, due_date, due_time, urgent, location,"
            " images, repeat, priority, missed_days, carried, last_alarm, repeat_unit, repeat_every,"
            " repeat_from, repeat_at, diary, address, sort_index, start_time, end_time, notes_format,"
            " copied_from)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title, notes, created_at, due_date, due_time, 1 if urgent else 0,
             location or "", json.dumps(list(images)), 1 if repeat else 0,
             self._clean_priority(priority), max(0, int(missed_days)), 1 if carried else 0, due_time,
             repeat_unit, repeat_every, repeat_from, repeat_at, 1 if diary else 0, 1 if address else 0,
             sort_index, start_time, end_time, notes_format or "", copied_from),
        )
        self._conn.commit()
        return self.get(cur.lastrowid)

    def set_positions(self, positions: Sequence[Tuple[int, int]]) -> None:
        """Set the manual order: (todo_id, sort_index) pairs, all written at once."""
        self._conn.executemany("UPDATE todos SET sort_index = ? WHERE id = ?",
                               [(index, todo_id) for todo_id, index in positions])
        self._conn.commit()

    def update(
        self,
        todo_id: int,
        title: str,
        notes: str = "",
        due_date: Optional[str] = None,
        due_time: Optional[str] = None,
        urgent: bool = False,
        location: str = "",
        images: Sequence[str] = (),
        repeat: bool = False,
        priority: int = PRIORITY_NORMAL,
        repeat_unit: str = "day",
        repeat_every: int = 1,
        repeat_from: Optional[str] = None,
        repeat_at: Optional[str] = None,
        diary: bool = False,
        address: bool = False,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        notes_format: Optional[str] = None,
    ) -> bool:
        """notes_format None keeps the stored one (e.g. a change that does not touch the notes)."""
        title = self._clean_title(title)
        # An address entry keeps its type: it cannot be turned back into a task (see Todo.address).
        row = self._conn.execute("SELECT address FROM todos WHERE id = ?", (todo_id,)).fetchone()
        address = address or bool(row is not None and row["address"])
        due_date, due_time = self._clean_due(due_date, due_time)
        start_time, end_time = self._clean_span(start_time, end_time)
        repeat_unit, repeat_every, repeat_from, repeat_at = self._clean_repeat(
            repeat_unit, repeat_every, repeat_from, repeat_at)
        due_time, urgent, repeat, repeat_unit, repeat_every, repeat_from, repeat_at, priority = (
            self._clean_plain(diary or address, due_time, urgent, repeat, repeat_unit, repeat_every,
                              repeat_from, repeat_at, priority))
        if notes_format is not None:
            notes, notes_format = migrate_links(notes or "", notes_format or "")
        cur = self._conn.execute(
            "UPDATE todos SET title = ?, notes = ?, due_date = ?, due_time = ?, urgent = ?,"
            " location = ?, images = ?, repeat = ?, priority = ?, last_alarm = COALESCE(?, last_alarm),"
            " repeat_unit = ?, repeat_every = ?, repeat_from = ?, repeat_at = ?, diary = ?, address = ?,"
            " start_time = ?, end_time = ?, notes_format = COALESCE(?, notes_format)"
            " WHERE id = ?",
            (title, notes or "", due_date, due_time, 1 if urgent else 0, location or "",
             json.dumps(list(images)), 1 if repeat else 0, self._clean_priority(priority), due_time,
             repeat_unit, repeat_every, repeat_from, repeat_at, 1 if diary else 0, 1 if address else 0,
             start_time, end_time, notes_format, todo_id),
        )
        if diary or address:
            # A diary or address entry cannot be completed and keeps no alarm.
            self._conn.execute(
                "UPDATE todos SET done = 0, done_date = NULL, done_at = NULL, last_alarm = NULL"
                " WHERE id = ?", (todo_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def set_done(self, todo_id: int, done: bool, today: Optional[date] = None,
                 done_at: Optional[str] = None, reopened: bool = False) -> bool:
        """Mark done (remembering the day and time, see Todo.done_date/done_at) or not done.

        done_at defaults to now; pass the original time when copying a completed todo.
        Not done: reopened records now as Todo.reopened_at (a completed todo opened again by the
        user), otherwise it is cleared (e.g. a repeating todo starting a new day).
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        if done:
            row = self._conn.execute("SELECT diary, address FROM todos WHERE id = ?",
                                     (todo_id,)).fetchone()
            if row is not None and (row["diary"] or row["address"]):
                return False  # a diary or address entry cannot be completed
            cur = self._conn.execute(
                "UPDATE todos SET done = 1, done_date = ?, done_at = ? WHERE id = ?",
                ((today or date.today()).isoformat(), done_at or now, todo_id),
            )
        else:
            cur = self._conn.execute(
                "UPDATE todos SET done = 0, done_date = NULL, done_at = NULL, reopened_at = ? WHERE id = ?",
                (now if reopened else None, todo_id),
            )
        self._conn.commit()
        return cur.rowcount > 0

    def set_modified(self, todo_id: int, stamp: Optional[str] = None) -> bool:
        """Record that the todo was changed (see Todo.modified_at); stamp defaults to now."""
        cur = self._conn.execute(
            "UPDATE todos SET modified_at = ? WHERE id = ?",
            (stamp or datetime.now().strftime("%Y-%m-%d %H:%M"), todo_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def set_created(self, todo_id: int, stamp: Optional[str] = None) -> bool:
        """Count the todo as created at stamp ("YYYY-MM-DDTHH:MM:SS", default now), not modified
        since (e.g. a todo carried over to today, or one restored to today)."""
        cur = self._conn.execute(
            "UPDATE todos SET created_at = ?, modified_at = NULL WHERE id = ?",
            (stamp or datetime.now().isoformat(timespec="seconds"), todo_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def set_carried(self, todo_id: int, carried: bool) -> bool:
        """Mark (or no longer mark) an uncompleted day that moved on (see Todo.carried)."""
        cur = self._conn.execute(
            "UPDATE todos SET carried = ? WHERE id = ?", (1 if carried else 0, todo_id))
        self._conn.commit()
        return cur.rowcount > 0

    def set_expanded(self, todo_id: int, expanded: Optional[bool]) -> bool:
        """Remember whether the row shows its notes (see Todo.expanded); None forgets the choice, so
        the row follows its notes again."""
        value = None if expanded is None else 1 if expanded else 0
        cur = self._conn.execute(
            "UPDATE todos SET expanded = ? WHERE id = ?", (value, todo_id))
        self._conn.commit()
        return cur.rowcount > 0

    def set_missed_days(self, todo_id: int, missed_days: int) -> bool:
        cur = self._conn.execute(
            "UPDATE todos SET missed_days = ? WHERE id = ?", (max(0, int(missed_days)), todo_id)
        )
        self._conn.commit()
        return cur.rowcount > 0

    def delete(self, todo_id: int) -> bool:
        """Delete permanently."""
        cur = self._conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def trash(self, todo_id: int) -> bool:
        """Move to the trash."""
        cur = self._conn.execute(
            "UPDATE todos SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
            (datetime.now().isoformat(timespec="seconds"), todo_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def restore(self, todo_id: int, due_date: Optional[str] = None) -> bool:
        """Take out of the trash, moved to due_date if given (keeping its time)."""
        if due_date is not None:
            date.fromisoformat(due_date)
            cur = self._conn.execute(
                "UPDATE todos SET deleted_at = NULL, due_date = ? WHERE id = ? AND deleted_at IS NOT NULL",
                (due_date, todo_id),
            )
        else:
            cur = self._conn.execute(
                "UPDATE todos SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL", (todo_id,)
            )
        self._conn.commit()
        return cur.rowcount > 0

    def empty_trash(self) -> List[Todo]:
        """Permanently delete the todos in the trash; returns them (e.g. to delete their images)."""
        removed = self.list_deleted()
        self._conn.execute("DELETE FROM todos WHERE deleted_at IS NOT NULL")
        self._conn.commit()
        return removed

    def close(self) -> None:
        self._conn.close()
