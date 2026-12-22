import json
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from ctod.platform.web.accounts import LoginThrottle


def png_bytes():
    image = QImage(2, 2, QImage.Format_RGB32)
    image.fill(Qt.red)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


def error_code(response):
    return json.loads(response.body.decode("utf-8"))["error"]


def test_removed_endpoints_and_static_errors(api, web, qapp):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    for method, path in [("POST", "/api/v1/test-mode"),
                         ("POST", "/api/v1/import/desktop"),
                         ("POST", "/api/v1/auth/password")]:
        response = api.call(method, path, body={}, token=token)
        assert response.status == 404
        assert error_code(response) == "not_found"
    # Unauthenticated calls are rejected before route lookup.
    assert api.call("GET", "/api/v1/todos").status == 401
    assert api.call("GET", "/").status == 200
    assert "text/html" in api.call("GET", "/").content_type
    assert api.call("GET", "/favicon.png").content_type == "image/png"
    static = api.call("GET", "/static/js/app.js")
    assert static.status == 200 and "Cache-Control" in static.headers
    assert api.call("GET", "/static/../ctod/__init__.py").status == 404
    assert api.call("GET", "/static/%2e%2e/ctod/__init__.py").status == 404
    assert api.call("GET", "/missing").status == 404
    assert api.call("POST", "/index.html").status == 405
    # Unknown API path still needs auth first, then 404.
    assert api.call("GET", "/api/v1/nope", token=token).status == 404


def test_csrf_origin_and_json_errors(api, web):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    response = api.call("POST", "/api/v1/todos", body={"title": "x"}, token=token,
                        headers={"X-Requested-With": ""})
    # Empty header is passed explicitly, so the server rejects it.
    assert response.status == 403 and error_code(response) == "csrf"
    response = api.call("POST", "/api/v1/todos", body={"title": "x"}, token=token,
                        headers={"Origin": "http://evil.example"})
    assert response.status == 403 and error_code(response) == "bad_origin"
    assert api.call("POST", "/api/v1/todos", body={"title": "x"}, token=token,
                    headers={"Origin": "http://localhost"}).status == 200
    assert api.call("POST", "/api/v1/todos", raw=b'{"title":1}',
                    token=token, content_type="text/plain").status == 415
    assert api.call("POST", "/api/v1/todos", raw=b"{bad", token=token,
                    content_type="application/json").status == 400
    assert api.call("POST", "/api/v1/todos", raw=b"[]", token=token,
                    content_type="application/json").status == 400
    assert api.call("POST", "/api/v1/todos", raw=b"{}", token=token,
                    content_type="application/json").status == 400  # empty title


def test_login_token_cookie_logout_and_throttle(api, web):
    app, accounts, contexts, tmp_path = web
    accounts.create_user("alice", "pw")
    bad = api.call("POST", "/api/v1/auth/login", body={"username": "alice", "password": "no"})
    assert bad.status == 401 and error_code(bad) == "invalid_credentials"
    ok = api.call("POST", "/api/v1/auth/login", body={"username": "alice", "password": "pw"})
    assert ok.status == 200
    cookie = ok.cookies[0]
    assert "ctod_session=" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert "Secure" not in cookie
    token = cookie.split(";")[0].split("=", 1)[1]
    me = api.call("GET", "/api/v1/auth/me", cookie=token)
    assert me.status == 200 and api.data(me)["user"]["username"] == "alice"
    assert api.call("GET", "/api/v1/auth/me", token=token).status == 200
    assert api.call("GET", "/api/v1/auth/me").status == 401
    logout = api.call("POST", "/api/v1/auth/logout", token=token)
    assert logout.status == 200 and "Max-Age=0" in logout.cookies[0]
    assert api.call("GET", "/api/v1/auth/me", token=token).status == 401

    # Token endpoint + secure cookies behind a TLS proxy.
    app.behind_proxy = True
    token_response = api.call("POST", "/api/v1/auth/token", body={
        "username": "alice", "password": "pw"},
        headers={"X-Forwarded-Proto": "https"})
    assert token_response.status == 200
    assert "Secure" in api.call(
        "POST", "/api/v1/auth/login", body={"username": "alice", "password": "pw"},
        headers={"X-Forwarded-Proto": "https"}).cookies[0]
    # Throttling after repeated failures.
    app.throttle = LoginThrottle(limit=2, window_seconds=60)
    for _ in range(2):
        assert api.call("POST", "/api/v1/auth/login",
                        body={"username": "alice", "password": "bad"},
                        address="10.0.0.1").status == 401
    blocked = api.call("POST", "/api/v1/auth/login",
                       body={"username": "alice", "password": "pw"}, address="10.0.0.1")
    assert blocked.status == 429 and "Retry-After" in blocked.headers
    assert api.call("POST", "/api/v1/auth/login",
                    body={"username": "alice", "password": "pw"}, address="10.0.0.2").status == 200


def test_multi_user_isolation(api, web):
    app, accounts, contexts, tmp_path = web
    alice = api.login(accounts, "alice", "pw")
    bob = api.login(accounts, "bob", "pw")
    created = api.call("POST", "/api/v1/todos", token=alice,
                       body={"title": "alice only"})
    todo_id = api.data(created)["id"]
    alice_list = api.data(api.call("GET", "/api/v1/todos", token=alice))["todos"]
    assert [item["title"] for item in alice_list] == ["alice only"]
    bob_list = api.data(api.call("GET", "/api/v1/todos", token=bob))["todos"]
    assert bob_list == []
    assert api.call("GET", f"/api/v1/todos/{todo_id}", token=bob).status == 404
    assert api.call("DELETE", f"/api/v1/todos/{todo_id}", token=bob).status == 404
    assert api.data(api.call("GET", "/api/v1/trash", token=bob))["trash"] == []
    bob_created = api.call("POST", "/api/v1/todos", token=bob, body={"title": "bob only"})
    assert api.data(bob_created)["id"] == todo_id  # separate SQLite databases
    alice_todo = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=alice))["todo"]
    assert alice_todo["title"] == "alice only"


def test_bootstrap_settings_and_removed_features(api, web):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    boot = api.data(api.call("GET", "/api/v1/bootstrap", token=token))
    assert boot["user"]["username"] == "alice"
    assert boot["today"] == date.today().isoformat()
    assert "testMode" not in boot and "language" not in boot
    assert "testMode" not in boot["settings"] and "language" not in boot["settings"]
    assert boot["settings"]["calendarShown"] is True
    assert "appInfo" in boot and boot["appInfo"]["version"]
    settings = api.data(api.call("GET", "/api/v1/settings", token=token))
    assert set(settings["settings"]) == {"calendarShown", "showCompleted", "amapKey", "amapSecret"}
    updated = api.call("PATCH", "/api/v1/settings", token=token, body={
        "calendarShown": False, "showCompleted": False, "amapKey": " k "})
    assert updated.status == 200
    data = api.data(updated)["settings"]
    assert data["calendarShown"] is False and data["showCompleted"] is False
    assert data["amapKey"] == "k"
    assert api.call("PATCH", "/api/v1/settings", token=token,
                    body={"amapSecret": 5}).status == 400
    assert api.call("PUT", "/api/v1/settings", token=token, body={}).status == 405


def test_todo_crud_actions_trash_and_move(api, web):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    today = date.today().isoformat()
    created = api.call("POST", "/api/v1/todos", token=token, body={
        "title": "first", "notes": "note text", "notesFormat": "", "dueDate": today,
        "dueTime": "09:00", "urgent": True, "repeat": True, "repeatUnit": "day",
        "repeatEvery": 2, "location": "home", "achievable": True})
    assert created.status == 200
    todo_id = api.data(created)["id"]
    detail = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]
    assert detail["title"] == "first" and detail["notes"] == "note text"
    assert detail["urgent"] is True and detail["repeat"] is True
    assert detail["repeatUnit"] == "day" and detail["repeatEvery"] == 2
    assert detail["achievable"] is True
    assert detail["location"] == "home"
    assert detail["hash"] and detail["uuid"] and detail["createdAt"]
    for removed in ("diary", "address", "startTime", "endTime", "chosenStartTime",
                    "chosenEndTime", "expanded", "priority"):
        assert removed not in detail, removed

    updated = api.call("PUT", f"/api/v1/todos/{todo_id}", token=token,
                       body={"title": "changed", "notes": "edited"})
    assert updated.status == 200
    detail = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]
    assert detail["title"] == "changed" and detail["notes"] == "edited"

    revoked = api.call("POST", f"/api/v1/todos/{todo_id}/done", token=token, body={"done": True})
    assert revoked.status == 200
    state = api.data(api.call("GET", "/api/v1/todos", token=token))
    item = next(entry for entry in state["todos"] if entry["id"] == todo_id)
    assert item["done"] is True and item["doneAt"] and item["doneDate"] == today
    assert item["hasNotes"] is True and item["modifiedAt"] and item["hash"]
    assert "expanded" not in item

    # Expanded state is local-only and the old endpoint is gone.
    assert api.call("POST", f"/api/v1/todos/{todo_id}/expanded", token=token,
                    body={"expanded": False}).status == 404
    assert api.call("POST", "/api/v1/todos/9999/expanded", token=token,
                    body={"expanded": True}).status == 404

    copy = api.call("POST", f"/api/v1/todos/{todo_id}/copy", token=token, body={"day": today})
    assert copy.status == 200 and api.data(copy)["id"] != todo_id
    assert api.call("POST", "/api/v1/todos/9999/copy", token=token,
                    body={}).status == 400
    copy_done = api.call("POST", "/api/v1/todos/9999/done", token=token, body={"done": True})
    assert copy_done.status == 400

    second = api.data(api.call("POST", "/api/v1/todos", token=token, body={"title": "second"}))
    third = api.data(api.call("POST", "/api/v1/todos", token=token, body={"title": "third"}))
    moved = api.call("POST", "/api/v1/todos/move", token=token,
                     body={"id": third["id"], "toId": todo_id})
    assert moved.status == 200
    order = [entry["title"] for entry in api.data(
        api.call("GET", "/api/v1/todos", token=token))["todos"]]
    assert order[0] in ("changed", "third")
    assert api.call("POST", "/api/v1/todos/move", token=token,
                    body={"id": 9999, "toId": todo_id}).status == 404
    assert api.call("POST", "/api/v1/todos/move", token=token,
                    body={"id": "x"}).status == 400
    second_id = second["id"]

    deleted = api.call("DELETE", f"/api/v1/todos/{second_id}", token=token)
    assert deleted.status == 200
    trash = api.data(api.call("GET", "/api/v1/trash", token=token))["trash"]
    assert [entry["id"] for entry in trash] == [second_id] and trash[0]["deletedAt"]
    assert api.call("DELETE", f"/api/v1/todos/{second_id}", token=token).status == 404
    assert api.call("POST", f"/api/v1/trash/{second_id}/restore", token=token,
                    body={"toToday": False}).status == 200
    assert api.data(api.call("GET", "/api/v1/trash", token=token))["trash"] == []
    assert api.call("POST", "/api/v1/trash/9999/restore", token=token,
                    body={}).status == 400
    api.call("DELETE", f"/api/v1/todos/{second_id}", token=token)
    emptied = api.call("POST", "/api/v1/trash/empty", token=token, body={})
    assert emptied.status == 200 and api.data(emptied)["removed"] == 1
    assert api.call("GET", "/api/v1/todos", token=token).status == 200
    assert api.call("GET", f"/api/v1/todos/{todo_id}/nope", token=token).status == 404


def test_todo_save_conflicts_with_base_hash(api, web):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    created = api.data(api.call("POST", "/api/v1/todos", token=token,
                                body={"title": "original", "notes": "n"}))
    todo_id = created["id"]
    created_dto = created["todo"]
    assert created_dto["hash"] and created_dto["id"] == todo_id
    listed = api.data(api.call("GET", "/api/v1/todos", token=token))["todos"][0]
    assert listed["hash"] == created_dto["hash"]

    # A stale base hash rejects the save and returns the current server version.
    conflict = api.call("PUT", f"/api/v1/todos/{todo_id}", token=token,
                        body={"title": "local edit", "notes": "n"},
                        headers={"X-Base-Hash": "stale"})
    assert conflict.status == 409
    payload = api.data(conflict)
    assert payload["error"] == "conflict"
    assert payload["server"]["id"] == todo_id and payload["server"]["title"] == "original"
    assert payload["serverHash"] == listed["hash"] and payload["serverHash"] != "stale"
    unchanged = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]
    assert unchanged["title"] == "original"

    # Matching base hash saves and returns the new hash.
    saved = api.call("PUT", f"/api/v1/todos/{todo_id}", token=token,
                     body={"title": "changed", "notes": "n"},
                     headers={"X-Base-Hash": listed["hash"]})
    assert saved.status == 200
    saved_dto = api.data(saved)["todo"]
    assert saved_dto["title"] == "changed" and saved_dto["hash"] != listed["hash"]
    detail = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]
    assert detail["hash"] == saved_dto["hash"]

    # Without X-Base-Hash the old unconditional behavior is kept.
    assert api.call("PUT", f"/api/v1/todos/{todo_id}", token=token,
                    body={"title": "no base", "notes": "n"}).status == 200
    current = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]

    # Done and delete also reject a stale base hash.
    done_conflict = api.call("POST", f"/api/v1/todos/{todo_id}/done", token=token,
                             body={"done": True}, headers={"X-Base-Hash": "old"})
    assert done_conflict.status == 409 and api.data(done_conflict)["error"] == "conflict"
    assert api.data(done_conflict)["server"]["done"] is False
    assert api.call("POST", f"/api/v1/todos/{todo_id}/done", token=token,
                    body={"done": True},
                    headers={"X-Base-Hash": current["hash"]}).status == 200
    done_list = api.data(api.call("GET", "/api/v1/todos", token=token))["todos"]
    done = next(entry for entry in done_list if entry["id"] == todo_id)
    assert done["done"] is True and done["hash"] and done["lastDay"] >= done["dueDate"]
    delete_conflict = api.call("DELETE", f"/api/v1/todos/{todo_id}", token=token,
                               headers={"X-Base-Hash": current["hash"]})
    assert delete_conflict.status == 409 and api.data(delete_conflict)["error"] == "conflict"
    assert api.data(delete_conflict)["server"]["id"] == todo_id
    deleted = api.call("DELETE", f"/api/v1/todos/{todo_id}", token=token,
                       headers={"X-Base-Hash": done["hash"]})
    assert deleted.status == 200
    trash = api.data(api.call("GET", "/api/v1/trash", token=token))["trash"]
    assert [entry["id"] for entry in trash] == [todo_id] and trash[0]["deletedAt"]
    assert trash[0]["hash"]

    # A stale save on a server-deleted event reports no server row.
    gone = api.call("PUT", f"/api/v1/todos/{todo_id}", token=token,
                    body={"title": "revive"}, headers={"X-Base-Hash": done["hash"]})
    assert gone.status == 409
    gone_payload = api.data(gone)
    assert gone_payload["error"] == "conflict" and gone_payload["server"] is None
    assert gone_payload["serverHash"] == ""


def test_image_upload_save_and_serving(api, web, qapp):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    data = png_bytes()
    uploaded = api.call("POST", "/api/v1/images", raw=data, content_type="image/png", token=token)
    assert uploaded.status == 200
    info = api.data(uploaded)
    assert info["url"].startswith("/api/v1/pasted/") and info["name"].endswith(".png")
    assert api.call("GET", info["url"], token=token).body == data
    assert api.call("GET", info["url"], token=token).headers["Cache-Control"] == "private, no-store"
    # Other users cannot fetch the image.
    other = api.login(accounts, "bob", "pw")
    assert api.call("GET", info["url"], token=other).status == 404
    assert api.call("POST", "/api/v1/images", raw=b"", content_type="image/png",
                    token=token).status == 400
    assert api.call("POST", "/api/v1/images", raw=b"not an image", content_type="image/png",
                    token=token).status == 400
    assert api.call("GET", "/api/v1/images/../accounts.db", token=token).status == 404
    assert api.call("GET", "/api/v1/images/%2e%2e/accounts.db", token=token).status == 404

    created = api.call("POST", "/api/v1/todos", token=token, body={
        "title": "with image", "notes": "\ufffc", "images": [info["url"]]})
    todo_id = api.data(created)["id"]
    todo = api.data(api.call("GET", f"/api/v1/todos/{todo_id}", token=token))["todo"]
    assert len(todo["images"]) == 1
    image_url = todo["images"][0]
    assert image_url.startswith("/api/v1/images/") and image_url.endswith(".png")
    saved = api.call("GET", image_url, token=token)
    assert saved.status == 200 and saved.body == data and saved.content_type == "image/png"
    # The pasted copy is removed after the todo is saved.
    assert api.call("GET", info["url"], token=token).status == 404
    # Invalid image references.
    assert api.call("POST", "/api/v1/todos", token=token,
                    body={"title": "x", "images": ["http://x/y.png"]}).status == 400
    assert api.call("POST", "/api/v1/todos", token=token,
                    body={"title": "x", "images": ["/api/v1/images/../x"]}).status == 400
    assert api.call("POST", "/api/v1/todos", token=token,
                    body={"title": "x", "images": "x"}).status == 400
    assert api.call("POST", "/api/v1/todos", token=token,
                    body={"title": "x", "images": [1]}).status == 400


def test_sync_merge_images_and_validation(api, web, qapp):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    row = {"id": 5, "title": "from app", "notes": "n", "created_at": "2026-12-01T08:00:00",
           "images": ["pic.png"], "expanded": True, "start_time": "09:00",
           "modified_at": "2026-12-01T09:00:00"}
    response = api.call("POST", "/api/v1/sync", token=token,
                        body={"rows": [row], "baseline": {}})
    assert response.status == 200
    result = api.data(response)
    assert [entry["id"] for entry in result["rows"]] == [5]
    assert result["rows"][0]["title"] == "from app"
    assert result["missingImages"] == ["pic.png"]
    # Upload the referenced image, then a second sync sees no missing images.
    data = png_bytes()
    uploaded = api.call("PUT", "/api/v1/sync/images/pic.png", raw=data,
                        content_type="image/png", token=token)
    assert uploaded.status == 200 and api.data(uploaded)["ok"] is True
    # Uploading an existing image keeps the original bytes.
    assert api.call("PUT", "/api/v1/sync/images/pic.png", raw=png_bytes(),
                    content_type="image/png", token=token).status == 200
    second = api.data(api.call("POST", "/api/v1/sync", token=token,
                               body={"rows": [], "baseline": {}}))
    assert second["missingImages"] == [] and second["rows"][0]["images"] == ["pic.png"]
    # Invalid uploads.
    assert api.call("PUT", "/api/v1/sync/images/bad.txt", raw=data,
                    token=token).status == 400
    assert api.call("PUT", "/api/v1/sync/images/pic.png", raw=b"",
                    token=token).status == 400
    assert api.call("PUT", "/api/v1/sync/images/pic.png", raw=b"not image",
                    token=token).status == 400
    assert api.call("PUT", "/api/v1/sync/images/a%2Fb.png", raw=data,
                    token=token).status == 400
    # Invalid sync payloads and rows.
    assert api.call("POST", "/api/v1/sync", token=token,
                    body={"rows": "x", "baseline": {}}).status == 400
    assert api.call("POST", "/api/v1/sync", token=token,
                    body={"rows": [], "baseline": []}).status == 400
    assert api.call("POST", "/api/v1/sync", token=token,
                    body={"rows": [{"title": "no id"}], "baseline": {}}).status == 400
    assert api.call("POST", "/api/v1/sync", token=token,
                    body={"rows": [{"id": 6, "title": "x", "images": ["../x.png"]}],
                          "baseline": {}}).status == 400
    # Sync requires auth and CSRF.
    assert api.call("POST", "/api/v1/sync", raw=b"{}", content_type="application/json",
                    headers={"X-Requested-With": ""}).status == 403
    login_headers = {"X-Requested-With": "CToD"}
    assert api.call("POST", "/api/v1/sync", raw=b"{}", content_type="application/json",
                    headers=login_headers).status == 401
    # Another user's sync state is independent.
    other = api.login(accounts, "bob", "pw")
    assert api.data(api.call("POST", "/api/v1/sync", token=other,
                             body={"rows": [], "baseline": {}}))["rows"] == []


def test_lunar_i18n_and_amap_endpoints(api, web, monkeypatch):
    app, accounts, contexts, tmp_path = web
    token = api.login(accounts, "alice", "pw")
    english = api.call("GET", "/api/v1/i18n/en")
    chinese = api.call("GET", "/api/v1/i18n/zh_CN")
    assert english.status == 200 and chinese.status == 200
    assert "Add" in api.data(english)
    assert api.call("GET", "/api/v1/i18n/fr").status == 404
    lunar = api.call("GET", "/api/v1/lunar", token=token,
                     query={"start": "2026-01-01", "end": "2026-01-03"})
    assert lunar.status == 200 and len(api.data(lunar)["days"]) == 3
    month = api.call("GET", "/api/v1/lunar", token=token,
                     query={"year": "2026", "month": "2"})
    assert month.status == 200 and len(api.data(month)["days"]) == 28
    assert api.call("GET", "/api/v1/lunar", token=token,
                    query={"start": "2026-01-01", "end": "2026-12-01"}).status == 400
    assert api.call("GET", "/api/v1/lunar", token=token,
                    query={"year": "x", "month": "2"}).status == 400
    assert api.call("GET", "/api/v1/amap/url", token=token,
                    query={"kind": "navigate", "place": "31.2,121.4"}).status == 200
    assert api.call("GET", "/api/v1/amap/url", token=token,
                    query={"kind": "bogus", "place": "x"}).status == 400
    converted = api.call("POST", "/api/v1/amap/convert", token=token,
                         body={"lat": 31.2, "lon": 121.4, "direction": "toGcj02"})
    assert converted.status == 200 and "lat" in api.data(converted)
    assert api.call("POST", "/api/v1/amap/convert", token=token,
                    body={"lat": 31.2, "lon": 121.4, "direction": "x"}).status == 400
    assert api.call("GET", "/api/v1/amap/regeo", token=token,
                    query={"lat": "x", "lon": "1"}).status == 400
    assert api.call("GET", "/api/v1/amap/search", token=token,
                    query={"q": "x"}).status == 200
    # AMap settings reflect credentials.
    api.call("PATCH", "/api/v1/settings", token=token, body={"amapKey": "test-key"})
    assert api.data(api.call("GET", "/api/v1/settings", token=token))["amapEnabled"] is True
