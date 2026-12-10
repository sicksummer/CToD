"""Platform-specific code, one package per platform: windows, ios and android.

Shared code (ctod.common) reaches platform code only through this module, which picks the
implementation for the running platform. The platform packages import their platform-only
dependencies (windows-toasts, winreg, rubicon-objc) inside functions, so every module can be
imported on every platform.
"""

import logging
import os
import sys
from functools import partial
from pathlib import Path
from typing import Callable, Optional

from ..common.reminders import Notifier

log = logging.getLogger(__name__)


def is_android() -> bool:
    """Android: sys.platform is "android" since Python 3.13 (PEP 738); builds made by
    python-for-android before that report "linux" with ANDROID_ARGUMENT in the environment."""
    if sys.platform == "android":
        return True
    return sys.platform == "linux" and "ANDROID_ARGUMENT" in os.environ


def create_notifier(icon: str = "", data_dir: Optional[Path] = None) -> Notifier:
    """The reminder notifier of the running platform (a do-nothing Notifier elsewhere).

    icon: image file shown on Windows notifications (empty: the default).
    data_dir: app data folder; Android needs it to publish the reminder schedule.
    """
    if is_android():
        if data_dir is None:
            log.warning("no data folder for the reminder schedule; reminders disabled")
            return Notifier()
        from .android.notifier import AndroidNotifier

        factory = partial(AndroidNotifier, data_dir)
    elif sys.platform == "win32":
        from .windows.notifier import WindowsNotifier

        factory = partial(WindowsNotifier, icon)
    elif sys.platform == "ios":
        from .ios.notifier import IosNotifier

        factory = IosNotifier
    else:
        return Notifier()
    try:
        return factory()
    except Exception:
        log.exception("notifications unavailable; reminders disabled")
        return Notifier()


def reverse_geocoder() -> Optional[Callable]:
    """Address lookup for LocationService: Apple's CLGeocoder on iOS; None elsewhere (the map
    picker asks AMap instead)."""
    if sys.platform == "ios":
        from .ios.geocode import reverse_geocode

        return reverse_geocode
    return None


def map_app_opener() -> Optional[Callable[[str, float, float, str], bool]]:
    """Opening a place in a map app, for the platforms that have one: iOS starts the AMap app and
    returns whether it did (kind is "navigate", "show" or "search", which uses the name as the
    keyword). Android goes through MapLinkActivity and the other platforms use the web page, so both
    get None here."""
    if sys.platform == "ios":
        from .ios.map_link import open_in_app

        return open_in_app
    return None
