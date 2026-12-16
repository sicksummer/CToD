"""Synchronous AMap Web service client for the web server.

The parsing and URL helpers live in ctod.common.amap; this module only performs the HTTP calls.
"""

import json
import logging
import os
import socket
import urllib.error
import urllib.request
from typing import Dict, Optional, Tuple

from ctod.common.amap import (
    API_BASE,
    KEY_ENV,
    SECRET_ENV,
    TIMEOUT_MS,
    first_geocode,
    first_poi,
    gcj02_to_wgs84,
    parse_coordinate,
    regeo_address,
    signed_query,
    web_map_url,
    wgs84_to_gcj02,
)

log = logging.getLogger(__name__)
USER_AGENT = "CToD/1.0 (web)"


def credentials(ctx) -> Tuple[str, str]:
    settings = ctx.settings()
    key = os.environ.get(KEY_ENV) or settings.get("amapKey", "")
    secret = os.environ.get(SECRET_ENV) or settings.get("amapSecret", "")
    return key, secret


def _get(service: str, params: Dict[str, str], key: str, secret: str) -> Optional[Dict]:
    url = API_BASE + service + "?" + signed_query(params, key, secret)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_MS / 1000.0) as reply:
            data = json.loads(reply.read().decode("utf-8"))
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError, ValueError) as exc:
        log.warning("AMap %s: %s", service, exc)
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("status")) != "1":
        log.warning("AMap %s: %s (%s)", service, data.get("info"), data.get("infocode"))
        return None
    return data


def search(ctx, text: str) -> Dict:
    text = (text or "").strip()
    key, secret = credentials(ctx)
    if text == "":
        return {"status": "noResults", "label": "", "lat": 0.0, "lon": 0.0}
    if not key:
        return {"status": "noKey", "label": "", "lat": 0.0, "lon": 0.0}
    data = _get("place/text", {"keywords": text, "offset": "1", "page": "1",
                               "extensions": "base"}, key, secret)
    if data is None:
        return {"status": "failed", "label": "", "lat": 0.0, "lon": 0.0}
    result = first_poi(data)
    if result is None:
        geo = _get("geocode/geo", {"address": text}, key, secret)
        if geo is None:
            return {"status": "failed", "label": "", "lat": 0.0, "lon": 0.0}
        result = first_geocode(geo)
    if result is None:
        return {"status": "noResults", "label": "", "lat": 0.0, "lon": 0.0}
    label, lat, lon = result
    return {"status": "ok", "label": label, "lat": lat, "lon": lon}


def reverse(ctx, lat: float, lon: float) -> str:
    key, secret = credentials(ctx)
    if not key:
        return ""
    data = _get("geocode/regeo", {"location": f"{lon:.6f},{lat:.6f}", "extensions": "base"},
                key, secret)
    return regeo_address(data) if data else ""


def convert(lat: float, lon: float, direction: str):
    if direction == "toGcj02":
        return list(wgs84_to_gcj02(lat, lon))
    if direction == "toWgs84":
        return list(gcj02_to_wgs84(lat, lon))
    raise ValueError("unknown direction")


def open_url(ctx, kind: str, place: str) -> str:
    place = (place or "").strip()
    if kind == "search":
        return web_map_url("search", name=place)
    coordinate = parse_coordinate(place)
    if coordinate is not None:
        lat, lon = wgs84_to_gcj02(*coordinate)
        return web_map_url("navigate" if kind == "navigate" else "show", lat, lon)
    if kind == "show":
        return web_map_url("search", name=place)
    if kind != "navigate":
        raise ValueError("unknown map action")
    found = search(ctx, place)
    if found.get("status") == "ok":
        return web_map_url("navigate", found["lat"], found["lon"], place)
    return web_map_url("search", name=place)
