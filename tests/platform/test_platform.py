import sys

from ctod.common.reminders import Notifier
from ctod.platform import create_notifier, is_android
from ctod.platform.android.notifier import AndroidNotifier


def test_is_android_needs_the_p4a_environment(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("ANDROID_ARGUMENT", raising=False)
    assert not is_android()
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/user/0/org.ctod.ctod/files/app")
    assert is_android()


def test_is_android_uses_the_platform_name_of_newer_python(monkeypatch):
    # CPython 3.13+ reports "android" (PEP 738), without the p4a environment variables.
    monkeypatch.setattr(sys, "platform", "android")
    monkeypatch.delenv("ANDROID_ARGUMENT", raising=False)
    assert is_android()


def test_create_notifier_is_the_android_notifier_on_android(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "android")
    assert isinstance(create_notifier(data_dir=tmp_path), AndroidNotifier)


def test_create_notifier_needs_a_data_folder_on_android(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/user/0/org.ctod.ctod/files/app")
    assert type(create_notifier()).__name__ == Notifier.__name__
