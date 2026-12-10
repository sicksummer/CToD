"""AMap (高德地图) "Web服务" API: place search, reverse geocoding, map links and GCJ-02 coordinates.

Search and address lookup need a Web service key; map links and coordinate conversion work without.
Locations saved as "lat, lon" text stay WGS-84 (GPS); only the AMap map and the AMap
services use GCJ-02, so coordinates are converted at that boundary.
"""

import hashlib
import json
import logging
import math
import os
import re
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import quote

from PySide6.QtCore import Property, QObject, QSettings, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ..platform import is_android, map_app_opener

log = logging.getLogger(__name__)

API_BASE = "https://restapi.amap.com/v3/"
KEY_SETTING = "amap/key"
SECRET_SETTING = "amap/secret"
KEY_ENV = "CTOD_AMAP_KEY"
SECRET_ENV = "CTOD_AMAP_SECRET"
SOURCE = "CToD"
TIMEOUT_MS = 10000

_COORDINATE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_A = 6378245.0
_EE = 0.00669342162296594323

Coordinate = Tuple[float, float]


def parse_coordinate(text: str) -> Optional[Coordinate]:
    """"lat, lon" text as (lat, lon), or None for an address."""
    m = _COORDINATE_RE.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def out_of_china(lat: float, lon: float) -> bool:
    return not (73.66 < lon < 135.05 and 3.86 < lat < 53.55)


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lat: float, lon: float) -> Coordinate:
    if out_of_china(lat, lon):
        return lat, lon
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = 1 - _EE * math.sin(radlat) ** 2
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * math.pi)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * math.pi)
    return lat + dlat, lon + dlon


def gcj02_to_wgs84(lat: float, lon: float) -> Coordinate:
    """Inverse of wgs84_to_gcj02 by iteration (well below a metre)."""
    if out_of_china(lat, lon):
        return lat, lon
    wlat, wlon = lat, lon
    for _ in range(10):
        glat, glon = wgs84_to_gcj02(wlat, wlon)
        dlat, dlon = glat - lat, glon - lon
        wlat, wlon = wlat - dlat, wlon - dlon
        if abs(dlat) < 1e-9 and abs(dlon) < 1e-9:
            break
    return wlat, wlon


def _query(params: Dict[str, str]) -> str:
    return "&".join(f"{k}={quote(str(v), safe=',')}" for k, v in params.items())


def signed_query(params: Dict[str, str], key: str, secret: str = "") -> str:
    """Query string with the key, plus the digital signature when a secret is set."""
    params = dict(params, key=key)
    if secret:
        raw = "&".join(f"{k}={params[k]}" for k in sorted(params))
        params["sig"] = hashlib.md5((raw + secret).encode("utf-8")).hexdigest()
    return _query(params)


def _text(value) -> str:
    # AMap returns [] instead of "" for empty fields.
    return value.strip() if isinstance(value, str) else ""


def _parse_location(text) -> Optional[Coordinate]:
    """AMap "lng,lat" as (lat, lon)."""
    parts = _text(text).split(",")
    if len(parts) != 2:
        return None
    try:
        return float(parts[1]), float(parts[0])
    except ValueError:
        return None


def _without_province(formatted: str, province: str, city: str) -> str:
    if province and city and province != city and formatted.startswith(province):
        return formatted[len(province):]
    return formatted


def regeo_address(data: dict) -> str:
    regeocode = data.get("regeocode") or {}
    component = regeocode.get("addressComponent") or {}
    return _without_province(_text(regeocode.get("formatted_address")),
                             _text(component.get("province")), _text(component.get("city")))


def first_poi(data: dict) -> Optional[Tuple[str, float, float]]:
    """(label, lat, lon) of the first place/text result, e.g. "上海虹桥站, 上海市闵行区"."""
    for poi in data.get("pois") or []:
        location = _parse_location(poi.get("location"))
        name = _text(poi.get("name"))
        if location is None or not name:
            continue
        area = _text(poi.get("cityname")) + _text(poi.get("adname"))
        label = f"{name}, {area}" if area and area not in name else name
        return (label, *location)
    return None


def first_geocode(data: dict) -> Optional[Tuple[str, float, float]]:
    for geocode in data.get("geocodes") or []:
        location = _parse_location(geocode.get("location"))
        label = _without_province(_text(geocode.get("formatted_address")),
                                  _text(geocode.get("province")), _text(geocode.get("city")))
        if location is not None and label:
            return (label, *location)
    return None


def _point(lat: float, lon: float, name: str = "") -> str:
    point = f"{lon:.6f},{lat:.6f}"
    name = re.sub(r"\s*,\s*", " ", name).strip()
    return f"{point},{name}" if name else point


def navigation_url(lat: float, lon: float, name: str = "") -> str:
    """Driving directions from the current location to a GCJ-02 point, as a web page."""
    return "https://uri.amap.com/navigation?" + _query(
        {"to": _point(lat, lon, name), "mode": "car", "src": SOURCE, "callnative": "1"})


def marker_url(lat: float, lon: float, coordinate: str = "wgs84") -> str:
    return "https://uri.amap.com/marker?" + _query(
        {"position": _point(lat, lon), "coordinate": coordinate, "src": SOURCE, "callnative": "1"})


def search_url(keyword: str) -> str:
    return "https://uri.amap.com/search?" + _query(
        {"keyword": keyword.strip(), "src": SOURCE, "callnative": "1"})


def web_map_url(kind: str, lat: float = 0.0, lon: float = 0.0, name: str = "") -> str:
    """The AMap web page for "navigate" (directions), "show" (a point) or "search" (a keyword:
    `name`); the coordinates are GCJ-02."""
    if kind == "search":
        return search_url(name)
    if kind == "show":
        return marker_url(lat, lon, "gcj02")
    return navigation_url(lat, lon, name)


# The AMap app's own URI API (lbs.amap.com/api/uri-api) is camelCase and needs the app's package
# name, neither of which Qt can send: QUrl lowercases the host, and openUrl has no package. So the
# parameters go to MapLinkActivity (ctod/platform/android/java), which builds the intent. Its scheme is ours, so
# QUrl leaves the (lowercase) host alone.
MAP_LINK_SCHEME = "ctod-map"


def map_link_url(kind: str, params: Dict[str, str]) -> str:
    """Android: a link to MapLinkActivity; "navigate", "show" (a point) or "search" (keyword)."""
    return f"{MAP_LINK_SCHEME}://{kind}?" + _query(params)


def _point_params(lat: float, lon: float, name: str = "") -> Dict[str, str]:
    """MapLinkActivity parameters for a GCJ-02 point."""
    params = {"lat": f"{lat:.6f}", "lon": f"{lon:.6f}"}
    if name:
        params["name"] = re.sub(r"\s*,\s*", " ", name).strip()
    return params


def tile_cache_directory() -> str:
    # Separate from the plugin's default cache, which may hold OpenStreetMap tiles of older versions.
    return QStandardPaths.writableLocation(QStandardPaths.CacheLocation) + "/QtLocation/amap"


class AmapService(QObject):
    """Exposed to QML as amapService. search()/reverseGeocode() return a request id that comes back
    with searchFinished/reverseFinished; coordinates in and out of them are GCJ-02."""

    enabledChanged = Signal()
    # request id, "ok" / "noResults" / "failed", label, lat, lon
    searchFinished = Signal(int, str, str, float, float)
    # request id, address ("" when the lookup failed or found nothing)
    reverseFinished = Signal(int, str)

    def __init__(self, settings: QSettings, network: Optional[QNetworkAccessManager] = None,
                 base_url: str = API_BASE,
                 open_url: Callable[[QUrl], object] = QDesktopServices.openUrl, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._key = os.environ.get(KEY_ENV) or str(settings.value(KEY_SETTING, "") or "")
        self._secret = os.environ.get(SECRET_ENV) or str(settings.value(SECRET_SETTING, "") or "")
        self._network = network or QNetworkAccessManager(self)
        self._base_url = base_url
        self._open_url = open_url
        self._next_id = 0
        self._replies = set()

    def _get_enabled(self) -> bool:
        return self._key != ""

    def _get_key(self) -> str:
        return self._key

    def _get_secret(self) -> str:
        return self._secret

    def _get_tile_cache_directory(self) -> str:
        return tile_cache_directory()

    enabled = Property(bool, _get_enabled, notify=enabledChanged)
    key = Property(str, _get_key, notify=enabledChanged)
    secret = Property(str, _get_secret, notify=enabledChanged)
    tileCacheDirectory = Property(str, _get_tile_cache_directory, constant=True)

    @Slot(str, str)
    def setCredentials(self, key: str, secret: str) -> None:
        key, secret = key.strip(), secret.strip()
        self._settings.setValue(KEY_SETTING, key)
        self._settings.setValue(SECRET_SETTING, secret)
        if (key, secret) != (self._key, self._secret):
            self._key, self._secret = key, secret
            self.enabledChanged.emit()

    @Slot(float, float, result="QVariantList")
    def toMap(self, latitude: float, longitude: float) -> list:
        """WGS-84 (saved coordinates, GPS) to the AMap map's GCJ-02."""
        return list(wgs84_to_gcj02(latitude, longitude))

    @Slot(float, float, result="QVariantList")
    def fromMap(self, latitude: float, longitude: float) -> list:
        return list(gcj02_to_wgs84(latitude, longitude))

    @Slot(str, result=int)
    def search(self, text: str) -> int:
        request_id = self._new_id()
        self._find(text, lambda status, label, lat, lon:
                   self.searchFinished.emit(request_id, status, label, lat, lon))
        return request_id

    @Slot(float, float, result=int)
    def reverseGeocode(self, latitude: float, longitude: float) -> int:
        request_id = self._new_id()
        params = {"location": f"{longitude:.6f},{latitude:.6f}", "extensions": "base"}
        self._get("geocode/regeo", params,
                  lambda data: self.reverseFinished.emit(request_id, regeo_address(data) if data else ""))
        return request_id

    @Slot(str)
    def navigate(self, place: str) -> None:
        """Directions to `place` ("lat, lon" WGS-84 or an address); falls back to a map search."""
        place = place.strip()
        coordinate = parse_coordinate(place)
        if coordinate is not None:
            lat, lon = wgs84_to_gcj02(*coordinate)
            self._open_maps("navigate", lat, lon)
            return
        def found(status: str, label: str, lat: float, lon: float) -> None:
            if status == "ok":
                self._open_maps("navigate", lat, lon, place)
            else:
                self._open_maps("search", name=place)

        self._find(place, found)

    @Slot(str)
    def openInMaps(self, place: str) -> None:
        coordinate = parse_coordinate(place)
        if coordinate is not None:
            lat, lon = wgs84_to_gcj02(*coordinate)
            self._open_maps("show", lat, lon)
        else:
            self._open_maps("search", name=place)

    def _new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _open_maps(self, kind: str, lat: float = 0.0, lon: float = 0.0, name: str = "") -> None:
        """"navigate" (directions), "show" (a point) or "search" (a keyword: `name`), in the map app
        where there is one and otherwise on the AMap web page.

        Android: MapLinkActivity starts the AMap app. iOS: the AMap app itself. Elsewhere (Windows,
        and a phone without the AMap app): the web page in the browser.
        """
        if is_android():
            params = {"keyword": name} if kind == "search" else _point_params(lat, lon, name)
            if self._open_url(QUrl(map_link_url(kind, params))):
                return
        open_in_app = map_app_opener()
        if open_in_app is not None and open_in_app(kind, lat, lon, name):
            return
        self._open_url(QUrl(web_map_url(kind, lat, lon, name)))

    def _open(self, url: str) -> None:
        self._open_url(QUrl(url))

    def _find(self, text: str, done: Callable[[str, str, float, float], None]) -> None:
        """Place search, then address geocoding if no place matched ("noKey" without a key)."""
        text = text.strip()
        if not self._key:
            QTimer.singleShot(0, self, lambda: done("noKey", "", 0.0, 0.0))
            return

        def geocoded(data: Optional[dict]) -> None:
            result = first_geocode(data) if data else None
            if result:
                done("ok", *result)
            else:
                done("noResults" if data else "failed", "", 0.0, 0.0)

        def searched(data: Optional[dict]) -> None:
            result = first_poi(data) if data else None
            if result:
                done("ok", *result)
            elif data is None:
                done("failed", "", 0.0, 0.0)
            else:
                self._get("geocode/geo", {"address": text}, geocoded)

        self._get("place/text", {"keywords": text, "offset": "1", "page": "1", "extensions": "base"},
                  searched)

    def _get(self, service: str, params: Dict[str, str], callback: Callable[[Optional[dict]], None]) -> None:
        """GET an API service; callback gets the JSON, or None on network or API errors."""
        url = QUrl(self._base_url + service + "?" + signed_query(params, self._key, self._secret))
        request = QNetworkRequest(url)
        request.setTransferTimeout(TIMEOUT_MS)
        # Qt 6.10's HTTP/2 drops the whole connection when a reply arrives for an aborted (e.g. timed
        # out) request ("HEADERS on invalid stream"); HTTP/1.1 has no such problem.
        request.setAttribute(QNetworkRequest.Attribute.Http2AllowedAttribute, False)
        reply = self._network.get(request)
        self._replies.add(reply)
        reply.finished.connect(lambda: self._on_reply(service, reply, callback))

    def _on_reply(self, service: str, reply: QNetworkReply, callback) -> None:
        self._replies.discard(reply)
        reply.deleteLater()
        data = None
        if reply.error() != QNetworkReply.NetworkError.NoError:
            log.warning("AMap %s: %s", service, reply.errorString())
        else:
            try:
                data = json.loads(bytes(reply.readAll()).decode("utf-8"))
            except ValueError:
                log.warning("AMap %s: invalid response", service)
            if data is not None and str(data.get("status")) != "1":
                log.warning("AMap %s: %s (%s)", service, data.get("info"), data.get("infocode"))
                data = None
        callback(data)
