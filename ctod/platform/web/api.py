"""HTTP API and static file handling for the CToD web server."""

import json
import logging
import mimetypes
import os
import re
import time
import urllib.parse
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImageReader

from ctod import __author__, __version__
from ctod.common.lunar import day_label, full_text
from ctod.common.sync_merge import (
    apply_manual_order,
    coerce_row,
    image_kind,
    merge_rows_report,
    referenced_images,
    row_hash,
)

from . import amap_client
from .accounts import SESSION_TTL_SECONDS, Accounts, LoginThrottle
from .contexts import ContextManager, UserContext
from .serialize import detail_dto, state_dto, todo_dto, trash_dto

log = logging.getLogger(__name__)

SESSION_COOKIE = "ctod_session"
JSON_LIMIT = 1024 * 1024
IMAGE_LIMIT = 20 * 1024 * 1024
FORMAT_SUFFIXES = {"png": ".png", "jpeg": ".jpg", "jpg": ".jpg",
                   "gif": ".gif", "bmp": ".bmp", "webp": ".webp"}

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}


class Request:
    def __init__(self, method: str, path: str, query: Dict[str, str],
                 headers: Dict[str, str], body: bytes = b"",
                 client_address: str = "", host: str = ""):
        self.method = method.upper()
        self.path = path
        self.query = query
        self.headers = headers
        self.body = body
        self.client_address = client_address
        self.host = host

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)


class Response:
    def __init__(self, body: bytes = b"", status: int = 200,
                 content_type: str = "application/json; charset=utf-8",
                 headers: Optional[Dict[str, str]] = None,
                 cookies: Optional[List[str]] = None):
        self.body = body if isinstance(body, bytes) else bytes(body)
        self.status = status
        self.content_type = content_type
        self.headers = dict(headers or {})
        self.cookies = list(cookies or [])


def json_response(data, status: int = 200, cookies: Optional[List[str]] = None,
                  headers: Optional[Dict[str, str]] = None) -> Response:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(body, status, "application/json; charset=utf-8", headers, cookies)


def error_response(status: int, code: str, detail: str = "",
                   headers: Optional[Dict[str, str]] = None) -> Response:
    return json_response({"error": code, "detail": detail or code}, status,
                         headers=headers)


def _file_mime(path: Path) -> str:
    return _MIME.get(path.suffix.lower()) or mimetypes.guess_type(str(path))[0] \
        or "application/octet-stream"


def _parse_query(raw: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for key, values in urllib.parse.parse_qs(raw, keep_blank_values=True).items():
        if values:
            result[key] = values[-1]
    return result


def _parse_cookies(raw: str) -> Dict[str, str]:
    cookies: Dict[str, str] = {}
    for item in (raw or "").split(";"):
        if "=" in item:
            name, value = item.split("=", 1)
            cookies[name.strip()] = value.strip()
    return cookies


def _safe_name(name: str) -> bool:
    return (bool(name) and len(name) <= 255 and name not in (".", "..")
            and "/" not in name and "\\" not in name and "\x00" not in name
            and Path(name).name == name)


def _parse_float(value: str) -> float:
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("invalid number")
    return number


class WebApp:
    def __init__(self, data_dir: Path, web_dir: Path, project_dir: Path,
                 accounts: Accounts, contexts: ContextManager,
                 translations: Dict[str, Dict[str, str]],
                 behind_proxy: bool = False, secure_cookies: bool = False):
        self.data_dir = Path(data_dir)
        self.web_dir = Path(web_dir).resolve()
        self.project_dir = Path(project_dir).resolve()
        self.accounts = accounts
        self.contexts = contexts
        self.translations = translations
        self.behind_proxy = behind_proxy
        self.secure_cookies = secure_cookies
        self.throttle = LoginThrottle()

    # --- helpers ---

    def _secure_request(self, req: Request) -> bool:
        if self.secure_cookies:
            return True
        if self.behind_proxy:
            proto = req.header("x-forwarded-proto", "").split(",")[0].strip().lower()
            return proto == "https"
        return False

    def _client_address(self, req: Request) -> str:
        if self.behind_proxy:
            forwarded = req.header("x-forwarded-for", "")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return req.client_address or "unknown"

    def _session_cookie(self, req: Request, token: str, max_age: int = SESSION_TTL_SECONDS) -> str:
        parts = [f"{SESSION_COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Lax",
                 f"Max-Age={max_age}"]
        if self._secure_request(req):
            parts.append("Secure")
        return "; ".join(parts)

    def _same_origin(self, req: Request) -> bool:
        origin = req.header("origin")
        if not origin:
            return True
        try:
            parsed = urllib.parse.urlsplit(origin)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https"):
            return False
        host = req.host or req.header("host")
        if not host:
            return True
        return parsed.netloc.lower() == host.lower()

    def _auth(self, req: Request) -> Tuple[Optional[Dict], Optional[str], str]:
        auth = req.header("authorization")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            user = self.accounts.session_user(token) if token else None
            return user, token or None, "bearer"
        cookies = _parse_cookies(req.header("cookie"))
        token = cookies.get(SESSION_COOKIE)
        user = self.accounts.session_user(token) if token else None
        return user, token or None, "cookie"

    @staticmethod
    def _json_body(req: Request, limit: int = JSON_LIMIT) -> Dict:
        content_type = req.header("content-type").split(";")[0].strip().lower()
        if content_type not in ("application/json",) and not content_type.endswith("+json"):
            raise ApiError(415, "unsupported_media_type", "expected application/json")
        if len(req.body) > limit:
            raise ApiError(413, "too_large", "request body is too large")
        try:
            data = json.loads(req.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "bad_json", "invalid JSON body")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "the JSON body must be an object")
        return data

    def _serve_file(self, path: Path, cache_control: str = "no-cache") -> Response:
        if not path.is_file():
            return error_response(404, "not_found")
        try:
            body = path.read_bytes()
        except OSError:
            return error_response(404, "not_found")
        return Response(body, 200, _file_mime(path),
                        {"Cache-Control": cache_control})

    def _safe_web_path(self, relative: str) -> Optional[Path]:
        relative = urllib.parse.unquote(relative)
        candidate = (self.web_dir / relative).resolve()
        try:
            candidate.relative_to(self.web_dir)
        except ValueError:
            return None
        return candidate if candidate.is_file() else None

    def _serve_static(self, req: Request) -> Response:
        path = req.path
        if path in ("/", "/index.html"):
            return self._serve_file(self.web_dir / "index.html")
        if path == "/favicon.png":
            return self._serve_file(self.project_dir / "res" / "wawaj.png",
                                    "private, max-age=86400")
        if path.startswith("/static/"):
            target = self._safe_web_path(path[len("/static/"):])
            if target is None:
                return error_response(404, "not_found")
            cache = "no-cache" if target.suffix.lower() in (".html", ".css", ".js") \
                else "private, max-age=86400"
            return self._serve_file(target, cache)
        return error_response(404, "not_found")

    # --- dispatch ---

    def dispatch(self, req: Request) -> Response:
        try:
            if req.path.startswith("/api/v1/"):
                self.contexts.maybe_tick()
                return self._dispatch_api(req)
            if req.method in ("GET", "HEAD"):
                return self._serve_static(req)
            return error_response(405, "method_not_allowed")
        except ApiError as exc:
            return error_response(exc.status, exc.code, exc.detail, exc.headers)
        except Exception:
            log.exception("request failed: %s %s", req.method, req.path)
            return error_response(500, "internal_error", "internal server error")

    def _dispatch_api(self, req: Request) -> Response:
        if req.method in ("POST", "PUT", "PATCH", "DELETE"):
            if req.header("x-requested-with") != "CToD":
                raise ApiError(403, "csrf", "missing X-Requested-With header")
            if not self._same_origin(req):
                raise ApiError(403, "bad_origin", "cross-origin request refused")
        path = req.path
        method = req.method
        if path == "/api/v1/auth/login":
            return self._login(req)
        if path == "/api/v1/auth/token":
            return self._token(req)
        if path.startswith("/api/v1/i18n/") and method == "GET":
            return self._i18n(req, path[len("/api/v1/i18n/"):])
        user, token, auth_kind = self._auth(req)
        if not user:
            raise ApiError(401, "unauthorized", "login required")
        ctx = self.contexts.get(user)
        if path == "/api/v1/sync" and method == "POST":
            return self._sync(req, ctx)
        match = re.fullmatch(r"/api/v1/sync/images/(.+)", path)
        if match and method == "PUT":
            return self._sync_upload_image(req, ctx, urllib.parse.unquote(match.group(1)))
        if path == "/api/v1/auth/logout":
            return self._logout(req, token)
        if path == "/api/v1/auth/me" and method == "GET":
            return json_response({"user": user})
        if path == "/api/v1/bootstrap" and method == "GET":
            return self._bootstrap(req, user, ctx)
        if path == "/api/v1/todos":
            if method == "GET":
                state = state_dto(ctx, include_trash=False)
                state.update(self._clock(ctx))
                return json_response(state)
            if method == "POST":
                return self._save_todo(req, ctx, -1)
            raise ApiError(405, "method_not_allowed")
        if path == "/api/v1/todos/move":
            if method != "POST":
                raise ApiError(405, "method_not_allowed")
            return self._move_todo(req, ctx)
        if path == "/api/v1/revision" and method == "GET":
            return json_response({"revision": ctx.revision, **self._clock(ctx)})
        match = re.fullmatch(r"/api/v1/todos/(\d+)", path)
        if match:
            todo_id = int(match.group(1))
            if method == "GET":
                return self._get_todo(ctx, todo_id)
            if method == "PUT":
                return self._save_todo(req, ctx, todo_id)
            if method == "DELETE":
                return self._delete_todo(req, ctx, todo_id)
            raise ApiError(405, "method_not_allowed")
        match = re.fullmatch(r"/api/v1/todos/(\d+)/(done|copy)", path)
        if match:
            if method != "POST":
                raise ApiError(405, "method_not_allowed")
            todo_id = int(match.group(1))
            action = match.group(2)
            if action == "done":
                return self._set_done(req, ctx, todo_id)
            return self._copy_todo(req, ctx, todo_id)
        if path == "/api/v1/trash" and method == "GET":
            deleted = ctx.repo.list_deleted()
            return json_response({"revision": ctx.revision,
                                  "trash": [trash_dto(ctx, todo) for todo in deleted]})
        if path == "/api/v1/trash/empty" and method == "POST":
            removed = ctx.model.emptyTrash()
            ctx.touch()
            return json_response({"removed": removed, "revision": ctx.revision})
        match = re.fullmatch(r"/api/v1/trash/(\d+)/restore", path)
        if match:
            if method != "POST":
                raise ApiError(405, "method_not_allowed")
            return self._restore_todo(req, ctx, int(match.group(1)))
        if path == "/api/v1/settings":
            if method == "GET":
                return json_response({"settings": self.accounts.get_settings(user["id"]),
                                      "amapEnabled": self._amap_enabled(ctx)})
            if method == "PATCH":
                data = self._json_body(req)
                try:
                    settings = self.accounts.update_settings(user["id"], data)
                except ValueError as exc:
                    raise ApiError(400, "invalid_settings", str(exc))
                return json_response({"settings": settings,
                                      "amapEnabled": self._amap_enabled(ctx)})
            raise ApiError(405, "method_not_allowed")
        if path == "/api/v1/patterns":
            if method == "GET":
                return json_response({"patterns": self.accounts.get_patterns(user["id"])})
            if method == "PUT":
                data = self._json_body(req)
                try:
                    patterns = self.accounts.set_patterns(user["id"], data.get("patterns"))
                except ValueError as exc:
                    raise ApiError(400, "invalid_patterns", str(exc))
                ctx.touch()
                return json_response({"patterns": patterns, "revision": ctx.revision})
            raise ApiError(405, "method_not_allowed")
        if path == "/api/v1/images" and method == "POST":
            return self._upload_image(req, ctx)
        match = re.fullmatch(r"/api/v1/(images|pasted)/(.+)", path)
        if match and method == "GET":
            return self._get_image(ctx, match.group(1), urllib.parse.unquote(match.group(2)))
        if path == "/api/v1/lunar" and method == "GET":
            return self._lunar(req)
        if path == "/api/v1/amap/search" and method == "GET":
            return json_response(amap_client.search(ctx, req.query.get("q", "")))
        if path == "/api/v1/amap/regeo" and method == "GET":
            try:
                lat = _parse_float(req.query.get("lat", ""))
                lon = _parse_float(req.query.get("lon", ""))
            except ValueError:
                raise ApiError(400, "invalid_coordinate")
            return json_response({"address": amap_client.reverse(ctx, lat, lon)})
        if path == "/api/v1/amap/convert" and method == "POST":
            data = self._json_body(req)
            try:
                lat = _parse_float(str(data.get("lat")))
                lon = _parse_float(str(data.get("lon")))
                direction = data.get("direction")
                converted = amap_client.convert(lat, lon, direction)
            except (ValueError, TypeError):
                raise ApiError(400, "invalid_coordinate")
            return json_response({"lat": converted[0], "lon": converted[1]})
        if path == "/api/v1/amap/url" and method == "GET":
            kind = req.query.get("kind", "navigate")
            if kind not in ("navigate", "show", "search"):
                raise ApiError(400, "invalid_argument")
            try:
                url = amap_client.open_url(ctx, kind, req.query.get("place", ""))
            except ValueError:
                raise ApiError(400, "invalid_argument")
            return json_response({"url": url})
        raise ApiError(404, "not_found")

    # --- auth ---

    def _login(self, req: Request) -> Response:
        data = self._json_body(req)
        username = str(data.get("username") or "")
        password = str(data.get("password") or "")
        address = self._client_address(req)
        wait = self.throttle.retry_after(address, username)
        if wait > 0:
            raise ApiError(429, "too_many_attempts", "try again later",
                           headers={"Retry-After": str(wait)})
        user = self.accounts.authenticate(username, password)
        if not user:
            self.throttle.record_failure(address, username)
            raise ApiError(401, "invalid_credentials", "wrong username or password")
        self.throttle.reset(address, username)
        token, _expires = self.accounts.create_session(user["id"])
        return json_response({"user": user},
                             cookies=[self._session_cookie(req, token)])

    def _token(self, req: Request) -> Response:
        data = self._json_body(req)
        username = str(data.get("username") or "")
        password = str(data.get("password") or "")
        address = self._client_address(req)
        wait = self.throttle.retry_after(address, username)
        if wait > 0:
            raise ApiError(429, "too_many_attempts", "try again later",
                           headers={"Retry-After": str(wait)})
        user = self.accounts.authenticate(username, password)
        if not user:
            self.throttle.record_failure(address, username)
            raise ApiError(401, "invalid_credentials", "wrong username or password")
        self.throttle.reset(address, username)
        token, expires = self.accounts.create_session(user["id"])
        return json_response({"user": user, "token": token, "expiresAt": expires})

    def _logout(self, req: Request, token: Optional[str]) -> Response:
        if token:
            self.accounts.revoke_session(token)
        return json_response({"ok": True},
                             cookies=[self._session_cookie(req, "", 0)])

    # --- state ---

    @staticmethod
    def _clock(ctx: UserContext) -> Dict:
        return {
            "serverNow": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "today": ctx.model.today().isoformat(),
            "amapEnabled": bool(amap_client.credentials(ctx)[0]),
        }

    def _amap_enabled(self, ctx: UserContext) -> bool:
        return bool(amap_client.credentials(ctx)[0])

    def _bootstrap(self, req: Request, user: Dict, ctx: UserContext) -> Response:
        state = state_dto(ctx, include_trash=True)
        state.update({
            "user": user,
            "settings": self.accounts.get_settings(user["id"]),
            "patterns": self.accounts.get_patterns(user["id"]),
            "appInfo": {"version": __version__, "author": __author__},
            **self._clock(ctx),
        })
        return json_response(state)

    # --- sync ---

    @staticmethod
    def _parse_id_list(raw) -> Optional[List[int]]:
        if not isinstance(raw, list):
            return None
        ids: List[int] = []
        for value in raw:
            if isinstance(value, bool):
                continue
            try:
                row_id = int(value)
            except (TypeError, ValueError):
                continue
            if row_id not in ids:
                ids.append(row_id)
        return ids

    def _sync(self, req: Request, ctx: UserContext) -> Response:
        """Manual sync: merge only the changed events sent by the app (or legacy full rows)."""
        data = self._json_body(req, limit=20 * 1024 * 1024)
        baseline = data.get("baseline")
        if baseline is None:
            baseline = {}
        if not isinstance(baseline, dict):
            raise ApiError(400, "invalid_sync", "baseline must be an object")
        manual = "changed" in data
        raw_changed = data.get("changed")
        rows = data.get("rows")
        if manual:
            if not isinstance(raw_changed, list):
                raise ApiError(400, "invalid_sync", "changed must be a list")
        elif not isinstance(rows, list):
            raise ApiError(400, "invalid_sync", "baseline and rows are required")

        server_rows = ctx.repo.export_rows()
        server_order = [int(row["id"]) for row in sorted(
            (row for row in server_rows if not row.get("deleted_at")),
            key=lambda row: (int(row.get("sort_index") or 0), int(row["id"])))]

        # A conflict resolved in the app's merge view is pushed as the final version.
        raw_resolved = data.get("resolved") or []
        raw_deleted = data.get("resolvedDeleted") or []
        if not isinstance(raw_resolved, list) or not isinstance(raw_deleted, list):
            raise ApiError(400, "invalid_sync", "resolved must be a list")
        resolved_uuids: set = set()
        resolved_rows: List[Dict] = []
        used_ids = {int(row["id"]) for row in server_rows}
        next_id = max([ctx.repo.next_id_hint()] + [row_id + 1 for row_id in used_ids])
        try:
            resolved_input = [coerce_row(row) for row in raw_resolved]
        except (TypeError, ValueError) as exc:
            raise ApiError(400, "invalid_data", str(exc))
        for row in resolved_input:
            if any(not _safe_name(name) or not image_kind(name) for name in row["images"]):
                raise ApiError(400, "invalid_images", "invalid image name")
            existing = next((item for item in server_rows if item["uuid"] == row["uuid"]), None)
            if existing is not None:
                row = dict(row, id=int(existing["id"]))
            elif int(row["id"]) in used_ids:
                row = dict(row, id=next_id)
                next_id += 1
            server_rows = [item for item in server_rows if item["uuid"] != row["uuid"]]
            server_rows.append(row)
            used_ids.add(int(row["id"]))
            resolved_uuids.add(row["uuid"])
            resolved_rows.append(row)
        for uuid_value in raw_deleted:
            if not isinstance(uuid_value, str) or not uuid_value:
                continue
            server_rows = [item for item in server_rows if item["uuid"] != uuid_value]
            resolved_uuids.add(uuid_value)

        baseline_order = None
        client_order = None
        if manual:
            # Start from the server state for events the app did not change, then overlay only
            # the locally changed events (and local deletions). The app sends the event hash so
            # the server can tell whether the other side (e.g. the browser) changed it too.
            local_map = {int(row["id"]): dict(row) for row in server_rows}
            temp_id = max([ctx.repo.next_id_hint()] + [row_id + 1 for row_id in local_map])
            server_by_uuid = {row["uuid"]: row for row in server_rows}
            for item in raw_changed:
                if not isinstance(item, dict):
                    raise ApiError(400, "invalid_data", "changed entries must be objects")
                if bool(item.get("deleted")):
                    uuid_value = item.get("uuid")
                    if isinstance(uuid_value, str) and uuid_value:
                        local_map = {key: value for key, value in local_map.items()
                                     if value["uuid"] != uuid_value}
                    else:
                        try:
                            local_map.pop(int(item.get("id")), None)
                        except (TypeError, ValueError):
                            pass
                    continue
                raw_row = item.get("row")
                if not isinstance(raw_row, dict):
                    raise ApiError(400, "invalid_data", "changed event row is required")
                try:
                    row = coerce_row(raw_row)
                except (TypeError, ValueError) as exc:
                    raise ApiError(400, "invalid_data", str(exc))
                if any(not _safe_name(name) or not image_kind(name) for name in row["images"]):
                    raise ApiError(400, "invalid_images", "invalid image name")
                uuid_value = row["uuid"]
                if uuid_value in resolved_uuids:
                    continue
                local_map = {key: value for key, value in local_map.items()
                             if value["uuid"] != uuid_value}
                existing = server_by_uuid.get(uuid_value)
                if existing is not None:
                    row = dict(row, id=int(existing["id"]))
                elif int(row["id"]) in local_map:
                    row = dict(row, id=temp_id)
                    temp_id += 1
                local_map[int(row["id"])] = row
            local_rows = list(local_map.values())
            client_order = self._parse_id_list(data.get("order"))
            baseline_order = self._parse_id_list(data.get("baselineOrder"))
        else:
            try:
                local_rows = [coerce_row(row) for row in rows]
            except (TypeError, ValueError) as exc:
                raise ApiError(400, "invalid_data", str(exc))
            for row in local_rows:
                if any(not _safe_name(name) or not image_kind(name) for name in row["images"]):
                    raise ApiError(400, "invalid_images", "invalid image name")
            baseline_order = self._parse_id_list(data.get("order"))

        local_for_merge = [row for row in local_rows if row["uuid"] not in resolved_uuids]
        server_for_merge = [row for row in server_rows if row["uuid"] not in resolved_uuids]
        if manual:
            merged, conflicts = merge_rows_report(
                local_for_merge, server_for_merge, baseline, ctx.repo.next_id_hint())
            merged.extend(resolved_rows)
            if client_order is not None:
                apply_manual_order(merged, client_order, baseline_order, server_order)
        else:
            merged, conflicts = merge_rows_report(
                local_for_merge, server_for_merge, baseline, ctx.repo.next_id_hint(),
                baseline_order=baseline_order)
            merged.extend(resolved_rows)
        merged.sort(key=lambda row: int(row["id"]))
        ctx.repo.replace_sync_rows(merged)
        ctx.reload()
        rows_out = ctx.repo.export_rows()
        missing = sorted(name for name in referenced_images(rows_out)
                         if not (ctx.images_dir / name).is_file())
        ctx.touch()
        return json_response({"rows": rows_out, "conflicts": conflicts,
                              "missingImages": missing, "revision": ctx.revision})

    def _sync_upload_image(self, req: Request, ctx: UserContext, name: str) -> Response:
        if not _safe_name(name) or not image_kind(name):
            raise ApiError(400, "invalid_images", "invalid image name")
        if len(req.body) == 0:
            raise ApiError(400, "empty_image")
        if len(req.body) > IMAGE_LIMIT:
            raise ApiError(413, "too_large", "image is too large")
        if self._image_suffix(req.body) is None:
            raise ApiError(400, "unsupported_image", "unsupported or invalid image")
        target = ctx.images_dir / name
        try:
            if not target.exists():
                target.write_bytes(req.body)
        except OSError as exc:
            raise ApiError(500, "upload_failed", str(exc))
        ctx.touch()
        return json_response({"ok": True})

    # --- todos ---

    def _get_todo(self, ctx: UserContext, todo_id: int) -> Response:
        for todo in ctx.model.todos():
            if todo.id == todo_id:
                return json_response({"todo": detail_dto(ctx, todo)})
        raise ApiError(404, "not_found")

    def _resolve_images(self, ctx: UserContext, images) -> Tuple[List[str], List[Path]]:
        if images is None:
            return [], []
        if not isinstance(images, list):
            raise ApiError(400, "invalid_images", "images must be a list")
        paths: List[str] = []
        pasted: List[Path] = []
        for item in images:
            if not isinstance(item, str):
                raise ApiError(400, "invalid_images", "invalid image entry")
            if item.startswith("/api/v1/images/"):
                name = item[len("/api/v1/images/"):]
                directory = ctx.images_dir
            elif item.startswith("/api/v1/pasted/"):
                name = item[len("/api/v1/pasted/"):]
                directory = ctx.pasted_dir
            else:
                raise ApiError(400, "invalid_images", "unknown image URL")
            if not _safe_name(name):
                raise ApiError(400, "invalid_images", "invalid image name")
            path = directory / name
            paths.append(str(path))
            if directory == ctx.pasted_dir:
                pasted.append(path)
        return paths, pasted

    @staticmethod
    def _conflict_for(req: Request, ctx: UserContext, todo_id: int) -> Optional[Response]:
        """Optimistic conflict check for an existing event when the client sends X-Base-Hash."""
        base_hash = req.header("X-Base-Hash")
        if not base_hash:
            return None
        row = next((item for item in ctx.repo.export_rows()
                    if int(item["id"]) == int(todo_id)), None)
        active = row is not None and not row.get("deleted_at")
        current_hash = row_hash(row) if active else ""
        if current_hash == base_hash:
            return None
        server = todo_dto(ctx, ctx.repo.get(todo_id)) if active else None
        return json_response({
            "error": "conflict",
            "detail": "The event was changed on the server",
            "server": server,
            "serverHash": current_hash,
        }, status=409)

    def _save_todo(self, req: Request, ctx: UserContext, todo_id: int) -> Response:
        data = self._json_body(req)
        if todo_id >= 0:
            conflict = self._conflict_for(req, ctx, todo_id)
            if conflict is not None:
                return conflict
        try:
            image_paths, pasted = self._resolve_images(ctx, data.get("images"))
            notes_format = data.get("notesFormat")
            if notes_format is not None:
                notes_format = str(notes_format)
            repeat_every = data.get("repeatEvery")
            if repeat_every is not None:
                repeat_every = int(repeat_every)
            payload = {
                "title": str(data.get("title") or ""),
                "notes": str(data.get("notes") or ""),
                "notesFormat": notes_format,
                "dueDate": (str(data["dueDate"]) if data.get("dueDate") else None),
                "dueTime": (str(data["dueTime"]) if data.get("dueTime") else None),
                "urgent": bool(data.get("urgent")),
                "repeat": bool(data.get("repeat")),
                "repeatUnit": (str(data["repeatUnit"]) if data.get("repeatUnit") else None),
                "repeatEvery": repeat_every,
                "location": str(data.get("location") or ""),
                "images": image_paths,
                # Missing: unchanged (a new todo can be completed).
                "achievable": (None if data.get("achievable") is None
                               else bool(data.get("achievable"))),
                "repeatStart": (str(data["repeatStart"]) if data.get("repeatStart") else None),
            }
        except (TypeError, ValueError) as exc:
            raise ApiError(400, "invalid_data", str(exc))
        saved_id = ctx.model.save(todo_id, payload)
        if saved_id < 0:
            raise ApiError(400, "save_failed", "the todo could not be saved")
        for path in pasted:
            try:
                path.unlink()
            except OSError:
                pass
        ctx.touch()
        payload = {"id": saved_id, "revision": ctx.revision}
        saved = ctx.repo.get(saved_id)
        if saved is not None:
            payload["todo"] = todo_dto(ctx, saved)
        return json_response(payload)

    def _set_done(self, req: Request, ctx: UserContext, todo_id: int) -> Response:
        data = self._json_body(req)
        conflict = self._conflict_for(req, ctx, todo_id)
        if conflict is not None:
            return conflict
        if not ctx.model.setDone(todo_id, bool(data.get("done"))):
            raise ApiError(400, "cannot_change", "the todo cannot be changed")
        ctx.touch()
        payload = {"revision": ctx.revision}
        todo = ctx.repo.get(todo_id)
        if todo is not None:
            payload["todo"] = todo_dto(ctx, todo)
        return json_response(payload)

    def _move_todo(self, req: Request, ctx: UserContext) -> Response:
        data = self._json_body(req)
        try:
            todo_id = int(data.get("id"))
            to_id = int(data.get("toId"))
        except (TypeError, ValueError):
            raise ApiError(400, "invalid_argument")
        from_row = ctx.model.row_of(todo_id)
        to_row = ctx.model.row_of(to_id)
        if from_row < 0 or to_row < 0:
            raise ApiError(404, "not_found")
        if not ctx.model.move_row(from_row, to_row):
            raise ApiError(400, "move_failed")
        ctx.touch()
        return json_response({"revision": ctx.revision,
                              "order": [todo.id for todo in ctx.model.todos()]})

    def _copy_todo(self, req: Request, ctx: UserContext, todo_id: int) -> Response:
        data = self._json_body(req)
        day = str(data.get("day") or "")
        copy_id = ctx.model.copyTo(todo_id, day)
        if copy_id < 0:
            raise ApiError(400, "copy_failed")
        ctx.touch()
        payload = {"id": copy_id, "revision": ctx.revision}
        copy_todo = ctx.repo.get(copy_id)
        if copy_todo is not None:
            payload["todo"] = todo_dto(ctx, copy_todo)
        return json_response(payload)

    def _delete_todo(self, req: Request, ctx: UserContext, todo_id: int) -> Response:
        conflict = self._conflict_for(req, ctx, todo_id)
        if conflict is not None:
            return conflict
        if not ctx.model.remove(todo_id):
            raise ApiError(404, "not_found")
        ctx.touch()
        payload = {"revision": ctx.revision}
        removed = ctx.repo.get(todo_id)
        if removed is not None:
            payload["todo"] = trash_dto(ctx, removed)
        return json_response(payload)

    def _restore_todo(self, req: Request, ctx: UserContext, todo_id: int) -> Response:
        data = self._json_body(req)
        if not ctx.model.restore(todo_id, bool(data.get("toToday"))):
            raise ApiError(400, "restore_failed")
        ctx.touch()
        payload = {"revision": ctx.revision}
        restored = ctx.repo.get(todo_id)
        if restored is not None:
            payload["todo"] = todo_dto(ctx, restored)
        return json_response(payload)

    # --- images ---

    @staticmethod
    def _image_suffix(data: bytes) -> Optional[str]:
        buffer = QBuffer()
        buffer.setData(data)
        if not buffer.open(QIODevice.ReadOnly):
            return None
        reader = QImageReader(buffer)
        name = bytes(reader.format()).decode("ascii", "ignore").lower()
        return FORMAT_SUFFIXES.get(name)

    def _upload_image(self, req: Request, ctx: UserContext) -> Response:
        if len(req.body) == 0:
            raise ApiError(400, "empty_image")
        if len(req.body) > IMAGE_LIMIT:
            raise ApiError(413, "too_large", "image is too large")
        suffix = self._image_suffix(req.body)
        if suffix is None:
            raise ApiError(400, "unsupported_image", "unsupported or invalid image")
        name = uuid.uuid4().hex + suffix
        target = ctx.pasted_dir / name
        try:
            target.write_bytes(req.body)
        except OSError as exc:
            raise ApiError(500, "upload_failed", str(exc))
        return json_response({"url": "/api/v1/pasted/" + name, "name": name})

    def _get_image(self, ctx: UserContext, kind: str, name: str) -> Response:
        if not _safe_name(name):
            raise ApiError(404, "not_found")
        directory = ctx.images_dir if kind == "images" else ctx.pasted_dir
        path = (directory / name).resolve()
        try:
            path.relative_to(directory.resolve())
        except ValueError:
            raise ApiError(404, "not_found")
        cache = "private, max-age=86400" if kind == "images" else "private, no-store"
        return self._serve_file(path, cache)

    # --- lunar / i18n ---

    def _lunar(self, req: Request) -> Response:
        try:
            if req.query.get("start") and req.query.get("end"):
                start = date.fromisoformat(req.query["start"])
                end = date.fromisoformat(req.query["end"])
            else:
                year = int(req.query.get("year", "0"))
                month = int(req.query.get("month", "0"))
                start = date(year, month, 1)
                following = date(year + (1 if month == 12 else 0),
                                 1 if month == 12 else month + 1, 1)
                end = date.fromordinal(following.toordinal() - 1)
        except (ValueError, TypeError):
            raise ApiError(400, "invalid_date")
        if (end - start).days < 0 or (end - start).days > 62:
            raise ApiError(400, "invalid_date", "range too large")
        days: Dict[str, Dict[str, str]] = {}
        current = start
        while current <= end:
            text, kind = day_label(current)
            days[current.isoformat()] = {
                "text": text, "kind": kind, "full": full_text(current)
            }
            current = date.fromordinal(current.toordinal() + 1)
        return json_response({"days": days})

    def _i18n(self, req: Request, lang: str) -> Response:
        lang = urllib.parse.unquote(lang)
        if lang not in self.translations:
            raise ApiError(404, "not_found")
        return json_response(self.translations[lang])


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str = "",
                 headers: Optional[Dict[str, str]] = None):
        super().__init__(detail or code)
        self.status = status
        self.code = code
        self.detail = detail or code
        self.headers = headers
