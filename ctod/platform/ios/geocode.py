"""Address lookup on iOS via Apple's CLGeocoder (used by LocationService, see
ctod.platform.reverse_geocoder)."""

from typing import Callable

from .objc_bridge import import_rubicon

_pending_geocodes = []  # keeps geocoders and their blocks alive until the callback runs


def reverse_geocode(latitude: float, longitude: float, callback: Callable[[str], None]) -> None:
    """Address via Apple's CLGeocoder (rubicon-objc); calls back with "" if none was found.

    Not verified on a device.
    """
    objc = import_rubicon()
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
