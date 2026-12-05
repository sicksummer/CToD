"""Current position / address lookup (the map picker's current-location button)."""

import logging
import sys
from typing import Callable, Optional

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QLocationPermission,
    QObject,
    Qt,
    Signal,
    Slot,
)
# Imported at module level so pyside6-ios-deploy detects and links Qt Positioning.
from PySide6.QtPositioning import QGeoPositionInfoSource

log = logging.getLogger(__name__)

TIMEOUT_MS = 15000


def format_coordinate(latitude: float, longitude: float) -> str:
    return f"{latitude:.5f}, {longitude:.5f}"


def request_location_permission(context: QObject, callback: Callable[[bool], None]) -> None:
    permission = QLocationPermission()
    permission.setAccuracy(QLocationPermission.Accuracy.Precise)
    permission.setAvailability(QLocationPermission.Availability.WhenInUse)
    app = QCoreApplication.instance()
    status = app.checkPermission(permission)
    if status == Qt.PermissionStatus.Undetermined:
        app.requestPermission(
            permission, context, lambda p: callback(p.status() == Qt.PermissionStatus.Granted)
        )
    else:
        callback(status == Qt.PermissionStatus.Granted)


def default_position_source(parent: QObject) -> Optional[QGeoPositionInfoSource]:
    return QGeoPositionInfoSource.createDefaultSource(parent)


_pending_geocodes = []  # keeps geocoders and their blocks alive until the callback runs


def _failure_reason(error) -> str:
    """A QGeoPositionInfoSource error to the reason shown to the user (see LocationService)."""
    errors = QGeoPositionInfoSource.Error
    if isinstance(error, int):  # a signal delivered as int (the enum's value)
        try:
            error = errors(error)
        except ValueError:
            return "unknown"
    if error == getattr(errors, "AccessError", None):
        return "permission"  # the positioning backend refused access
    if error == errors.ClosedError:
        # The backend closed: no usable provider, typically location services switched off.
        return "disabled"
    if error == errors.UpdateTimeoutError:
        return "timeout"
    return "unknown"


def ios_reverse_geocode(latitude: float, longitude: float, callback: Callable[[str], None]) -> None:
    """Address via Apple's CLGeocoder (rubicon-objc); calls back with "" if none was found.

    Not verified on a device.
    """
    from .reminders import _import_rubicon

    objc = _import_rubicon()
    objc.runtime.load_library("CoreLocation")
    location = objc.ObjCClass("CLLocation").alloc().initWithLatitude(latitude, longitude=longitude)
    geocoder = objc.ObjCClass("CLGeocoder").alloc().init()
    entry = []

    def done(placemarks: objc.ObjCInstance, error: objc.ObjCInstance) -> None:
        if entry in _pending_geocodes:
            _pending_geocodes.remove(entry)
        address = ""
        if placemarks is not None and len(placemarks) > 0:
            mark = placemarks[0]
            parts = [mark.name, mark.subLocality, mark.locality]
            texts = []
            for part in parts:
                text = str(part) if part is not None else ""
                if text and text not in texts:
                    texts.append(text)
            address = ", ".join(texts)
        callback(address)

    block = objc.Block(done, None, objc.ObjCInstance, objc.ObjCInstance)
    entry.extend([geocoder, block])
    _pending_geocodes.append(entry)
    geocoder.reverseGeocodeLocation(location, completionHandler=block)


class LocationService(QObject):
    """locate(): asks for permission, reads the current position and turns it into an address.

    Emits positioned(latitude, longitude) once the position is known, then located(text) with an
    address, or with coordinates when no address is available; failed(reason) when there is no
    permission or no position. findPosition() does the same without the address lookup.

    reason (failed) says why, so the UI can tell the user what to do: "permission" (not allowed),
    "disabled" (location services are off or unavailable), "timeout", or "unknown".
    """

    positioned = Signal(float, float)
    located = Signal(str)
    failed = Signal(str)
    busyChanged = Signal()

    def __init__(self, request_permission=request_location_permission,
                 create_source=default_position_source,
                 reverse_geocode: Optional[Callable] = None, parent=None):
        super().__init__(parent)
        self._request_permission = request_permission
        self._create_source = create_source
        if reverse_geocode is None and sys.platform == "ios":
            reverse_geocode = ios_reverse_geocode
        self._reverse_geocode = reverse_geocode
        self._source = None
        self._busy = False
        self._want_address = True

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=busyChanged)

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    @Slot()
    def locate(self) -> None:
        self._start(want_address=True)

    @Slot()
    def findPosition(self) -> None:
        self._start(want_address=False)

    def _start(self, want_address: bool) -> None:
        if self._busy:
            return
        self._want_address = want_address
        self._set_busy(True)
        try:
            self._request_permission(self, self._on_permission)
        except Exception:
            log.exception("location permission request failed")
            self._fail("unknown")

    def _on_permission(self, granted: bool) -> None:
        if not granted:
            self._fail("permission")
            return
        source = self._create_source(self)
        if source is None:
            self._fail("unknown")
            return
        self._source = source
        source.positionUpdated.connect(self._on_position)
        source.errorOccurred.connect(self._on_error)
        source.requestUpdate(TIMEOUT_MS)

    def _on_error(self, error=None) -> None:
        log.warning("position unavailable: %s", error)
        self._fail(_failure_reason(error))

    def _on_position(self, info) -> None:
        self._drop_source()
        coordinate = info.coordinate()
        lat, lon = coordinate.latitude(), coordinate.longitude()
        if not self._want_address:
            self._set_busy(False)
        self.positioned.emit(lat, lon)
        if not self._want_address:
            return
        fallback = format_coordinate(lat, lon)
        if self._reverse_geocode is None:
            self._finish(fallback)
            return
        try:
            self._reverse_geocode(lat, lon, lambda address: self._finish(address or fallback))
        except Exception:
            log.exception("reverse geocoding failed")
            self._finish(fallback)

    def _finish(self, text: str) -> None:
        self._set_busy(False)
        self.located.emit(text)

    def _fail(self, reason: str) -> None:
        self._drop_source()
        self._set_busy(False)
        self.failed.emit(reason)

    def _drop_source(self) -> None:
        if self._source is not None:
            self._source.deleteLater()
            self._source = None
