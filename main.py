import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtNetwork import QNetworkProxyFactory
from PySide6.QtQml import QQmlApplicationEngine

from todo import __author__, __version__
from todo.amap import AmapService
from todo.clipboard import ImagePaster
from todo.i18n import SETTINGS_KEY, LanguageManager
from todo.images import ImageStore
from todo.location import LocationService
from todo.lunar import LunarCalendar
from todo.model import TodoFilterModel, TodoListModel, TrashModel
from todo.notes import NotesEditor
from todo.picker import ImagePicker
from todo.prefs import Preferences
from todo.reminders import ReminderScheduler, create_notifier, use_own_taskbar_button
from todo.storage import TodoRepository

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
    todo_filter = TodoFilterModel(model)
    # Date view: the selected day's todos, completed ones included until hidden from the menu.
    day_filter = TodoFilterModel(model)
    day_filter.showCompleted = True
    # Address view: the address entries, which no other view shows.
    address_filter = TodoFilterModel(model)
    address_filter.addressView = True
    trash = TrashModel(model, repo)
    preferences = Preferences(QSettings())

    def apply_sort_mode():
        for proxy in (todo_filter, day_filter, address_filter):
            proxy.sortMode = preferences.sortMode
            proxy.sortReversed = preferences.sortReversed

    apply_sort_mode()
    preferences.sortModeChanged.connect(apply_sort_mode)
    preferences.sortReversedChanged.connect(apply_sort_mode)
    languages = LanguageManager(QSettings())
    reminders = ReminderScheduler(
        model,
        create_notifier(notification_icon(Path(db_path).parent), Path(db_path).parent),
    )
    location = LocationService()
    amap = AmapService(QSettings())
    lunar = LunarCalendar()
    # Pasted images wait here until the todo is saved (which copies them into the image store).
    paste_dir = Path(db_path).parent / "pasted"
    shutil.rmtree(paste_dir, ignore_errors=True)
    image_paster = ImagePaster(paste_dir)
    notes_editor = NotesEditor()
    # Android: the system image picker runs in its own activity (see todo/picker.py).
    image_picker = ImagePicker(Path(db_path).parent)
    # Daily repeating todos move to the new day shortly after 00:00 (checked every minute, so
    # also after the PC wakes up) and at startup.
    model.roll_repeats()
    repeat_timer = QTimer()
    repeat_timer.setInterval(60 * 1000)
    repeat_timer.timeout.connect(model.roll_repeats)
    repeat_timer.start()
    reminders.sync_all()

    engine = QQmlApplicationEngine()
    languages.set_engine(engine)
    # Windows: notification-area icon; closing the window asks to minimize to it or quit, so
    # the app keeps running (and the window can come back) after its window is hidden.
    tray = sys.platform == "win32"
    app.setQuitOnLastWindowClosed(not tray)
    engine.setInitialProperties(
        {"todoModel": model, "todoFilter": todo_filter, "dayFilter": day_filter,
         "addressFilter": address_filter, "trashModel": trash,
         "preferences": preferences,
         "languageManager": languages,
         "locationService": location, "imagePaster": image_paster, "notesEditor": notes_editor,
         "imagePicker": image_picker,
         "amapService": amap, "lunarCalendar": lunar, "trayEnabled": tray,
         "appInfo": {"version": __version__, "author": __author__}}
    )
    engine.load(APP_DIR / "qml" / "Main.qml")
    if not engine.rootObjects():
        return -1

    exit_code = app.exec()
    # Destroy the QML scene while the models its bindings use still exist.
    languages.set_engine(None)
    del engine
    repo.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
