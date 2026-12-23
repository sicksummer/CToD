"""Full UI test for the Windows desktop app (real QQmlApplicationEngine window, temporary data).

Usage: python tests/ui/ui_full_test.py [zh_CN|en]
Screenshots go to .pytest_cache/ui_full_test/<language>/ (ignored by git). Exit code is 1 on any failure.
"""

import json
import sys
import tempfile
import traceback
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Q_ARG, QCoreApplication, QMetaObject, QDate, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtCore import QObject, Property, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QTextCursor
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from ctod import __author__, __version__
from ctod.common.clipboard import ImagePaster
from ctod.common.i18n import LanguageManager
from ctod.common.images import ImageStore
from ctod.common.lunar import LunarCalendar
from ctod.common.model import TodoFilterModel, TodoListModel, TrashModel
from ctod.common.note_links import LINK_ICON
from ctod.common.notes import AUTO_LINK_PROPERTY, NotesEditor
from ctod.common.storage import TodoRepository
from ctod.common.view_state import ViewState


class UrlHandler(QObject):
    def __init__(self):
        super().__init__()
        self.urls = []

    @Slot("QUrl")
    def handle(self, url):
        self.urls.append(url.toString())


class FakeAmap(QObject):
    keyChanged = Signal()

    def __init__(self):
        super().__init__()
        self._key = ""
        self._secret = ""

    def _get_key(self):
        return self._key

    def _set_key(self, value):
        self._key = str(value)
        self.keyChanged.emit()

    def _get_secret(self):
        return self._secret

    def _set_secret(self, value):
        self._secret = str(value)

    key = Property(str, _get_key, _set_key, notify=keyChanged)
    secret = Property(str, _get_secret, _set_secret, notify=keyChanged)

    @Slot(str, str)
    def setCredentials(self, key, secret):
        self._key = key or ""
        self._secret = secret or ""
        self.keyChanged.emit()

    @Slot(str)
    def navigate(self, place):
        pass


class FakeSync(QObject):
    stateChanged = Signal()
    loginSucceeded = Signal()
    loginFailed = Signal(str)
    syncFinished = Signal(bool)
    conflictsChanged = Signal()
    conflictsDetected = Signal(int)
    localChangesChanged = Signal()
    syncResult = Signal(int, int, int, int, int, int, int, bool)
    syncDetails = Signal(int, int, int, int, int, int)

    def __init__(self):
        super().__init__()
        self._host = ""
        self._port = ""
        self._username = ""
        self._logged_in = False
        self._connecting = False
        self._syncing = False
        self._last_error = ""
        self._last_sync = ""
        self._conflicts = []
        self._has_local_changes = False
        self.login_calls = []
        self.prepare_calls = []
        self.resolve_calls = []

    def _get_host(self):
        return self._host

    def _get_port(self):
        return self._port

    def _get_username(self):
        return self._username

    def _get_logged_in(self):
        return self._logged_in

    def _get_connecting(self):
        return self._connecting

    def _get_syncing(self):
        return self._syncing

    def _get_last_error(self):
        return self._last_error

    def _get_last_sync(self):
        return self._last_sync

    def _get_conflicts(self):
        return list(self._conflicts)

    def _get_has_local_changes(self):
        return self._has_local_changes

    host = Property(str, _get_host, notify=stateChanged)
    port = Property(str, _get_port, notify=stateChanged)
    username = Property(str, _get_username, notify=stateChanged)
    loggedIn = Property(bool, _get_logged_in, notify=stateChanged)
    connecting = Property(bool, _get_connecting, notify=stateChanged)
    syncing = Property(bool, _get_syncing, notify=stateChanged)
    lastError = Property(str, _get_last_error, notify=stateChanged)
    lastSync = Property(str, _get_last_sync, notify=stateChanged)
    conflicts = Property("QVariantList", _get_conflicts, notify=conflictsChanged)
    hasLocalChanges = Property(bool, _get_has_local_changes, notify=localChangesChanged)

    @Slot(str, str, str, str)
    def login(self, host, port, username, password):
        self.login_calls.append((host, port, username, password))
        self._host = host
        self._port = port
        self._username = username
        self.stateChanged.emit()

    @Slot()
    def logout(self):
        self._logged_in = False
        self.stateChanged.emit()

    @Slot()
    def syncNow(self):
        self._last_sync = "now"
        self.stateChanged.emit()

    @Slot(str)
    def prepareConflict(self, uuid):
        self.prepare_calls.append(uuid)

    @Slot(str, "QVariantMap", result=bool)
    def resolveConflict(self, uuid, data):
        self.resolve_calls.append((uuid, dict(data)))
        self._conflicts = [item for item in self._conflicts if item.get("uuid") != uuid]
        self.conflictsChanged.emit()
        return True


class UiTest:
    def __init__(self, lang):
        self.lang = lang
        self.checks = 0
        self.failures = []
        self.keep = []
        self.temp = tempfile.TemporaryDirectory(prefix="ctod-ui-")
        self.tmp = Path(self.temp.name)
        self.out = ROOT / ".pytest_cache" / "ui_full_test" / lang
        self.out.mkdir(parents=True, exist_ok=True)
        settings_dir = self.tmp / "settings"
        settings_dir.mkdir(parents=True, exist_ok=True)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(settings_dir))
        QCoreApplication.setOrganizationName("CToD UI Test")
        QCoreApplication.setApplicationName("CToD UI Test")
        self.settings = QSettings()
        self.settings.clear()
        self.settings.setValue("language", lang)
        self.settings.sync()
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        self.data_dir = self.tmp / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "todos.db"
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        self.tomorrow = self.today + timedelta(days=1)
        self.old_day = self.today - timedelta(days=2)
        self.ids = {}
        self.repo = TodoRepository(str(self.db_path))
        self.seed()
        self.images = ImageStore(self.data_dir / "images")
        self.model = TodoListModel(self.repo, self.images)
        self.model.roll_repeats()
        self.view_state = ViewState(self.settings)
        self.day_filter = TodoFilterModel(self.model)
        self.day_filter.showCompleted = self.view_state.showCompleted
        self.view_state.showCompletedChanged.connect(
            lambda: setattr(self.day_filter, "showCompleted", self.view_state.showCompleted))
        self.trash = TrashModel(self.model, self.repo)
        self.notes_editor = NotesEditor()
        self.language = LanguageManager(self.settings)
        self.lunar = LunarCalendar()
        paste_dir = self.data_dir / "pasted"
        paste_dir.mkdir(parents=True, exist_ok=True)
        self.image_paster = ImagePaster(paste_dir)
        self.amap = FakeAmap()
        self.sync = FakeSync()
        self.url_handler = UrlHandler()
        QDesktopServices.setUrlHandler("https", self.url_handler, "handle")
        self.engine = QQmlApplicationEngine()
        self.language.set_engine(self.engine)
        self.engine.setInitialProperties({
            "todoModel": self.model,
            "dayFilter": self.day_filter,
            "trashModel": self.trash,
            "viewState": self.view_state,
            "languageManager": self.language,
            "locationService": None,
            "imagePaster": self.image_paster,
            "notesEditor": self.notes_editor,
            "amapService": self.amap,
            "syncService": self.sync,
            "lunarCalendar": self.lunar,
            "trayEnabled": False,
            "appInfo": {"version": __version__, "author": __author__},
        })
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "qml" / "common" / "Main.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("QML failed to load")
        self.window = self.engine.rootObjects()[0]
        self.window.setWidth(480)
        self.window.setHeight(900)
        self.wait(1200)
        self.root_keep = [self.window]

    def seed(self):
        today = self.today.isoformat()
        yesterday = self.yesterday.isoformat()
        tomorrow = self.tomorrow.isoformat()
        old_day = self.old_day.isoformat()
        self.ids["notes"] = self.repo.add("Task with notes", notes="note body", due_date=today).id
        self.ids["plain"] = self.repo.add("Plain task", due_date=today).id
        self.ids["record_today"] = self.repo.add(
            "Record today", notes="record note", due_date=today, achievable=False).id
        self.ids["address_note"] = self.repo.add(
            "Address note", notes="open example.com now", due_date=today).id
        old_done = self.repo.add(
            "Old done", notes="old note " + LINK_ICON,
            notes_format=json.dumps([[9, 10, "https://example.com"]]), due_date=yesterday)
        self.ids["old_done"] = old_done.id
        self.repo.set_done(old_done.id, True, today=self.yesterday, done_at=yesterday + " 10:00")
        self.repo.set_modified(old_done.id, yesterday + " 11:00")
        done_today = self.repo.add("Done today", due_date=today)
        self.ids["done_today"] = done_today.id
        self.repo.set_done(done_today.id, True)
        self.ids["daily"] = self.repo.add(
            "Daily task", due_date=yesterday, due_time="07:00", repeat=True, repeat_unit="day").id
        self.ids["old_record"] = self.repo.add(
            "Old record", due_date=old_day, achievable=False).id
        self.ids["t1"] = self.repo.add("T1", due_date=tomorrow).id
        self.ids["t2"] = self.repo.add("T2", due_date=tomorrow).id
        self.ids["t3"] = self.repo.add("T3", due_date=tomorrow).id
        self.ids["reminder"] = self.repo.add(
            "Reminder task", due_date=tomorrow, due_time="09:30",
            repeat=True, repeat_unit="day", location="Park").id

    # --- helpers ---

    def wait(self, ms=150):
        QTest.qWait(ms)

    def check(self, name, condition, detail=""):
        self.checks += 1
        if condition:
            print("PASS", name, flush=True)
        else:
            text = name + (": " + str(detail) if detail != "" else "")
            print("FAIL", text, flush=True)
            self.failures.append(text)

    def run_step(self, name, func):
        try:
            func()
        except Exception as exc:  # noqa: BLE001
            self.checks += 1
            text = name + ": " + repr(exc)
            print("FAIL", text, flush=True)
            traceback.print_exc()
            self.failures.append(text)
            self.screenshot("FAIL-" + name.replace(" ", "_").replace("/", "_"))

    def find(self, name, root=None):
        target = self.window if root is None else root
        item = target.findChild(QObject, name)
        if item is not None:
            self.keep.append(item)
        return item

    def find_visual(self, name, root=None):
        """Finds an item by objectName through QQuickItem's visual tree (Repeater delegates
        are visual children, not QObject children found by QObject.findChild)."""
        target = self.window.property("contentItem") if root is None else root
        stack = [target]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            try:
                if item.objectName() == name:
                    self.keep.append(item)
                    return item
                stack.extend(item.childItems())
            except Exception:
                continue
        return None

    @staticmethod
    def variant(value):
        """Unwraps a QJSValue property into Python values (lists, dicts, strings)."""
        return value.toVariant() if hasattr(value, "toVariant") else value

    def find_descendant(self, root, name):
        """Finds an objectName in a QQuickItem visual subtree (e.g. swipe action labels)."""
        stack = [root]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            try:
                if item.objectName() == name:
                    self.keep.append(item)
                    return item
                stack.extend(item.childItems())
            except Exception:
                continue
        return None

    def open_swipe(self, row):
        """Swipes a list row left with real pointer events, revealing its action strip."""
        title_row = row.findChild(QObject, "titleRow")
        point = self.center(title_row)
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point.toPoint())
        self.wait(40)
        QTest.mouseMove(self.window, QPoint(int(point.x() - 80), int(point.y())), 60)
        self.wait(220)
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier,
                           QPoint(int(point.x() - 80), int(point.y())))
        self.wait(300)

    def screenshot(self, name):
        try:
            self.window.grabWindow().save(str(self.out / (name + ".png")))
        except Exception:
            pass

    def qml(self, obj, method, *args):
        qtargs = [Q_ARG("QVariant", value) for value in args]
        return QMetaObject.invokeMethod(obj, method, Qt.DirectConnection, *qtargs)

    def emit(self, obj, signal_name, *args):
        signal = getattr(obj, signal_name, None)
        if signal is not None and hasattr(signal, "emit"):
            signal.emit(*args)
            return True
        try:
            self.qml(obj, signal_name, *args)
            return True
        except Exception:
            return False

    def click(self, obj):
        self.emit(obj, "clicked")

    def page(self):
        for child in self.window.findChildren(QObject):
            if "TodoListPage" in child.metaObject().className():
                self.keep.append(child)
                return child
        return None

    def detail(self):
        for child in self.window.findChildren(QObject):
            if "TodoDetailPage" in child.metaObject().className():
                self.keep.append(child)
                return child
        return None

    def stack(self):
        for child in self.window.findChildren(QObject):
            if "StackView" in child.metaObject().className():
                self.keep.append(child)
                return child
        return None

    def list_titles(self, view):
        model = view.property("model")
        if model is None:
            return []
        self.keep.append(model)
        roles = model.roleNames()
        title_role = None
        for role, raw in roles.items():
            name = bytes(raw).decode() if not isinstance(raw, str) else raw
            if name == "title":
                title_role = role
                break
        return [model.data(model.index(row, 0), title_role) for row in range(model.rowCount())]

    def delegates(self, view):
        result = []
        content = view.property("contentItem")
        if content is None:
            return result
        for child in content.childItems():
            try:
                if child.property("todoId") is not None:
                    result.append(child)
            except Exception:
                pass
        result.sort(key=lambda item: item.property("y") or 0)
        return result

    def delegate(self, view, title):
        count = view.property("count") or 0
        for attempt in range(max(1, count)):
            for item in self.delegates(view):
                if item.property("title") == title:
                    self.keep.append(item)
                    return item
            try:
                QMetaObject.invokeMethod(view, "positionViewAtIndex", Qt.DirectConnection,
                                         Q_ARG("int", attempt), Q_ARG("int", 2))
            except Exception:
                break
            self.wait(60)
        return None

    def center(self, item):
        content = self.window.property("contentItem")
        return item.mapToItem(content, QPointF((item.width() or 1) / 2, (item.height() or 1) / 2))

    def mouse_click(self, item, button=Qt.LeftButton):
        point = self.center(item)
        QTest.mouseClick(self.window, button, Qt.NoModifier, point.toPoint())
        self.wait(120)

    def select_text(self, item, start, end):
        return QMetaObject.invokeMethod(item, "select", Qt.DirectConnection,
                                        Q_ARG("int", start), Q_ARG("int", end))

    def select_day(self, day):
        calendar = self.find("dayCalendar")
        calendar.setProperty("selectedDate", QDate(day.year, day.month, day.day))
        self.wait(250)

    def expect_localized(self, source, actual):
        if self.lang == "zh_CN":
            return actual != source and any("\u4e00" <= ch <= "\u9fff" for ch in actual)
        return actual == source

    def fresh_view_state(self, calendar=None, completed=None):
        state = ViewState(self.settings)
        if calendar is not None:
            state.calendarShown = calendar
        if completed is not None:
            state.showCompleted = completed
        self.settings.sync()
        return ViewState(self.settings)

    def link_dialogs(self):
        return [child for child in self.window.findChildren(QObject)
                if "LinkCopyDialog" in child.metaObject().className()]

    def link_dialog_for(self, text):
        for dialog in self.link_dialogs():
            if dialog.property("linkText") == text:
                self.keep.append(dialog)
                return dialog
        return None

    def text_point(self, area, position):
        document = area.property("textDocument").textDocument()
        document.documentLayout().documentChanged(0, 0, document.characterCount())
        block = document.begin()
        line = block.layout().lineAt(0)
        origin = document.documentLayout().blockBoundingRect(block).topLeft()
        x = origin.x() + line.cursorToX(position)[0]
        y = origin.y() + line.y() + line.height() / 2
        left = area.property("leftPadding") or 0
        top = area.property("topPadding") or 0
        content = self.window.property("contentItem")
        return area.mapToItem(content, QPointF(x + left, y + top))

    def open_detail(self, todo_id):
        self.qml(self.window, "openDetail", todo_id, "")
        self.wait(450)

    def run(self):
        try:
            self.phase_startup()
            self.phase_expand_and_trash()
            self.phase_tomorrow_reorder_and_shortcuts()
            self.phase_image_viewer()
            self.phase_detail_and_links()
            self.phase_records_repeat_and_locked()
            self.phase_trash()
            self.phase_conflict()
            self.phase_menus_search_and_language()
            self.phase_search_details()
            self.phase_calendar_and_amap_end()
        finally:
            self.screenshot("final")
            self.shutdown()
        print(f"UI FULL TEST {self.lang}: {self.checks - len(self.failures)} passed, "
              f"{len(self.failures)} failed", flush=True)
        if self.failures:
            for failure in self.failures:
                print("  FAILED:", failure, flush=True)
            return 1
        return 0

    def shutdown(self):
        try:
            self.language.set_engine(None)
        except Exception:
            pass
        try:
            del self.engine
            self.wait(100)
        except Exception:
            pass
        try:
            self.repo.close()
        except Exception:
            pass
        try:
            QDesktopServices.unsetUrlHandler("https")
        except Exception:
            pass
        try:
            self.temp.cleanup()
        except Exception:
            pass

    # --- phases ---

    def phase_startup(self):
        def basic():
            self.check("window visible", self.window.property("visible") is True)
            self.check("date view shown at startup",
                       self.find("dateView").property("visible") is True)
            self.check("date filter starts on today",
                       self.day_filter.property("date") == self.today.isoformat(),
                       self.day_filter.property("date"))
            titles = self.list_titles(self.find("dayList"))
            self.check("seeded tasks listed", "Task with notes" in titles and "Plain task" in titles,
                       titles)
            self.check("records from earlier days are not carried into today",
                       "Old record" not in titles and "Record today" in titles, titles)
            self.check("day title and lunar text removed from header",
                       self.find("dayTitle") is None and self.find("dayLunar") is None)
            self.check("day progress shown", self.find("dayProgress").property("visible") is True)
            self.check("calendar visible at startup",
                       self.find("dayCalendar").property("visible") is True)
            self.check("no motto in header", self.find("motto") is None)
            self.screenshot("01-date-view")
        self.run_step("startup basics", basic)

        def date_navigation():
            label = self.find("selectedDateLabel")
            previous = self.find_visual("previousDayButton")
            today_button = self.find_visual("todayDayButton")
            following = self.find_visual("nextDayButton")
            cal = self.find("dayCalendar")
            today_text = self.today.strftime("%Y/%m/%d")
            yesterday_text = self.yesterday.strftime("%Y/%m/%d")
            self.check("selected date label starts on today in yyyy/MM/dd",
                       label.property("text") == today_text,
                       label.property("text"))
            self.check("day navigation buttons are present and localized",
                       previous is not None and today_button is not None and following is not None
                       and self.expect_localized("Previous day", previous.property("text"))
                       and self.expect_localized("Today", today_button.property("text"))
                       and self.expect_localized("Next day", following.property("text")))
            self.check("today button is disabled while today is selected",
                       today_button.property("enabled") is False
                       and previous.property("enabled") is True
                       and following.property("enabled") is True)
            self.click(previous)
            self.wait(300)
            self.check("previous day button shows yesterday",
                       label.property("text") == yesterday_text
                       and self.day_filter.property("date") == self.yesterday.isoformat()
                       and today_button.property("enabled") is True,
                       (label.property("text"), self.day_filter.property("date")))
            self.click(following)
            self.wait(300)
            self.check("next day button returns to today and disables today button",
                       label.property("text") == today_text
                       and self.day_filter.property("date") == self.today.isoformat()
                       and today_button.property("enabled") is False)

            cal.setProperty("selectedDate", QDate(2026, 12, 31))
            self.wait(250)
            self.click(following)
            self.wait(300)
            self.check("next day crosses the year with zero padded label",
                       label.property("text") == "2027/01/01"
                       and self.day_filter.property("date") == "2027-01-01"
                       and today_button.property("enabled") is True,
                       (label.property("text"), self.day_filter.property("date")))
            self.click(previous)
            self.wait(250)
            self.check("previous day crosses back to New Year's Eve",
                       label.property("text") == "2026/12/31"
                       and self.day_filter.property("date") == "2026-12-31")

            toggle = self.find("calendarToggle")
            self.click(toggle)
            self.wait(300)
            self.check("calendar hidden before hidden-calendar navigation",
                       cal.property("visible") is False)
            self.click(previous)
            self.wait(250)
            self.check("hidden calendar still switches days",
                       label.property("text") == "2026/12/30"
                       and self.day_filter.property("date") == "2026-12-30")
            self.click(following)
            self.wait(250)
            self.check("hidden calendar follows the next day",
                       label.property("text") == "2026/12/31"
                       and self.day_filter.property("date") == "2026-12-31")
            self.click(today_button)
            self.wait(300)
            self.check("today button returns to today while the calendar is hidden",
                       label.property("text") == today_text
                       and self.day_filter.property("date") == self.today.isoformat()
                       and today_button.property("enabled") is False)
            self.click(toggle)
            self.wait(300)
            self.check("calendar shown again after date navigation checks",
                       cal.property("visible") is True)
        self.run_step("selected date and day navigation", date_navigation)

        def calendar():
            cal = self.find("dayCalendar")
            month = cal.property("viewMonth")
            self.qml(cal, "slideMonth", 1)
            self.wait(250)
            self.check("calendar month changes", cal.property("viewMonth") != month)
            self.qml(cal, "slideMonth", -1)
            self.wait(200)
            self.qml(cal, "goToday")
            self.wait(250)
            toggle = self.find("calendarToggle")
            self.check("calendar button localized",
                       self.expect_localized("Hide calendar", toggle.property("text")),
                       toggle.property("text"))
            self.click(toggle)
            self.wait(350)
            self.check("calendar hidden by button",
                       self.find("dayCalendar").property("visible") is False)
            self.check("calendar hidden text localized",
                       self.expect_localized("Show calendar", toggle.property("text")),
                       toggle.property("text"))
            self.check("calendar hidden remembered",
                       self.fresh_view_state(calendar=False).calendarShown is False)
            self.click(toggle)
            self.wait(350)
            self.check("calendar shown again",
                       self.find("dayCalendar").property("visible") is True)
            self.click(toggle)
            self.wait(300)
            self.check("calendar hidden again for list checks",
                       self.find("dayCalendar").property("visible") is False)
        self.run_step("calendar", calendar)

        def completed_toggle():
            toggle = self.find("hideCompletedToggle")
            self.check("completed toggle localized",
                       self.expect_localized("Hide completed", toggle.property("text")),
                       toggle.property("text"))
            self.click(toggle)
            self.wait(250)
            self.check("completed hidden flag set",
                       self.view_state.showCompleted is False
                       and self.day_filter.showCompleted is False)
            titles = self.list_titles(self.find("dayList"))
            self.check("completed todo hidden immediately", "Done today" not in titles, titles)
            self.check("show completed button localized",
                       self.expect_localized("Show completed", toggle.property("text")),
                       toggle.property("text"))
            self.click(toggle)
            self.wait(250)
            self.check("completed todo shown again",
                       "Done today" in self.list_titles(self.find("dayList")))
        self.run_step("completed toggle", completed_toggle)

    def phase_expand_and_trash(self):
        def expansion():
            view = self.find("dayList")
            notes_row = self.delegate(view, "Task with notes")
            plain_row = self.delegate(view, "Plain task")
            self.check("notes and plain rows found",
                       notes_row is not None and plain_row is not None)
            if notes_row is None or plain_row is None:
                return
            self.check("row with notes expanded by default",
                       notes_row.property("expanded") is True
                       and notes_row.findChild(QObject, "notesText").property("visible") is True)
            self.check("row without notes collapsed by default",
                       plain_row.property("expanded") is False
                       and plain_row.findChild(QObject, "notesIndicator").property("visible") is False)
            title_row = notes_row.findChild(QObject, "titleRow")
            self.mouse_click(title_row)
            self.wait(250)
            self.check("clicking title line collapses row",
                       notes_row.property("expanded") is False
                       and notes_row.findChild(QObject, "notesText").property("visible") is False)
            self.check("collapsed row with notes shows notes indicator",
                       notes_row.findChild(QObject, "notesIndicator").property("visible") is True)
            self.check("expansion state saved in database",
                       self.repo.get(notes_row.property("todoId")).expanded is False)
            self.mouse_click(title_row)
            self.wait(250)
            self.check("clicking title line expands row again",
                       notes_row.property("expanded") is True)
            notes_text = notes_row.findChild(QObject, "notesText")
            self.mouse_click(notes_text)
            self.wait(250)
            self.check("clicking notes text does not collapse row",
                       notes_row.property("expanded") is True)
            plain_title = plain_row.findChild(QObject, "titleRow")
            self.mouse_click(plain_title)
            self.wait(250)
            self.check("clicking plain row expands it",
                       plain_row.property("expanded") is True)
            self.mouse_click(plain_title)
            self.wait(250)
            self.check("clicking plain row collapses it",
                       plain_row.property("expanded") is False)
        self.run_step("expand and collapse", expansion)

    def phase_tomorrow_reorder_and_shortcuts(self):
        def tomorrow_icons_and_history():
            self.select_day(self.tomorrow)
            view = self.find("dayList")
            titles = self.list_titles(view)
            self.check("tomorrow tasks listed",
                       {"T1", "T2", "T3", "Reminder task"} <= set(titles), titles)
            reminder = self.delegate(view, "Reminder task")
            plain = self.delegate(view, "T1")
            self.check("tomorrow delegates found",
                       reminder is not None and plain is not None)
            if reminder is None or plain is None:
                return
            alarm = reminder.findChild(QObject, "alarmIcon")
            repeat = reminder.findChild(QObject, "repeatIcon")
            location = reminder.findChild(QObject, "locationIcon")
            self.check("alarm/repeat/location icons visible when set",
                       alarm.property("visible") is True and repeat.property("visible") is True
                       and location.property("visible") is True)
            self.check("status icons are blue",
                       QColor(alarm.property("iconColor")).name() == "#007aff"
                       and QColor(repeat.property("iconColor")).name() == "#007aff"
                       and QColor(location.property("iconColor")).name() == "#007aff")
            if plain.property("expanded") is not True:
                self.mouse_click(plain.findChild(QObject, "titleRow"))
                self.wait(200)
            self.check("row without alarm/repeat shows no icons",
                       plain.findChild(QObject, "alarmIcon").property("visible") is False
                       and plain.findChild(QObject, "repeatIcon").property("visible") is False)
            history = plain.findChild(QObject, "historyLabel")
            lines = history.property("text").split("\n")
            self.check("new row history has only the created line",
                       len(lines) == 1 and bool(lines[0]), lines)
            self.check("old time columns and tags removed",
                       self.find("startTimeLabel") is None
                       and self.find("endTimeLabel") is None
                       and reminder.findChild(QObject, "timeTag") is None
                       and reminder.findChild(QObject, "delayTag") is None)
            self.screenshot("05-tomorrow")
        self.run_step("tomorrow icons and history", tomorrow_icons_and_history)

        def drag_reorder():
            view = self.find("dayList")
            before = self.list_titles(view)
            t1 = self.delegate(view, "T1")
            t3 = self.delegate(view, "T3")
            self.check("rows for drag found", t1 is not None and t3 is not None)
            if t1 is None or t3 is None:
                return
            start = self.center(t1.findChild(QObject, "titleRow"))
            target = self.center(t3.findChild(QObject, "titleRow"))
            QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, start.toPoint())
            self.wait(700)
            y = start.y()
            step = (target.y() - start.y()) / 8
            for i in range(1, 9):
                y = start.y() + step * i
                QTest.mouseMove(self.window, QPoint(int(start.x()), int(y)), 30)
                self.wait(40)
            QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier,
                               QPoint(int(start.x()), int(y)))
            self.wait(600)
            after = self.list_titles(view)
            self.check("long press drag reorders date view",
                       after != before and after.index("T1") > before.index("T1"),
                       (before, after))
            self.check("dragged order saved in database",
                       [t.title for t in self.repo.list()
                        if t.due_date == self.tomorrow.isoformat()][0] == after[0])
        self.run_step("drag reorder", drag_reorder)

        def detail_alarm_edit():
            view = self.find("dayList")
            before = self.list_titles(view)
            t1 = next(t for t in self.model.todos() if t.title == "T1")
            self.open_detail(t1.id)
            page = self.detail()
            self.check("details page opens existing task", page is not None)
            if page is None:
                return
            self.check("detailed task has no start/end time fields",
                       self.find("timeRow") is None
                       and page.property("startHour") is None
                       and page.property("endHour") is None)
            page.setProperty("hasTime", True)
            page.setProperty("hour", 7)
            page.setProperty("minute", 0)
            self.wait(100)
            self.click(self.find("saveButton"))
            self.wait(400)
            todo = self.repo.get(t1.id)
            self.check("alarm time saved from details page",
                       todo.due_time == "07:00" and todo.due_date == self.tomorrow.isoformat(),
                       (todo.due_time, todo.due_date))
            self.check("alarm time change does not reorder date view",
                       self.list_titles(view) == before,
                       (before, self.list_titles(view)))
        self.run_step("detail alarm edit", detail_alarm_edit)

        def shortcuts_and_hover():
            self.window.requestActivate()
            content = self.window.property("contentItem")
            if content is not None:
                content.forceActiveFocus()
            self.wait(150)
            page = self.page()
            self.check("legacy address/diary list views removed",
                       page.property("subList") is None
                       and self.find("addressList") is None
                       and self.find("diaryList") is None)
            # The drag test leaves the pointer over a row: move it off the rows first, so Ctrl+D
            # has no hovered target here (it is tested with a hovered row below).
            QTest.mouseMove(self.window, QPoint(5, 5))
            self.wait(300)
            self.check("moving the mouse off rows clears the hovered row",
                       page.property("hoveredRow") is None)
            QTest.keyClick(self.window, Qt.Key_A, Qt.ControlModifier)
            self.wait(150)
            QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
            self.wait(200)
            self.check("Ctrl+A and Ctrl+D without hover do nothing",
                       self.find("dateView").property("visible") is True
                       and self.stack().property("depth") == 1
                       and self.find("deleteDialog").property("visible") is False)
            cal = self.find("dayCalendar")
            was_cal = cal.property("visible")
            QTest.keyClick(self.window, Qt.Key_Q, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+Q toggles calendar",
                       cal.property("visible") is not was_cal,
                       (was_cal, cal.property("visible")))
            QTest.keyClick(self.window, Qt.Key_Q, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+Q toggles calendar back",
                       cal.property("visible") is was_cal)
            was_completed = self.day_filter.property("showCompleted")
            QTest.keyClick(self.window, Qt.Key_W, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+W hides completed todos",
                       self.day_filter.property("showCompleted") is not was_completed,
                       (was_completed, self.day_filter.property("showCompleted")))
            QTest.keyClick(self.window, Qt.Key_W, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+W shows completed todos again",
                       self.day_filter.property("showCompleted") is was_completed)

            # Ctrl+T and Ctrl+M are no longer trash shortcuts.
            QTest.keyClick(self.window, Qt.Key_T, Qt.ControlModifier)
            self.wait(250)
            self.check("Ctrl+T no longer opens trash",
                       self.stack().property("depth") == 1
                       and self.find("trashPage") is None)
            self.qml(self.window, "showView", "trash")
            self.wait(350)
            self.check("trash can still be opened by showView",
                       self.stack().property("depth") == 2 and self.find("trashPage") is not None)
            QTest.keyClick(self.window, Qt.Key_M, Qt.ControlModifier)
            self.wait(250)
            self.check("Ctrl+M no longer leaves the trash",
                       self.stack().property("depth") == 2 and self.find("trashPage") is not None)
            # Date-view shortcuts do nothing while another page is open.
            search_dialog = self.find("searchDialog")
            delete_dialog = self.find("deleteDialog")
            QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier)
            QTest.keyClick(self.window, Qt.Key_N, Qt.ControlModifier)
            QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
            QTest.keyClick(self.window, Qt.Key_E, Qt.ControlModifier)
            self.wait(250)
            self.check("date-view shortcuts do nothing in the trash",
                       search_dialog.property("visible") is False
                       and delete_dialog.property("visible") is False
                       and self.stack().property("depth") == 2
                       and self.detail() is None)
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
            self.check("Esc closes trash", self.stack().property("depth") == 1)

            # Ctrl+F opens the empty search dialog; Esc closes it.
            QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+F opens search",
                       search_dialog.property("visible") is True
                       and self.find("searchField").property("text") == "")
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(250)
            self.check("Esc closes search opened with Ctrl+F",
                       search_dialog.property("visible") is False)

            # Ctrl+N opens the new-todo page for the selected day, same as the "+" button.
            before_count = len(self.model.todos())
            QTest.keyClick(self.window, Qt.Key_N, Qt.ControlModifier)
            self.wait(450)
            detail = self.detail()
            self.check("Ctrl+N opens a new todo for the selected day",
                       detail is not None
                       and detail.property("todoId") == -1
                       and detail.property("defaultDate") == self.tomorrow.isoformat()
                       and detail.property("readOnly") is False,
                       None if detail is None else (detail.property("todoId"),
                                                    detail.property("defaultDate")))
            if detail is not None:
                # Shortcuts stay off while the details page is open.
                QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier)
                QTest.keyClick(self.window, Qt.Key_N, Qt.ControlModifier)
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                cal_was = cal.property("visible")
                completed_was = self.day_filter.property("showCompleted")
                QTest.keyClick(self.window, Qt.Key_Q, Qt.ControlModifier)
                QTest.keyClick(self.window, Qt.Key_W, Qt.ControlModifier)
                self.wait(250)
                self.check("shortcuts do nothing while the details page is open",
                           search_dialog.property("visible") is False
                           and delete_dialog.property("visible") is False
                           and self.stack().property("depth") == 2
                           and cal.property("visible") is cal_was
                           and self.day_filter.property("showCompleted") is completed_was)
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait(350)
            self.check("Esc closes the new todo page without adding anything",
                       self.detail() is None and len(self.model.todos()) == before_count)

            view = self.find("dayList")
            row = self.delegate(view, "T2")
            self.check("row for Ctrl+E found", row is not None)
            if row is not None:
                point = self.center(row.findChild(QObject, "titleRow"))
                QTest.mouseMove(self.window, point.toPoint())
                self.wait(350)
                self.check("hover sets hovered row", page.property("hoveredRow") is not None)
                self.window.requestActivate()
                QTest.keyClick(self.window, Qt.Key_E, Qt.ControlModifier)
                self.wait(500)
                detail = self.detail()
                self.check("Ctrl+E opens hovered row in details",
                           detail is not None
                           and self.find("titleField").property("text") == "T2")
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait(300)
                self.check("Esc closes details page", self.detail() is None)

            # Ctrl+D deletes the hovered row after confirmation: cancel keeps it, confirm trashes
            # it (and it stays deleted from the date list).
            if row is not None:
                t2_id = row.property("todoId")
                point = self.center(row.findChild(QObject, "titleRow"))
                QTest.mouseMove(self.window, point.toPoint())
                self.wait(350)
                self.window.requestActivate()
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(300)
                self.check("Ctrl+D on hovered row opens delete confirmation",
                           delete_dialog.property("visible") is True
                           and delete_dialog.property("todoId") == t2_id)
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait(300)
                self.check("cancelling Ctrl+D keeps the row",
                           delete_dialog.property("visible") is False
                           and any(t.id == t2_id for t in self.model.todos()))
                QTest.mouseMove(self.window, point.toPoint())
                self.wait(350)
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(300)
                if delete_dialog.property("visible") is True:
                    self.click(self.find("confirmDeleteButton"))
                    self.wait(400)
                self.check("confirming Ctrl+D moves the hovered row to the trash",
                           any(t.id == t2_id for t in self.repo.list_deleted())
                           and not any(t.id == t2_id for t in self.model.todos()))
                # Put T2 back so the later checks still find the seeded rows.
                self.model.restore(t2_id, False)
                self.wait(350)
                self.check("Ctrl+D target restored for later checks",
                           any(t.id == t2_id for t in self.model.todos()))
        self.run_step("shortcuts and hover", shortcuts_and_hover)

        def back_to_today():
            self.select_day(self.today)
        self.run_step("back to today", back_to_today)

    def phase_image_viewer(self):
        def viewer():
            image_path = self.tmp / "picture.png"
            image = QImage(8, 8, QImage.Format_RGB32)
            image.fill(QColor("#FF0000"))
            image.save(str(image_path))
            viewer = self.find("imageViewer")
            self.qml(viewer, "show", QUrl.fromLocalFile(str(image_path)))
            self.wait(400)
            self.check("image viewer opens", viewer.property("visible") is True)
            rect = self.window.contentItem()
            point = QPointF(rect.width() / 2, rect.height() / 2).toPoint()
            QTest.mouseClick(self.window, Qt.RightButton, Qt.NoModifier, point)
            self.wait(350)
            menu = self.find("imageMenu")
            self.check("right click shows image copy menu", menu.property("visible") is True)
            item = self.find("copyImageItem")
            self.check("image copy menu text localized",
                       self.expect_localized("Copy", item.property("text")),
                       item.property("text"))
            self.emit(item, "triggered")
            self.wait(250)
            self.qml(viewer, "close")
            self.wait(250)
        self.run_step("image viewer", viewer)

    def phase_detail_and_links(self):
        def add_and_edit():
            self.click(self.find("addButton"))
            self.wait(450)
            page = self.detail()
            self.check("add button opens details page", page is not None)
            if page is None:
                return
            self.check("new task type card and achievable",
                       self.find("typeRowCard").property("visible") is True
                       and page.property("achievable") is True
                       and self.find("achievableRow") is not None)
            self.check("new task hides its date picker",
                       self.find("dateTimeCard").property("visible") is False)
            self.check("notes toolbar has no pattern button",
                       self.find("notesPatternButton") is None)
            pattern_button = self.find("titlePatternButton")
            self.check("title toolbar retains pattern button localized",
                       pattern_button is not None
                       and self.expect_localized("Patterns", pattern_button.property("tip")),
                       None if pattern_button is None else pattern_button.property("tip"))
            page.setProperty("titleText", "")
            self.wait(100)
            self.check("empty title cannot save",
                       page.property("canSave") is False
                       and self.find("saveButton").property("enabled") is False)
            page.setProperty("titleText", "Edited task")
            self.wait(100)
            self.click(self.find("saveButton"))
            self.wait(450)
            self.check("details page closed after save", self.detail() is None)
            saved = next(t for t in self.model.todos() if t.title == "Edited task")
            self.ids["edited"] = saved.id
            todo = self.repo.get(saved.id)
            self.check("saved task has today's date and empty notes",
                       todo.due_date == self.today.isoformat() and todo.notes == "")
            self.check("creation does not record modified time", todo.modified_at is None)
        self.run_step("add and edit task", add_and_edit)

        def notes_auto_link_and_dialog():
            self.open_detail(self.ids["edited"])
            page = self.detail()
            self.check("details page for notes", page is not None)
            if page is None:
                return
            self.check("existing task detail shows date picker",
                       self.find("dateTimeCard").property("visible") is True)
            notes = self.find("notesArea")
            notes.setProperty("text", "see example.com now")
            self.wait(250)
            self.check("notes raw address kept as text",
                       page.property("notesText") == "see example.com now",
                       page.property("notesText"))
            quick_document = notes.property("textDocument")
            document = (quick_document.textDocument()
                        if hasattr(quick_document, "textDocument") else quick_document)
            cursor = QTextCursor(document)
            cursor.setPosition(5)
            fmt_at = cursor.charFormat()
            self.check("editor auto-colors raw address blue",
                       fmt_at.property(AUTO_LINK_PROPERTY) == "example.com"
                       and fmt_at.foreground().color().name().lower() == "#007aff",
                       (fmt_at.property(AUTO_LINK_PROPERTY),
                        fmt_at.foreground().color().name()))
            self.check("auto-colored address not stored as a link",
                       "example.com" not in page.property("notesFormat"),
                       page.property("notesFormat"))
            point = self.text_point(notes, 5)
            doc_point = point - notes.mapToItem(self.window.property("contentItem"), QPointF(0, 0))
            link_at = self.notes_editor.linkAt(
                notes.property("textDocument"),
                doc_point.x() - (notes.property("leftPadding") or 0),
                doc_point.y() - (notes.property("topPadding") or 0))
            self.check("auto address detected as link at its position",
                       link_at == "example.com", link_at)
            self.check("browser address Go URL adds https",
                       self.notes_editor.gotoUrl("example.com") == "https://example.com")

            notes.setProperty("text", "go ")
            self.wait(150)
            notes.setProperty("cursorPosition", 3)
            self.select_text(notes, 0, 3)
            self.wait(100)
            self.click(self.find("notesLinkButton"))
            self.wait(300)
            link_dialog = self.find("linkDialog")
            self.check("link dialog has URL field and buttons",
                       self.find("linkUrlField", link_dialog) is not None
                       and self.find("linkOkButton", link_dialog) is not None
                       and self.find("linkCancelButton", link_dialog) is not None)
            self.find("linkUrlField", link_dialog).setProperty("text", "example.com")
            self.wait(100)
            self.click(self.find("linkOkButton", link_dialog))
            self.wait(300)
            notes_text = page.property("notesText")
            self.check("link inserts icon replacing selection",
                       LINK_ICON in notes_text and "go " not in notes_text, notes_text)
            self.check("link format saved in editor",
                       "example.com" in page.property("notesFormat"),
                       page.property("notesFormat"))
            icon_pos = notes_text.index(LINK_ICON)
            self.select_text(notes, icon_pos, icon_pos + 1)
            self.wait(150)
            self.click(self.find("notesLinkButton"))
            self.wait(250)
            self.check("selecting link icon opens edit link dialog",
                       link_dialog.property("editing") is True)
            self.check("edit link dialog title localized",
                       self.expect_localized("Edit link", link_dialog.property("title")),
                       link_dialog.property("title"))
            edit_field = self.find("linkUrlField", link_dialog)
            self.check("edit link dialog shows address",
                       edit_field.property("text") == "example.com",
                       edit_field.property("text"))
            copy_button = self.find("linkEditCopyButton", link_dialog)
            save_button = self.find("linkOkButton", link_dialog)
            cancel_button = self.find("linkCancelButton", link_dialog)
            self.check("edit link dialog has Copy, Save and Cancel localized",
                       copy_button.property("visible") is True
                       and save_button.property("visible") is True
                       and cancel_button.property("visible") is True
                       and self.expect_localized("Copy", copy_button.property("text"))
                       and self.expect_localized("Save", save_button.property("text"))
                       and self.expect_localized("Cancel", cancel_button.property("text")),
                       (copy_button.property("text"), save_button.property("text"),
                        cancel_button.property("text")))
            self.click(copy_button)
            self.wait(200)
            self.check("Copy keeps the link unchanged",
                       "example.com" in page.property("notesFormat"))
            self.select_text(notes, icon_pos, icon_pos + 1)
            self.wait(100)
            self.click(self.find("notesLinkButton"))
            self.wait(200)
            self.find("linkUrlField", link_dialog).setProperty("text", "cancel.example")
            self.click(self.find("linkCancelButton", link_dialog))
            self.wait(200)
            self.check("Cancel keeps the link unchanged",
                       "example.com" in page.property("notesFormat")
                       and "cancel.example" not in page.property("notesFormat"),
                       page.property("notesFormat"))
            self.select_text(notes, icon_pos, icon_pos + 1)
            self.wait(100)
            self.click(self.find("notesLinkButton"))
            self.wait(200)
            self.find("linkUrlField", link_dialog).setProperty("text", "example.org")
            self.click(self.find("linkOkButton", link_dialog))
            self.wait(250)
            self.check("Save edits the link address",
                       "example.org" in page.property("notesFormat")
                       and LINK_ICON in page.property("notesText"),
                       page.property("notesFormat"))
            self.click(self.find("saveButton"))
            self.wait(400)
            todo = self.repo.get(self.ids["edited"])
            self.check("saved notes keep link icon and edited format",
                       LINK_ICON in todo.notes and "example.org" in todo.notes_format,
                       (todo.notes, todo.notes_format))
        self.run_step("notes auto link and link dialog", notes_auto_link_and_dialog)

        def list_links_and_read_only_dialog():
            delegate = self.delegate(self.find("dayList"), "Edited task")
            self.check("list row for edited task exists", delegate is not None)
            if delegate is not None:
                rich = delegate.property("notesRich")
                self.check("list notes render link icon blue without underline",
                           "example.org" in rich and LINK_ICON in rich
                           and "#007AFF" in rich and "text-decoration:none" in rich
                           and "<a href" in rich, rich)
                notes_text = delegate.findChild(QObject, "notesText")
                if notes_text is not None:
                    self.emit(notes_text, "linkActivated", "example.org")
                    self.wait(350)
                dialog = self.link_dialog_for("example.org")
                self.check("list link click opens link dialog", dialog is not None)
                if dialog is not None:
                    copy_button = self.find("linkCopyButton", dialog)
                    goto_button = self.find("linkGotoButton", dialog)
                    cancel_button = self.find("linkCloseButton", dialog)
                    self.check("link dialog has Copy, Go and Cancel localized",
                               dialog.property("showGoto") is True
                               and self.expect_localized("Copy", copy_button.property("text"))
                               and self.expect_localized("Go", goto_button.property("text"))
                               and self.expect_localized("Cancel", cancel_button.property("text")),
                               (copy_button.property("text"), goto_button.property("text"),
                                cancel_button.property("text")))
                    self.check("link dialog shows the link content",
                               self.find("linkCopyText", dialog).property("text") == "example.org",
                               self.find("linkCopyText", dialog).property("text"))
                    self.click(copy_button)
                    self.wait(200)
                    self.url_handler.urls.clear()
                    self.click(goto_button)
                    self.wait(300)
                    self.check("link Go opens browser",
                               "https://example.org" in self.url_handler.urls,
                               self.url_handler.urls)

            address_delegate = self.delegate(self.find("dayList"), "Address note")
            self.check("row with raw address exists", address_delegate is not None)
            if address_delegate is not None:
                address_rich = address_delegate.property("notesRich")
                self.check("list raw address rendered as blue link",
                           'href="https://example.com"' in address_rich
                           and "example.com" in address_rich
                           and "#007AFF" in address_rich
                           and "text-decoration:none" in address_rich, address_rich)
                address_text = address_delegate.findChild(QObject, "notesText")
                if address_text is not None:
                    self.emit(address_text, "linkActivated", "https://example.com")
                    self.wait(350)
                address_dialog = self.link_dialog_for("https://example.com")
                self.check("raw address click opens link dialog",
                           address_dialog is not None)
                if address_dialog is not None:
                    self.check("raw address link dialog shows the address",
                               self.find("linkCopyText", address_dialog).property("text")
                               == "https://example.com")

            self.open_detail(self.ids["old_done"])
            page = self.detail()
            self.check("locked row details open read-only",
                       page is not None and page.property("readOnly") is True)
            if page is None:
                return
            notes = self.find("notesArea")
            self.check("locked details notes are read-only",
                       notes.property("readOnly") is True)
            dialogs = self.link_dialogs()
            self.check("read-only link dialog offers Go",
                       any(d.property("showGoto") is True for d in dialogs))
            read_only_dialog = next(
                (d for d in page.findChildren(QObject)
                 if "LinkCopyDialog" in d.metaObject().className()), None)
            self.check("read-only detail owns a LinkCopyDialog",
                       read_only_dialog is not None)
            if read_only_dialog is not None:
                self.qml(read_only_dialog, "openWith", "https://example.com")
                self.wait(250)
                self.check("read-only link dialog shows Copy, Go and Cancel localized",
                           self.expect_localized(
                               "Copy", self.find("linkCopyButton", read_only_dialog)
                               .property("text"))
                           and self.expect_localized(
                               "Go", self.find("linkGotoButton", read_only_dialog)
                               .property("text"))
                           and self.expect_localized(
                               "Cancel", self.find("linkCloseButton", read_only_dialog)
                               .property("text")))
                self.check("read-only link dialog shows content",
                           self.find("linkCopyText", read_only_dialog).property("text")
                           == "https://example.com")
                self.url_handler.urls.clear()
                self.click(self.find("linkGotoButton", read_only_dialog))
                self.wait(300)
                self.check("read-only link Go opens browser",
                           "https://example.com" in self.url_handler.urls,
                           self.url_handler.urls)
            self.qml(page, "cancel")
            self.wait(300)
            self.check("locked details closed", self.detail() is None)
        self.run_step("list links and read-only dialog", list_links_and_read_only_dialog)

    def phase_records_repeat_and_locked(self):
        def records():
            view = self.find("dayList")
            row = self.delegate(view, "Record today")
            self.check("record row found", row is not None)
            if row is not None:
                done = row.findChild(QObject, "doneButton")
                record_icon = row.findChild(QObject, "recordIcon")
                self.check("record shows notebook icon and cannot be completed",
                           row.property("plain") is True
                           and record_icon.property("visible") is True
                           and done.property("enabled") is False,
                           (row.property("plain"), record_icon.property("visible"),
                            done.property("enabled")))
            self.open_detail(self.ids["record_today"])
            page = self.detail()
            self.check("record details open as not achievable",
                       page is not None and page.property("achievable") is False
                       and page.property("plain") is True)
            if page is not None:
                self.check("record detail hides alarm and repeat rows",
                           self.find("typeRowCard").property("visible") is True
                           and self.find("achievableRow") is not None
                           and self.find("alarmRow").property("visible") is False
                           and self.find("repeatRow").property("visible") is False)
                self.click(self.find("cancelButton"))
                self.wait(300)
                self.check("record details closed", self.detail() is None)
            self.select_day(self.tomorrow)
            titles = self.list_titles(self.find("dayList"))
            self.check("records do not show on later days",
                       "Record today" not in titles and "Old record" not in titles, titles)
            self.select_day(self.today)
        self.run_step("records", records)

        def repeat_and_locked():
            self.select_day(self.yesterday)
            view = self.find("dayList")
            titles = self.list_titles(view)
            self.check("yesterday shows uncompleted repeat and locked row",
                       "Daily task" in titles and "Old done" in titles, titles)
            daily = self.delegate(view, "Daily task")
            self.check("repeat row is not carried and can be completed",
                       daily is not None
                       and daily.property("carried") is False
                       and daily.property("locked") is False
                       and daily.findChild(QObject, "doneButton").property("enabled") is True)
            daily_id = daily.property("todoId") if daily is not None else -1
            old = self.delegate(view, "Old done")
            self.check("old completed row locked and done",
                       old is not None and old.property("locked") is True
                       and old.property("done") is True
                       and old.findChild(QObject, "doneButton").property("enabled") is False)
            if old is not None:
                history = old.findChild(QObject, "historyLabel")
                lines = history.property("text").split("\n")
                self.check("completed row history has created, modified and completed lines",
                           len(lines) == 3 and all(lines), lines)
                before = len(self.model.todos())
                self.emit(old, "copyRequested")
                self.wait(300)
                self.click(self.find("saveCopyButton"))
                self.wait(400)
                self.check("locked todo copied to today",
                           len(self.model.todos()) == before + 1)
                copy = next((t for t in self.model.todos() if t.title == "Old done"
                             and t.due_date == self.today.isoformat()), None)
                self.check("copy is due today and not completed",
                           copy is not None and not copy.done)
            self.select_day(self.today)
            view = self.find("dayList")
            rows = [row for row in self.delegates(view) if row.property("title") == "Daily task"]
            self.check("uncompleted repeat shows on today as one row", len(rows) == 1)
            if not rows:
                return
            row = rows[0]
            self.check("repeat today is the same todo without copy",
                       row.property("todoId") == daily_id
                       and len([t for t in self.repo.list() if t.title == "Daily task"]) == 1)
            self.check("repeat today unlocked and not carried",
                       row.property("locked") is False and row.property("carried") is False
                       and row.findChild(QObject, "doneButton").property("enabled") is True)
            history = row.findChild(QObject, "historyLabel")
            lines = history.property("text").split("\n")
            self.check("unmodified delayed row history has created and delayed lines",
                       len(lines) == 2
                       and self.expect_localized("Delayed 1 times", lines[1]), lines)
        self.run_step("repeat and locked row", repeat_and_locked)

        def hidden_completed_delay():
            self.click(self.find("hideCompletedToggle"))
            self.wait(200)
            view = self.find("dayList")
            row = self.delegate(view, "Edited task")
            self.check("row for hidden completed delay found", row is not None)
            if row is None:
                self.click(self.find("hideCompletedToggle"))
                return
            todo_id = row.property("todoId")
            self.click(row.findChild(QObject, "doneButton"))
            self.wait(200)
            self.check("completing while hidden keeps row briefly",
                       row.property("pendingDone") is True
                       and "Edited task" in self.list_titles(view))
            hide_timer = next(
                (child for child in row.findChildren(QObject)
                 if "Timer" in child.metaObject().className()
                 and child.property("interval") == 700), None)
            if hide_timer is not None:
                self.emit(hide_timer, "triggered")
            else:
                self.emit(row, "doneToggled", True)
            self.wait(400)
            self.check("completed row disappears",
                       "Edited task" not in self.list_titles(view))
            self.check("delayed completion saved as done",
                       self.repo.get(todo_id).done is True)
            self.click(self.find("hideCompletedToggle"))
            self.wait(250)
        self.run_step("hidden completed delay", hidden_completed_delay)

    def phase_trash(self):
        def delete_and_restore():
            view = self.find("dayList")
            row = self.delegate(view, "Plain task")
            self.check("plain row found for deletion", row is not None)
            if row is None:
                return
            self.emit(row, "deleteRequested")
            self.wait(300)
            dialog = self.find("deleteDialog")
            self.check("delete action opens confirmation",
                       dialog.property("visible") is True)
            self.click(self.find("confirmDeleteButton"))
            self.wait(400)
            titles = self.list_titles(self.find("dayList"))
            self.check("deleted task removed from date view", "Plain task" not in titles, titles)
            self.check("deleted task is in trash", len(self.repo.list_deleted()) == 1)
            self.qml(self.window, "showView", "trash")
            self.wait(400)
            self.check("trash page opens",
                       self.find("trashPage") is not None and self.stack().property("depth") == 2)
            self.check("trash lists the deleted task",
                       self.find("trashList").property("count") == 1)
            deleted_id = self.repo.list_deleted()[0].id
            self.model.restore(deleted_id, False)
            self.wait(300)
            self.check("task restored from trash",
                       self.repo.list_deleted() == []
                       and any(t.title == "Plain task" for t in self.model.todos()))
            self.model.remove(self.ids["address_note"])
            self.wait(300)
            self.check("second deleted task is in trash", len(self.repo.list_deleted()) == 1)
            empty_button = self.find("emptyTrashButton")
            self.check("empty trash button enabled",
                       empty_button is not None and empty_button.property("enabled") is True)
            if empty_button is None:
                return
            self.click(empty_button)
            self.wait(250)
            self.click(self.find("confirmEmptyTrashButton"))
            self.wait(350)
            self.check("trash emptied permanently",
                       self.repo.list_deleted() == [] and self.trash.rowCount() == 0)
            self.click(self.find("trashCloseButton"))
            self.wait(300)
            self.check("trash close returns to list", self.stack().property("depth") == 1)
        self.run_step("delete and trash", delete_and_restore)

    def phase_conflict(self):
        todo = self.repo.get(self.ids["notes"])
        uuid = todo.uuid
        today = self.today.isoformat()
        tomorrow = self.tomorrow.isoformat()
        local_row = {
            "uuid": uuid, "id": todo.id, "title": "Task with notes", "notes": "local note",
            "due_date": today, "due_time": "09:00", "done": False,
        }
        server_row = {
            "uuid": uuid, "id": todo.id, "title": "Server task", "notes": "server note",
            "due_date": tomorrow, "due_time": "10:30", "done": True,
        }
        conflicts = [{"uuid": uuid, "local": local_row, "server": server_row}]

        def set_conflicts(values):
            self.sync._conflicts = list(values)
            self.sync.conflictsChanged.emit()
            self.wait(120)
            if values:
                self.sync.conflictsDetected.emit(len(values))
            self.wait(300)

        def conflict_dialog():
            self.model.set_conflict_uuids([uuid])
            self.wait(200)
            view = self.find("dayList")
            row = self.delegate(view, "Task with notes")
            button = row.findChild(QObject, "conflictButton") if row is not None else None
            self.check("conflicted row shows red exclamation icon",
                       button is not None and button.property("visible") is True)
            self.sync.prepare_calls.clear()
            self.sync.resolve_calls.clear()
            set_conflicts(conflicts)
            dialog = self.find("syncConflictDialog")
            self.check("sync conflicts open the conflict dialog directly",
                       dialog.property("visible") is True
                       and self.find("syncNoticeDialog") is None)
            self.check("conflict dialog title localized",
                       self.expect_localized("Sync conflict", dialog.property("title")),
                       dialog.property("title"))
            self.check("conflict dialog prepared target",
                       uuid in self.sync.prepare_calls, self.sync.prepare_calls)
            self.qml(dialog, "prepare")
            self.wait(150)
            local_card = self.find("conflictLocalCard", dialog)
            server_card = self.find("conflictServerCard", dialog)
            self.check("conflict cards shown side by side",
                       local_card.property("visible") is True
                       and server_card.property("visible") is True
                       and local_card.property("width") > 0
                       and server_card.property("width") > 0
                       and server_card.property("x") > local_card.property("x") + 10
                       and abs(server_card.property("y") - local_card.property("y")) < 10,
                       (local_card.property("x"), local_card.property("width"),
                        server_card.property("x"), server_card.property("width")))
            self.check("conflict local card shows local version",
                       self.find("conflictLocalTitle", dialog).property("text")
                       == "Task with notes"
                       and self.find("conflictLocalNotes", dialog).property("text")
                       == "local note"
                       and self.find("conflictLocalDate", dialog).property("text")
                       == today + " 09:00")
            self.check("conflict server card shows server version",
                       self.find("conflictServerTitle", dialog).property("text") == "Server task"
                       and self.find("conflictServerNotes", dialog).property("text")
                       == "server note"
                       and self.find("conflictServerDate", dialog).property("text")
                       == tomorrow + " 10:30")
            self.check("merged version starts from local values",
                       self.find("conflictMergedTitle", dialog).property("text")
                       == "Task with notes"
                       and self.find("conflictMergedNotes", dialog).property("text")
                       == "local note"
                       and self.find("conflictMergedDate", dialog).property("text") == today
                       and self.find("conflictMergedTime", dialog).property("text") == "09:00",
                       (self.find("conflictMergedTitle", dialog).property("text"),
                        self.find("conflictMergedNotes", dialog).property("text")))
            use_server = self.find("conflictUseServerButton", dialog)
            use_local = self.find("conflictUseLocalButton", dialog)
            save_button = self.find("conflictSaveButton", dialog)
            delete_button = self.find("conflictDeleteButton", dialog)
            later_button = self.find("conflictLaterButton", dialog)
            self.check("conflict actions localized",
                       self.expect_localized("Use server version",
                                             use_server.property("text"))
                       and self.expect_localized("Use local version",
                                                 use_local.property("text"))
                       and self.expect_localized("Save merged", save_button.property("text"))
                       and self.expect_localized("Close", later_button.property("text"))
                       and delete_button.property("visible") is False,
                       (use_server.property("text"), use_local.property("text"),
                        save_button.property("text"), later_button.property("text")))
            self.click(later_button)
            self.wait(250)
            self.check("Close does not resolve conflict", self.sync.resolve_calls == [])
            self.check("Close keeps red conflict icon", button.property("visible") is True)
            self.sync.prepare_calls.clear()
            self.click(button)
            self.wait(300)
            self.check("conflict icon opens conflict dialog for that event",
                       uuid in self.sync.prepare_calls)
            self.find("conflictMergedTitle", dialog).setProperty("text", "Merged title")
            self.find("conflictMergedNotes", dialog).setProperty("text", "merged notes")
            self.find("conflictMergedDate", dialog).setProperty("text", today)
            self.find("conflictMergedTime", dialog).setProperty("text", "11:15")
            self.wait(100)
            self.click(save_button)
            self.wait(300)
            self.check("Save merged resolves with edited fields",
                       self.sync.resolve_calls[-1:]
                       == [(uuid, {"source": "merged", "title": "Merged title",
                                   "notes": "merged notes", "dueDate": today,
                                   "dueTime": "11:15"})],
                       self.sync.resolve_calls[-1:])
            self.check("resolved conflict removed from dialog",
                       dialog.property("conflict") is None)

            self.sync.resolve_calls.clear()
            set_conflicts(conflicts)
            self.click(self.find("conflictUseServerButton", dialog))
            self.wait(250)
            self.check("Use server resolves from server",
                       self.sync.resolve_calls[-1:] == [(uuid, {"source": "server"})])
            self.sync.resolve_calls.clear()
            set_conflicts(conflicts)
            self.click(self.find("conflictUseLocalButton", dialog))
            self.wait(250)
            self.check("Use local resolves from local",
                       self.sync.resolve_calls[-1:] == [(uuid, {"source": "local"})])

            self.sync.resolve_calls.clear()
            local_deleted = dict(local_row, deleted_at=today + " 12:00")
            set_conflicts([{"uuid": uuid, "local": local_deleted, "server": server_row}])
            self.check("delete conflict shows Delete on server",
                       self.find("conflictLocalDeleted", dialog).property("visible") is True
                       and self.find("conflictDeleteButton", dialog).property("visible") is True
                       and self.find("conflictSaveButton", dialog).property("visible") is False
                       and self.expect_localized(
                           "Delete on server",
                           self.find("conflictDeleteButton", dialog).property("text")))
            self.click(self.find("conflictDeleteButton", dialog))
            self.wait(250)
            self.check("Delete on server resolves by deleting",
                       self.sync.resolve_calls[-1:] == [(uuid, {"delete": True})])
            self.sync.resolve_calls.clear()
            server_deleted = dict(server_row, deleted_at=tomorrow + " 12:00")
            set_conflicts([{"uuid": uuid, "local": local_row, "server": server_deleted}])
            self.check("server deleted conflict shows deleted state",
                       self.find("conflictServerDeleted", dialog).property("visible") is True
                       and self.find("conflictUseServerButton", dialog).property("visible") is True
                       and self.find("conflictSaveButton", dialog).property("visible") is True)
            self.click(self.find("conflictLaterButton", dialog))
            self.wait(200)
            self.model.set_conflict_uuids([])
            self.sync._conflicts = []
            self.sync.conflictsChanged.emit()
            self.wait(250)
            view = self.find("dayList")
            row = self.delegate(view, "Task with notes")
            button = row.findChild(QObject, "conflictButton") if row is not None else None
            self.check("clearing conflicts hides red icon",
                       button is not None and button.property("visible") is False)
        self.run_step("conflict dialog", conflict_dialog)

    def phase_menus_search_and_language(self):
        def menu_and_search():
            self.click(self.find("moreButton"))
            self.wait(250)
            login = self.find("loginItem")
            search = self.find("searchItem")
            about = self.find("aboutItem")
            self.check("more menu has login, search and about in order",
                       login.property("y") < search.property("y") < about.property("y"))
            self.check("menu labels localized",
                       self.expect_localized("Login\u2026", login.property("text"))
                       and self.expect_localized("Search\u2026", search.property("text"))
                       and self.expect_localized("About", about.property("text")))
            self.check("old filter/sort/address/diary menu entries removed",
                       self.find("filterMenu") is None and self.find("sortMenu") is None
                       and self.find("addressViewItem") is None
                       and self.find("diaryViewItem") is None
                       and self.find("addressListItem") is None
                       and self.find("diaryListItem") is None)
            self.emit(search, "triggered")
            self.wait(300)
            search_dialog = self.find("searchDialog")
            self.find("searchField").setProperty("text", "Task with notes")
            self.wait(350)
            results = search_dialog.property("searchResults")
            self.check("search finds matching task",
                       len(results) == 1 and results[0]["title"] == "Task with notes",
                       results)
            self.check("search result has history attributes",
                       bool(results and results[0]["createdAt"]),
                       results[0] if results else None)
            self.click(self.find("searchCloseButton"))
            self.wait(250)

            self.click(self.find("moreButton"))
            self.wait(200)
            self.emit(self.find("aboutItem"), "triggered")
            self.wait(250)
            self.check("about dialog has version and author",
                       bool(self.find("aboutVersion").property("text"))
                       and bool(self.find("aboutAuthor").property("text")))
            self.click(self.find("aboutOkButton"))
            self.wait(200)
            self.click(self.find("moreButton"))
            self.wait(200)
            self.emit(self.find("loginItem"), "triggered")
            self.wait(300)
            dialog = self.find("loginDialog")
            self.check("login dialog has fields and default port",
                       self.find("syncHostField") is not None
                       and self.find("syncPortField").property("text") == "8080"
                       and self.find("syncUserField") is not None
                       and self.find("syncPasswordField") is not None)
            self.click(self.find("syncCloseButton"))
            self.wait(250)
            status_button = self.find("serverStatus")
            status_text = self.find("serverStatusText")
            self.check("sync button visible, localized and blue when logged out",
                       status_button.property("visible") is True
                       and self.expect_localized("Sync", status_text.property("text"))
                       and QColor(status_text.property("color")).name() == "#007aff",
                       (status_text.property("text"),
                        QColor(status_text.property("color")).name()))
            self.click(status_button)
            self.wait(300)
            self.check("sync button opens login dialog when logged out",
                       dialog.property("visible") is True)
            self.click(self.find("syncCloseButton"))
            self.wait(200)
        self.run_step("menu and search", menu_and_search)

        def sync_summary():
            page = self.page()
            self.sync.syncResult.emit(1, 2, 0, 0, 0, 0, 0, False)
            self.wait(200)
            self.sync.syncDetails.emit(1, 1, 2, 2, 3, 4)
            self.wait(350)
            items = {item["key"]: item
                     for item in self.variant(page.property("syncResultItems"))}
            expected = {
                "trashToServer": ("delete", "arrowUp", "1", "1 trash change synced to server"),
                "trashFromServer": ("delete", "arrowDown", "1", "1 trash change synced from server"),
                "patternsToServer": ("pattern", "arrowUp", "2",
                                     "2 title pattern change synced to server"),
                "patternsFromServer": ("pattern", "arrowDown", "2",
                                       "2 title pattern change synced from server"),
                "amapToServer": ("map", "arrowUp", "3", "3 AMap key change synced to server"),
                "amapFromServer": ("map", "arrowDown", "4", "4 AMap key change synced from server"),
            }
            self.check("sync summary row is visible for details-only tokens",
                       self.find("syncResult").property("visible") is True)
            self.check("sync summary has all six trash/pattern/AMap detail tokens",
                       set(expected) <= set(items), sorted(items))
            for key, (icon, arrow, count, source_label) in expected.items():
                item = items.get(key, {})
                self.check("sync summary %s icon, arrow and count" % key,
                           item.get("icon") == icon and item.get("arrow") == arrow
                           and item.get("text") == count,
                           item)
                token_row = self.find_visual("syncResult-" + key)
                token_label = self.find_visual("syncResultLabel-" + key)
                self.check("sync summary %s row shown with label" % key,
                           token_row is not None and token_row.property("visible") is True
                           and token_label is not None and token_label.property("text") == count)
                label = item.get("label", "")
                self.check("sync summary %s label localized" % key,
                           bool(label) and self.expect_localized(source_label, label),
                           (source_label, label))
            self.check("sync summary detail icons keep their colors",
                       items["trashToServer"]["color"] == "#FF9500"
                       and items["patternsToServer"]["color"] == "#5856D6"
                       and items["amapToServer"]["color"] == "#32ADE6")
            self.screenshot("sync-summary")

            # Everything zero shows the up-to-date token instead.
            self.sync.syncResult.emit(0, 0, 0, 0, 0, 0, 0, False)
            self.wait(200)
            self.sync.syncDetails.emit(0, 0, 0, 0, 0, 0)
            self.wait(300)
            up_items = {item["key"]: item
                        for item in self.variant(page.property("syncResultItems"))}
            self.check("sync summary up to date token localized",
                       set(up_items) == {"upToDate"}
                       and up_items["upToDate"].get("icon") == "check"
                       and self.expect_localized("Up to date", up_items["upToDate"].get("label", "")),
                       up_items)
            page.setProperty("syncResultVisible", False)
            self.wait(150)
        self.run_step("sync summary details", sync_summary)

        def language_and_test_mode():
            self.click(self.find("moreButton"))
            self.wait(200)
            language_menu = self.find("languageMenu")
            languages = self.language.property("languages")
            self.check("language menu has both languages",
                       len(languages) == 2
                       and sorted(entry["code"] for entry in languages) == ["en", "zh_CN"]
                       and self.expect_localized("Language", language_menu.property("title")))
            other = "en" if self.lang == "zh_CN" else "zh_CN"
            self.language.setProperty("language", other)
            self.wait(300)
            login_text = self.find("loginItem").property("text")
            self.check("language switch retranslates QML",
                       self.expect_localized_for(other, "Login\u2026", login_text), login_text)
            self.language.setProperty("language", self.lang)
            self.wait(300)
            self.check("language switched back",
                       self.language.property("effectiveLanguage") == self.lang)
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(200)

            self.click(self.find("moreButton"))
            self.wait(200)
            self.emit(self.find("aboutItem"), "triggered")
            self.wait(250)
            dialog = self.find("aboutDialog")
            for _ in range(5):
                self.qml(dialog, "versionTapped")
                self.wait(40)
            for _ in range(10):
                if self.model.property("testMode") is True:
                    break
                self.wait(50)
            self.check("tapping version five times turns on test mode",
                       self.model.property("testMode") is True
                       and self.find("testModeTag").property("visible") is True)
            self.click(self.find("aboutOkButton"))
            self.wait(200)
            self.model.setProperty("testMode", False)
            self.wait(150)
            self.check("test mode tag hides when off",
                       self.find("testModeTag").property("visible") is False)
            main_qml = (ROOT / "qml" / "common" / "Main.qml").read_text(encoding="utf-8")
            tray_qml = ROOT / "qml" / "platform" / "windows" / "TrayIcon.qml"
            self.check("tray icon loads from qml/platform/windows",
                       "../platform/windows/TrayIcon.qml" in main_qml and tray_qml.is_file())
        self.run_step("language and test mode", language_and_test_mode)

    def phase_search_details(self):
        highlight = "#FFE066"
        needle = self.model.add(
            "Needle Title", "first line\nNeedle in notes", due_date=self.today.isoformat(),
            due_time="10:15", location="Needle Street 12", repeat=True, repeat_unit="day",
            repeat_every=1)
        delete_target = self.model.add(
            "Search Delete target", "search delete note", due_date=self.today.isoformat())
        self.wait(300)
        needle_id, delete_id = needle.id, delete_target.id

        def search_dialog_opened():
            dialog = self.find("searchDialog")
            return dialog is not None and dialog.property("visible") is True

        def set_query(query):
            self.find("searchField").setProperty("text", query)
            self.wait(350)

        def search_rows():
            return self.delegates(self.find("searchResultsList"))

        def row_for(todo_id):
            for row in search_rows():
                if row.property("todoId") == todo_id:
                    return row
            return None

        def result_fields():
            results = self.variant(self.find("searchDialog").property("searchResults"))
            return {item["todoId"]: item for item in results}

        def checked_tags():
            return self.variant(self.find("searchDialog").property("checkedTags"))

        def open_search():
            self.qml(self.page(), "openSearch")
            self.wait(350)

        def close_search():
            button = self.find("searchCloseButton")
            self.click(button)
            self.wait(250)

        def search_details_and_layout():
            self.window.requestActivate()
            dialog = self.find("searchDialog")
            content = self.window.property("contentItem")
            original_size = (self.window.width(), self.window.height())
            open_search()
            self.check("search dialog opens from page.openSearch", search_dialog_opened())
            self.check("search dialog is as large as the main window",
                       abs(dialog.property("width") - self.window.width()) <= 1
                       and abs(dialog.property("height") - self.window.height()) <= 1,
                       (dialog.property("width"), dialog.property("height"),
                        self.window.width(), self.window.height()))
            close_button = self.find("searchCloseButton")
            top_left = close_button.mapToItem(content, QPointF(0, 0))
            self.check("search close button is a top-right X",
                       close_button.property("text") == "✕"
                       and top_left.x() > self.window.width() * 0.75
                       and top_left.y() < 90,
                       (top_left.x(), top_left.y()))
            self.check("search dialog has no old bottom Close button",
                       all(child.property("text") != "Close"
                           for child in dialog.findChildren(QObject)
                           if child.metaObject().className().startswith("QQuickButton")))

            tags_box = self.find("searchTags")
            tag_children = [child for child in tags_box.childItems()
                            if child.objectName().startswith("searchTag_")]
            by_tag_name = {child.objectName(): child for child in tag_children}
            tags = [by_tag_name.get("searchTag_" + tag)
                    for tag in ("title", "notes", "address")]
            self.check("search has only the three field tags, all checked by default",
                       all(tag is not None for tag in tags)
                       and self.variant(self.find("searchDialog").property("allTags")) == [
                           "title", "notes", "address"]
                       and len(tag_children) == 3
                       and all(tag.property("on") is True for tag in tags),
                       [None if tag is None else tag.property("text") for tag in tags])
            fields = self.find("searchField")
            tags_box = self.find("searchTags")
            field_top = fields.mapToItem(content, QPointF(0, 0)).y()
            tags_top = tags_box.mapToItem(content, QPointF(0, 0)).y()
            self.check("search input and tags are near the top",
                       field_top < 150 and tags_top < 220,
                       (field_top, tags_top))
            self.check("search tags are localized and selected",
                       all(tag.property("on") is True for tag in tags)
                       and self.expect_localized("In title", tags[0].property("text"))
                       and self.expect_localized("In notes", tags[1].property("text"))
                       and self.expect_localized("In address", tags[2].property("text")),
                       [tag.property("text") for tag in tags])

            set_query("note")
            note_results = self.find("searchDialog").property("searchResults")
            count_label = self.find("searchCount")
            expected_count_text = ("1 match" if len(note_results) == 1
                                   else "%d matches" % len(note_results))
            self.check("search shows the number of matching events",
                       len(note_results) > 1
                       and count_label.property("visible") is True
                       and count_label.property("count") == len(note_results)
                       and self.expect_localized(expected_count_text,
                                                 count_label.property("text")),
                       (len(note_results), count_label.property("text")))
            self.check("search input and tags stay at the top after results appear",
                       abs(fields.mapToItem(content, QPointF(0, 0)).y() - field_top) <= 1
                       and abs(tags_box.mapToItem(content, QPointF(0, 0)).y() - tags_top) <= 1)

            set_query("needle")
            results = result_fields()
            self.check("search finds the matching event once",
                       len(results) == 1 and needle_id in results, list(results))
            result = results.get(needle_id, {})
            self.check("search result has full event fields",
                       result.get("dueTime") == "10:15"
                       and result.get("location") == "Needle Street 12"
                       and result.get("repeat") is True
                       and result.get("repeatUnit") == "day"
                       and result.get("hasNotes") is True
                       and result.get("uuid") == needle.uuid
                       and bool(result.get("createdAt"))
                       and "notes" in result and "images" in result
                       and "carried" in result and "reopenedAt" in result
                       and "conflict" in result,
                       {key: result.get(key) for key in (
                           "dueTime", "location", "repeat", "hasNotes", "uuid")})
            self.check("search highlights title, notes and address matches",
                       highlight in result.get("titleHtml", "")
                       and result.get("notesRich", "").count(highlight) == 1
                       and highlight in result.get("locationHtml", ""),
                       (result.get("titleHtml"), result.get("locationHtml")))
            row = row_for(needle_id)
            self.check("search result is a search-mode row, expanded by default",
                       row is not None and row.property("searchMode") is True
                       and row.property("expanded") is True)
            if row is not None:
                title_label = row.findChild(QObject, "titleLabel")
                notes_text = row.findChild(QObject, "notesText")
                location_label = row.findChild(QObject, "searchLocationLabel")
                history = row.findChild(QObject, "historyLabel").property("text")
                lines = history.split("\n")
                notes_html = notes_text.property("text").lower()
                self.check("search row shows highlighted title, notes and location",
                           highlight in row.property("titleHtml")
                           and highlight in title_label.property("text")
                           and "#ffe066" in notes_html
                           and "first line" in notes_html and "in notes" in notes_html
                           and location_label.property("visible") is True
                           and highlight in location_label.property("text")
                           and self.expect_localized("Location",
                                                     location_label.property("text").split(":")[0]),
                           (title_label.property("text"), notes_text.property("text")[:120],
                            location_label.property("text")))
                self.check("search row history starts with the date and ends with UUID",
                           self.expect_localized("Date", lines[0].split(":")[0])
                           and lines[-1] == "UUID: " + needle.uuid
                           and any(self.expect_localized("Created", line.split(":")[0])
                                   for line in lines[1:-1])
                           and highlight not in history,
                           lines)
                self.open_swipe(row)
                actions = {name: self.find_descendant(row, name) for name in (
                    "editAction", "copyAction", "viewAction", "deleteAction")}
                self.check("search row has Edit, Copy to, View and Delete actions",
                           all(actions[name] is not None
                               and actions[name].parentItem().property("visible") is True
                               for name in actions)
                           and self.expect_localized("Edit", actions["editAction"].property("text"))
                           and self.expect_localized("Copy to", actions["copyAction"].property("text"))
                           and self.expect_localized("View", actions["viewAction"].property("text"))
                           and self.expect_localized("Delete", actions["deleteAction"].property("text")),
                           {name: None if action is None else action.property("text")
                            for name, action in actions.items()})

            set_query(needle.uuid)
            self.check("UUID text does not match in search",
                       self.find("searchDialog").property("searchResults") == []
                       and self.find("searchEmpty").property("visible") is True
                       and self.find("searchCount").property("visible") is False)

            # Where to look: unchecking a tag removes it from matching and highlighting.
            set_query("needle")
            self.click(tags[0])  # title off
            self.wait(200)
            title_off = result_fields().get(needle_id, {})
            self.check("unchecking In title keeps matches via other fields without title highlight",
                       title_off.get("todoId") == needle_id
                       and highlight not in title_off.get("titleHtml", "")
                       and highlight in title_off.get("notesRich", "")
                       and highlight in title_off.get("locationHtml", ""),
                       title_off.get("titleHtml"))
            self.click(tags[1])  # notes off
            self.wait(200)
            notes_off = result_fields().get(needle_id, {})
            self.check("unchecking In notes leaves only address matching and highlight",
                       notes_off.get("todoId") == needle_id
                       and highlight not in notes_off.get("notesRich", "")
                       and highlight in notes_off.get("locationHtml", ""),
                       notes_off.get("locationHtml"))
            self.click(tags[2])  # address off: none checked
            self.wait(200)
            self.check("unchecking all search tags shows no matches",
                       self.find("searchDialog").property("searchResults") == []
                       and self.find("searchEmpty").property("visible") is True)
            self.click(tags[2])  # only address checked
            self.wait(200)
            self.check("address-only tag finds the address match and highlights it",
                       len(self.find("searchDialog").property("searchResults")) == 1
                       and checked_tags() == ["address"])

            # Clicking the title collapses/expands the result without opening its details.
            row = row_for(needle_id)
            self.check("search row exists before collapse checks", row is not None)
            if row is not None:
                title_row = row.findChild(QObject, "titleRow")
                self.mouse_click(title_row)
                self.wait(250)
                self.check("clicking a search title collapses its details",
                           row.property("expanded") is False and self.detail() is None
                           and search_dialog_opened())
                self.mouse_click(title_row)
                self.wait(250)
                self.check("clicking the search title again expands it",
                           row.property("expanded") is True and self.detail() is None)

                # View opens read-only details with Edit / Copy to; Edit makes it editable and
                # closing returns to search with the same query and tags.
                self.emit(row, "viewRequested")
                self.wait(450)
                detail = self.detail()
                self.check("View opens read-only details with Edit and Copy to",
                           detail is not None and detail.property("readOnly") is True
                           and detail.property("viewOnly") is True
                           and self.find("viewActions", detail).property("visible") is True
                           and self.find("viewEditButton", detail).property("visible") is True
                           and self.find("viewCopyButton", detail).property("visible") is True
                           and detail.property("locked") is False
                           and self.find("lockedHint", detail).property("visible") is False)
                if detail is not None:
                    self.click(self.find("viewCopyButton", detail))
                    self.wait(300)
                    detail_copy = self.find("copyDialog", detail)
                    self.check("View's Copy to opens the copy dialog for that event",
                               detail_copy is not None and detail_copy.property("visible") is True
                               and detail_copy.property("todoId") == needle_id)
                    if detail_copy is not None:
                        self.qml(detail_copy, "reject")
                        self.wait(200)
                    self.click(self.find("viewEditButton", detail))
                    self.wait(250)
                    self.check("View's Edit switches the details page to editable",
                               detail.property("readOnly") is False
                               and detail.property("viewOnly") is False
                               and self.find("saveButton", detail).property("visible") is True
                               and self.find("viewActions", detail).property("visible") is False)
                    self.click(self.find("cancelButton", detail))
                    self.wait(450)
                self.check("closing details returns to search with query and tags preserved",
                           self.detail() is None and search_dialog_opened()
                           and self.find("searchField").property("text") == "needle"
                           and checked_tags() == ["address"]
                           and len(self.find("searchDialog").property("searchResults")) == 1)
            # Check all tags again for the remaining result checks.
            for tag in tags:
                if tag.property("on") is False:
                    self.click(tag)
                    self.wait(150)
            fields = self.find("searchField")

            # Past completed event: locked, no Edit; View shows only Copy to and the lock hint.
            set_query("Old done")
            old_result = result_fields()
            self.check("search finds the old completed event",
                       self.ids["old_done"] in old_result
                       and old_result[self.ids["old_done"]].get("locked") is True,
                       [(key, item.get("title")) for key, item in old_result.items()])
            old_row = row_for(self.ids["old_done"])
            self.check("old completed search row is locked",
                       old_row is not None and old_row.property("locked") is True
                       and old_row.property("done") is True)
            if old_row is not None:
                self.open_swipe(old_row)
                old_actions = {name: self.find_descendant(old_row, name) for name in (
                    "editAction", "copyAction", "viewAction", "deleteAction")}
                self.check("locked search row actions are Copy to, View and Delete",
                           all(action is not None for action in old_actions.values())
                           and old_actions["editAction"].parentItem().property("visible") is False
                           and old_actions["copyAction"].parentItem().property("visible") is True
                           and self.expect_localized("Copy to",
                                                     old_actions["copyAction"].property("text"))
                           and old_actions["viewAction"].parentItem().property("visible") is True
                           and self.expect_localized("View",
                                                     old_actions["viewAction"].property("text"))
                           and old_actions["deleteAction"].parentItem().property("visible") is True,
                           {name: None if action is None
                            else (action.parentItem().property("visible"), action.property("text"))
                            for name, action in old_actions.items()})
                self.emit(old_row, "viewRequested")
                self.wait(450)
                old_detail = self.detail()
                self.check("locked View opens read-only details with only Copy to",
                           old_detail is not None and old_detail.property("readOnly") is True
                           and old_detail.property("locked") is True
                           and self.find("viewEditButton", old_detail).property("visible") is False
                           and self.find("viewCopyButton", old_detail).property("visible") is True
                           and self.find("lockedHint", old_detail).property("visible") is True)
                if old_detail is not None:
                    self.click(self.find("cancelButton", old_detail))
                    self.wait(450)
                returned_old = result_fields()
                self.check("closing locked View returns to the old-done search",
                           self.detail() is None and search_dialog_opened()
                           and self.find("searchField").property("text") == "Old done"
                           and self.ids["old_done"] in returned_old,
                           (self.detail(), search_dialog_opened(),
                            self.find("searchField").property("text"), list(returned_old)))

            # Current/future event: Edit opens the editable details and closing returns to search.
            set_query("Reminder")
            reminder_result = result_fields()
            self.check("search finds the future reminder event", len(reminder_result) == 1)
            reminder_row = next(iter(search_rows()), None)
            if reminder_row is not None:
                self.emit(reminder_row, "editRequested")
                self.wait(450)
                reminder_detail = self.detail()
                self.check("search Edit opens editable details",
                           reminder_detail is not None
                           and reminder_detail.property("readOnly") is False
                           and reminder_detail.property("viewOnly") is False
                           and self.find("titleField", reminder_detail).property("text")
                           == "Reminder task")
                if reminder_detail is not None:
                    self.click(self.find("cancelButton", reminder_detail))
                    self.wait(450)
                self.check("closing Edit returns to the reminder search",
                           self.detail() is None and search_dialog_opened()
                           and self.find("searchField").property("text") == "Reminder"
                           and len(self.find("searchDialog").property("searchResults")) == 1)

            # Copy to from a search result stays in search; the copied event also matches.
            set_query("Needle")
            row = row_for(needle_id)
            if row is not None:
                self.emit(row, "copyRequested")
                self.wait(300)
                list_copy = self.find("copyDialog")
                self.check("search Copy to opens the copy dialog for that event",
                           list_copy.property("visible") is True
                           and list_copy.property("todoId") == needle_id)
                self.click(self.find("saveCopyButton"))
                self.wait(450)
                copies = [t for t in self.model.todos() if t.title == "Needle Title"]
                self.check("search Copy to creates a copy and keeps search open",
                           len(copies) == 2 and search_dialog_opened()
                           and self.find("searchField").property("text") == "Needle")
                copy_id = next((t.id for t in copies if t.id != needle_id), -1)
                self.wait(200)
                self.check("search results update with the copied matching event",
                           len(self.find("searchDialog").property("searchResults")) == 2)
                if copy_id >= 0:
                    copy_row = row_for(copy_id)
                    self.check("copied event appears as a search row", copy_row is not None)
                    if copy_row is not None:
                        self.emit(copy_row, "deleteRequested")
                        self.wait(300)
                        delete_dialog = self.find("deleteDialog")
                        self.check("search Delete opens confirmation for the result",
                                   delete_dialog.property("visible") is True
                                   and delete_dialog.property("todoId") == copy_id)
                        self.click(self.find("confirmDeleteButton"))
                        self.wait(400)
                        self.check("confirming search Delete removes the result and keeps search open",
                                   not any(t.id == copy_id for t in self.model.todos())
                                   and len(self.find("searchDialog").property("searchResults")) == 1
                                   and search_dialog_opened())

            # Search Ctrl+D deletes only a hovered result, after confirmation, and search stays.
            set_query("Search Delete")
            target_row = row_for(delete_id)
            self.check("search row for Ctrl+D found", target_row is not None)
            if target_row is not None:
                QTest.mouseMove(self.window, QPoint(5, 5))
                self.wait(300)
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(250)
                self.check("search Ctrl+D without a hovered result does nothing",
                           self.find("deleteDialog").property("visible") is False)
                title_row = target_row.findChild(QObject, "titleRow")
                QTest.mouseMove(self.window, self.center(title_row).toPoint())
                self.wait(350)
                self.window.requestActivate()
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(300)
                delete_dialog = self.find("deleteDialog")
                self.check("search Ctrl+D on a hovered result opens delete confirmation",
                           delete_dialog.property("visible") is True
                           and delete_dialog.property("todoId") == delete_id)
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait(300)
                self.check("cancelling search Ctrl+D keeps the result and search",
                           delete_dialog.property("visible") is False
                           and any(t.id == delete_id for t in self.model.todos())
                           and search_dialog_opened())
                QTest.mouseMove(self.window, self.center(title_row).toPoint())
                self.wait(350)
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(300)
                if delete_dialog.property("visible") is True:
                    self.click(self.find("confirmDeleteButton"))
                    self.wait(400)
                self.check("confirming search Ctrl+D deletes the result and keeps search open",
                           any(t.id == delete_id for t in self.repo.list_deleted())
                           and not any(t.id == delete_id for t in self.model.todos())
                           and search_dialog_opened()
                           and self.find("searchDialog").property("searchResults") == [])

            # Esc closes an upper dialog first and then the search; X also closes search.
            set_query("Needle")
            row = row_for(needle_id)
            self.emit(row, "deleteRequested")
            self.wait(300)
            self.check("delete confirmation opens above search", self.find("deleteDialog").property("visible") is True)
            self.window.requestActivate()
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
            self.check("Esc closes the upper dialog first and keeps search open",
                       self.find("deleteDialog").property("visible") is False
                       and search_dialog_opened())
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
            self.check("Esc then closes search", search_dialog_opened() is False)

            self.qml(self.page(), "openSearch")
            self.wait(300)
            self.check("search reopened for close button check", search_dialog_opened())
            self.click(self.find("searchCloseButton"))
            self.wait(250)
            self.check("top-right X closes search", search_dialog_opened() is False)

            # Date view Ctrl+D still works after closing search.
            view = self.find("dayList")
            date_row = self.delegate(view, "Task with notes")
            self.check("date view row for Ctrl+D after search found", date_row is not None)
            if date_row is not None:
                self.window.requestActivate()
                self.wait(250)
                content = self.window.property("contentItem")
                if content is not None:
                    content.forceActiveFocus()
                self.wait(150)
                QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
                self.wait(200)
                QTest.mouseMove(self.window, QPoint(5, 5))
                self.wait(300)
                point = self.center(date_row.findChild(QObject, "titleRow"))
                QTest.mouseMove(self.window, point.toPoint())
                self.wait(400)
                hovered = self.page().property("hoveredRow")
                hit = content.childAt(point.x(), point.y()) if content is not None else None
                hit_chain = []
                while hit is not None:
                    hit_chain.append((hit.metaObject().className(), hit.objectName()))
                    hit = hit.parentItem()
                self.check("date view hover is active after closing search",
                           hovered is not None and hovered.property("todoId") == date_row.property("todoId"),
                           (point.x(), point.y(), None if hovered is None else hovered.property("todoId"),
                            date_row.property("todoId"), self.window.isActive(),
                            self.stack().property("depth"), self.find("dateView").property("visible"),
                            date_row.property("visible"), date_row.property("y"),
                            self.find("dayList").property("contentY"), hit_chain[:6]))
                QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
                self.wait(300)
                self.check("date view Ctrl+D still works after closing search",
                           self.find("deleteDialog").property("visible") is True,
                           self.find("deleteDialog").property("visible"))
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.wait(250)

            # Wide window: the search dialog still fills the main window and shows the count.
            self.window.setWidth(1600)
            self.window.setHeight(900)
            self.wait(500)
            open_search()
            self.check("wide search dialog matches the main window size",
                       abs(dialog.property("width") - self.window.width()) <= 1
                       and abs(dialog.property("height") - self.window.height()) <= 1,
                       (dialog.property("width"), dialog.property("height"),
                        self.window.width(), self.window.height()))
            set_query("Needle")
            wide_count = self.find("searchCount")
            self.check("wide search still shows the match count",
                       wide_count.property("visible") is True
                       and wide_count.property("count") == 1
                       and self.expect_localized("1 match", wide_count.property("text")))
            self.click(self.find("searchCloseButton"))
            self.wait(250)
            self.window.setWidth(original_size[0])
            self.window.setHeight(original_size[1])
            self.wait(450)

            # Clean the trash produced by the search-delete checks for later phases.
            self.model.emptyTrash()
            self.wait(250)
        self.run_step("search details, rows and return to search", search_details_and_layout)

    def expect_localized_for(self, lang, source, actual):
        if lang == "zh_CN":
            return actual != source and any("\u4e00" <= ch <= "\u9fff" for ch in actual)
        return actual == source

    def phase_calendar_and_amap_end(self):
        def calendar_and_amap():
            toggle = self.find("calendarToggle")
            was_shown = self.find("dayCalendar").property("visible")
            self.click(toggle)
            self.wait(300)
            if was_shown:
                self.click(toggle)
                self.wait(300)
            self.check("calendar can be shown again at end",
                       self.find("dayCalendar").property("visible") is True)
            original_size = (self.window.width(), self.window.height())
            page = self.page()
            portrait_height = self.find("dayCalendar").property("height")
            portrait_ratio = portrait_height / max(1, page.property("height"))
            self.window.setWidth(1600)
            self.window.setHeight(980)
            self.wait(600)
            wide_calendar = self.find("dayCalendar")
            wide_height = wide_calendar.property("height")
            wide_page_height = page.property("height")
            self.check("wide maximized window calendar takes about 40% of the height",
                       wide_calendar.property("visible") is True
                       and wide_page_height > 0
                       and wide_height <= wide_page_height * 0.45
                       and wide_height < portrait_height,
                       (wide_height, wide_page_height, portrait_height, portrait_ratio))
            self.window.setWidth(original_size[0])
            self.window.setHeight(original_size[1])
            self.wait(500)
            self.check("window restored after wide calendar check",
                       self.window.width() == original_size[0]
                       and self.window.height() == original_size[1])
            self.click(self.find("moreButton"))
            self.wait(250)
            amap = self.find("amapKeyItem")
            self.check("amap key menu visible when service exists",
                       amap is not None and amap.property("visible") is True)
            self.emit(amap, "triggered")
            self.wait(250)
            self.find("amapKeyField").setProperty("text", "key")
            self.find("amapSecretField").setProperty("text", "secret")
            self.click(self.find("saveAmapKeyButton"))
            self.wait(250)
            self.check("amap key saved through dialog",
                       self.amap.property("key") == "key"
                       and self.amap.property("secret") == "secret")
            self.screenshot("07-final-date-view")
        self.run_step("calendar and amap dialog at end", calendar_and_amap)


def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else "zh_CN"
    if lang not in ("zh_CN", "en"):
        print("usage: python tests/ui/ui_full_test.py [zh_CN|en]", file=sys.stderr)
        return 2
    test = UiTest(lang)
    return test.run()


if __name__ == "__main__":
    sys.exit(main())
