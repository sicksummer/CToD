"""Platform-specific code, one package per platform: windows (the desktop app) and web (the
browser server).

Shared code (ctod.common) reaches platform code only through this module, which picks the
implementation for the running platform. The platform packages import their platform-only
dependencies (windows-toasts, winreg) inside functions, so every module can be imported on every
platform (the web server runs on Linux without them).
"""

import logging
import sys

from ..common.reminders import Notifier

log = logging.getLogger(__name__)


def create_notifier(icon: str = "") -> Notifier:
    """The reminder notifier of the running platform (a do-nothing Notifier elsewhere).

    icon: image file shown on Windows notifications (empty: the default).
    """
    if sys.platform != "win32":
        return Notifier()
    try:
        from .windows.notifier import WindowsNotifier

        return WindowsNotifier(icon)
    except Exception:
        log.exception("notifications unavailable; reminders disabled")
        return Notifier()
