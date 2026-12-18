"""Full UI test for the Windows desktop app (real QQmlApplicationEngine window, temporary data).

Usage: python tests/ui/ui_full_test.py [zh_CN|en]
Screenshots go to log/ui_full_test/<language>/ (ignored by git). Exit code is 1 on any failure.
"""

import sys
import tempfile
import traceback
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import (
    Q_ARG,
    QCoreApplication,
    QDate,
    QMetaObject,
    QPoint,
    QPointF,
    QSettings,
    Qt,
    QUrl,
)
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from ctod import __author__, __version__
from ctod.common.i18n import LanguageManager
from ctod.common.images import ImageStore
from ctod.common.lunar import LunarCalendar
from ctod.common.model import TodoFilterModel, TodoListModel, TrashModel
from ctod.common.notes import NotesEditor
from ctod.common.storage import TodoRepository
from ctod.common.view_state import ViewState
from ctod.common.clipboard import ImagePaster
from PySide6.QtCore import QObject, Property, Signal, Slot


class FakeAmap(QObject):
    keyChanged = Signal()

    def __init__(self):
        super().__init__()
        self._key = ""
        self._secret = ""
        self.navigated = []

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
        self.navigated.append(place)


class FakeSync(QObject):
    stateChanged = Signal()
    loginSucceeded = Signal()
    loginFailed = Signal(str)
    syncFinished = Signal(bool)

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
        self.login_calls = []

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

    host = Property(str, _get_host, notify=stateChanged)
    port = Property(str, _get_port, notify=stateChanged)
    username = Property(str, _get_username, notify=stateChanged)
    loggedIn = Property(bool, _get_logged_in, notify=stateChanged)
    connecting = Property(bool, _get_connecting, notify=stateChanged)
    syncing = Property(bool, _get_syncing, notify=stateChanged)
    lastError = Property(str, _get_last_error, notify=stateChanged)
    lastSync = Property(str, _get_last_sync, notify=stateChanged)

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
        self.settings_dir = self.tmp / "settings"
        self.settings_dir.mkdir(parents=True, exist_ok=True)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(self.settings_dir))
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
        self.model.carry_over()
        self.ids["carried_copy"] = next(
            t.id for t in self.repo.list()
            if t.title == "Carried task" and t.due_date == self.today.isoformat()
        )
        self.view_state = ViewState(self.settings)
        self.day_filter = TodoFilterModel(self.model)
        self.day_filter.showCompleted = self.view_state.showCompleted
        self.view_state.showCompletedChanged.connect(
            lambda: setattr(self.day_filter, "showCompleted", self.view_state.showCompleted)
        )
        self.day_filter.hideDiary = True
        self.address_filter = TodoFilterModel(self.model)
        self.address_filter.addressView = True
        self.diary_filter = TodoFilterModel(self.model)
        self.diary_filter.diaryView = True
        self.trash = TrashModel(self.model, self.repo)
        self.notes_editor = NotesEditor()
        self.language = LanguageManager(self.settings)
        self.lunar = LunarCalendar()
        self.paste_dir = self.data_dir / "pasted"
        self.paste_dir.mkdir(parents=True, exist_ok=True)
        self.image_paster = ImagePaster(self.paste_dir)
        self.amap = FakeAmap()
        self.sync = FakeSync()
        self.engine = QQmlApplicationEngine()
        self.language.set_engine(self.engine)
        self.engine.setInitialProperties({
            "todoModel": self.model,
            "dayFilter": self.day_filter,
            "addressFilter": self.address_filter,
            "diaryFilter": self.diary_filter,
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
        self.ids["span"] = self.repo.add(
            "Timed task", due_date=today, start_time="08:00", end_time="10:00").id
        old_done = self.repo.add("Old done", notes="old note", due_date=yesterday)
        self.ids["old_done"] = old_done.id
        self.repo.set_done(old_done.id, True, today=self.yesterday,
                           done_at=yesterday + " 10:00")
        self.repo.set_modified(old_done.id, yesterday + " 11:00")
        done_today = self.repo.add("Done today", due_date=today)
        self.ids["done_today"] = done_today.id
        self.repo.set_done(done_today.id, True)
        self.ids["carried"] = self.repo.add(
            "Carried task", due_date=yesterday, start_time="07:00").id
        self.ids["office"] = self.repo.add(
            "Office", location="Main Street 1", due_date=today, address=True).id
        self.ids["no_spot"] = self.repo.add(
            "Place no spot", due_date=today, address=True).id
        self.ids["diary_old"] = self.repo.add(
            "Diary old", due_date=old_day, diary=True).id
        self.ids["diary_today"] = self.repo.add(
            "Diary today", due_date=today, diary=True).id
        self.ids["t1"] = self.repo.add("T1", due_date=tomorrow).id
        self.ids["t2"] = self.repo.add("T2", due_date=tomorrow).id
        self.ids["t3"] = self.repo.add("T3", due_date=tomorrow).id
        self.ids["reminder"] = self.repo.add(
            "Reminder task", due_date=tomorrow, due_time="09:30",
            repeat=True, repeat_unit="day", location="Park").id
        self.ids["span_tomorrow"] = self.repo.add(
            "Span task", due_date=tomorrow, start_time="10:00", end_time="11:30").id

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

    def screenshot(self, name):
        try:
            image = self.window.grabWindow()
            image.save(str(self.out / (name + ".png")))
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
        return [model.data(model.index(row, 0), title_role)
                for row in range(model.rowCount())]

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
        point = item.mapToItem(content, QPointF((item.width() or 1) / 2,
                                                (item.height() or 1) / 2))
        return point

    def visual_walk(self, item):
        yield item
        if isinstance(item, QQuickItem):
            for child in item.childItems():
                yield from self.visual_walk(child)

    def find_visual(self, item, name):
        for child in self.visual_walk(item):
            if child.objectName() == name:
                self.keep.append(child)
                return child
        return None

    def select_text(self, item, start, end):
        return QMetaObject.invokeMethod(item, "select", Qt.DirectConnection,
                                        Q_ARG("int", start), Q_ARG("int", end))

    def swipe_left(self, row):
        title_row = self.find_visual(row, "titleRow")
        if title_row is None:
            title_row = row.findChild(QObject, "titleRow")
        point = self.center(title_row)
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point.toPoint())
        for dx in (30, 80, 140, 200):
            QTest.mouseMove(self.window, QPoint(int(point.x() - dx), int(point.y())), 30)
            self.wait(30)
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier,
                           QPoint(int(point.x() - 200), int(point.y())))
        self.wait(400)

    def focus_window(self):
        self.window.requestActivate()
        content = self.window.property("contentItem")
        if content is not None:
            content.forceActiveFocus()
        self.wait(150)

    def mouse_click(self, item, button=Qt.LeftButton):
        point = self.center(item)
        QTest.mouseClick(self.window, button, Qt.NoModifier, point.toPoint())
        self.wait(100)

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

    def run(self):
        try:
            self.phase_startup()
            self.phase_detail_and_notes()
            self.phase_expand_and_copy()
            self.phase_address_list()
            self.phase_diary_list()
            self.phase_carried_and_locked()
            self.phase_swipe_and_trash()
            self.phase_tomorrow_and_icons()
            self.phase_reorder()
            self.phase_shortcuts_and_menus()
            self.phase_image_viewer()
            self.phase_calendar_again()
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
            self.engine.deleteLater()
            self.wait(100)
        except Exception:
            pass
        try:
            self.repo.close()
        except Exception:
            pass
        try:
            self.temp.cleanup()
        except Exception:
            pass

    # --- phases ---

    def phase_startup(self):
        win = self.window
        self.check("window visible", win.property("visible") is True)

        def basic():
            date_view = self.find("dateView")
            self.check("date view shown at startup", date_view.property("visible") is True)
            self.check("date filter starts on today",
                       self.day_filter.property("date") == self.today.isoformat(),
                       self.day_filter.property("date"))
            titles = self.list_titles(self.find("dayList"))
            self.check("seeded tasks listed", "Task with notes" in titles and "Plain task" in titles,
                       titles)
            self.check("address and diary entries not in date view",
                       "Office" not in titles and "Diary today" not in titles, titles)
            day_title = self.find("dayTitle")
            day_lunar = self.find("dayLunar")
            self.check("day title and lunar text shown",
                       bool(day_title.property("text")) and bool(day_lunar.property("text")),
                       (day_title.property("text"), day_lunar.property("text")))
            self.check("calendar visible at startup", self.find("dayCalendar").property("visible") is True)
            self.check("no motto in header", self.find("motto") is None)
            self.screenshot("01-date-view")
        self.run_step("startup basics", basic)

        def separators():
            calendar = self.find("dayCalendar")
            separators = [sep for sep in self.visual_walk(calendar)
                          if sep.objectName() == "weekSeparator" and sep.property("visible")]
            self.check("calendar has 5 visible week rows of 7 separators", len(separators) == 35,
                       len(separators))
            rows = {}
            for sep in separators:
                cell = sep.parentItem()
                if cell is None:
                    continue
                point = cell.mapToItem(calendar, QPointF(cell.width() / 2, cell.height() / 2))
                rows.setdefault(round(point.y()), []).append(sep)
            self.check("week separators form 5 rows", len(rows) == 5 and all(
                len(group) == 7 for group in rows.values()), [len(g) for g in rows.values()])
            for group in rows.values():
                spans = []
                for sep in group:
                    left = sep.mapToItem(calendar, QPointF(0, 0)).x()
                    right = sep.mapToItem(calendar, QPointF(sep.width(), 0)).x()
                    spans.append((left, right))
                spans.sort()
                contiguous = all(abs(spans[i + 1][0] - spans[i][1]) <= 2
                                 for i in range(len(spans) - 1))
                self.check("week separator row continuous", contiguous, spans)
                if not contiguous:
                    break
        self.run_step("calendar week separators", separators)

        def calendar_month_and_responsive():
            calendar = self.find("dayCalendar")
            month = calendar.property("viewMonth")
            self.qml(calendar, "slideMonth", 1)
            self.wait(250)
            changed = calendar.property("viewMonth") != month
            self.check("calendar month changes with next", changed)
            self.qml(calendar, "slideMonth", -1)
            self.wait(250)
            self.qml(calendar, "goToday")
            self.wait(300)
            self.window.setWidth(900)
            self.window.setHeight(900)
            self.wait(300)
            big = calendar.property("cellSize")
            block = calendar.property("blockWidth")
            self.check("calendar grows on wide window but stays left", big > 38 and block < 900,
                       (big, block))
            self.window.setWidth(480)
            self.window.setHeight(900)
            self.wait(300)
            self.check("calendar shrinks to minimum on small window",
                       calendar.property("cellSize") >= 34, calendar.property("cellSize"))
            self.check("day list still visible after resize",
                       self.find("dayList").property("visible") is True)
        self.run_step("calendar responsive and month switch", calendar_month_and_responsive)

        def hide_calendar():
            toggle = self.find("calendarToggle")
            list_view = self.find("dayList")
            before = list_view.height()
            source_text = "Hide calendar"
            self.check("calendar button localized", self.expect_localized(
                source_text, toggle.property("text")), toggle.property("text"))
            self.click(toggle)
            self.wait(300)
            self.check("calendar hidden by button",
                       self.find("dayCalendar").property("visible") is False)
            self.check("list taller when calendar hidden", list_view.height() > before,
                       (before, list_view.height()))
            self.check("calendar hidden button text localized", self.expect_localized(
                "Show calendar", toggle.property("text")), toggle.property("text"))
            self.check("calendar hidden remembered",
                       self.fresh_view_state(calendar=False).calendarShown is False)
            self.click(toggle)
            self.wait(300)
            self.check("calendar shown again", self.find("dayCalendar").property("visible") is True)
            self.check("calendar shown remembered",
                       self.fresh_view_state(calendar=True).calendarShown is True)
            # Keep the calendar hidden while inspecting list rows.
            self.click(toggle)
            self.wait(250)
        self.run_step("hide and show calendar", hide_calendar)

        def hide_completed():
            toggle = self.find("hideCompletedToggle")
            self.check("completed toggle localized", self.expect_localized(
                "Hide completed", toggle.property("text")), toggle.property("text"))
            self.click(toggle)
            self.wait(250)
            self.check("completed hidden flag set", self.view_state.showCompleted is False
                       and self.day_filter.showCompleted is False)
            titles = self.list_titles(self.find("dayList"))
            self.check("completed todo hidden immediately", "Done today" not in titles, titles)
            self.check("completed hidden remembered",
                       self.fresh_view_state(completed=False).showCompleted is False)
            self.check("show completed button text localized", self.expect_localized(
                "Show completed", toggle.property("text")), toggle.property("text"))
            self.click(toggle)
            self.wait(250)
            titles = self.list_titles(self.find("dayList"))
            self.check("completed todo shown again", "Done today" in titles, titles)
            self.check("completed shown remembered",
                       self.fresh_view_state(completed=True).showCompleted is True)
        self.run_step("hide and show completed", hide_completed)

    def open_detail_via_add(self):
        self.click(self.find("addButton"))
        self.wait(500)
        return self.detail()

    def phase_detail_and_notes(self):
        def add_and_validate():
            page = self.open_detail_via_add()
            self.check("add button opens details page", page is not None)
            if page is None:
                return
            self.check("new task has no priority field", page.property("priority") is None
                       and page.findChild(QObject, "priorityRow") is None)
            self.check("new task type card visible for a task",
                       self.find("typeRowCard").property("visible") is True)
            page.setProperty("titleText", "")
            self.wait(100)
            self.check("empty title cannot save", page.property("canSave") is False
                       and self.find("saveButton").property("enabled") is False)
            page.setProperty("titleText", "   ")
            self.wait(100)
            self.check("blank title cannot save", page.property("canSave") is False)
            page.setProperty("titleText", "UI task")
            self.wait(100)
            self.check("valid title can save", page.property("canSave") is True)
            self.click(self.find("saveButton"))
            self.wait(500)
            self.check("details page closed after save", self.detail() is None)
            titles = self.list_titles(self.find("dayList"))
            self.check("new task appears in date view", "UI task" in titles, titles)
            saved = next(t for t in self.model.todos() if t.title == "UI task")
            self.ids["ui_task"] = saved.id
            todo = self.repo.get(saved.id)
            self.check("saved task has today's date and empty notes",
                       todo.due_date == self.today.isoformat() and todo.notes == "")
            self.check("creation does not record modified time", todo.modified_at is None)
        self.run_step("add task and validation", add_and_validate)

        def edit_existing():
            saved = self.repo.get(self.ids["ui_task"])
            self.qml(self.window, "openDetail", saved.id, "", "")
            self.wait(500)
            page = self.detail()
            self.check("details page opens existing task", page is not None
                       and self.find("titleField").property("text") == "UI task")
            if page is None:
                return
            page.setProperty("titleText", "")
            self.wait(100)
            self.check("edited empty title cannot save", page.property("canSave") is False)
            self.click(self.find("saveButton"))
            self.wait(200)
            self.check("invalid save keeps details page open", self.detail() is not None)
            page.setProperty("titleText", "Edited task")
            self.wait(100)
            self.click(self.find("saveButton"))
            self.wait(500)
            self.check("edited task saved and page closed", self.detail() is None)
            todo = self.repo.get(self.ids["ui_task"])
            self.check("edited title persisted", todo.title == "Edited task", todo.title)
            self.check("modified time updated after edit", bool(todo.modified_at))
            self.ids["edited"] = self.ids["ui_task"]
        self.run_step("edit task", edit_existing)

        def notes_link_in_editor():
            self.qml(self.window, "openDetail", self.ids["edited"], "", "")
            self.wait(500)
            page = self.detail()
            if page is None:
                self.check("details page for notes", False)
                return
            notes = self.find("notesArea")
            notes.setProperty("text", "go ")
            self.wait(150)
            self.check("notes text synced", page.property("notesText") == "go ",
                       page.property("notesText"))
            notes.setProperty("cursorPosition", 3)
            self.select_text(notes, 0, 3)
            self.wait(100)
            self.check("notes text selection set",
                       notes.property("selectionStart") == 0
                       and notes.property("selectionEnd") == 3,
                       (notes.property("selectionStart"), notes.property("selectionEnd")))
            self.click(self.find("notesLinkButton"))
            self.wait(300)
            link_dialog = self.find("linkDialog")
            self.check("link dialog opens from link button", link_dialog.property("visible") is True)
            field = self.find("linkUrlField")
            field.setProperty("text", "example.com")
            self.wait(100)
            self.click(self.find("linkOkButton"))
            self.wait(350)
            self.check("link dialog closed", link_dialog.property("visible") is False)
            notes_text = page.property("notesText")
            fmt = page.property("notesFormat")
            self.check("link inserts icon replacing selection",
                       "\U0001F517" in notes_text and "go " not in notes_text, notes_text)
            self.check("link format saved in editor", "example.com" in fmt, fmt)
            icon_pos = notes_text.index("\U0001F517")
            notes.setProperty("cursorPosition", icon_pos + 1)
            self.select_text(notes, icon_pos, icon_pos + 1)
            self.wait(100)
            self.click(self.find("notesLinkButton"))
            self.wait(300)
            dialog = self.visible_link_copy_dialog()
            self.check("selecting existing link icon opens link details",
                       dialog is not None)
            if dialog is not None:
                self.check("editor link details has no Goto",
                           dialog.property("showGoto") is False
                           and self.find("linkGotoButton", dialog).property("visible") is False)
                self.check("editor link details shows content",
                           self.find("linkCopyText", dialog).property("text") == "example.com",
                           self.find("linkCopyText", dialog).property("text"))
                self.click(self.find("linkCopyButton", dialog))
                self.wait(300)
                clipboard = QGuiApplication.clipboard()
                self.check("editor link Copy copies content",
                           clipboard.text() == "example.com", clipboard.text())
                dialog = self.visible_link_copy_dialog()
                if dialog is not None and dialog.property("visible"):
                    self.click(self.find("linkCloseButton", dialog))
                    self.wait(300)
            self.click(self.find("saveButton"))
            self.wait(500)
            todo = self.repo.get(self.ids["edited"])
            self.check("saved notes keep link icon and format",
                       "\U0001F517" in todo.notes and "example.com" in todo.notes_format,
                       (todo.notes, todo.notes_format))
            self.check("notes have no blue link color", "#007AFF" not in todo.notes_format)
        self.run_step("notes link in editor", notes_link_in_editor)

        def list_link_display_and_dialog():
            delegate = self.delegate(self.find("dayList"), "Edited task")
            self.check("list row for edited task exists", delegate is not None)
            if delegate is None:
                return
            rich = delegate.property("notesRich")
            self.check("list notes render link icon without blue underline",
                       "example.com" in rich and "\U0001F517" in rich
                       and "#007AFF" not in rich and "<a href" in rich, rich)
            notes_text = delegate.findChild(QObject, "notesText")
            self.check("list notes text exists", notes_text is not None)
            if notes_text is not None:
                self.emit(notes_text, "linkActivated", "example.com")
                self.wait(350)
            dialog = self.visible_link_copy_dialog()
            self.check("list link click opens details dialog", dialog is not None)
            if dialog is not None:
                self.check("list details has Copy and Goto",
                           dialog.property("showGoto") is True
                           and self.find("linkCopyButton", dialog).property("visible") is True
                           and self.find("linkGotoButton", dialog).property("visible") is True)
                self.check("list details shows link content",
                           self.find("linkCopyText", dialog).property("text") == "example.com")
                self.click(self.find("linkCopyButton", dialog))
                self.wait(350)
                self.check("list link Copy copies content",
                           QGuiApplication.clipboard().text() == "example.com",
                           QGuiApplication.clipboard().text())
                dialog = self.visible_link_copy_dialog()
                if dialog is not None and dialog.property("visible"):
                    self.click(self.find("linkCloseButton", dialog))
                    self.wait(300)
        self.run_step("list link display and dialog", list_link_display_and_dialog)

    def visible_link_copy_dialog(self):
        for child in self.window.findChildren(QObject):
            if "LinkCopyDialog" in child.metaObject().className():
                if child.property("visible") is True:
                    self.keep.append(child)
                    return child
        return None

    def phase_expand_and_copy(self):
        def expansion():
            view = self.find("dayList")
            notes_row = self.delegate(view, "Task with notes")
            plain_row = self.delegate(view, "Plain task")
            self.check("notes row found", notes_row is not None)
            self.check("plain row found", plain_row is not None)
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
                       plain_row.property("expanded") is True
                       and self.repo.get(plain_row.property("todoId")).expanded is True)
            self.mouse_click(plain_title)
            self.wait(250)
            self.check("clicking plain row collapses it",
                       plain_row.property("expanded") is False)
            self.check("plain row never shows notes indicator",
                       plain_row.findChild(QObject, "notesIndicator").property("visible") is False)
        self.run_step("expand and collapse", expansion)

        def copy_notes():
            row = self.delegate(self.find("dayList"), "Task with notes")
            if row is None:
                self.check("row for copy notes", False)
                return
            self.window.requestActivate()
            notes_text = row.findChild(QObject, "notesText")
            notes_text.forceActiveFocus()
            notes_text.selectAll()
            self.wait(150)
            QTest.keyClick(self.window, Qt.Key_C, Qt.ControlModifier)
            self.wait(200)
            self.check("selecting and copying notes puts text on clipboard",
                       QGuiApplication.clipboard().text() == "note body",
                       QGuiApplication.clipboard().text())
            self.check("notes clipboard has custom MIME format",
                       QGuiApplication.clipboard().mimeData().hasFormat("application/x-ctod-notes"))
        self.run_step("copy notes from list", copy_notes)

    def phase_address_list(self):
        def open_address_list():
            self.click(self.find("moreButton"))
            self.wait(300)
            item = self.find("addressListItem")
            self.check("more menu has address list and localized",
                       item is not None
                       and self.expect_localized("Address list", item.property("text")),
                       None if item is None else item.property("text"))
            if item is not None:
                self.emit(item, "triggered")
            self.wait(400)
            page = self.page()
            self.check("address list shown", page.property("subList") == "address")
            self.check("date view hidden in address list",
                       self.find("dateView").property("visible") is False)
            titles = self.list_titles(self.find("addressList"))
            self.check("address list only has address entries",
                       set(titles) == {"Office", "Place no spot"}, titles)
            close_button = self.find("addressListCloseButton")
            self.check("address list close button localized and round top-right",
                       close_button.property("visible") is True
                       and close_button.property("width") == 40
                       and close_button.property("x") > self.window.property("width") / 2,
                       (close_button.property("x"), close_button.property("width")))
            title = self.find("addressListTitle")
            self.check("address list title localized",
                       self.expect_localized("Address list", title.property("text")),
                       title.property("text"))
            self.screenshot("02-address-list")
        self.run_step("open address list", open_address_list)

        def address_navigation():
            view = self.find("addressList")
            office = self.delegate(view, "Office")
            no_spot = self.delegate(view, "Place no spot")
            self.check("address delegates found", office is not None and no_spot is not None)
            if office is None or no_spot is None:
                return
            button = office.findChild(QObject, "navigateButton")
            self.check("address with location shows navigation button",
                       button.property("visible") is True)
            expanded_before = office.property("expanded")
            self.click(button)
            self.wait(150)
            self.check("navigation arrow opens map link with location",
                       self.amap.navigated == ["Main Street 1"], self.amap.navigated)
            self.check("clicking navigation does not collapse row",
                       office.property("expanded") == expanded_before)
            no_button = no_spot.findChild(QObject, "navigateButton")
            self.check("address without location has no navigation button",
                       no_button.property("visible") is False)
            self.check("address rows reorderable", office.property("reorderable") is True)
        self.run_step("address navigation", address_navigation)

        def add_address():
            self.click(self.find("addButton"))
            self.wait(500)
            page = self.detail()
            self.check("add from address list opens address details",
                       page is not None and page.property("address") is True
                       and page.property("diary") is False)
            if page is None:
                return
            self.check("new address hides type switches and opens location",
                       self.find("typeRowCard").property("visible") is False
                       and self.find("locationRow").property("visible") is False
                       and self.find("locationField").property("visible") is True)
            page.setProperty("titleText", "New place")
            page.setProperty("locationText", "Park Avenue")
            self.wait(100)
            self.click(self.find("saveButton"))
            self.wait(500)
            self.check("new address saved", self.detail() is None)
            titles = self.list_titles(self.find("addressList"))
            self.check("new address listed", "New place" in titles, titles)
            saved = next(t for t in self.model.todos() if t.title == "New place")
            self.check("saved address stores location",
                       bool(saved.address) and saved.location == "Park Avenue")
            self.ids["new_address"] = saved.id
            self.click(self.find("addressListCloseButton"))
            self.wait(300)
        self.run_step("add address entry", add_address)

        def sublist_close_button():
            self.click(self.find("moreButton"))
            self.wait(250)
            self.emit(self.find("diaryListItem"), "triggered")
            self.wait(350)
            page = self.page()
            self.check("diary list opens from menu", page.property("subList") == "diary")
            close_button = self.find("addressListCloseButton")
            self.check("diary list close button visible top-right",
                       close_button.property("visible") is True
                       and close_button.property("x") > self.window.property("width") / 2)
            self.click(close_button)
            self.wait(300)
            self.check("close button returns to date view", page.property("subList") == "")
        self.run_step("diary list close button", sublist_close_button)

    def phase_diary_list(self):
        def open_diary():
            self.click(self.find("moreButton"))
            self.wait(250)
            self.emit(self.find("diaryListItem"), "triggered")
            self.wait(350)
            page = self.page()
            self.check("diary list shown", page.property("subList") == "diary"
                       and self.find("diaryList").property("visible") is True)
            title = self.find("addressListTitle")
            self.check("diary list title localized",
                       self.expect_localized("Diary list", title.property("text")),
                       title.property("text"))
            titles = self.list_titles(self.find("diaryList"))
            self.check("diary list has only diary entries and sorted by diary date",
                       titles == ["Diary today", "Diary old"], titles)
        self.run_step("open diary list", open_diary)

        def diary_columns():
            view = self.find("diaryList")
            today_row = self.delegate(view, "Diary today")
            old_row = self.delegate(view, "Diary old")
            self.check("diary rows found", today_row is not None and old_row is not None)
            if today_row is None or old_row is None:
                return
            self.check("diary row shows day column", today_row.property("showDay") is True
                       and today_row.findChild(QObject, "timeColumn").property("visible") is True)
            expected_day = self.today.strftime("%Y/") + f"{self.today.month}/{self.today.day}"
            start_label = today_row.findChild(QObject, "startTimeLabel")
            self.check("diary day label shows the diary date",
                       start_label.property("text") == expected_day,
                       (start_label.property("text"), expected_day))
            created = self.repo.get(self.ids["diary_today"]).created_at[11:16]
            end_label = today_row.findChild(QObject, "endTimeLabel")
            self.check("diary written today shows creation time",
                       end_label.property("text") == created,
                       (end_label.property("text"), created))
            old_end = old_row.findChild(QObject, "endTimeLabel")
            self.check("diary written for another day shows 00:00",
                       old_end.property("text") == "00:00", old_end.property("text"))
            self.check("diary list not reorderable",
                       today_row.property("reorderable") is False)
        self.run_step("diary columns and ordering", diary_columns)

        def add_diary():
            self.click(self.find("addButton"))
            self.wait(500)
            page = self.detail()
            self.check("add from diary list opens diary details",
                       page is not None and page.property("diary") is True)
            if page is None:
                return
            self.check("new diary has fixed type and only date",
                       self.find("typeRowCard").property("visible") is False
                       and self.find("dateRow").property("visible") is True
                       and self.find("timeRow").property("visible") is False
                       and self.find("alarmRow").property("visible") is False
                       and self.find("repeatRow").property("visible") is False)
            page.setProperty("titleText", "New diary")
            page.setProperty("selectedDate", QDate(self.tomorrow.year, self.tomorrow.month,
                                                  self.tomorrow.day))
            self.wait(150)
            self.click(self.find("saveButton"))
            self.wait(500)
            self.check("new diary saved", self.detail() is None)
            titles = self.list_titles(self.find("diaryList"))
            self.check("new diary with future date sorted first",
                       titles[0] == "New diary" and "Diary today" in titles, titles)
            saved = next(t for t in self.model.todos() if t.title == "New diary")
            self.ids["new_diary"] = saved.id
            self.qml(self.window, "openDetail", saved.id, "", "")
            self.wait(400)
            page = self.detail()
            self.check("editing diary keeps fixed type and date only",
                       page is not None and page.property("diary") is True
                       and self.find("typeRowCard").property("visible") is False
                       and self.find("timeRow").property("visible") is False)
            self.click(self.find("cancelButton"))
            self.wait(300)
            self.click(self.find("addressListCloseButton"))
            self.wait(250)
        self.run_step("add diary entry", add_diary)

    def phase_carried_and_locked(self):
        def select_yesterday():
            self.select_day(self.yesterday)
            titles = self.list_titles(self.find("dayList"))
            self.check("yesterday view has carried and locked rows",
                       "Carried task" in titles and "Old done" in titles, titles)
            self.screenshot("03-yesterday")
        self.run_step("select yesterday", select_yesterday)

        def carried_row():
            view = self.find("dayList")
            row = self.delegate(view, "Carried task")
            self.check("carried row found", row is not None)
            if row is None:
                return
            self.check("carried row marked carried", row.property("carried") is True)
            self.check("carried row shows carried tag",
                       row.findChild(QObject, "carriedTag").property("visible") is True)
            done = row.findChild(QObject, "doneButton")
            self.check("carried completion button disabled", done.property("enabled") is False)
            delete_icon = None
            for child in done.findChildren(QObject):
                if child.property("name") == "delete":
                    delete_icon = child
                    break
            self.check("carried row shows trash-can icon",
                       delete_icon is not None and delete_icon.property("visible") is True)
            self.swipe_left(row)
            edit_action = self.find_visual(row, "editAction")
            copy_action = self.find_visual(row, "copyAction")
            delete_action = self.find_visual(row, "deleteAction")
            self.check("carried swipe has only copy and delete",
                       edit_action is not None and copy_action is not None
                       and delete_action is not None
                       and edit_action.parentItem().property("visible") is False
                       and copy_action.parentItem().property("visible") is True
                       and delete_action.parentItem().property("visible") is True)
            self.check("carried swipe actions localized labels",
                       self.expect_localized("Copy", copy_action.property("text"))
                       and self.expect_localized("Delete", delete_action.property("text")),
                       (copy_action.property("text"), delete_action.property("text")))
        self.run_step("carried row", carried_row)

        def locked_row_copy():
            view = self.find("dayList")
            row = self.delegate(view, "Old done")
            self.check("locked old done row found", row is not None)
            if row is None:
                return
            self.check("old completed row locked and done",
                       row.property("locked") is True and row.property("done") is True)
            self.check("locked row completion button disabled",
                       row.findChild(QObject, "doneButton").property("enabled") is False)
            self.swipe_left(row)
            edit_action = self.find_visual(row, "editAction")
            copy_action = self.find_visual(row, "copyAction")
            self.check("locked swipe action says View and has Copy",
                       edit_action is not None and copy_action is not None
                       and self.expect_localized("View", edit_action.property("text"))
                       and copy_action.parentItem().property("visible") is True,
                       None if edit_action is None else edit_action.property("text"))
            history = row.findChild(QObject, "historyLabel")
            self.check("completed row history has created, completed and modified",
                       len(history.property("text").split("  ")) == 3,
                       history.property("text"))
            before = len(self.model.todos())
            # Open the row's copy dialog through its swipe action signal.
            self.emit(row, "copyRequested")
            self.wait(350)
            dialog = self.find("copyDialog")
            self.check("copy dialog opens for locked row", dialog is not None
                       and dialog.property("visible") is True)
            if dialog is not None:
                self.click(self.find("saveCopyButton"))
                self.wait(450)
            self.check("locked todo copied to today",
                       len(self.model.todos()) == before + 1)
            copy = next((t for t in self.model.todos() if t.title == "Old done"
                         and t.due_date == self.today.isoformat()), None)
            self.check("copy is due today and not completed",
                       copy is not None and not copy.done, None if copy is None else copy.id)
            if copy is not None:
                self.ids["old_copy"] = copy.id
        self.run_step("locked row and copy", locked_row_copy)

        def carried_copy_today():
            self.select_day(self.today)
            view = self.find("dayList")
            rows = [row for row in self.delegates(view) if row.property("title") == "Carried task"]
            self.check("carried copy is in today's list", len(rows) == 1)
            if not rows:
                return
            row = rows[0]
            start_label = row.findChild(QObject, "startTimeLabel")
            self.check("today's carried copy starts at 09:00",
                       start_label.property("text") == "09:00",
                       start_label.property("text"))
            self.check("today's carried copy created at 09:00",
                       "09:00" in row.property("createdAt"), row.property("createdAt"))
            self.check("today's copy is unlocked", row.property("locked") is False
                       and row.property("carried") is False)
        self.run_step("today's carried copy", carried_copy_today)

    def phase_swipe_and_trash(self):
        def swipe_delete():
            view = self.find("dayList")
            row = self.delegate(view, "Plain task")
            if row is None:
                self.check("plain task row found for delete", False)
                return
            self.swipe_left(row)
            strip = self.find_visual(row, "swipeActionsClip")
            self.check("left swipe reveals swipe actions",
                       strip is not None and strip.property("width") > 0,
                       None if strip is None else strip.property("width"))
            self.screenshot("04-left-swipe")
            delete_action = self.find_visual(row, "deleteAction")
            if delete_action is not None:
                self.mouse_click(delete_action)
            self.wait(300)
            dialog = self.find("deleteDialog")
            self.check("delete action opens confirmation", dialog.property("visible") is True)
            self.click(self.find("confirmDeleteButton"))
            self.wait(450)
            titles = self.list_titles(self.find("dayList"))
            self.check("deleted task removed from date view", "Plain task" not in titles, titles)
            self.check("deleted task is in trash", len(self.repo.list_deleted()) == 1)
        self.run_step("swipe delete to trash", swipe_delete)

        def trash_restore():
            self.qml(self.window, "showView", "trash")
            self.wait(400)
            page = self.find("trashPage")
            stack = self.stack()
            self.check("trash page opens", page is not None
                       and stack.property("depth") == 2)
            trash_list = self.find("trashList")
            self.check("trash has deleted task", trash_list.property("count") == 1)
            row = None
            for item in self.visual_walk(trash_list):
                if isinstance(item, QQuickItem) and item.property("todoId") is not None:
                    row = item
                    break
            if row is None:
                self.check("trash row found", False)
                return
            self.mouse_click(row)
            self.wait(300)
            menu = self.find("restoreMenu")
            self.check("tapping trash row opens restore menu",
                       menu.property("visible") is True)
            self.emit(self.find("restoreSameDayItem"), "triggered")
            self.wait(400)
            self.check("restored task returns to date view",
                       self.repo.list_deleted() == []
                       and any(t.title == "Plain task" for t in self.model.todos()))
            self.click(self.find("trashCloseButton"))
            self.wait(300)
            self.check("trash close returns to list", self.stack().property("depth") == 1)
        self.run_step("restore from trash", trash_restore)

        def trash_empty():
            # Delete a current task through the dialog (without a swipe gesture).
            row = self.delegate(self.find("dayList"), "Plain task")
            if row is None:
                self.check("row for empty trash test", False)
                return
            self.emit(row, "deleteRequested")
            self.wait(300)
            self.click(self.find("confirmDeleteButton"))
            self.wait(400)
            self.qml(self.window, "showView", "trash")
            self.wait(350)
            empty_button = self.find("emptyTrashButton")
            self.check("trash clear all button enabled",
                       empty_button.property("enabled") is True)
            self.click(empty_button)
            self.wait(300)
            dialog = self.find("emptyTrashDialog")
            self.check("empty trash confirmation opens", dialog.property("visible") is True)
            self.click(self.find("confirmEmptyTrashButton"))
            self.wait(400)
            self.check("trash emptied permanently",
                       self.repo.list_deleted() == [] and self.trash.rowCount() == 0)
            self.click(self.find("trashCloseButton"))
            self.wait(300)
        self.run_step("empty trash", trash_empty)

        def hidden_completed_delay():
            self.click(self.find("hideCompletedToggle"))
            self.wait(200)
            view = self.find("dayList")
            row = self.delegate(view, "Edited task")
            if row is None:
                self.check("row for hidden completed delay", False)
                return
            todo_id = row.property("todoId")
            done_button = row.findChild(QObject, "doneButton")
            self.click(done_button)
            self.wait(200)
            titles = self.list_titles(view)
            self.check("completing while hidden keeps row briefly",
                       "Edited task" in titles, titles)
            self.wait(1200)
            titles = self.list_titles(view)
            self.check("completed row disappears after about 0.7 seconds",
                       "Edited task" not in titles, titles)
            self.check("delayed completion saved as done",
                       self.repo.get(todo_id).done is True)
            self.click(self.find("hideCompletedToggle"))
            self.wait(300)
        self.run_step("hide completed delay", hidden_completed_delay)

    def phase_tomorrow_and_icons(self):
        def select_tomorrow():
            self.select_day(self.tomorrow)
            titles = self.list_titles(self.find("dayList"))
            self.check("tomorrow tasks listed",
                       {"T1", "T2", "T3", "Reminder task", "Span task"} <= set(titles), titles)
            self.screenshot("05-tomorrow")
        self.run_step("select tomorrow", select_tomorrow)

        def status_icons_and_times():
            view = self.find("dayList")
            reminder = self.delegate(view, "Reminder task")
            span = self.delegate(view, "Span task")
            plain = self.delegate(view, "T1")
            self.check("tomorrow delegates found",
                       reminder is not None and span is not None and plain is not None)
            if reminder is None or span is None or plain is None:
                return
            # Expand rows to show status icons and history.
            self.mouse_click(reminder.findChild(QObject, "titleRow"))
            self.wait(250)
            self.check("reminder row expanded after click", reminder.property("expanded") is True)
            alarm = reminder.findChild(QObject, "alarmIcon")
            repeat = reminder.findChild(QObject, "repeatIcon")
            location = reminder.findChild(QObject, "locationIcon")
            self.check("alarm/repeat/location icons visible when set",
                       alarm.property("visible") is True and repeat.property("visible") is True
                       and location.property("visible") is True)
            self.check("status icons are blue",
                       QColor(alarm.property("iconColor")).name() == "#007aff"
                       and QColor(repeat.property("iconColor")).name() == "#007aff")
            plain_expanded = plain.property("expanded")
            if not plain_expanded:
                self.mouse_click(plain.findChild(QObject, "titleRow"))
                self.wait(200)
            self.check("row without alarm/repeat shows no icons",
                       plain.findChild(QObject, "alarmIcon").property("visible") is False
                       and plain.findChild(QObject, "repeatIcon").property("visible") is False)
            start_label = span.findChild(QObject, "startTimeLabel")
            end_label = span.findChild(QObject, "endTimeLabel")
            self.check("time column shows start and end times",
                       start_label.property("text") == "10:00"
                       and end_label.property("text") == "11:30"
                       and bool(end_label.property("visible")),
                       (start_label.property("text"), end_label.property("text"),
                        end_label.property("visible")))
            self.check("no today/earlier/future tags or delay tags on rows",
                       reminder.findChild(QObject, "timeTag") is None
                       and reminder.findChild(QObject, "delayTag") is None)
        self.run_step("status icons and time column", status_icons_and_times)

    def phase_reorder(self):
        def drag_reorder():
            view = self.find("dayList")
            before = self.list_titles(view)
            t1 = self.delegate(view, "T1")
            t3 = self.delegate(view, "T3")
            if t1 is None or t3 is None:
                self.check("rows for drag found", False)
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
                       [t.title for t in self.repo.list() if t.due_date == self.tomorrow.isoformat()][0]
                       == after[0])
            self.screenshot("06-after-drag")
        self.run_step("drag reorder", drag_reorder)

        def reorder_after_time_edit():
            view = self.find("dayList")
            before = self.list_titles(view)
            t1 = next(t for t in self.model.todos() if t.title == "T1")
            self.qml(self.window, "openDetail", t1.id, "", "")
            self.wait(500)
            page = self.detail()
            if page is None:
                self.check("detail page for time edit", False)
                return
            page.setProperty("hasSpan", True)
            page.setProperty("startHour", 7)
            page.setProperty("startMinute", 0)
            page.setProperty("endHour", 8)
            page.setProperty("endMinute", 0)
            self.wait(100)
            self.click(self.find("saveButton"))
            self.wait(450)
            todo = self.repo.get(t1.id)
            self.check("times saved from details page",
                       todo.start_time == "07:00" and todo.end_time == "08:00",
                       (todo.start_time, todo.end_time))
            self.check("time change does not reorder date view",
                       self.list_titles(view) == before,
                       (before, self.list_titles(view)))
        self.run_step("time edit keeps order", reorder_after_time_edit)

    def phase_shortcuts_and_menus(self):
        def sublist_shortcuts():
            self.focus_window()
            page = self.page()
            QTest.keyClick(self.window, Qt.Key_A, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+A opens address list", page.property("subList") == "address",
                       page.property("subList"))
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
            self.check("Esc closes address list", page.property("subList") == "")
            QTest.keyClick(self.window, Qt.Key_D, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+D opens diary list", page.property("subList") == "diary",
                       page.property("subList"))
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
            self.check("Esc closes diary list", page.property("subList") == "")
            QTest.keyClick(self.window, Qt.Key_T, Qt.ControlModifier)
            self.wait(300)
            self.check("Ctrl+T opens trash", self.stack().property("depth") == 2)
            QTest.keyClick(self.window, Qt.Key_T, Qt.ControlModifier)
            self.wait(250)
            self.check("Ctrl+T does not open trash twice",
                       self.stack().property("depth") == 2)
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(250)
            self.check("Esc closes trash", self.stack().property("depth") == 1)
            QTest.keyClick(self.window, Qt.Key_M, Qt.ControlModifier)
            self.wait(250)
            self.check("Ctrl+M returns to date view", page.property("subList") == "")
        self.run_step("view shortcuts", sublist_shortcuts)

        def shortcut_disabled_in_detail():
            t2 = next(t for t in self.model.todos() if t.title == "T2")
            self.qml(self.window, "openDetail", t2.id, "", "")
            self.wait(450)
            page = self.page()
            self.window.requestActivate()
            QTest.keyClick(self.window, Qt.Key_A, Qt.ControlModifier)
            self.wait(250)
            self.check("Ctrl+A does not switch view while editing",
                       self.detail() is not None and page.property("subList") == "")
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(350)
            self.check("Esc closes details page", self.detail() is None)
        self.run_step("shortcuts disabled in detail", shortcut_disabled_in_detail)

        def edit_hovered_shortcut():
            view = self.find("dayList")
            row = self.delegate(view, "T2")
            if row is None:
                self.check("row for Ctrl+E", False)
                return
            title = row.findChild(QObject, "titleRow")
            point = self.center(title)
            QTest.mouseMove(self.window, point.toPoint())
            self.wait(350)
            page = self.page()
            hovered = page.property("hoveredRow")
            self.check("hover sets hovered row", hovered is not None)
            self.window.requestActivate()
            QTest.keyClick(self.window, Qt.Key_E, Qt.ControlModifier)
            self.wait(500)
            detail = self.detail()
            self.check("Ctrl+E opens hovered row in details",
                       detail is not None
                       and self.find("titleField").property("text") == "T2",
                       None if detail is None else self.find("titleField").property("text"))
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(300)
        self.run_step("edit hovered row", edit_hovered_shortcut)

        def menu_items_and_login_dialog():
            self.click(self.find("moreButton"))
            self.wait(300)
            login = self.find("loginItem")
            about = self.find("aboutItem")
            self.check("more menu has login above about",
                       login is not None and about is not None
                       and login.property("y") < about.property("y"),
                       None if login is None else (login.property("y"),
                                                   about.property("y") if about else None))
            self.check("login and about labels localized",
                       self.expect_localized("Login\u2026", login.property("text"))
                       and self.expect_localized("About", about.property("text")),
                       (login.property("text"), about.property("text")))
            self.check("more menu has no filter, sort or old address view entries",
                       self.find("filterMenu") is None and self.find("sortMenu") is None
                       and self.find("addressViewItem") is None
                       and self.find("diaryViewItem") is None)
            self.check("more menu has no motto item", self.find("mottoItem") is None)
            self.emit(about, "triggered")
            self.wait(300)
            about_dialog = self.find("aboutDialog")
            self.check("about dialog opens with version and author",
                       about_dialog.property("visible") is True
                       and bool(self.find("aboutVersion").property("text"))
                       and bool(self.find("aboutAuthor").property("text")))
            self.click(self.find("aboutOkButton"))
            self.wait(250)
            self.click(self.find("moreButton"))
            self.wait(250)
            self.emit(self.find("loginItem"), "triggered")
            self.wait(350)
            dialog = self.find("loginDialog")
            self.check("login dialog opens from menu", dialog.property("visible") is True)
            self.check("login fields present with default port 8080",
                       self.find("syncHostField") is not None
                       and self.find("syncPortField").property("text") == "8080"
                       and self.find("syncUserField") is not None
                       and self.find("syncPasswordField") is not None)
            self.click(self.find("syncCloseButton"))
            self.wait(300)
            self.check("login dialog closes", dialog.property("visible") is False)
        self.run_step("menu and login dialog", menu_items_and_login_dialog)

        def language_menu():
            self.click(self.find("moreButton"))
            self.wait(250)
            language_menu = self.find("languageMenu")
            languages = self.language.property("languages")
            self.check("language menu has both languages",
                       language_menu is not None
                       and len(languages) == 2
                       and sorted(entry["code"] for entry in languages) == ["en", "zh_CN"]
                       and self.expect_localized("Language", language_menu.property("title")),
                       (languages, language_menu.property("title") if language_menu else None))
            self.check("current language is selected in the UI",
                       self.language.property("effectiveLanguage") == self.lang)
            other = "en" if self.lang == "zh_CN" else "zh_CN"
            self.language.setProperty("language", other)
            self.wait(350)
            self.check("language switch updates manager",
                       self.language.property("effectiveLanguage") == other,
                       self.language.property("effectiveLanguage"))
            login_text = self.find("loginItem").property("text")
            self.check("language switch retranslates QML",
                       self.expect_localized_for(other, "Login\u2026", login_text), login_text)
            self.language.setProperty("language", self.lang)
            self.wait(350)
            self.check("language switched back",
                       self.language.property("effectiveLanguage") == self.lang)
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait(200)
        self.run_step("language menu", language_menu)

        def test_mode_toggle():
            self.click(self.find("moreButton"))
            self.wait(200)
            self.emit(self.find("aboutItem"), "triggered")
            self.wait(250)
            dialog = self.find("aboutDialog")
            if dialog.property("visible") is not True:
                self.qml(dialog, "openDialog")
                self.wait(200)
            for _ in range(5):
                self.qml(dialog, "versionTapped")
                self.wait(40)
            for _ in range(10):
                if self.model.property("testMode") is True:
                    break
                self.wait(50)
            self.check("tapping version five times turns on test mode",
                       self.model.property("testMode") is True
                       and self.find("testModeTag").property("visible") is True,
                       (self.model.property("testMode"), self.find("testModeTag").property("visible")))
            self.click(self.find("aboutOkButton"))
            self.wait(250)
            self.model.setProperty("testMode", False)
            self.wait(150)
            self.check("test mode tag hides when off",
                       self.find("testModeTag").property("visible") is False)
        self.run_step("test mode toggle", test_mode_toggle)

        def tray_source():
            main_qml = (ROOT / "qml" / "common" / "Main.qml").read_text(encoding="utf-8")
            tray_qml = ROOT / "qml" / "platform" / "windows" / "TrayIcon.qml"
            self.check("tray icon loads from qml/platform/windows",
                       "../platform/windows/TrayIcon.qml" in main_qml and tray_qml.is_file())
        self.run_step("tray loader source", tray_source)

    def expect_localized_for(self, lang, source, actual):
        if lang == "zh_CN":
            return actual != source and any("\u4e00" <= ch <= "\u9fff" for ch in actual)
        return actual == source

    def phase_image_viewer(self):
        def viewer_copy():
            image_path = self.tmp / "picture.png"
            image = QImage(8, 8, QImage.Format_RGB32)
            image.fill(QColor("#FF0000"))
            image.save(str(image_path))
            viewer = self.find("imageViewer")
            self.qml(viewer, "show", QUrl.fromLocalFile(str(image_path)))
            self.wait(400)
            self.check("image viewer opens", viewer.property("opened") is True)
            rect = self.window.contentItem()
            point = QPointF(rect.width() / 2, rect.height() / 2).toPoint()
            QTest.mouseClick(self.window, Qt.RightButton, Qt.NoModifier, point)
            self.wait(350)
            menu = self.find("imageMenu")
            self.check("right click in image viewer shows copy menu",
                       menu.property("visible") is True)
            item = self.find("copyImageItem")
            self.check("image copy menu text localized",
                       self.expect_localized("Copy", item.property("text")),
                       item.property("text"))
            self.emit(item, "triggered")
            self.wait(300)
            self.check("image copied to clipboard",
                       QGuiApplication.clipboard().mimeData().hasImage())
            self.click(self.find("closeImageButton"))
            self.wait(250)
            self.check("image viewer closes", viewer.property("opened") is False)
        self.run_step("image viewer right click copy", viewer_copy)

    def phase_calendar_again(self):
        def show_calendar_and_menu():
            toggle = self.find("calendarToggle")
            was_shown = self.find("dayCalendar").property("visible")
            self.click(toggle)
            self.wait(300)
            if was_shown:
                self.click(toggle)
                self.wait(300)
            self.check("calendar can be shown again at end",
                       self.find("dayCalendar").property("visible") is True,
                       (was_shown, self.find("dayCalendar").property("visible")))
            self.click(self.find("moreButton"))
            self.wait(250)
            amap = self.find("amapKeyItem")
            self.check("amap key menu visible when service exists",
                       amap is not None and amap.property("visible") is True)
            self.emit(amap, "triggered")
            self.wait(300)
            dialog = self.find("amapDialog")
            self.check("amap key dialog opens with fields",
                       dialog.property("visible") is True
                       and self.find("amapKeyField") is not None
                       and self.find("amapSecretField") is not None)
            self.find("amapKeyField").setProperty("text", "key")
            self.find("amapSecretField").setProperty("text", "secret")
            self.click(self.find("saveAmapKeyButton"))
            self.wait(300)
            self.check("amap key saved through dialog",
                       self.amap.property("key") == "key"
                       and self.amap.property("secret") == "secret")
            self.screenshot("07-final-date-view")
        self.run_step("calendar and amap dialog at end", show_calendar_and_menu)


def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else "zh_CN"
    if lang not in ("zh_CN", "en"):
        print("usage: python tests/ui/ui_full_test.py [zh_CN|en]", file=sys.stderr)
        return 2
    test = UiTest(lang)
    return test.run()


if __name__ == "__main__":
    sys.exit(main())
