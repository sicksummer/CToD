"""The app's identity on Windows (AppUserModelID): the source name and icon of its notifications,
and its own taskbar button."""

import logging

log = logging.getLogger(__name__)

APP_ID = "CToD.CToD"
APP_NAME = "CToD"
LEGACY_APP_ID = "TodoApp.TodoApp"  # used before the app was renamed


def register_app_id(icon: str = "") -> None:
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
    """Give the app's windows their own taskbar button, showing the window icon, instead of
    grouping them under python.exe (when run from source). Call before showing a window."""
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        log.exception("could not set the app ID")


def make_app_id_known(toaster) -> None:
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


def remove_legacy_app_id() -> None:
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
