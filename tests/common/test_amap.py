import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QSettings
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from ctod.common.amap import (
    AmapService,
    first_geocode,
    first_poi,
    gcj02_to_wgs84,
    regeo_address,
    signed_query,
    wgs84_to_gcj02,
)


def wait_for(cond, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not cond() and time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.AllEvents, 50)
    return cond()


def test_coordinate_conversion():
    lat, lon = wgs84_to_gcj02(31.23356, 121.50552)  # Shanghai: shifted by a few hundred meters
    assert 0.001 < abs(lat - 31.23356) + abs(lon - 121.50552) < 0.01
    back = gcj02_to_wgs84(lat, lon)
    assert abs(back[0] - 31.23356) < 1e-5 and abs(back[1] - 121.50552) < 1e-5
    assert wgs84_to_gcj02(48.8566, 2.3522) == (48.8566, 2.3522)  # outside China: unchanged


def test_signed_query():
    assert signed_query({"keywords": "上海 站"}, "k") == "keywords=%E4%B8%8A%E6%B5%B7%20%E7%AB%99&key=k"
    sig = hashlib.md5("key=k&keywords=x" "secret".encode()).hexdigest()
    assert signed_query({"keywords": "x"}, "k", "secret") == f"keywords=x&key=k&sig={sig}"


def test_parse_responses():
    poi = {"pois": [{"name": [], "location": "1,2"},
                    {"name": "虹桥站", "location": "121.32,31.19", "cityname": "上海市", "adname": "闵行区"}]}
    assert first_poi(poi) == ("虹桥站, 上海市闵行区", 31.19, 121.32)
    geo = {"geocodes": [{"formatted_address": "浙江省杭州市西湖区", "province": "浙江省", "city": "杭州市",
                         "location": "120.13,30.25"}]}
    assert first_geocode(geo) == ("杭州市西湖区", 30.25, 120.13)
    regeo = {"regeocode": {"formatted_address": "上海市浦东新区陆家嘴",
                           "addressComponent": {"province": "上海市", "city": []}}}
    assert regeo_address(regeo) == "上海市浦东新区陆家嘴"  # municipality: kept as is
    assert first_poi({"pois": []}) is None and first_geocode({}) is None


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.delenv("CTOD_AMAP_KEY", raising=False)
    monkeypatch.delenv("CTOD_AMAP_SECRET", raising=False)
    return QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)


def test_without_key(qapp, settings):
    opened = []
    service = AmapService(settings, open_url=opened.append)
    results = []
    service.searchFinished.connect(lambda *args: results.append(args))
    request_id = service.search("Somewhere")
    assert wait_for(lambda: results)
    assert results == [(request_id, "noKey", "", 0.0, 0.0)]

    service.navigate("Some street")  # no key: falls back to a map search
    assert wait_for(lambda: opened)
    assert opened[0].toEncoded().data().decode().startswith("https://uri.amap.com/search?keyword=Some%20street")
    service.navigate("31.23356, 121.50552")
    lat, lon = wgs84_to_gcj02(31.23356, 121.50552)
    assert f"to={lon:.6f},{lat:.6f}" in opened[1].toString()


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        self.server.queries.append((url.path, parse_qs(url.query)))
        if url.path.endswith("place/text"):
            data = {"status": "1", "pois": []}
        else:
            data = {"status": "1", "geocodes": [{"formatted_address": "杭州市西湖区", "location": "120.13,30.25"}]}
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _RecordingNetwork:
    def __init__(self):
        self._network = QNetworkAccessManager()
        self.requests = []

    def get(self, request):
        self.requests.append(request)
        return self._network.get(request)


def test_search_falls_back_to_geocoding_over_http1(qapp, settings):
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.queries = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        settings.setValue("amap/key", "k")
        network = _RecordingNetwork()
        service = AmapService(settings, network=network,
                              base_url="http://127.0.0.1:%d/v3/" % server.server_port)
        results = []
        service.searchFinished.connect(lambda *args: results.append(args))
        request_id = service.search("西湖")
        assert wait_for(lambda: results)
    finally:
        server.shutdown()
    assert results == [(request_id, "ok", "杭州市西湖区", 30.25, 120.13)]
    assert [(path, query["key"]) for path, query in server.queries] == [
        ("/v3/place/text", ["k"]), ("/v3/geocode/geo", ["k"])]
    # Qt 6.10's HTTP/2 drops the whole connection after an aborted request.
    assert all(r.attribute(QNetworkRequest.Attribute.Http2AllowedAttribute) is False for r in network.requests)


@pytest.fixture
def android(monkeypatch, settings):
    """Pretend to run on Android; make(installed=...) returns the service and the opened URLs."""
    monkeypatch.setattr("ctod.common.amap.is_android", lambda: True)

    def make(installed=True):
        opened = []

        def open_url(url):
            # The encoded form: what Qt hands to the platform (toString() would decode the text).
            opened.append(bytes(url.toEncoded()).decode())
            return installed  # False: no app handles the scheme, the web link is used

        return AmapService(settings, open_url=open_url), opened

    return make


def test_android_navigation_uses_the_amap_app(qapp, android):
    service, opened = android()
    service.navigate("31.23356, 121.50552")  # WGS-84 text, GCJ-02 in the link
    lat, lon = wgs84_to_gcj02(31.23356, 121.50552)
    # MapLinkActivity (ctod/platform/android/java) turns this into the AMap app's intent.
    assert opened == [f"ctod-map://navigate?lat={lat:.6f}&lon={lon:.6f}"]


def test_android_show_point_uses_the_already_converted_coordinates(qapp, android):
    service, opened = android()
    service.openInMaps("31.23356, 121.50552")
    lat, lon = wgs84_to_gcj02(31.23356, 121.50552)
    assert opened == [f"ctod-map://show?lat={lat:.6f}&lon={lon:.6f}"]


def test_android_falls_back_to_the_web_link_without_the_app(qapp, android):
    service, opened = android(installed=False)
    service.openInMaps("31.23356, 121.50552")
    lat, lon = wgs84_to_gcj02(31.23356, 121.50552)
    # The coordinates are already GCJ-02, so the web link must not convert them again.
    assert opened[-1].startswith(f"https://uri.amap.com/marker?position={lon:.6f},{lat:.6f}")
    assert "coordinate=gcj02" in opened[-1]


def test_android_address_navigation_falls_back_to_the_app_search(qapp, android):
    service, opened = android()
    service.navigate("西湖")  # no key: the app's own keyword search (deferred to the event loop)
    assert wait_for(lambda: opened)
    assert opened == ["ctod-map://search?keyword=%E8%A5%BF%E6%B9%96"]
