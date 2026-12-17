"""Pure helpers for syncing todos between an app database and a server account.

Rows are plain dicts with the todo's database columns. Each side keeps the full rows (including
rows in the trash). The client sends its rows plus the hashes of the rows as it last saw them
from the server (the baseline); the server merges both sides and returns the merged rows.

Conflicts (an id changed on both sides since the baseline, or the same id has different content
without a baseline) keep the server row at that id and create a new event for the client's row.
"""

import hashlib
import json
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Sequence, Set

# Fields of Todo that are synced (see storage.Todo); id is separate.
SYNC_FIELDS = (
    "title", "notes", "created_at", "done", "due_date", "due_time", "urgent", "location",
    "images", "repeat", "done_date", "deleted_at", "priority", "missed_days", "carried",
    "last_alarm", "done_at", "reopened_at", "repeat_unit", "repeat_every", "repeat_from",
    "repeat_at", "diary", "address", "sort_index", "start_time", "end_time", "modified_at",
    "expanded", "notes_format",
)
_BOOL_FIELDS = ("done", "urgent", "repeat", "carried", "diary", "address")
_OPTIONAL_STR_FIELDS = (
    "due_date", "due_time", "done_date", "deleted_at", "last_alarm", "done_at", "reopened_at",
    "repeat_from", "repeat_at", "start_time", "end_time", "modified_at",
)
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")


def coerce_row(raw) -> Dict:
    """A validated sync row dict with every sync field and an integer id."""
    if not isinstance(raw, dict):
        raise ValueError("a sync row must be an object")
    try:
        row_id = int(raw.get("id"))
    except (TypeError, ValueError):
        raise ValueError("invalid todo id")
    if row_id <= 0:
        raise ValueError("invalid todo id")
    images = raw.get("images")
    if images is None:
        images = []
    if not isinstance(images, list) or not all(isinstance(name, str) for name in images):
        raise ValueError("invalid images")
    row = {
        "id": row_id,
        "title": str(raw.get("title") or ""),
        "notes": str(raw.get("notes") or ""),
        "created_at": str(raw.get("created_at") or datetime.now().isoformat(timespec="seconds")),
        "images": list(images),
        "location": str(raw.get("location") or ""),
        "priority": int(raw.get("priority") if raw.get("priority") is not None else 1),
        "missed_days": max(0, int(raw.get("missed_days") or 0)),
        "repeat_unit": str(raw.get("repeat_unit") or "day"),
        "repeat_every": max(1, int(raw.get("repeat_every") or 1)),
        "sort_index": int(raw.get("sort_index") or 0),
        "notes_format": str(raw.get("notes_format") or ""),
        "expanded": None if raw.get("expanded") is None else bool(raw.get("expanded")),
    }
    for name in _BOOL_FIELDS:
        row[name] = bool(raw.get(name))
    for name in _OPTIONAL_STR_FIELDS:
        value = raw.get(name)
        row[name] = None if value is None or value == "" else str(value)
    return row


def row_hash(row: Dict) -> str:
    """Stable hash of a row's synced content (the id is the baseline key, not part of it)."""
    normalized = coerce_row(row)
    payload = {name: normalized[name] for name in SYNC_FIELDS}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def referenced_images(rows: Iterable[Dict]) -> Set[str]:
    """Safe image file names referenced by the rows."""
    names: Set[str] = set()
    for row in rows:
        for name in row.get("images") or []:
            if (isinstance(name, str) and name and name not in (".", "..")
                    and "/" not in name and "\\" not in name and "\x00" not in name):
                names.add(name)
    return names


def merge_rows(local_rows: Sequence[Dict], server_rows: Sequence[Dict],
               baseline: Dict, next_id_hint: int = 1) -> List[Dict]:
    """Merge local app rows into server rows.

    baseline maps an id to the hash of the server row at the last sync (missing for rows never
    synced). Returns the merged rows (the server state after the sync).
    """
    local = {row["id"]: coerce_row(row) for row in local_rows}
    server = {row["id"]: coerce_row(row) for row in server_rows}
    base: Dict[int, str] = {}
    for key, value in (baseline or {}).items():
        try:
            base[int(key)] = str(value)
        except (TypeError, ValueError):
            continue
    conflicts: List[Dict] = []
    result: List[Dict] = []
    for row_id in sorted(set(local) | set(server)):
        local_row = local.get(row_id)
        server_row = server.get(row_id)
        base_hash = base.get(row_id)
        if local_row is not None and server_row is not None:
            local_hash = row_hash(local_row)
            server_hash = row_hash(server_row)
            if local_hash == server_hash:
                result.append(server_row)
            elif base_hash is not None and local_hash == base_hash and server_hash != base_hash:
                result.append(server_row)  # only the server changed
            elif base_hash is not None and server_hash == base_hash and local_hash != base_hash:
                result.append(local_row)  # only the app changed
            else:
                # Both sides changed (or there is no baseline and they differ): keep the server
                # row at this id and give the app's version a new event id.
                result.append(server_row)
                conflicts.append(local_row)
        elif local_row is not None:
            local_hash = row_hash(local_row)
            if base_hash is None:
                result.append(local_row)  # a new app event: keep its id on the server
            elif local_hash == base_hash:
                pass  # deleted on the server, unchanged in the app
            else:
                conflicts.append(local_row)  # changed in the app while deleted on the server
        elif server_row is not None:
            server_hash = row_hash(server_row)
            if base_hash is not None and server_hash == base_hash:
                pass  # deleted in the app, unchanged on the server
            else:
                result.append(server_row)  # a new (or changed) server row
    next_id = max([int(next_id_hint or 1)]
                  + [row["id"] + 1 for row in local.values()]
                  + [row["id"] + 1 for row in server.values()])
    for row in conflicts:
        copy = dict(row)
        copy["id"] = next_id
        next_id += 1
        result.append(copy)
    result.sort(key=lambda row: row["id"])
    return result


def image_kind(name: str) -> bool:
    """Whether name looks like a supported image file name."""
    lower = (name or "").lower()
    return any(lower.endswith(suffix) for suffix in _IMAGE_SUFFIXES)
