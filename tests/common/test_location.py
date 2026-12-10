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
    def make(granted=True, geocode=None, source=True):
        sources = []

        def create_source(parent):
            if not source:
                return None
            sources.append(FakeSource(parent))
            return sources[-1]

        service = LocationService(lambda ctx, cb: cb(granted), create_source, geocode)
        events = []
        service.located.connect(lambda text: events.append(("located", text)))
        service.failed.connect(lambda reason: events.append(("failed", reason)))
        return service, sources, events

    return make


def test_address_from_geocoder(make):
    service, sources, events = make(geocode=lambda lat, lon, cb: cb("Apple Park, Cupertino"))
    service.locate()
    assert service.busy and sources[0].requested
    service.locate()  # ignored while busy
    assert len(sources) == 1
    sources[0].positionUpdated.emit(position(37.33467, -122.00898))
    assert events == [("located", "Apple Park, Cupertino")]
    assert not service.busy


@pytest.mark.parametrize("geocode", [None, lambda lat, lon, cb: cb(""),
                                     lambda lat, lon, cb: 1 / 0])
def test_coordinates_when_no_address(make, geocode):
    service, sources, events = make(geocode=geocode)
    service.locate()
    sources[0].positionUpdated.emit(position(31.230416, 121.473701))
    assert events == [("located", "31.23042, 121.47370")]


@pytest.mark.parametrize("kwargs, reason", [(dict(granted=False), "permission"),
                                            (dict(source=False), "unknown")])
def test_fails_without_permission_or_source(make, kwargs, reason):
    service, _, events = make(**kwargs)
    service.locate()
    assert events == [("failed", reason)] and not service.busy


@pytest.mark.parametrize("error, reason", [
    (QGeoPositionInfoSource.Error.ClosedError, "disabled"),  # location services switched off
    (QGeoPositionInfoSource.Error.AccessError, "permission"),
    (QGeoPositionInfoSource.Error.UpdateTimeoutError, "timeout"),
])
def test_fails_on_position_error(make, error, reason):
    service, sources, events = make()
    service.locate()
    sources[0].errorOccurred.emit(error)
    assert events == [("failed", reason)] and not service.busy


def test_find_position_skips_address_lookup(make):
    lookups = []
    service, sources, events = make(geocode=lambda lat, lon, cb: lookups.append(lat))
    positions = []
    service.positioned.connect(lambda lat, lon: positions.append((lat, lon)))
    service.findPosition()
    sources[0].positionUpdated.emit(position(31.5, 121.25))
    assert positions == [(31.5, 121.25)]
    assert events == [] and lookups == [] and not service.busy
