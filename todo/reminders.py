"""Reminder notifications for todos with an alarm.

A todo's alarm is on when it has a time: it is reminded at due_date + due_time,
unless it is done or the time has passed. A date alone (every new todo has one) does not remind. Platform notifiers schedule the
notification with the OS, so it fires even when the app is not running.
"""

import json
import logging
import os
import sys
from datetime import date, datetime, time
from functools import partial
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QModelIndex, QObject

from .notes import plain_text
from .storage import Todo

log = logging.getLogger(__name__)

APP_ID = "CToD.CToD"
APP_NAME = "CToD"
LEGACY_APP_ID = "TodoApp.TodoApp"  # used before the app was renamed


def is_android() -> bool:
    """Android: sys.platform is "android" since Python 3.13 (PEP 738); builds made by
    python-for-android before that report "linux" with ANDROID_ARGUMENT in the environment."""
    if sys.platform == "android":
        return True
    return sys.platform == "linux" and "ANDROID_ARGUMENT" in os.environ


def reminder_time(todo: Todo) -> Optional[datetime]:
    if not todo.due_date or not todo.due_time:
        return None
    return datetime.combine(date.fromisoformat(todo.due_date), time.fromisoformat(todo.due_time))


class Notifier:
    """Schedules OS notifications; this base class does nothing (unsupported platform)."""

    def schedule(self, todo: Todo, when: datetime) -> None:
        pass

    def cancel(self, todo_id: int) -> None:
        pass

    def cancel_all(self) -> None:
        pass


def _tag(todo_id: int) -> str:
    return f"todo-{todo_id}"


def _body(todo: Todo, when: datetime) -> str:
    parts = [when.strftime("%Y-%m-%d %H:%M")]
    if todo.location:
        parts.append(todo.location)
    notes = plain_text(todo.notes)
    if notes:
        parts.append(notes)
    return "\n".join(parts)


class WindowsNotifier(Notifier):
    """Scheduled toast notifications via windows-toasts (WinRT)."""

    def __init__(self, icon: str = ""):
        from windows_toasts import InteractableWindowsToaster

        _register_app_id(icon)
        try:
            _remove_legacy_app_id()
        except Exception:
            log.exception("could not clean up legacy notifications")
        self._toaster = InteractableWindowsToaster(APP_NAME, APP_ID)
        try:
            _make_app_id_known(self._toaster)
        except Exception:
            log.exception("could not register the app with the notification platform")

    def schedule(self, todo: Todo, when: datetime) -> None:
        from windows_toasts import (
            AudioSource,
            Toast,
            ToastAudio,
            ToastDuration,
            ToastScenario,
            ToastSystemButton,
            ToastSystemButtonAction,
        )

        toast = Toast([("!!! " if todo.urgent else "") + todo.title, _body(todo, when)])
        toast.tag = _tag(todo.id)
        toast.group = "todo"
        if todo.urgent:
            # Alarm scenario keeps the toast on screen with a looping sound until dismissed;
            # Windows only honours it when the toast has a button.
            toast.scenario = ToastScenario.Alarm
            toast.audio = ToastAudio(AudioSource.Alarm, looping=True)
            toast.duration = ToastDuration.Long
            toast.AddAction(ToastSystemButton(ToastSystemButtonAction.Dismiss))
        self.cancel(todo.id)
        self._toaster.schedule_toast(toast, when)

    def cancel(self, todo_id: int) -> None:
        tag = _tag(todo_id)
        notifier = self._toaster.toastNotifier
        for scheduled in notifier.get_scheduled_toast_notifications():
            if scheduled.tag == tag:
                notifier.remove_from_schedule(scheduled)

    def cancel_all(self) -> None:
        self._toaster.clear_scheduled_toasts()


def _register_app_id(icon: str = "") -> None:
    """Register the AppUserModelID so toasts show "CToD" and its icon as their source (per user,
    no admin)."""
    import winreg

    key_path = rf"Software\Classes\AppUserModelId\{APP_ID}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        if icon:
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, icon)
        else:
            try:
                winreg.DeleteValue(key, "IconUri")
            except FileNotFoundError:
                pass


def use_own_taskbar_button() -> None:
    """Windows: give the app's windows their own taskbar button, showing the window icon, instead of
    grouping them under python.exe (when run from source). Call before showing a window."""
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        log.exception("could not set the app ID")


def _make_app_id_known(toaster) -> None:
    """Windows silently drops scheduled toasts of an app ID that has never shown a toast (its
    notification settings do not exist yet). Show one without a popup, then remove it again."""
    try:
        toaster.toastNotifier.setting
        return  # already known to the notification platform
    except OSError:
        pass
    from windows_toasts import Toast
    from winrt.windows.ui.notifications import ToastNotificationManager

    toast = Toast([APP_NAME], suppress_popup=True)
    toast.tag, toast.group = "ctod-init", "init"
    toaster.show_toast(toast)
    ToastNotificationManager.history.remove_grouped_tag_with_id(toast.tag, toast.group, APP_ID)


def _remove_legacy_app_id() -> None:
    """Drop reminders scheduled under the pre-rename app ID (they are rescheduled under the new one)."""
    import winreg

    from winrt.windows.ui.notifications import ToastNotificationManager

    key_path = rf"Software\Classes\AppUserModelId\{LEGACY_APP_ID}"
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path).Close()
    except FileNotFoundError:
        return
    notifier = ToastNotificationManager.create_toast_notifier_with_id(LEGACY_APP_ID)
    for scheduled in notifier.get_scheduled_toast_notifications():
        notifier.remove_from_schedule(scheduled)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)


class IosNotifier(Notifier):
    """Local notifications via UNUserNotificationCenter, called through rubicon-objc.

    Not verified on a device. rubicon-objc must be copied into the project
    directory before running pyside6-ios-deploy (see README).
    """

    def __init__(self):
        objc = _import_rubicon()
        objc.runtime.load_library("UserNotifications")
        self._objc = objc
        self._center = objc.ObjCClass("UNUserNotificationCenter").currentNotificationCenter()
        alert, sound, badge = 1 << 2, 1 << 1, 1 << 0

        def on_authorized(granted: bool, error: objc.ObjCInstance) -> None:
            log.info("notification permission granted: %s", granted)

        # Keep a reference so the block outlives the asynchronous call.
        self._auth_block = objc.Block(on_authorized, None, bool, objc.ObjCInstance)
        self._center.requestAuthorizationWithOptions(
            alert | sound | badge, completionHandler=self._auth_block
        )

    def schedule(self, todo: Todo, when: datetime) -> None:
        objc = self._objc
        content = objc.ObjCClass("UNMutableNotificationContent").alloc().init()
        content.title = ("!!! " if todo.urgent else "") + todo.title
        content.body = _body(todo, when)
        content.sound = objc.ObjCClass("UNNotificationSound").defaultSound
        if todo.urgent:
            # Takes effect only with the Time Sensitive Notifications capability; otherwise ignored.
            content.interruptionLevel = 2  # UNNotificationInterruptionLevelTimeSensitive

        components = objc.ObjCClass("NSDateComponents").alloc().init()
        components.year, components.month, components.day = when.year, when.month, when.day
        components.hour, components.minute = when.hour, when.minute
        trigger = objc.ObjCClass("UNCalendarNotificationTrigger").triggerWithDateMatchingComponents(
            components, repeats=False
        )
        request = objc.ObjCClass("UNNotificationRequest").requestWithIdentifier(
            _tag(todo.id), content=content, trigger=trigger
        )
        # Adding a request with an existing identifier replaces it.
        self._center.addNotificationRequest(request, withCompletionHandler=None)

    def cancel(self, todo_id: int) -> None:
        ids = self._objc.ObjCClass("NSArray").arrayWithObject(_tag(todo_id))
        self._center.removePendingNotificationRequestsWithIdentifiers(ids)

    def cancel_all(self) -> None:
        self._center.removeAllPendingNotificationRequests()


class AndroidNotifier(Notifier):
    """Reminders on Android, through the Java code in android/src.

    The schedule is mirrored to ``reminders.json`` in the app data folder (the same folder as
    the database, which is the app's files dir). The activity turns every entry into an
    AlarmManager alarm and ReminderReceiver posts the notification when an alarm fires, so
    reminders also arrive while the app is not running.
    """

    FILE_NAME = "reminders.json"

    def __init__(self, directory: Path):
        self._path = Path(directory) / self.FILE_NAME
        # todo id -> (epoch milliseconds, title, body)
        self._entries = {}

    def schedule(self, todo: Todo, when: datetime) -> None:
        self._entries[todo.id] = (int(when.timestamp() * 1000), todo.title, _body(todo, when))
        self._write()

    def cancel(self, todo_id: int) -> None:
        if self._entries.pop(todo_id, None) is not None:
            self._write()

    def cancel_all(self) -> None:
        if self._entries:
            self._entries.clear()
        self._write()

    def _write(self) -> None:
        items = [{"id": todo_id, "time": when, "title": title, "body": body}
                 for todo_id, (when, title, body) in self._entries.items()]
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # Rename so the file watcher on the Java side never sees a half-written file.
            temporary = self._path.with_name(self._path.name + ".tmp")
            temporary.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError:
            log.exception("cannot write the reminder schedule")


def _import_rubicon():
    # When rubicon is copied into the app without its .dist-info, its __init__ fails to read
    # the package version; a stand-in setuptools_scm satisfies that lookup.
    import types

    added = "setuptools_scm" not in sys.modules
    if added:
        shim = types.ModuleType("setuptools_scm")
        shim.get_version = lambda *args, **kwargs: "0+vendored"
        sys.modules["setuptools_scm"] = shim
    try:
        import rubicon.objc as objc
    finally:
        if added:
            del sys.modules["setuptools_scm"]
    return objc


def create_notifier(icon: str = "", data_dir: Optional[Path] = None) -> Notifier:
    """icon: image file shown on Windows notifications (empty: the default).

    data_dir: app data folder; Android needs it to publish the reminder schedule.
    """
    factories = {"win32": lambda: WindowsNotifier(icon), "ios": IosNotifier}
    if is_android():
        if data_dir is None:
            log.warning("no data folder for the reminder schedule; reminders disabled")
            return Notifier()
        android = partial(AndroidNotifier, data_dir)
        factories["android"] = android
        factories["linux"] = android  # python-for-android builds before CPython 3.13
    factory = factories.get(sys.platform)
    if factory is None:
        return Notifier()
    try:
        return factory()
    except Exception:
        log.exception("notifications unavailable; reminders disabled")
        return Notifier()


class ReminderScheduler(QObject):
    """Keeps OS notifications in sync with the todo list model."""

    def __init__(self, model, notifier: Notifier, now: Callable[[], datetime] = datetime.now,
                 parent=None):
        super().__init__(parent)
        self._model = model
        self._notifier = notifier
        self._now = now
        model.rowsInserted.connect(self._on_rows_changed)
        model.dataChanged.connect(self._on_data_changed)
        model.rowsAboutToBeRemoved.connect(self._on_rows_removed)

    def sync_all(self) -> None:
        """Replace all scheduled notifications (e.g. at startup)."""
        self._call(self._notifier.cancel_all)
        for todo in self._model.todos():
            self.sync(todo, cancel_first=False)

    def sync(self, todo: Todo, cancel_first: bool = True) -> None:
        when = reminder_time(todo)
        # A carried-over day of a repeating todo is not reminded (the todo itself moved on).
        if when is not None and not todo.done and not todo.carried and when > self._now():
            self._call(self._notifier.schedule, todo, when)
        elif cancel_first:
            self._call(self._notifier.cancel, todo.id)

    def _on_rows_changed(self, parent: QModelIndex, first: int, last: int) -> None:
        for row in range(first, last + 1):
            self.sync(self._model.todo_at(row))

    def _on_data_changed(self, top_left: QModelIndex, bottom_right: QModelIndex, roles=()) -> None:
        self._on_rows_changed(QModelIndex(), top_left.row(), bottom_right.row())

    def _on_rows_removed(self, parent: QModelIndex, first: int, last: int) -> None:
        for row in range(first, last + 1):
            self._call(self._notifier.cancel, self._model.todo_at(row).id)

    @staticmethod
    def _call(fn, *args) -> None:
        # A failing notification backend must never break editing todos.
        try:
            fn(*args)
        except Exception:
            log.exception("reminder update failed")
