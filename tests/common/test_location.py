import pytest
from PySide6.QtCore import QDateTime, QObject, Signal
from PySide6.QtPositioning import QGeoCoordinate, QGeoPositionInfo, QGeoPositionInfoSource

from ctod.common.location import LocationService


class FakeSource(QObject):
    positionUpdated = Signal(object)
    errorOccurred = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.requested = []

    def requestUpdate(self, timeout):
        self.requested.append(timeout)


def position(lat, lon):
    return QGeoPositionInfo(QGeoCoordinate(lat, lon), QDateTime.currentDateTime())


@pytest.fixture
def make(qapp):
    def make(granted=True, source=True):
        sources = []

        def create_source(parent):
            if not source:
                return None
            sources.append(FakeSource(parent))
            return sources[-1]

        service = LocationService(lambda ctx, cb: cb(granted), create_source)
        events = []
        service.positioned.connect(lambda lat, lon: events.append(("positioned", lat, lon)))
        service.failed.connect(lambda reason: events.append(("failed", reason)))
        return service, sources, events

    return make


def test_position_is_emitted(make):
    service, sources, events = make()
    service.findPosition()
    assert service.busy and sources[0].requested
    service.findPosition()  # ignored while busy
    assert len(sources) == 1
    sources[0].positionUpdated.emit(position(31.230416, 121.473701))
    assert len(events) == 1 and events[0][0] == "positioned"
    assert events[0][1] == pytest.approx(31.230416) and events[0][2] == pytest.approx(121.473701)
    assert not service.busy


@pytest.mark.parametrize("kwargs, reason", [(dict(granted=False), "permission"),
                                            (dict(source=False), "unknown")])
def test_fails_without_permission_or_source(make, kwargs, reason):
    service, _, events = make(**kwargs)
    service.findPosition()
    assert events == [("failed", reason)] and not service.busy


@pytest.mark.parametrize("error, reason", [
    (QGeoPositionInfoSource.Error.ClosedError, "disabled"),  # location services switched off
    (QGeoPositionInfoSource.Error.AccessError, "permission"),
    (QGeoPositionInfoSource.Error.UpdateTimeoutError, "timeout"),
])
def test_fails_on_position_error(make, error, reason):
    service, sources, events = make()
    service.findPosition()
    sources[0].errorOccurred.emit(error)
    assert events == [("failed", reason)] and not service.busy
