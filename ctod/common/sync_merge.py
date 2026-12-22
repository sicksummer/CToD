"""Pure helpers for syncing todos between an app database and a server account.

Rows are plain dicts with the todo's database columns. Each side keeps the full rows (including
rows in the trash). The client sends its rows plus the hashes of the rows as it last saw them
from the server (the baseline); the server merges both sides and returns the merged rows.

Conflicts (an id changed on both sides since the baseline, or the same id has different content
without a baseline) keep the server row at that id and create a new event for the client's row.
"""

import hashlib
import json
import uuid as uuid_module
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Sequence, Set

# Fields of Todo that are synced (see storage.Todo); id is separate.
SYNC_FIELDS = (
    "title", "notes", "created_at", "done", "due_date", "due_time", "urgent", "location",
    "images", "repeat", "done_date", "deleted_at", "carried",
    "last_alarm", "done_at", "reopened_at", "repeat_unit", "repeat_every", "repeat_from",
    "repeat_at", "diary", "address", "sort_index", "modified_at",
    "notes_format", "copied_from", "delay_times", "uuid", "achievable",
)
# Not synced: Todo.expanded (whether a row shows its notes) is kept on each device only, so sync
# rows neither carry it nor let another device change it (see storage.replace_sync_rows).
_BOOL_FIELDS = ("done", "urgent", "repeat", "carried", "diary", "address")
_OPTIONAL_STR_FIELDS = (
    "due_date", "due_time", "done_date", "deleted_at", "last_alarm", "done_at", "reopened_at",
    "repeat_from", "repeat_at", "modified_at",
)
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
_UUID_NAMESPACE = uuid_module.UUID("6f1d6d52-6c1a-4bfb-9a9e-2f4c2f0b7a11")


def new_uuid() -> str:
    """A new todo's unique id."""
    return str(uuid_module.uuid4())


def legacy_uuid(row_id, created_at) -> str:
    """The uuid of a todo created before todos had one: derived from its id and creation time, so
    the app and the server give the same todo the same uuid."""
    return str(uuid_module.uuid5(_UUID_NAMESPACE, f"ctod:{int(row_id)}:{created_at or ''}"))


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
    copied_from = raw.get("copied_from")
    if copied_from in (None, ""):
        copied_from = None
    else:
        try:
            copied_from = int(copied_from)
        except (TypeError, ValueError):
            raise ValueError("invalid copied_from")
        if copied_from <= 0:
            raise ValueError("invalid copied_from")
    row = {
        "id": row_id,
        "title": str(raw.get("title") or ""),
        "notes": str(raw.get("notes") or ""),
        "created_at": str(raw.get("created_at") or datetime.now().isoformat(timespec="seconds")),
        "images": list(images),
        "location": str(raw.get("location") or ""),
        "repeat_unit": str(raw.get("repeat_unit") or "day"),
        "repeat_every": max(1, int(raw.get("repeat_every") or 1)),
        "sort_index": int(raw.get("sort_index") or 0),
        "delay_times": max(0, int(raw.get("delay_times") or 0)),
        "notes_format": str(raw.get("notes_format") or ""),
        "copied_from": copied_from,
    }
    for name in _BOOL_FIELDS:
        row[name] = bool(raw.get(name))
    for name in _OPTIONAL_STR_FIELDS:
        value = raw.get(name)
        row[name] = None if value is None or value == "" else str(value)
    row["uuid"] = str(raw.get("uuid") or legacy_uuid(row_id, row["created_at"]))
    row["achievable"] = raw.get("achievable") is None or bool(raw.get("achievable"))
    if row["diary"] or row["address"]:
        # A diary or address entry (from an older version) is a todo that cannot be completed.
        row.update(diary=False, address=False, achievable=False, due_time=None, urgent=False,
                   repeat=False, repeat_unit="day", repeat_every=1, repeat_from=None,
                   repeat_at=None, last_alarm=None, done=False, done_date=None, done_at=None)
    if row["due_date"] is None:
        row["due_date"] = row["created_at"][:10]
    return row


def _row_hash(row: Dict, include_order: bool) -> str:
    normalized = coerce_row(row)
    # copied_from is left out while it is unset, so baselines saved before it existed stay valid.
    # delay_times is left out while it is 0, the uuid while it is the legacy one and achievable
    # while it is True, for the same reason (rows from older versions).
    payload = {name: normalized[name] for name in SYNC_FIELDS
               if (include_order or name != "sort_index")
               and not (name == "copied_from" and normalized[name] is None)
               and not (name == "delay_times" and normalized[name] == 0)
               and not (name == "uuid"
                        and normalized[name] == legacy_uuid(normalized["id"], normalized["created_at"]))
               and not (name == "achievable" and normalized[name])}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def row_hash(row: Dict) -> str:
    """Stable hash of a row's synced content (the id and the list order are handled separately)."""
    return _row_hash(row, include_order=False)


def _legacy_row_hash(row: Dict) -> str:
    """The hash before the list order was split from the row content (old baseline files)."""
    return _row_hash(row, include_order=True)


def _matches_baseline(row: Dict, base_hash: Optional[str], content_hash: Optional[str] = None) -> bool:
    if base_hash is None:
        return False
    if (row_hash(row) if content_hash is None else content_hash) == base_hash:
        return True
    return _legacy_row_hash(row) == base_hash


def _active_order(rows: Iterable[Dict]) -> List[int]:
    active = [row for row in rows if not row.get("deleted_at")]
    active.sort(key=lambda row: (int(row.get("sort_index") or 0), int(row["id"])))
    return [int(row["id"]) for row in active]


def _apply_order(result: List[Dict], local: Dict[int, Dict], server: Dict[int, Dict],
                 baseline_order: Sequence) -> None:
    """Gives the merged active rows the order from the side that changed the order.

    A drag changes the sort_index of every row, so per-row merging would mix two orders or
    treat the reorder as a conflict. The order is compared with the last synced order instead:
    only the app reordered -> its order; only the server reordered -> the server order; both
    reordered -> the app's order (it just sent the change); neither -> the server order.
    """
    active = {row["id"]: row for row in result if not row.get("deleted_at")}
    local_order = _active_order(local.values())
    server_order = _active_order(server.values())
    base_ids: List[int] = []
    for value in baseline_order:
        try:
            row_id = int(value)
        except (TypeError, ValueError):
            continue
        if row_id not in base_ids:
            base_ids.append(row_id)
    base_set = set(base_ids)
    local_set, server_set = set(local_order), set(server_order)
    local_changed = ([row_id for row_id in local_order if row_id in base_set]
                     != [row_id for row_id in base_ids if row_id in local_set])
    server_changed = ([row_id for row_id in server_order if row_id in base_set]
                      != [row_id for row_id in base_ids if row_id in server_set])
    if local_changed and not server_changed:
        chosen = local_order
    elif server_changed and not local_changed:
        chosen = server_order
    elif local_changed and server_changed:
        chosen = local_order
    else:
        chosen = server_order
    ordered: List[int] = []
    seen: Set[int] = set()
    for source in (chosen, local_order, server_order):
        for row_id in source:
            if row_id in active and row_id not in seen:
                ordered.append(row_id)
                seen.add(row_id)
    for row_id in active:
        if row_id not in seen:
            ordered.append(row_id)
    for index, row_id in enumerate(ordered, 1):
        active[row_id]["sort_index"] = index


def row_matches_baseline(row: Dict, base_hash: Optional[str]) -> bool:
    """Whether a row's synced content still matches the hash saved at the last sync."""
    return _matches_baseline(row, base_hash)


def apply_manual_order(result: List[Dict], client_order: Optional[Sequence],
                       baseline_order: Optional[Sequence],
                       server_order: Optional[Sequence]) -> None:
    """Applies the active-row order for a manual sync that sends only changed events.

    client_order is the app's current active order, baseline_order the order at the last sync
    (sent by the app), server_order the account's active order before merging. Like _apply_order,
    the side that changed the order since the baseline wins; when both changed, the manually
    synchronizing app wins, and when neither changed the server order is kept.
    """
    if client_order is None:
        return
    active = {int(row["id"]): row for row in result if not row.get("deleted_at")}
    if not active:
        return

    def parse_ids(values) -> List[int]:
        ids: List[int] = []
        if not isinstance(values, (list, tuple)):
            return ids
        for value in values:
            if isinstance(value, bool):
                continue
            try:
                row_id = int(value)
            except (TypeError, ValueError):
                continue
            if row_id not in ids:
                ids.append(row_id)
        return ids

    client_ids = parse_ids(client_order)
    server_ids = parse_ids(server_order)
    if baseline_order is None:
        chosen = server_ids
    else:
        base_ids = parse_ids(baseline_order)
        base_set, client_set, server_set = set(base_ids), set(client_ids), set(server_ids)
        local_changed = ([row_id for row_id in client_ids if row_id in base_set]
                         != [row_id for row_id in base_ids if row_id in client_set])
        server_changed = ([row_id for row_id in server_ids if row_id in base_set]
                          != [row_id for row_id in base_ids if row_id in server_set])
        if local_changed and not server_changed:
            chosen = client_ids
        elif server_changed and not local_changed:
            chosen = server_ids
        elif local_changed and server_changed:
            chosen = client_ids
        else:
            chosen = server_ids
    ordered: List[int] = []
    seen: Set[int] = set()
    for source in (chosen, client_ids, server_ids):
        for row_id in source:
            if row_id in active and row_id not in seen:
                ordered.append(row_id)
                seen.add(row_id)
    remaining = sorted((row_id for row_id in active if row_id not in seen),
                       key=lambda row_id: (int(active[row_id].get("sort_index") or 0),
                                           row_id))
    ordered.extend(remaining)
    for index, row_id in enumerate(ordered, 1):
        active[row_id]["sort_index"] = index


def referenced_images(rows: Iterable[Dict]) -> Set[str]:
    """Safe image file names referenced by the rows."""
    names: Set[str] = set()
    for row in rows:
        for name in row.get("images") or []:
            if (isinstance(name, str) and name and name not in (".", "..")
                    and "/" not in name and "\\" not in name and "\x00" not in name):
                names.add(name)
    return names


def _copy_key(row: Dict):
    """The rollover that generated this row (source id, due date), or None for a normal todo."""
    source = row.get("copied_from")
    if source is None:
        return None
    return int(source), row.get("due_date") or ""


def _copy_content(row: Dict):
    images = row.get("images") or []
    fields = tuple(row[name] for name in SYNC_FIELDS if name not in ("images", "sort_index"))
    return fields, len(images)


def _activity(row: Dict) -> str:
    stamps = [row[name] for name in ("modified_at", "done_at", "reopened_at", "deleted_at")
              if row.get(name)]
    return max(stamps) if stamps else ""


def _source_activity(row: Dict, rows: Dict[int, Dict]) -> str:
    source_id = row.get("copied_from")
    source = rows.get(int(source_id)) if source_id is not None else None
    return _activity(source) if source is not None else ""


def _source_signature(row: Dict):
    """The fields that show two source rows are the same todo (ignoring the rollover's changes)."""
    fields = ("title", "notes", "created_at", "due_date", "due_time", "location", "done",
              "done_date", "diary", "address")
    return tuple(row[name] for name in fields), tuple(row.get("images") or [])


def _same_source(local_row: Dict, server_row: Dict, local: Dict[int, Dict],
                 server: Dict[int, Dict], base: Dict[int, str]) -> bool:
    """Whether the copies both sides made come from the same todo rather than two unrelated
    todos that happened to get the same id while they were never synced."""
    source_id = local_row.get("copied_from")
    if source_id is None:
        return False
    if int(source_id) in base:
        return True
    local_source, server_source = local.get(int(source_id)), server.get(int(source_id))
    if local_source is not None and server_source is not None:
        return _source_signature(local_source) == _source_signature(server_source)
    if local_source is None and server_source is None:
        return True
    return _copy_content(local_row) == _copy_content(server_row)


def _pick_copy(local_row: Dict, server_row: Dict, local: Dict[int, Dict],
               server: Dict[int, Dict]) -> Dict:
    """Which side's content to keep when both sides carried the same todo over."""
    if _copy_content(local_row) == _copy_content(server_row):
        return server_row
    local_activity, server_activity = _activity(local_row), _activity(server_row)
    if local_activity != server_activity:
        return local_row if local_activity > server_activity else server_row
    if local_activity:
        return server_row
    local_source, server_source = _source_activity(local_row, local), _source_activity(server_row, server)
    if local_source != server_source:
        return local_row if local_source > server_source else server_row
    return server_row


def _collapse_generated_copies(local: Dict[int, Dict], server: Dict[int, Dict],
                               base: Dict[int, str]) -> None:
    """Collapse the copies both sides made at day rollover (carry_over, repeat history copies).

    Both sides run carry_over / roll_repeats independently, so each may have made its own copy
    of the same todo for the same day, possibly with different ids (or different image file
    names / sort positions). They are the same event: keep one row at the server's id.
    """
    local_groups: Dict[tuple, List[Dict]] = {}
    for row in local.values():
        key = _copy_key(row)
        if key is not None:
            local_groups.setdefault(key, []).append(row)
    server_groups: Dict[tuple, List[Dict]] = {}
    for row in server.values():
        key = _copy_key(row)
        if key is not None:
            server_groups.setdefault(key, []).append(row)
    for key, local_rows in local_groups.items():
        server_rows = server_groups.get(key)
        if not server_rows:
            continue
        server_row = min(server_rows, key=lambda row: row["id"])
        local_row = min(local_rows, key=lambda row: row["id"])
        if (local_row["id"] == server_row["id"] and local_row["id"] in base):
            # The same copy (same id) already synced before: normal baseline merging must decide
            # whether the app edited it (e.g. its notes); _pick_copy could drop that edit when
            # modified_at only has minute precision.
            continue
        if not _same_source(local_row, server_row, local, server, base):
            continue
        chosen = _pick_copy(local_row, server_row, local, server)
        canonical = coerce_row({**chosen, "id": server_row["id"], "uuid": server_row["uuid"]})
        server_id = canonical["id"]
        for row in server_rows:
            if row["id"] != server_id:
                server.pop(row["id"], None)
        for row in local_rows:
            if row["id"] != server_id:
                local.pop(row["id"], None)
        server[server_id] = canonical
        if server_id not in local or any(row["id"] == server_id for row in local_rows):
            local[server_id] = canonical


def merge_rows(local_rows: Sequence[Dict], server_rows: Sequence[Dict],
               baseline: Dict, next_id_hint: int = 1,
               baseline_order: Optional[Sequence] = None) -> List[Dict]:
    """Merge local app rows into server rows.

    baseline maps an id to the hash of the server row at the last sync (missing for rows never
    synced). baseline_order is the order of the active row ids at that sync (None for old
    baselines, where the order is kept as merged). Returns the merged rows (the server state
    after the sync).
    """
    local = {row["id"]: coerce_row(row) for row in local_rows}
    server = {row["id"]: coerce_row(row) for row in server_rows}
    all_ids = set(local) | set(server)
    base: Dict[int, str] = {}
    for key, value in (baseline or {}).items():
        try:
            base[int(key)] = str(value)
        except (TypeError, ValueError):
            continue
    _collapse_generated_copies(local, server, base)
    conflicts: List[Dict] = []
    result: List[Dict] = []
    for row_id in sorted(set(local) | set(server)):
        local_row = local.get(row_id)
        server_row = server.get(row_id)
        base_hash = base.get(row_id)
        if local_row is not None and server_row is not None:
            local_hash = row_hash(local_row)
            server_hash = row_hash(server_row)
            local_unchanged = _matches_baseline(local_row, base_hash, local_hash)
            server_unchanged = _matches_baseline(server_row, base_hash, server_hash)
            if local_hash == server_hash:
                result.append(server_row)
            elif local_unchanged and not server_unchanged:
                result.append(server_row)  # only the server changed
            elif server_unchanged and not local_unchanged:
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
            elif _matches_baseline(local_row, base_hash, local_hash):
                pass  # deleted on the server, unchanged in the app
            else:
                conflicts.append(local_row)  # changed in the app while deleted on the server
        elif server_row is not None:
            server_hash = row_hash(server_row)
            if base_hash is not None and _matches_baseline(server_row, base_hash, server_hash):
                pass  # deleted in the app, unchanged on the server
            else:
                result.append(server_row)  # a new (or changed) server row
    next_id = max([int(next_id_hint or 1)] + [row_id + 1 for row_id in all_ids])
    for row in conflicts:
        copy = dict(row)
        copy["id"] = next_id
        copy["uuid"] = new_uuid()  # a separate event now
        next_id += 1
        result.append(copy)
    if baseline_order is not None:
        _apply_order(result, local, server, baseline_order)
    result.sort(key=lambda row: row["id"])
    return result


def merge_rows_report(local_rows: Sequence[Dict], server_rows: Sequence[Dict],
                       baseline: Dict, next_id_hint: int = 1,
                       baseline_order: Optional[Sequence] = None) -> tuple:
    """Merge rows by UUID and report conflicts instead of resolving them.

    A conflict is returned as a dict with the shared uuid, id, kind and the local / server
    rows (``None`` on the side where the event is missing). The server keeps its own row in
    the merged result; the app keeps its local row and shows a merge view.
    """
    local = {row["id"]: coerce_row(row) for row in local_rows}
    server = {row["id"]: coerce_row(row) for row in server_rows}
    base: Dict[int, str] = {}
    for key, value in (baseline or {}).items():
        try:
            base[int(key)] = str(value)
        except (TypeError, ValueError):
            continue
    _collapse_generated_copies(local, server, base)

    local_by_uuid: Dict[str, Dict] = {}
    for row in sorted(local.values(), key=lambda item: item["id"]):
        local_by_uuid.setdefault(row["uuid"], row)
    server_by_uuid: Dict[str, Dict] = {}
    for row in sorted(server.values(), key=lambda item: item["id"]):
        server_by_uuid.setdefault(row["uuid"], row)

    used_ids = {row["id"] for row in server.values()}
    next_id = max([int(next_id_hint or 1)] + [row_id + 1 for row_id in used_ids])
    result: List[Dict] = []
    conflicts: List[Dict] = []
    aligned_local: Dict[int, Dict] = {}

    all_uuids = set(local_by_uuid) | set(server_by_uuid)
    ordered_uuids = sorted(
        all_uuids,
        key=lambda uuid: ((server_by_uuid.get(uuid) or local_by_uuid[uuid])["id"], uuid))
    for uuid in ordered_uuids:
        local_row = local_by_uuid.get(uuid)
        server_row = server_by_uuid.get(uuid)
        if local_row is not None and server_row is not None:
            base_hash = base.get(server_row["id"])
            if base_hash is None and local_row["id"] != server_row["id"]:
                base_hash = base.get(local_row["id"])
            aligned_local[server_row["id"]] = local_row
            local_hash = row_hash(local_row)
            server_hash = row_hash(server_row)
            local_unchanged = _matches_baseline(local_row, base_hash, local_hash)
            server_unchanged = _matches_baseline(server_row, base_hash, server_hash)
            if local_hash == server_hash:
                result.append(server_row)
            elif local_unchanged and not server_unchanged:
                result.append(server_row)
            elif server_unchanged and not local_unchanged:
                result.append(coerce_row({**local_row, "id": server_row["id"],
                                          "uuid": server_row["uuid"]}))
            else:
                result.append(server_row)
                conflicts.append({
                    "uuid": uuid,
                    "id": server_row["id"],
                    "kind": "both",
                    "local": local_row,
                    "server": server_row,
                    "baseHash": base_hash,
                })
        elif local_row is not None:
            base_hash = base.get(local_row["id"])
            if base_hash is None:
                assigned_id = local_row["id"]
                if assigned_id in used_ids:
                    assigned_id = next_id
                    next_id += 1
                used_ids.add(assigned_id)
                applied = coerce_row({**local_row, "id": assigned_id})
                result.append(applied)
                aligned_local[assigned_id] = local_row
            elif _matches_baseline(local_row, base_hash):
                # Deleted on the server and unchanged in the app.
                aligned_local[local_row["id"]] = local_row
            else:
                aligned_local[local_row["id"]] = local_row
                conflicts.append({
                    "uuid": uuid,
                    "id": local_row["id"],
                    "kind": "local_only",
                    "local": local_row,
                    "server": None,
                    "baseHash": base_hash,
                })
        elif server_row is not None:
            base_hash = base.get(server_row["id"])
            if base_hash is None:
                result.append(server_row)
            elif _matches_baseline(server_row, base_hash):
                # Deleted in the app and unchanged on the server.
                pass
            else:
                result.append(server_row)
                conflicts.append({
                    "uuid": uuid,
                    "id": server_row["id"],
                    "kind": "server_only",
                    "local": None,
                    "server": server_row,
                    "baseHash": base_hash,
                })

    if baseline_order is not None:
        server_map = {row["id"]: row for row in server.values()}
        _apply_order(result, aligned_local, server_map, baseline_order)
    result.sort(key=lambda row: row["id"])
    return result, conflicts


def image_kind(name: str) -> bool:
    """Whether name looks like a supported image file name."""
    lower = (name or "").lower()
    return any(lower.endswith(suffix) for suffix in _IMAGE_SUFFIXES)
