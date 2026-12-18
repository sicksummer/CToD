"""Current position (the map picker's current-location button)."""

import logging
from typing import Optional

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QLocationPermission,
    QObject,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtPositioning import QGeoPositionInfoSource

log = logging.getLogger(__name__)

TIMEOUT_MS = 15000


def request_location_permission(context: QObject, callback) -> None:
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


class LocationService(QObject):
    """findPosition(): asks for permission, reads the current position and emits
    positioned(latitude, longitude); failed(reason) when there is no permission or no position.

    reason (failed) says why, so the UI can tell the user what to do: "permission" (not allowed),
    "disabled" (location services are off or unavailable), "timeout", or "unknown".
    """

    positioned = Signal(float, float)
    failed = Signal(str)
    busyChanged = Signal()

    def __init__(self, request_permission=request_location_permission,
                 create_source=default_position_source, parent=None):
        super().__init__(parent)
        self._request_permission = request_permission
        self._create_source = create_source
        self._source = None
        self._busy = False

    def _get_busy(self) -> bool:
        return self._busy

    busy = Property(bool, _get_busy, notify=busyChanged)

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    @Slot()
    def findPosition(self) -> None:
        if self._busy:
            return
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
        self._set_busy(False)
        self.positioned.emit(coordinate.latitude(), coordinate.longitude())

    def _fail(self, reason: str) -> None:
        self._drop_source()
        self._set_busy(False)
        self.failed.emit(reason)

    def _drop_source(self) -> None:
        if self._source is not None:
            self._source.deleteLater()
            self._source = None
