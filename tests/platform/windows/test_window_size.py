from PySide6.QtCore import QCoreApplication, QObject, QRect, QSettings, Signal
from PySide6.QtGui import QWindow

from ctod.platform.windows import window_size
from ctod.platform.windows.window_size import SETTINGS_KEY, WindowSizeKeeper, saved_size


class FakeScreen:
    def __init__(self, width, height):
        self._rect = QRect(0, 0, width, height)

    def availableGeometry(self):
        return self._rect


class FakeApp(QObject):
    aboutToQuit = Signal()


class FakeGui:
    screen = FakeScreen(1920, 1080)
    app = FakeApp()

    @classmethod
    def primaryScreen(cls):
        return cls.screen

    @classmethod
    def instance(cls):
        return cls.app


class FakeWindow(QObject):
    widthChanged = Signal(int)
    heightChanged = Signal(int)

    def __init__(self, width=800, height=600, visibility=QWindow.Visibility.Windowed):
        super().__init__()
        self._width = width
        self._height = height
        self._visibility = visibility

    def width(self):
        return self._width

    def height(self):
        return self._height

    def visibility(self):
        return self._visibility

    def resize(self, width, height, visibility=None):
        self._width, self._height = width, height
        if visibility is not None:
            self._visibility = visibility
        self.widthChanged.emit(width)
        self.heightChanged.emit(height)


def ini(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)


def test_saved_size_reads_and_fits_the_screen(tmp_path, monkeypatch):
    FakeGui.screen = FakeScreen(1920, 1080)
    monkeypatch.setattr(window_size, "QGuiApplication", FakeGui)
    store = ini(tmp_path)
    assert saved_size(store) == {}

    store.setValue(SETTINGS_KEY, "900x700")
    assert saved_size(store) == {"width": 900, "height": 700}

    store.setValue(SETTINGS_KEY, "99999x99999")
    assert saved_size(store) == {"width": 1920, "height": 1080}

    store.setValue(SETTINGS_KEY, "100x50")
    assert saved_size(store) == {"width": 320, "height": 480}

    for bad in ("bad", "10x", "x20", "10x20x30", "10.5x20"):
        store.setValue(SETTINGS_KEY, bad)
        assert saved_size(store) == {}, bad


def test_keeper_records_only_the_normal_size_and_saves_on_quit(tmp_path, monkeypatch, qapp):
    FakeGui.app = FakeApp()
    monkeypatch.setattr(window_size, "QGuiApplication", FakeGui)
    store = ini(tmp_path)
    window = FakeWindow(800, 600)
    keeper = WindowSizeKeeper(window, store)

    # A maximized window does not change the remembered size.
    window.resize(1920, 1080, QWindow.Visibility.Maximized)
    keeper._record()
    # Hidden in the tray (not visible) it keeps the last normal size too.
    window.resize(1600, 900, QWindow.Visibility.Hidden)
    keeper._record()
    # Back in normal state: the new size is remembered.
    window.resize(900, 700, QWindow.Visibility.Windowed)
    keeper._record()
    # Changing the size again triggers the timer that records it.
    window.resize(1000, 750)
    QCoreApplication.processEvents()
    assert window.visibility() == QWindow.Visibility.Windowed
    # The quit signal saves the remembered size.
    FakeGui.app.aboutToQuit.emit()
    assert store.value(SETTINGS_KEY) == "1000x750"


def test_keeper_keeps_its_size_while_maximized_on_quit(tmp_path, monkeypatch):
    FakeGui.app = FakeApp()
    monkeypatch.setattr(window_size, "QGuiApplication", FakeGui)
    store = ini(tmp_path)
    window = FakeWindow(640, 520)
    keeper = WindowSizeKeeper(window, store)
    window.resize(1920, 1080, QWindow.Visibility.Maximized)
    keeper._record()
    keeper.save()
    assert store.value(SETTINGS_KEY) == "640x520"
