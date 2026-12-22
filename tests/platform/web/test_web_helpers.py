import json
from pathlib import Path
from urllib.parse import unquote

import pytest

from ctod.common.sync_merge import row_hash
from ctod.platform.web import amap_client, serialize, translations
from ctod.platform.web.serialize import detail_dto, image_url, state_dto, todo_dto, trash_dto


class FakeCtx:
    def __init__(self, settings=None):
        self._settings = settings or {}

    def settings(self):
        return dict(self._settings)


def test_todo_dtos_include_new_fields_and_no_removed_ones(web):
    app, accounts, contexts, _ = web
    user = accounts.create_user("alice", "pw")
    context = contexts.get(user)
    todo = context.repo.add("task", notes="note")
    dto = todo_dto(context, todo)
    for key in ("id", "hash", "title", "notes", "notesFormat", "dueDate", "dueTime", "urgent",
                "repeat", "repeatUnit", "repeatEvery", "repeatFrom", "repeatAt", "location",
                "images", "uuid", "achievable", "plain", "lastDay", "lastAlarm", "createdAt",
                "modifiedAt", "hasModified", "delayTimes", "done", "doneDate", "doneAt",
                "reopenedAt", "carried", "hasNotes", "locked", "sortIndex", "deletedAt"):
        assert key in dto
    for removed in ("diary", "address", "startTime", "endTime", "chosenStartTime",
                    "chosenEndTime", "expanded", "priority", "missedDays"):
        assert removed not in dto, removed
    assert dto["hash"] and dto["uuid"]
    assert dto["achievable"] is True and dto["plain"] is False
    assert dto["modifiedAt"] and dto["hasNotes"] is True and dto["hasModified"] is False
    assert dto["delayTimes"] == 0
    assert dto["images"] == []
    detail = detail_dto(context, todo)
    for key in ("id", "hash", "title", "notes", "notesFormat", "dueDate", "dueTime", "urgent",
                "repeat", "repeatUnit", "repeatEvery", "repeatAt", "locked", "lastAlarm",
                "location", "images", "uuid", "achievable", "carried", "createdAt"):
        assert key in detail
    for removed in ("diary", "address", "startTime", "endTime", "expanded", "priority"):
        assert removed not in detail, removed
    assert detail["hash"] == dto["hash"]
    assert "hash" in trash_dto(context, todo)
    trash = context.repo.add("deleted")
    context.repo.trash(trash.id)
    deleted = context.repo.list_deleted()[0]
    trash_data = trash_dto(context, deleted)
    assert trash_data["deletedAt"] and trash_data["hash"]
    context.reload()
    state = state_dto(context)
    assert isinstance(state["revision"], int) and state["today"] and len(state["todos"]) == 1
    assert len(state["trash"]) == 1
    rows = {int(item["id"]): row_hash(item) for item in context.repo.export_rows()}
    assert state["todos"][0]["hash"] == rows[int(todo.id)]
    assert state["trash"][0]["hash"] == rows[int(trash.id)] == trash_data["hash"]
    assert "trash" not in state_dto(context, include_trash=False)
    assert image_url("pic.png") == "/api/v1/images/pic.png"


def test_todo_dto_hash_and_locked_from_repository(web):
    app, accounts, contexts, _ = web
    user = accounts.create_user("alice", "pw")
    context = contexts.get(user)
    todo = context.repo.add("no notes")
    first = todo_dto(context, todo)
    row = next(item for item in context.repo.export_rows() if int(item["id"]) == int(todo.id))
    assert first["hash"] == row_hash(row)
    assert first["hash"] == detail_dto(context, todo)["hash"]
    assert "expanded" not in first
    assert first["locked"] is False
    context.repo.update(todo.id, "no notes", notes="has notes")
    updated = todo_dto(context, context.repo.get(todo.id))
    assert updated["hash"] != first["hash"]
    assert updated["hasNotes"] is True
    carried = context.repo.add("old carried", carried=True)
    assert detail_dto(context, carried)["locked"] is True
    assert todo_dto(context, carried)["locked"] is True


def test_amap_client_credentials_search_reverse_and_urls(monkeypatch):
    ctx = FakeCtx({"amapKey": "settings-key", "amapSecret": "settings-secret"})
    monkeypatch.delenv("CTOD_AMAP_KEY", raising=False)
    monkeypatch.delenv("CTOD_AMAP_SECRET", raising=False)
    assert amap_client.credentials(ctx) == ("settings-key", "settings-secret")
    monkeypatch.setenv("CTOD_AMAP_KEY", "env-key")
    monkeypatch.setenv("CTOD_AMAP_SECRET", "env-secret")
    assert amap_client.credentials(ctx) == ("env-key", "env-secret")

    monkeypatch.delenv("CTOD_AMAP_KEY", raising=False)
    monkeypatch.delenv("CTOD_AMAP_SECRET", raising=False)
    assert amap_client.search(FakeCtx(), "place") == {
        "status": "noKey", "label": "", "lat": 0.0, "lon": 0.0}
    assert amap_client.search(ctx, "  ") == {
        "status": "noResults", "label": "", "lat": 0.0, "lon": 0.0}

    calls = []

    def fake_get(service, params, key, secret):
        calls.append((service, params, key, secret))
        if service == "place/text":
            return {"pois": [{"name": "Station", "location": "121.1,31.2",
                              "cityname": "City", "adname": "District"}]}
        if service == "geocode/geo":
            return {"geocodes": [{"formatted_address": "ProvinceStreet",
                                  "province": "Province", "location": "120.5,30.5"}]}
        return {"regeocode": {"formatted_address": "Where", "addressComponent": {}}}

    monkeypatch.setattr(amap_client, "_get", fake_get)
    found = amap_client.search(ctx, " Station ")
    assert found == {"status": "ok", "label": "Station, CityDistrict",
                     "lat": 31.2, "lon": 121.1}
    assert calls[-1][0] == "place/text" and calls[-1][1]["keywords"] == "Station"
    assert calls[-1][2:] == ("settings-key", "settings-secret")

    geo_calls = []

    def geo_only(service, params, key, secret):
        geo_calls.append(service)
        if service == "place/text":
            return {"pois": []}
        return {"geocodes": [{"formatted_address": "ProvinceStreet",
                              "province": "Province", "location": "120.5,30.5"}]}

    monkeypatch.setattr(amap_client, "_get", geo_only)
    found = amap_client.search(ctx, "Street")
    assert found == {"status": "ok", "label": "ProvinceStreet", "lat": 30.5, "lon": 120.5}
    assert geo_calls == ["place/text", "geocode/geo"]

    monkeypatch.setattr(amap_client, "_get", lambda *args: {"pois": [], "geocodes": []})
    assert amap_client.search(ctx, "nothing")["status"] == "noResults"
    monkeypatch.setattr(amap_client, "_get", lambda *args: None)
    assert amap_client.search(ctx, "down")["status"] == "failed"

    monkeypatch.setattr(amap_client, "_get",
                        lambda service, params, key, secret: {"regeocode": {
                            "formatted_address": "Address", "addressComponent": {}}})
    assert amap_client.reverse(ctx, 31.2, 121.1) == "Address"
    assert amap_client.reverse(FakeCtx(), 31.2, 121.1) == ""

    converted = amap_client.convert(31.2, 121.4, "toGcj02")
    assert converted == list(amap_client.wgs84_to_gcj02(31.2, 121.4))
    assert amap_client.convert(converted[0], converted[1], "toWgs84") == pytest.approx(
        [31.2, 121.4], abs=1e-6)
    with pytest.raises(ValueError):
        amap_client.convert(31.2, 121.4, "sideways")


def test_amap_client_open_url_variants(monkeypatch):
    ctx = FakeCtx()
    search_url = amap_client.open_url(ctx, "search", "Coffee Shop")
    assert "https://uri.amap.com/search?" in search_url and "Coffee" in search_url
    navigate = amap_client.open_url(ctx, "navigate", "31.2, 121.4")
    assert "https://uri.amap.com/navigation?" in navigate and "to=" in navigate
    show = amap_client.open_url(ctx, "show", "31.2, 121.4")
    assert "https://uri.amap.com/marker?" in show and "coordinate=gcj02" in show
    address_show = amap_client.open_url(ctx, "show", "Somewhere")
    assert "https://uri.amap.com/search?" in address_show
    monkeypatch.setattr(amap_client, "search",
                        lambda ctx, text: {"status": "ok", "label": text, "lat": 30.0, "lon": 120.0})
    found_nav = amap_client.open_url(ctx, "navigate", "Somewhere")
    assert "https://uri.amap.com/navigation?" in found_nav and "Somewhere" in unquote(found_nav)
    monkeypatch.setattr(amap_client, "search",
                        lambda ctx, text: {"status": "noResults", "label": "", "lat": 0.0, "lon": 0.0})
    fallback = amap_client.open_url(ctx, "navigate", "Unknown Place")
    assert "https://uri.amap.com/search?" in fallback
    with pytest.raises(ValueError):
        amap_client.open_url(ctx, "fly", "Somewhere")


def test_load_translations_merges_ts_and_web_json(tmp_path):
    ts = tmp_path / "ctod_zh_CN.ts"
    ts.write_text(
        '<TS><context><name>Main</name>'
        '<message><source>Hello</source><translation>你好TS</translation></message>'
        '<message><source>Skip</source><translation type="unfinished">跳过</translation></message>'
        '<message><source>Old</source><translation type="vanished">旧</translation></message>'
        '</context></TS>', encoding="utf-8")
    web_dir = tmp_path / "web"
    web_dir.mkdir()
    (web_dir / "i18n-web.json").write_text(json.dumps({
        "zh_CN": {"Hello": "你好Web", "WebOnly": "网页"},
        "en": {"Hello": "Hi", "Empty": ""},
        "other": {"Hello": "Olá"},
    }), encoding="utf-8")
    result = translations.load_translations(web_dir, ts)
    assert set(result) == {"zh_CN", "en"}
    assert result["zh_CN"]["Hello"] == "你好Web"
    assert result["zh_CN"]["WebOnly"] == "网页"
    assert "Skip" not in result["zh_CN"] and "Old" not in result["zh_CN"]
    assert result["en"] == {"Hello": "Hi"}
    # Missing or malformed files are ignored.
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    (bad_dir / "i18n-web.json").write_text("{not json", encoding="utf-8")
    bad_ts = tmp_path / "bad.ts"
    bad_ts.write_text("<TS", encoding="utf-8")
    assert translations.load_translations(bad_dir, bad_ts) == {"zh_CN": {}, "en": {}}
    assert translations.load_translations(tmp_path / "missing", tmp_path / "nope.ts") == {
        "zh_CN": {}, "en": {}}


def test_real_translations_contain_qml_and_web_messages():
    project = Path(__file__).resolve().parents[3]
    result = translations.load_translations(project / "web", project / "i18n" / "ctod_zh_CN.ts")
    assert result["zh_CN"]["Add"] and result["en"]["Add"]
    assert len(result["zh_CN"]) > 100 and len(result["en"]) > 10
