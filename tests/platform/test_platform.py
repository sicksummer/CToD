import sys

from ctod.common.reminders import Notifier
from ctod.platform import create_notifier


def test_create_notifier_is_a_noop_without_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert type(create_notifier()) is Notifier


def test_create_notifier_is_the_windows_notifier_on_windows(monkeypatch):
    class FakeWindowsNotifier:
        def __init__(self, icon=""):
            self.icon = icon

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("ctod.platform.windows.notifier.WindowsNotifier", FakeWindowsNotifier)
    notifier = create_notifier("icon.png")
    assert isinstance(notifier, FakeWindowsNotifier) and notifier.icon == "icon.png"


def test_create_notifier_falls_back_when_windows_notifications_fail(monkeypatch):
    class BrokenWindowsNotifier:
        def __init__(self, icon=""):
            raise RuntimeError("no notifications")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("ctod.platform.windows.notifier.WindowsNotifier", BrokenWindowsNotifier)
    assert type(create_notifier()) is Notifier
