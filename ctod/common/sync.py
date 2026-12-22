"""Log in to a CToD server account and keep the local todos in sync with it."""

import hashlib
import json
import logging
import urllib.parse
import uuid as uuid_module
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import (
    Property,
    QByteArray,
    QObject,
    QSettings,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .model import TodoListModel
from .patterns import dedupe_patterns, merge_synced_patterns, normalize_patterns
from .storage import TodoRepository
from .sync_merge import coerce_row, image_kind, referenced_images, row_hash

log = logging.getLogger(__name__)

HOST_SETTING = "sync/host"
PORT_SETTING = "sync/port"
USER_SETTING = "sync/username"
TOKEN_SETTING = "sync/token"
DEVICE_SETTING = "sync/device"
DEFAULT_PORT = "8080"
HEARTBEAT_INTERVAL_MS = 5000


def build_base_url(host: str, port: str) -> str:
    """The server address: http://host:port, or the given http/https URL with the port field."""
    host = (host or "").strip().rstrip("/")
    port = str(port or "").strip()
    if not host:
        return ""
    if host.lower().startswith(("http://", "https://")):
        parsed = urllib.parse.urlsplit(host)
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname or ""
        if not hostname:
            return ""
        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"
        final_port = port or (str(parsed.port) if parsed.port else ("443" if scheme == "https" else "80"))
        return f"{scheme}://{hostname}:{final_port}"
    if not port or not port.isdigit() or not 1 <= int(port) <= 65535:
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{int(port)}"


class SyncService(QObject):
    """The login dialog and automatic two-way sync with a CToD web server account."""

    stateChanged = Signal()
    loginSucceeded = Signal()
    loginFailed = Signal(str)
    syncFinished = Signal(bool)
    conflictsChanged = Signal()
    editStateChanged = Signal()
    editLockLost = Signal(str)
    editLockBlocked = Signal(str)

    def __init__(self, repo: TodoRepository, model: TodoListModel, data_dir: Path,
                 settings: QSettings, parent=None, pattern_store=None, amap_service=None):
        super().__init__(parent)
        self._repo = repo
        self._model = model
        self._data_dir = Path(data_dir)
        self._images_dir = self._data_dir / "images"
        self._baseline_path = self._data_dir / "sync_baseline.json"
        self._conflicts_path = self._data_dir / "sync_conflicts.json"
        self._resolved_path = self._data_dir / "sync_resolved.json"
        self._settings = settings
        self._patterns = pattern_store
        self._amap = amap_service
        self._network = QNetworkAccessManager(self)
        self._aux_network = QNetworkAccessManager(self)
        self._aux_replies: List[QNetworkReply] = []
        self._device = str(settings.value(DEVICE_SETTING, "") or "")
        if not self._device:
            self._device = str(uuid_module.uuid4())
            settings.setValue(DEVICE_SETTING, self._device)
            settings.sync()
        self._host = str(settings.value(HOST_SETTING, "") or "")
        saved_port = str(settings.value(PORT_SETTING, "") or "")
        self._port = saved_port or (DEFAULT_PORT if self._host else "")
        self._username = str(settings.value(USER_SETTING, "") or "")
        self._token = str(settings.value(TOKEN_SETTING, "") or "")
        self._base_url = build_base_url(self._host, self._port)
        self._logged_in = bool(self._token and self._base_url)
        self._connecting = False
        self._syncing = False
        self._applying = False
        self._sync_pending = False
        self._drag_sync_pending = False
        # The local rows sent with the sync request in flight (see _apply_sync).
        self._sent_rows: Optional[List[dict]] = None
        self._last_error = ""
        self._last_sync = ""
        self._online = self._logged_in
        self._editing_uuid = ""
        self._edit_lock_held = False
        self._edit_lock_lost = False
        self._heartbeat_busy = False
        self._conflicts: List[dict] = []
        self._forced_rows: List[dict] = []
        self._forced_deleted: List[str] = []
        self._reply: Optional[QNetworkReply] = None
        self._handler = None
        if self._logged_in:
            self._load_saved_state()

        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(HEARTBEAT_INTERVAL_MS)
        self._heartbeat.timeout.connect(self._heartbeat_tick)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(800)
        self._debounce.timeout.connect(self.syncNow)
        for signal in (model.rowsInserted, model.rowsRemoved, model.rowsMoved, model.modelReset):
            signal.connect(self._schedule_sync)
        model.dataChanged.connect(self._on_data_changed)
        model.dragStarted.connect(self._on_drag_started)
        model.dragFinished.connect(self._on_drag_finished)
        if pattern_store is not None:
            pattern_store.changed.connect(self._schedule_sync)
        if amap_service is not None:
            amap_service.credentialsChanged.connect(self._schedule_sync)
        # Resume the session saved before the last exit (the token is kept until logging out).
        QTimer.singleShot(0, self, self._resume)

    # --- properties for QML ---

    def _get_host(self) -> str:
        return self._host

    def _get_port(self) -> str:
        return self._port

    def _get_username(self) -> str:
        return self._username

    def _get_logged_in(self) -> bool:
        return self._logged_in

    def _get_connecting(self) -> bool:
        return self._connecting

    def _get_syncing(self) -> bool:
        return self._syncing

    def _get_last_error(self) -> str:
        return self._last_error

    def _get_last_sync(self) -> str:
        return self._last_sync

    def _get_online(self) -> bool:
        return self._online

    def _get_conflicts(self) -> List[dict]:
        return self._conflicts

    def _get_editing(self) -> bool:
        return bool(self._editing_uuid)

    host = Property(str, _get_host, notify=stateChanged)
    port = Property(str, _get_port, notify=stateChanged)
    username = Property(str, _get_username, notify=stateChanged)
    loggedIn = Property(bool, _get_logged_in, notify=stateChanged)
    connecting = Property(bool, _get_connecting, notify=stateChanged)
    syncing = Property(bool, _get_syncing, notify=stateChanged)
    lastError = Property(str, _get_last_error, notify=stateChanged)
    lastSync = Property(str, _get_last_sync, notify=stateChanged)
    online = Property(bool, _get_online, notify=stateChanged)
    conflicts = Property("QVariantList", _get_conflicts, notify=conflictsChanged)
    editing = Property(bool, _get_editing, notify=editStateChanged)

    # --- login / logout ---

    @Slot(str, str, str, str)
    def login(self, host: str, port: str, username: str, password: str) -> None:
        host = str(host or "").strip()
        port = str(port or "").strip()
        username = str(username or "").strip()
        password = str(password or "")
        # Save what was entered (never the password), even if connecting or validating fails.
        self._host, self._port, self._username = host, port, username
        self._settings.setValue(HOST_SETTING, host)
        self._settings.setValue(PORT_SETTING, port)
        self._settings.setValue(USER_SETTING, username)
        self._settings.sync()
        base = build_base_url(host, port)
        if not host or not port or not username or not password or not base:
            self._fail_login("invalid_input")
            return
        self._base_url = base
        self._connecting = True
        self._last_error = ""
        self.stateChanged.emit()
        self._request("POST", "/api/v1/auth/token",
                      body={"username": username, "password": password},
                      token="", handler=self._on_login_reply)

    def _on_login_reply(self, status: int, data: bytes, error: str) -> None:
        self._connecting = False
        if error or status == 0:
            self._fail_login("network")
            return
        if status == 401:
            self._fail_login("invalid_credentials")
            return
        if status == 429:
            self._fail_login("too_many_attempts")
            return
        if status != 200:
            self._fail_login("server_error")
            return
        payload = self._json(data)
        token = str((payload or {}).get("token") or "")
        if not token:
            self._fail_login("server_error")
            return
        self._token = token
        self._settings.setValue(TOKEN_SETTING, token)
        self._settings.sync()
        self._logged_in = True
        self._online = True
        self._last_error = ""
        self._load_saved_state()
        self._start_heartbeat()
        self.stateChanged.emit()
        self.loginSucceeded.emit()
        self.syncNow()

    def _fail_login(self, code: str) -> None:
        self._connecting = False
        self._last_error = code
        self.stateChanged.emit()
        self.loginFailed.emit(code)

    def shutdown(self) -> None:
        """Stops the timers and requests in flight when the app exits."""
        self._debounce.stop()
        self._heartbeat.stop()
        self._logged_in = False
        self._syncing = False
        self._connecting = False
        self._cancel_request()
        self._abort_aux()

    @Slot()
    def logout(self) -> None:
        token = self._token
        if self._editing_uuid and self._logged_in:
            self._release_lock(self._editing_uuid)
        self._editing_uuid = ""
        self._edit_lock_held = False
        self._edit_lock_lost = False
        self.editStateChanged.emit()
        self._cancel_request()
        self._debounce.stop()
        self._heartbeat.stop()
        self._heartbeat_busy = False
        self._token = ""
        self._settings.setValue(TOKEN_SETTING, "")
        self._settings.sync()
        self._logged_in = False
        self._online = False
        self._connecting = False
        self._syncing = False
        self._sync_pending = False
        self._last_error = ""
        self._conflicts = []
        self.conflictsChanged.emit()
        self.stateChanged.emit()
        if token and self._base_url:
            # Tell the server the session is gone; the local logout does not wait for it.
            request = self._build_request("POST", "/api/v1/auth/logout", token=token,
                                          content_type="application/json")
            reply = self._network.post(request, QByteArray(b"{}"))
            reply.finished.connect(reply.deleteLater)

    # --- heartbeat, offline detection and edit locks ---

    def _start_heartbeat(self) -> None:
        if self._logged_in:
            self._heartbeat.start()

    def _set_online(self, online: bool) -> None:
        if self._online != online:
            self._online = online
            self.stateChanged.emit()

    def _heartbeat_tick(self) -> None:
        if not self._logged_in or not self._token or not self._base_url:
            return
        if self._heartbeat_busy:
            return
        if self._editing_uuid and not self._edit_lock_held and not self._edit_lock_lost:
            self._request_edit_lock(self._editing_uuid)
        locks = [self._editing_uuid] if self._editing_uuid and self._edit_lock_held else []
        body = {"device": self._device, "locks": locks}
        self._heartbeat_busy = True
        self._aux_post("/api/v1/sync/heartbeat", body, self._on_heartbeat_reply)

    def _on_heartbeat_reply(self, status: int, data: bytes, error: str) -> None:
        self._heartbeat_busy = False
        if not self._logged_in:
            return
        if error or status == 0:
            if self._online or self._last_error != "network":
                self._online = False
                self._last_error = "network"
                self.stateChanged.emit()
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._heartbeat.stop()
            return
        if status != 200:
            return
        payload = self._json(data) or {}
        lost = payload.get("lockLost")
        if isinstance(lost, list) and self._editing_uuid and self._editing_uuid in lost:
            self._edit_lock_held = False
            if not self._edit_lock_lost:
                self._edit_lock_lost = True
                self.editLockLost.emit(self._editing_uuid)
        was_offline = not self._online
        if was_offline or self._last_error == "network":
            self._online = True
            if self._last_error == "network":
                self._last_error = ""
            self.stateChanged.emit()
        if was_offline and not self._syncing and not self._connecting:
            # Back online: exchange data and push local changes not yet on the server.
            QTimer.singleShot(0, self, self.syncNow)

    @Slot(str)
    def beginEdit(self, uuid: str) -> None:
        uuid = str(uuid or "").strip()
        if not uuid:
            return
        if self._editing_uuid and self._editing_uuid != uuid:
            self.endEdit(self._editing_uuid)
        self._editing_uuid = uuid
        self._edit_lock_held = False
        self._edit_lock_lost = False
        self.editStateChanged.emit()
        if not self._logged_in or not self._token or not self._base_url:
            return
        self._request_edit_lock(uuid)

    def _request_edit_lock(self, uuid: str) -> None:
        if not self._logged_in or not self._token or not self._base_url:
            return
        self._aux_post("/api/v1/sync/lock", {"uuid": uuid, "device": self._device},
                       lambda s, d, e, u=uuid: self._on_lock_reply(u, s, d, e))

    def _on_lock_reply(self, uuid: str, status: int, data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if not error and status == 200:
            if uuid == self._editing_uuid:
                self._edit_lock_held = True
            else:
                # The page was closed while the lock request was in flight.
                self._release_lock(uuid)
            return
        if uuid != self._editing_uuid:
            return
        if status == 409:
            self._edit_lock_lost = True
            self.editLockBlocked.emit(uuid)

    @Slot(str)
    def endEdit(self, uuid: str) -> None:
        target = str(uuid or "").strip() or self._editing_uuid
        if not target:
            return
        if self._editing_uuid == target:
            self._editing_uuid = ""
            self._edit_lock_held = False
            self._edit_lock_lost = False
            self.editStateChanged.emit()
        if self._logged_in and self._token and self._base_url:
            self._release_lock(target)

    def _release_lock(self, uuid: str) -> None:
        if not self._logged_in or not self._token or not self._base_url:
            return
        self._aux_post("/api/v1/sync/lock/release",
                       {"uuid": uuid, "device": self._device},
                       lambda _s, _d, _e: None)

    def _abort_aux(self) -> None:
        replies, self._aux_replies = self._aux_replies, []
        for reply in replies:
            try:
                reply.abort()
                reply.deleteLater()
            except RuntimeError:
                pass

    # --- syncing ---

    def _resume(self) -> None:
        if self._logged_in:
            self._start_heartbeat()
            self.syncNow()

    def _on_data_changed(self, _top_left=None, _bottom_right=None, roles=()) -> None:
        """Sync after a todo actually changed. The local row display (expanded) and values that
        only depend on the current day (last day, delay count) are not saved changes, so they do
        not trigger a sync."""
        roles = list(roles or [])
        derived = {self._model.ExpandedRole, self._model.LastDayRole, self._model.DelayTimesRole}
        if roles and all(role in derived for role in roles):
            return
        self._schedule_sync()

    def _on_drag_started(self) -> None:
        """Hold sync while a row is being dragged: the intermediate order is not final."""
        if self._debounce.isActive():
            self._drag_sync_pending = True
            self._debounce.stop()

    def _on_drag_finished(self, changed: bool) -> None:
        pending = self._drag_sync_pending or changed or self._sync_pending
        self._drag_sync_pending = False
        self._sync_pending = False
        if pending:
            self._schedule_sync()

    def _schedule_sync(self, *_args) -> None:
        if self._model.drag_active():
            return
        if not self._logged_in or self._applying:
            return
        if self._syncing:
            self._sync_pending = True
            return
        if not self._online:
            # Offline: keep the local change; the heartbeat reconnects and pushes it.
            self._sync_pending = True
            return
        if not self._connecting:
            self._debounce.start()

    @Slot()
    def syncNow(self) -> None:
        if not self._logged_in or not self._token or not self._base_url:
            return
        if self._connecting:
            return
        if self._syncing:
            self._sync_pending = True
            return
        self._debounce.stop()
        self._syncing = True
        self._last_error = ""
        self.stateChanged.emit()
        try:
            rows = self._repo.export_rows()
        except Exception:
            log.exception("sync: cannot read local rows")
            self._finish_sync(False, "local_error")
            return
        self._sent_rows = rows
        body = {"rows": rows, "baseline": self._load_baseline(),
                "order": self._load_order_baseline()}
        if self._forced_rows:
            body["resolved"] = list(self._forced_rows)
        if self._forced_deleted:
            body["resolvedDeleted"] = list(self._forced_deleted)
        self._request("POST", "/api/v1/sync", body=body, handler=self._on_sync_reply)

    def _on_sync_reply(self, status: int, data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if error or status == 0:
            self._finish_sync(False, "network")
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._finish_sync(False, "unauthorized")
            return
        if status != 200:
            self._finish_sync(False, "server_error")
            return
        payload = self._json(data)
        rows = (payload or {}).get("rows")
        if not isinstance(rows, list):
            self._finish_sync(False, "server_error")
            return
        conflicts = (payload or {}).get("conflicts")
        if not isinstance(conflicts, list):
            conflicts = []
        self._online = True
        missing = (payload or {}).get("missingImages") or []
        if not isinstance(missing, list):
            missing = []
        self._upload_images([str(name) for name in missing], 0,
                            lambda: self._download_images_from(
                                sorted(referenced_images(rows)), 0,
                                lambda: self._apply_sync(rows, conflicts)))

    def _upload_images(self, names: List[str], index: int, done) -> None:
        if not self._logged_in:
            return
        while index < len(names):
            name = names[index]
            index += 1
            if not image_kind(name) or "/" in name or "\\" in name:
                continue
            path = self._images_dir / name
            try:
                if not path.is_file():
                    continue
                raw = path.read_bytes()
            except OSError:
                continue
            self._request("PUT", "/api/v1/sync/images/" + urllib.parse.quote(name),
                          raw=raw, content_type="application/octet-stream",
                          handler=lambda s, d, e, ni=index: self._upload_images(names, ni, done))
            return
        done()

    def _save_image(self, name: str, status: int, data: bytes, error: str,
                    names: List[str], index: int, done) -> None:
        if not self._logged_in:
            return
        if not error and status == 200 and data:
            try:
                self._images_dir.mkdir(parents=True, exist_ok=True)
                (self._images_dir / name).write_bytes(data)
            except OSError:
                log.exception("sync: cannot save image %s", name)
        self._download_images_from(names, index, done)

    def _download_images_from(self, names: List[str], index: int, done) -> None:
        if not self._logged_in:
            return
        while index < len(names):
            name = names[index]
            index += 1
            if not image_kind(name):
                continue
            if (self._images_dir / name).is_file():
                continue
            self._request("GET", "/api/v1/images/" + urllib.parse.quote(name),
                          handler=lambda s, d, e, ni=index, n=name: self._save_image(n, s, d, e, names, ni, done))
            return
        done()

    @staticmethod
    def _coerce_conflict(raw) -> Optional[dict]:
        if not isinstance(raw, dict):
            return None
        local_row = None
        server_row = None
        try:
            if isinstance(raw.get("local"), dict):
                local_row = coerce_row(raw["local"])
            if isinstance(raw.get("server"), dict):
                server_row = coerce_row(raw["server"])
        except (TypeError, ValueError):
            return None
        uuid = str(raw.get("uuid") or "")
        if not uuid:
            source = local_row or server_row
            uuid = str((source or {}).get("uuid") or "")
        if not uuid or (local_row is None and server_row is None):
            return None
        source = server_row or local_row or {}
        return {
            "uuid": uuid,
            "id": int(raw.get("id") or source.get("id") or 0),
            "kind": str(raw.get("kind") or ("both" if local_row and server_row
                                             else "local_only" if local_row else "server_only")),
            "local": local_row,
            "server": server_row,
            "baseHash": raw.get("baseHash"),
        }

    def _normalize_conflicts(self, raw) -> List[dict]:
        result: List[dict] = []
        seen = set()
        if not isinstance(raw, list):
            return result
        for item in raw:
            conflict = self._coerce_conflict(item)
            if conflict is None or conflict["uuid"] in seen:
                continue
            seen.add(conflict["uuid"])
            result.append(conflict)
        return result

    def _set_conflicts(self, conflicts: List[dict]) -> None:
        self._conflicts = conflicts
        self._persist_conflicts()
        self.conflictsChanged.emit()

    def _apply_local_rows(self, rows: List[dict]) -> bool:
        try:
            self._applying = True
            self._repo.replace_sync_rows(rows)
            self._model.reload()
        except Exception:
            log.exception("sync: cannot apply rows locally")
            self._applying = False
            return False
        self._applying = False
        return True

    def _apply_sync(self, rows: List[dict], conflicts: Optional[List[dict]] = None) -> None:
        if not self._logged_in:
            return
        clean_conflicts = self._normalize_conflicts(conflicts or [])
        # Local changes made while the request was in flight (expanding / collapsing a row,
        # completing a todo, ...) are not in the server's answer. Keep the local rows instead of
        # replacing them with the older answer: the answer becomes the new baseline and the next
        # sync, started right away, merges the local changes into it.
        local_changes = self._local_rows_changed() or self._model.drag_active()
        if local_changes:
            if clean_conflicts:
                self._set_conflicts(clean_conflicts)
            self._save_baseline(rows)
            self._sync_pending = True
        else:
            if clean_conflicts:
                conflict_by_uuid = {item["uuid"]: item for item in clean_conflicts}
                try:
                    local_now = self._repo.export_rows()
                except Exception:
                    log.exception("sync: cannot read local rows")
                    self._finish_sync(False, "local_error")
                    return
                local_by_uuid = {row["uuid"]: row for row in local_now}
                applied: List[dict] = []
                added_uuids = set()
                for raw in rows:
                    try:
                        server_row = coerce_row(raw)
                    except (TypeError, ValueError):
                        log.exception("sync: invalid server row")
                        self._finish_sync(False, "server_error")
                        return
                    uuid = server_row["uuid"]
                    if uuid in conflict_by_uuid:
                        local_row = local_by_uuid.get(uuid) or conflict_by_uuid[uuid].get("local")
                        if local_row is not None:
                            applied.append(local_row)
                            added_uuids.add(uuid)
                        # Local deleted while the server changed: keep it absent locally until
                        # the merge view decides.
                    else:
                        applied.append(server_row)
                        added_uuids.add(uuid)
                for conflict in clean_conflicts:
                    uuid = conflict["uuid"]
                    if uuid in added_uuids:
                        continue
                    local_row = local_by_uuid.get(uuid) or conflict.get("local")
                    if local_row is not None:
                        applied.append(local_row)
                        added_uuids.add(uuid)
                applied.sort(key=lambda row: int(row["id"]))
                if self._rows_differ(applied):
                    if not self._apply_local_rows(applied):
                        self._finish_sync(False, "local_error")
                        return
                self._set_conflicts(clean_conflicts)
            else:
                # Nothing changed on either side: leave the local rows and the model alone.
                # Reloading them would reset the lists and jump back to the top.
                if self._rows_differ(rows):
                    if not self._apply_local_rows(rows):
                        self._finish_sync(False, "local_error")
                        return
                if self._conflicts:
                    self._set_conflicts([])
            self._save_baseline(rows)
        if self._patterns is not None:
            self._sync_patterns(rows)
        else:
            self._sync_settings(rows)

    def _find_conflict(self, uuid: str) -> Optional[dict]:
        for conflict in self._conflicts:
            if conflict.get("uuid") == uuid:
                return conflict
        return None

    @Slot(str, "QVariantMap", result=bool)
    def resolveConflict(self, uuid: str, merged) -> bool:
        """Applies a merged version locally and queues it as the final server version."""
        uuid = str(uuid or "")
        conflict = self._find_conflict(uuid)
        if conflict is None or not isinstance(merged, dict):
            return False
        local_row = conflict.get("local")
        server_row = conflict.get("server")
        accept_delete = bool(merged.get("delete"))
        try:
            rows = self._repo.export_rows()
        except Exception:
            log.exception("sync: cannot read local rows")
            return False
        rows = [row for row in rows if row.get("uuid") != uuid]
        if not accept_delete:
            source = str(merged.get("source") or "")
            if source == "server" and server_row is not None:
                final = dict(server_row)
            elif source == "local" and local_row is not None:
                final = dict(local_row)
            else:
                final = dict(local_row if local_row is not None else (server_row or {}))
            if not final:
                return False
            for key, field in (
                ("title", "title"),
                ("notes", "notes"),
                ("notesFormat", "notes_format"),
                ("dueDate", "due_date"),
                ("dueTime", "due_time"),
                ("location", "location"),
                ("achievable", "achievable"),
                ("done", "done"),
                ("deletedAt", "deleted_at"),
            ):
                if key in merged and merged[key] is not None:
                    final[field] = merged[key]
            used_ids = {int(row["id"]) for row in rows}
            if "id" in final and int(final["id"]) not in used_ids:
                final_id = int(final["id"])
            elif local_row is not None and int(local_row["id"]) not in used_ids:
                final_id = int(local_row["id"])
            elif server_row is not None and int(server_row["id"]) not in used_ids:
                final_id = int(server_row["id"])
            else:
                final_id = max([self._repo.next_id_hint()] + [row_id + 1 for row_id in used_ids])
            final["id"] = final_id
            final["uuid"] = uuid
            try:
                final_row = coerce_row(final)
            except (TypeError, ValueError):
                return False
            rows.append(final_row)
            rows.sort(key=lambda row: int(row["id"]))
            if not self._apply_local_rows(rows):
                return False
            self._forced_rows = [row for row in self._forced_rows if row.get("uuid") != uuid]
            self._forced_deleted = [value for value in self._forced_deleted if value != uuid]
            self._forced_rows.append(final_row)
        else:
            rows.sort(key=lambda row: int(row["id"]))
            if not self._apply_local_rows(rows):
                return False
            self._forced_rows = [row for row in self._forced_rows if row.get("uuid") != uuid]
            self._forced_deleted = [value for value in self._forced_deleted if value != uuid]
            self._forced_deleted.append(uuid)
        self._persist_forced()
        remaining = [item for item in self._conflicts if item.get("uuid") != uuid]
        self._set_conflicts(remaining)
        if self._logged_in:
            if self._online:
                self.syncNow()
            else:
                self._sync_pending = True
        return True

    def _load_saved_state(self) -> None:
        self._conflicts = []
        self._forced_rows = []
        self._forced_deleted = []
        try:
            data = json.loads(self._conflicts_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("target") == self._target_key():
                self._conflicts = self._normalize_conflicts(data.get("conflicts"))
        except (OSError, ValueError):
            pass
        try:
            data = json.loads(self._resolved_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("target") == self._target_key():
                for raw in data.get("rows") or []:
                    try:
                        self._forced_rows.append(coerce_row(raw))
                    except (TypeError, ValueError):
                        continue
                deleted = data.get("deleted") or []
                if isinstance(deleted, list):
                    self._forced_deleted = [str(value) for value in deleted
                                            if isinstance(value, str) and value]
        except (OSError, ValueError):
            pass
        self.conflictsChanged.emit()

    def _persist_conflicts(self) -> None:
        self._write_json_file(self._conflicts_path, {
            "target": self._target_key(), "conflicts": self._conflicts})

    def _persist_forced(self) -> None:
        self._write_json_file(self._resolved_path, {
            "target": self._target_key(), "rows": self._forced_rows,
            "deleted": self._forced_deleted})

    def _write_json_file(self, path: Path, data: Dict) -> None:
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            temp.replace(path)
        except OSError:
            log.exception("sync: cannot write %s", path.name)

    def _rows_differ(self, rows: List[dict]) -> bool:
        """Whether the server rows differ from the local rows (anything to apply)."""
        try:
            server_rows = [coerce_row(row) for row in rows]
            return server_rows != self._repo.export_rows()
        except Exception:
            return True  # let replace_sync_rows handle (and report) the problem

    def _local_rows_changed(self) -> bool:
        """Whether the local rows differ from the ones sent with the sync request in flight."""
        sent = self._sent_rows
        if sent is None:
            return False
        try:
            return self._repo.export_rows() != sent
        except Exception:
            log.exception("sync: cannot read local rows")
            return True

    def _finish_sync_ok(self) -> None:
        self._last_sync = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self._forced_rows or self._forced_deleted:
            self._forced_rows = []
            self._forced_deleted = []
            self._persist_forced()
        self._finish_sync(True, "")

    def _sync_patterns(self, rows: List[dict]) -> None:
        if not self._logged_in or self._patterns is None:
            return
        self._request("GET", "/api/v1/patterns",
                      handler=lambda s, d, e: self._on_patterns_reply(rows, s, d, e))

    def _on_patterns_reply(self, rows: List[dict], status: int,
                           data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if error or status == 0:
            self._finish_sync(False, "network")
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._finish_sync(False, "unauthorized")
            return
        if status != 200:
            self._finish_sync(False, "server_error")
            return
        payload = self._json(data) or {}
        server = payload.get("patterns")
        if not isinstance(server, list):
            self._finish_sync(False, "server_error")
            return
        try:
            local = list(self._patterns.property("patterns") or [])
            merged, upload = merge_synced_patterns(
                local, server, self._load_pattern_baseline())
        except ValueError:
            self._finish_sync(False, "server_error")
            return
        if upload:
            self._request("PUT", "/api/v1/patterns", body={"patterns": merged},
                          handler=lambda s, d, e: self._on_patterns_put_reply(
                              rows, merged, s, d, e))
            return
        self._apply_patterns(rows, merged)

    def _on_patterns_put_reply(self, rows: List[dict], merged: List[str],
                               status: int, data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if error or status == 0:
            self._finish_sync(False, "network")
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._finish_sync(False, "unauthorized")
            return
        if status != 200:
            self._finish_sync(False, "server_error")
            return
        payload = self._json(data) or {}
        saved = payload.get("patterns")
        if isinstance(saved, list):
            try:
                merged = normalize_patterns(saved)
            except ValueError:
                pass
        self._apply_patterns(rows, merged)

    def _apply_patterns(self, rows: List[dict], patterns: List[str]) -> None:
        try:
            self._applying = True
            self._patterns.replace_patterns(patterns)
        except Exception:
            log.exception("sync: cannot apply the server patterns")
            self._applying = False
            self._finish_sync(False, "local_error")
            return
        self._applying = False
        self._save_baseline(rows, patterns)
        self._sync_settings(rows, patterns)

    @staticmethod
    def _credential_hash(value: str) -> str:
        return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()

    def _sync_settings(self, rows: List[dict], patterns: Optional[List[str]] = None) -> None:
        if not self._logged_in:
            return
        if self._amap is None:
            self._finish_sync_ok()
            return
        self._request("GET", "/api/v1/settings",
                      handler=lambda s, d, e: self._on_settings_reply(rows, patterns, s, d, e))

    def _on_settings_reply(self, rows: List[dict], patterns: Optional[List[str]], status: int,
                           data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if error or status == 0:
            self._finish_sync(False, "network")
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._finish_sync(False, "unauthorized")
            return
        if status != 200:
            self._finish_sync(False, "server_error")
            return
        payload = self._json(data) or {}
        settings = payload.get("settings")
        if not isinstance(settings, dict):
            self._finish_sync(False, "server_error")
            return
        local_key = str(self._amap.property("key") or "")
        local_secret = str(self._amap.property("secret") or "")
        server_key = str(settings.get("amapKey") or "")
        server_secret = str(settings.get("amapSecret") or "")
        local_hashes = (self._credential_hash(local_key), self._credential_hash(local_secret))
        server_hashes = (self._credential_hash(server_key), self._credential_hash(server_secret))
        base = self._load_amap_baseline()
        upload = False
        use = (local_key, local_secret)
        if base is None:
            if (local_key, local_secret) == (server_key, server_secret):
                use = (local_key, local_secret)
            elif server_key == "" and server_secret == "":
                upload = True
            else:
                use = (server_key, server_secret)
        else:
            local_changed = local_hashes != base
            server_changed = server_hashes != base
            if local_changed and not server_changed:
                upload = True
            elif server_changed:
                use = (server_key, server_secret)
            else:
                use = (local_key, local_secret)
        if upload:
            self._request("PATCH", "/api/v1/settings",
                          body={"amapKey": local_key, "amapSecret": local_secret},
                          handler=lambda s, d, e: self._on_settings_patch_reply(
                              rows, patterns, local_key, local_secret, s, d, e))
            return
        self._apply_amap(rows, patterns, use[0], use[1])

    def _on_settings_patch_reply(self, rows: List[dict], patterns: Optional[List[str]],
                                 key: str, secret: str, status: int,
                                 data: bytes, error: str) -> None:
        if not self._logged_in:
            return
        if error or status == 0:
            self._finish_sync(False, "network")
            return
        if status == 401:
            self._clear_session("unauthorized")
            self._finish_sync(False, "unauthorized")
            return
        if status != 200:
            self._finish_sync(False, "server_error")
            return
        payload = self._json(data) or {}
        settings = payload.get("settings")
        if isinstance(settings, dict):
            key = str(settings.get("amapKey") or "")
            secret = str(settings.get("amapSecret") or "")
        self._apply_amap(rows, patterns, key, secret)

    def _apply_amap(self, rows: List[dict], patterns: Optional[List[str]],
                    key: str, secret: str) -> None:
        try:
            self._applying = True
            self._amap.setCredentials(key, secret)
        except Exception:
            log.exception("sync: cannot apply the account AMap credentials")
            self._applying = False
            self._finish_sync(False, "local_error")
            return
        self._applying = False
        self._save_baseline(rows, patterns,
                            (self._credential_hash(key), self._credential_hash(secret)))
        self._finish_sync_ok()

    def _finish_sync(self, ok: bool, code: str) -> None:
        self._syncing = False
        self._sent_rows = None
        if ok:
            self._online = True
        elif code == "network":
            self._online = False
        self._last_error = code
        self.stateChanged.emit()
        self.syncFinished.emit(ok)
        if self._sync_pending and not self._model.drag_active():
            self._sync_pending = False
            if ok:
                QTimer.singleShot(0, self, self.syncNow)

    def _clear_session(self, code: str) -> None:
        self._token = ""
        self._settings.setValue(TOKEN_SETTING, "")
        self._settings.sync()
        self._logged_in = False
        self._online = False
        self._heartbeat.stop()
        self._heartbeat_busy = False
        self._editing_uuid = ""
        self._edit_lock_held = False
        self._edit_lock_lost = False
        self.editStateChanged.emit()
        self._last_error = code
        self.stateChanged.emit()

    # --- baseline ---

    def _target_key(self) -> str:
        return f"{self._username}@{self._host}:{self._port}"

    def _load_baseline_data(self) -> Dict:
        try:
            data = json.loads(self._baseline_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or data.get("target") != self._target_key():
            return {}
        return data

    def _load_baseline(self) -> Dict[str, str]:
        hashes = self._load_baseline_data().get("hashes")
        if not isinstance(hashes, dict):
            return {}
        return {str(key): value for key, value in hashes.items() if isinstance(value, str)}

    def _load_order_baseline(self) -> Optional[List[int]]:
        """The active row ids in list order at the last sync, or None for an old baseline."""
        order = self._load_baseline_data().get("order")
        if not isinstance(order, list):
            return None
        ids: List[int] = []
        for value in order:
            if isinstance(value, bool):
                continue
            try:
                row_id = int(value)
            except (TypeError, ValueError):
                continue
            if row_id not in ids:
                ids.append(row_id)
        return ids

    def _load_pattern_baseline(self) -> List[str]:
        patterns = self._load_baseline_data().get("patterns")
        if not isinstance(patterns, list):
            return []
        try:
            return normalize_patterns(patterns)
        except ValueError:
            return []

    def _load_amap_baseline(self) -> Optional[Tuple[str, str]]:
        data = self._load_baseline_data()
        key = data.get("amapKeyHash")
        secret = data.get("amapSecretHash")
        if isinstance(key, str) and isinstance(secret, str):
            return key, secret
        return None

    def _save_baseline(self, rows: List[dict], patterns: Optional[List[str]] = None,
                       amap: Optional[Tuple[str, str]] = None) -> None:
        hashes = {}
        for row in rows:
            try:
                hashes[str(row["id"])] = row_hash(row)
            except (KeyError, TypeError, ValueError):
                continue
        if self._conflicts:
            # A conflicted event keeps the baseline from before the conflict until the user
            # resolves it in the merge view; otherwise its local version would silently win.
            old_hashes = self._load_baseline()
            for conflict in self._conflicts:
                keys = set()
                if conflict.get("id"):
                    keys.add(str(conflict["id"]))
                for side in ("local", "server"):
                    row = conflict.get(side)
                    if isinstance(row, dict) and row.get("id") is not None:
                        keys.add(str(row["id"]))
                for key in keys:
                    if key in old_hashes:
                        hashes[key] = old_hashes[key]
                    else:
                        hashes.pop(key, None)
        if patterns is None:
            patterns = self._load_pattern_baseline()
        if amap is None:
            amap = self._load_amap_baseline()
        order: List[int] = []
        try:
            active = [row for row in rows if not row.get("deleted_at")]
            active.sort(key=lambda row: (int(row.get("sort_index") or 0), int(row["id"])))
            order = [int(row["id"]) for row in active]
        except (KeyError, TypeError, ValueError):
            order = []
        data = {
            "target": self._target_key(),
            "hashes": hashes,
            "order": order,
            "patterns": dedupe_patterns(list(patterns)),
        }
        if amap is not None:
            data["amapKeyHash"], data["amapSecretHash"] = amap
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            temp = self._baseline_path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            temp.replace(self._baseline_path)
        except OSError:
            log.exception("sync: cannot write the baseline")

    # --- HTTP ---

    def _cancel_request(self) -> None:
        reply = self._reply
        self._reply = None
        self._handler = None
        if reply is not None:
            reply.abort()
            reply.deleteLater()

    def _json(self, data: bytes) -> Optional[dict]:
        try:
            value = json.loads(bytes(data).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def _build_request(self, method: str, path: str, body=None, raw: Optional[bytes] = None,
                       token: Optional[str] = None, content_type: str = "") -> QNetworkRequest:
        request = QNetworkRequest(QUrl(self._base_url + path))
        request.setTransferTimeout(15000)
        request.setAttribute(QNetworkRequest.Attribute.Http2AllowedAttribute, False)
        request.setRawHeader(b"X-Requested-With", b"CToD")
        request.setRawHeader(b"Accept", b"application/json")
        use_token = self._token if token is None else token
        if use_token:
            request.setRawHeader(b"Authorization", b"Bearer " + use_token.encode("utf-8"))
        if body is not None:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                              "application/json; charset=utf-8")
        elif raw is not None:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                              content_type or "application/octet-stream")
        return request

    def _request(self, method: str, path: str, body=None, raw: Optional[bytes] = None,
                 token: Optional[str] = None, content_type: str = "", handler=None) -> None:
        if self._reply is not None:
            # Only one request at a time; drop a stale one before starting a new operation.
            self._cancel_request()
        request = self._build_request(method, path, body, raw, token, content_type)
        if body is not None:
            payload = QByteArray(json.dumps(body, ensure_ascii=False).encode("utf-8"))
        else:
            payload = QByteArray(raw or b"")
        if method == "GET":
            reply = self._network.get(request)
        elif method == "POST":
            reply = self._network.post(request, payload)
        elif method == "PUT":
            reply = self._network.put(request, payload)
        elif method == "DELETE":
            reply = self._network.deleteResource(request)
        else:
            reply = self._network.sendCustomRequest(request, method.encode("ascii"), payload)
        self._reply = reply
        self._handler = handler
        reply.finished.connect(lambda r=reply: self._on_reply(r))

    def _adopt_final_url(self, final_url: QUrl) -> None:
        """After a redirect (HTTP -> HTTPS), keep using the final scheme/host/port."""
        if not final_url.isValid() or not final_url.host():
            return
        scheme = final_url.scheme().lower()
        if scheme not in ("http", "https"):
            return
        host = final_url.host()
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = final_url.port()
        if port == -1:
            port = 443 if scheme == "https" else 80
        base = f"{scheme}://{host}:{port}"
        if base == self._base_url:
            return
        self._base_url = base
        new_host = f"{scheme}://{host}"
        new_port = str(port)
        if new_host != self._host or new_port != self._port:
            self._host, self._port = new_host, new_port
            self._settings.setValue(HOST_SETTING, new_host)
            self._settings.setValue(PORT_SETTING, new_port)
            self._settings.sync()
            self.stateChanged.emit()

    def _aux_post(self, path: str, body: Dict, handler) -> None:
        """A request that does not share the single sync reply slot (heartbeat and locks)."""
        if not self._token or not self._base_url:
            return
        request = self._build_request("POST", path, body=body)
        payload = QByteArray(json.dumps(body, ensure_ascii=False).encode("utf-8"))
        reply = self._aux_network.post(request, payload)
        self._aux_replies.append(reply)

        def done(r: QNetworkReply = reply) -> None:
            try:
                self._aux_replies.remove(r)
            except ValueError:
                pass
            status = r.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            status = int(status) if status is not None else 0
            data = bytes(r.readAll())
            error = ""
            if r.error() != QNetworkReply.NetworkError.NoError and status == 0:
                error = "network"
            r.deleteLater()
            if handler is not None:
                try:
                    handler(status, data, error)
                except RuntimeError:
                    pass

        reply.finished.connect(done)

    def _on_reply(self, reply: QNetworkReply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return
        handler = self._handler
        self._reply = None
        self._handler = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        status = int(status) if status is not None else 0
        data = bytes(reply.readAll())
        error = ""
        if reply.error() != QNetworkReply.NetworkError.NoError and status == 0:
            error = "network"
        final_url = QUrl(reply.url())
        reply.deleteLater()
        if status != 0:
            self._adopt_final_url(final_url)
        if handler is not None:
            handler(status, data, error)
