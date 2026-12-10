"""Windows: the main window opens with the size it had when the app was last quit."""

from PySide6.QtCore import QObject, QSettings, QTimer
from PySide6.QtGui import QGuiApplication, QWindow

SETTINGS_KEY = "window/size"
MIN_WIDTH, MIN_HEIGHT = 320, 480


def _parse(value) -> tuple:
    width, height = (int(part) for part in str(value).split("x"))
    return width, height


def saved_size(settings: QSettings) -> dict:
    """The saved size as the window's initial properties ({"width", "height"}), fitted to the
    screen; {} when none was saved (the window keeps its default size)."""
    value = settings.value(SETTINGS_KEY)
    if not value:
        return {}
    try:
        width, height = _parse(value)
    except ValueError:
        return {}
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        width, height = min(width, available.width()), min(height, available.height())
    return {"width": max(width, MIN_WIDTH), "height": max(height, MIN_HEIGHT)}


class WindowSizeKeeper(QObject):
    """Remembers the window's normal size (not maximized or minimized) and saves it when the app
    quits, also when the window is hidden in the tray at that time."""

    def __init__(self, window: QWindow, settings: QSettings, parent=None):
        super().__init__(parent)
        self._window = window
        self._settings = settings
        self._size = (window.width(), window.height())
        # Checked after the event that resized the window, when its state (maximized...) is final.
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._record)
        window.widthChanged.connect(lambda: self._timer.start())
        window.heightChanged.connect(lambda: self._timer.start())
        QGuiApplication.instance().aboutToQuit.connect(self.save)

    def _record(self) -> None:
        if self._window.visibility() == QWindow.Visibility.Windowed:
            self._size = (self._window.width(), self._window.height())

    def save(self) -> None:
        self._settings.setValue(SETTINGS_KEY, "%dx%d" % self._size)
        self._settings.sync()
