"""Reminders on Windows: scheduled toast notifications via windows-toasts (WinRT)."""

import logging
from datetime import datetime

from ...common.reminders import Notifier, notification_body, notification_tag
from ...common.storage import Todo
from .app_id import APP_ID, APP_NAME, make_app_id_known, register_app_id, remove_legacy_app_id

log = logging.getLogger(__name__)


class WindowsNotifier(Notifier):
    """Scheduled toast notifications via windows-toasts (WinRT)."""

    def __init__(self, icon: str = ""):
        from windows_toasts import InteractableWindowsToaster

        register_app_id(icon)
        try:
            remove_legacy_app_id()
        except Exception:
            log.exception("could not clean up legacy notifications")
        self._toaster = InteractableWindowsToaster(APP_NAME, APP_ID)
        try:
            make_app_id_known(self._toaster)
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

        toast = Toast([("!!! " if todo.urgent else "") + todo.title, notification_body(todo, when)])
        toast.tag = notification_tag(todo.id)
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
        tag = notification_tag(todo_id)
        notifier = self._toaster.toastNotifier
        for scheduled in notifier.get_scheduled_toast_notifications():
            if scheduled.tag == tag:
                notifier.remove_from_schedule(scheduled)

    def cancel_all(self) -> None:
        self._toaster.clear_scheduled_toasts()
