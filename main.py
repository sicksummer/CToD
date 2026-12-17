import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtNetwork import QNetworkProxyFactory
from PySide6.QtQml import QQmlApplicationEngine

from ctod import __author__, __version__
from ctod.common.amap import AmapService
from ctod.common.clipboard import ImagePaster
from ctod.common.i18n import SETTINGS_KEY, LanguageManager
from ctod.common.images import ImageStore
from ctod.common.location import LocationService
from ctod.common.lunar import LunarCalendar
from ctod.common.model import TodoFilterModel, TodoListModel, TrashModel
from ctod.common.notes import NotesEditor
from ctod.common.reminders import ReminderScheduler
from ctod.common.sync import SyncService
from ctod.common.storage import TodoRepository
from ctod.common.view_state import ViewState
from ctod.platform import create_notifier, reverse_geocoder
from ctod.platform.android.picker import ImagePicker
from ctod.platform.windows.app_id import use_own_taskbar_button
from ctod.platform.windows.window_size import WindowSizeKeeper, saved_size

APP_DIR = Path(__file__).resolve().parent
APP_NAME = "CToD"
LEGACY_APP_NAME = "TodoApp"  # name used before the rename; its data is migrated once
DB_NAME = "todos.db"
# Window and notification icon (the Windows executable uses res/wawaj.ico, iOS res/ios/).
ICON = APP_DIR / "res" / "wawaj.png"


def _app_data_dir(name: str) -> Path:
    QCoreApplication.setOrganizationName(name)
    QCoreApplication.setApplicationName(name)
    return Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))


def migrate_legacy_data(legacy_dir: Path, current_dir: Path, legacy_settings: QSettings,
                        settings: QSettings) -> bool:
    """Copy the database and language choice from the pre-rename app, unless already migrated."""
    if not (legacy_dir / DB_NAME).exists() or (current_dir / DB_NAME).exists():
        return False
    current_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy_dir / DB_NAME, current_dir / DB_NAME)
    if legacy_settings.contains(SETTINGS_KEY) and not settings.contains(SETTINGS_KEY):
        settings.setValue(SETTINGS_KEY, legacy_settings.value(SETTINGS_KEY))
    return True


def data_dir() -> Path:
    """App data folder (created if missing), with data from the legacy name copied over once."""
    legacy = _app_data_dir(LEGACY_APP_NAME)
    current = _app_data_dir(APP_NAME)
    current.mkdir(parents=True, exist_ok=True)
    migrate_legacy_data(legacy, current, QSettings(LEGACY_APP_NAME, LEGACY_APP_NAME), QSettings())
    return current


def default_db_path() -> str:
    return str(data_dir() / DB_NAME)


def notification_icon(folder: Path) -> str:
    """A copy of the app icon in the data folder: notifications can show after the app has quit,
    when a one-file build's temporary files (with the original) are gone. "" if unavailable."""
    target = folder / "icon.png"
    try:
        data = ICON.read_bytes()
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    except OSError:
        return ""
    return str(target)


def main() -> int:
    QCoreApplication.setOrganizationName(APP_NAME)
    QCoreApplication.setApplicationName(APP_NAME)
    app = QGuiApplication(sys.argv)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(ICON)))
    if sys.platform == "win32":
        use_own_taskbar_button()
        # Avoid mixed CJK fallback glyphs with the default font.
        app.setFont(QFont("Microsoft YaHei UI", app.font().pointSize()))
    # Map tiles and address lookups go through the system proxy settings (incl. PAC).
    QNetworkProxyFactory.setUseSystemConfiguration(True)

    db_path = default_db_path()
    repo = TodoRepository(db_path)
    model = TodoListModel(repo, ImageStore(Path(db_path).parent / "images"))
    # Date view: the selected day's todos in the manual order, completed ones included unless
    # filtered out. Whether it shows the calendar and the completed todos is remembered.
    view_state = ViewState(QSettings())
    day_filter = TodoFilterModel(model)
    day_filter.showCompleted = view_state.showCompleted
    view_state.showCompletedChanged.connect(
        lambda: setattr(day_filter, "showCompleted", view_state.showCompleted))
    # Diary entries are in the diary list instead.
    day_filter.hideDiary = True
    # Address list (•••): the address entries, which the date view does not show.
    address_filter = TodoFilterModel(model)
    address_filter.addressView = True
    # Diary list (•••): every diary entry, whatever its day.
    diary_filter = TodoFilterModel(model)
    diary_filter.diaryView = True
    trash = TrashModel(model, repo)

    languages = LanguageManager(QSettings())
    reminders = ReminderScheduler(
        model,
        create_notifier(notification_icon(Path(db_path).parent), Path(db_path).parent),
    )
    location = LocationService(reverse_geocode=reverse_geocoder())
    amap = AmapService(QSettings())
    lunar = LunarCalendar()
    # Pasted images wait here until the todo is saved (which copies them into the image store).
    paste_dir = Path(db_path).parent / "pasted"
    shutil.rmtree(paste_dir, ignore_errors=True)
    image_paster = ImagePaster(paste_dir)
    notes_editor = NotesEditor()
    # Android: the system image picker runs in its own activity (see ctod/platform/android/picker.py).
    image_picker = ImagePicker(Path(db_path).parent)
    # Daily repeating todos move to the new day shortly after 00:00 (checked every minute, so
    # also after the PC wakes up) and at startup; uncompleted todos of earlier days are then
    # carried over to today.
    def new_day():
        model.roll_repeats()
        model.carry_over()

    new_day()
    repeat_timer = QTimer()
    repeat_timer.setInterval(60 * 1000)
    repeat_timer.timeout.connect(new_day)
    repeat_timer.start()
    reminders.sync_all()
    # Login and automatic sync with a CToD server account; the address, port, username and
    # session token are remembered until logging out (the password is never saved).
    sync_service = SyncService(repo, model, Path(db_path).parent, QSettings())

    engine = QQmlApplicationEngine()
    languages.set_engine(engine)
    # Windows: notification-area icon; closing the window asks to minimize to it or quit, so
    # the app keeps running (and the window can come back) after its window is hidden.
    tray = sys.platform == "win32"
    app.setQuitOnLastWindowClosed(not tray)
    # Windows: the window opens with the size it had when the app was last quit.
    window_size = saved_size(QSettings()) if sys.platform == "win32" else {}
    engine.setInitialProperties(
        {"todoModel": model, "dayFilter": day_filter,
         "addressFilter": address_filter, "diaryFilter": diary_filter, "trashModel": trash,
         "viewState": view_state,
         "languageManager": languages,
         "locationService": location, "imagePaster": image_paster, "notesEditor": notes_editor,
         "imagePicker": image_picker,
         "amapService": amap, "syncService": sync_service, "lunarCalendar": lunar, "trayEnabled": tray,
         "appInfo": {"version": __version__, "author": __author__}, **window_size}
    )
    engine.load(APP_DIR / "qml" / "common" / "Main.qml")
    if not engine.rootObjects():
        return -1
    size_keeper = None
    if sys.platform == "win32":
        size_keeper = WindowSizeKeeper(engine.rootObjects()[0], QSettings())

    exit_code = app.exec()
    del size_keeper
    # Destroy the QML scene while the models its bindings use still exist.
    languages.set_engine(None)
    del engine
    sync_service.shutdown()
    repo.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
