"""Opening the AMap app on iOS (lbs.amap.com/api/uri-api): directions, a point or a keyword search.

Qt's QUrl lowercases the host of a URL and the AMap scheme's "viewMap" is case-sensitive, so the
link is handed to UIApplication as a string through rubicon-objc (see objc_bridge) instead of
QDesktopServices. canOpenURL is not used either: without the scheme in LSApplicationQueriesSchemes it
reports every app as missing, while openURL simply fails when the app is not installed.
"""

import logging
from urllib.parse import urlencode

from .objc_bridge import import_rubicon

log = logging.getLogger(__name__)

# What the AMap app shows as the caller.
APP_NAME = "CToD"
# The AMap app's paths: Qt would lowercase "viewMap" in a URL's host.
_PATHS = {"navigate": "navi", "show": "viewMap", "search": "poi"}


def app_url(kind: str, lat: float = 0.0, lon: float = 0.0, name: str = "") -> str:
    """The AMap app's link for "navigate" (directions), "show" (a point) or "search" (a keyword:
    `name`). The coordinates are GCJ-02, which is what dev=0 says."""
    if kind == "search":
        params = {"sourceApplication": APP_NAME, "keywords": name, "dev": "0"}
    else:
        params = {"sourceApplication": APP_NAME, "lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
                  "dev": "0"}
        if name:
            params["poiname"] = name
    return f"iosamap://{_PATHS.get(kind, 'navi')}?{urlencode(params)}"


def open_in_app(kind: str, lat: float = 0.0, lon: float = 0.0, name: str = "") -> bool:
    """Open the place in the AMap app; False when it is not installed (the caller then opens the
    web page)."""
    try:
        objc = import_rubicon()
        nsurl = objc.ObjCClass("NSURL").URLWithString_(app_url(kind, lat, lon, name))
        return bool(objc.ObjCClass("UIApplication").sharedApplication.openURL_(nsurl))
    except Exception:
        log.exception("could not open the AMap app")
        return False
