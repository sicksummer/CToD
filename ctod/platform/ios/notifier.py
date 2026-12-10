"""Reminders on iOS: local notifications via UNUserNotificationCenter."""

import logging
from datetime import datetime

from ...common.reminders import Notifier, notification_body, notification_tag
from ...common.storage import Todo
from .objc_bridge import import_rubicon

log = logging.getLogger(__name__)


class IosNotifier(Notifier):
    """Local notifications via UNUserNotificationCenter, called through rubicon-objc.

    Not verified on a device. rubicon-objc must be copied into the project
    directory before running pyside6-ios-deploy (see PLAT.md).
    """

    def __init__(self):
        objc = import_rubicon()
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
        content.body = notification_body(todo, when)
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
            notification_tag(todo.id), content=content, trigger=trigger
        )
        # Adding a request with an existing identifier replaces it.
        self._center.addNotificationRequest(request, withCompletionHandler=None)

    def cancel(self, todo_id: int) -> None:
        ids = self._objc.ObjCClass("NSArray").arrayWithObject(notification_tag(todo_id))
        self._center.removePendingNotificationRequestsWithIdentifiers(ids)

    def cancel_all(self) -> None:
        self._center.removeAllPendingNotificationRequests()
