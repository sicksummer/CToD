import contextlib
import sys

from ctod.platform.windows.app_id import register_app_id


class FakeRegistry:
    """The parts of winreg used to register the app ID."""
    HKEY_CURRENT_USER, REG_SZ = "HKCU", 1

    def __init__(self):
        self.values = {}

    def CreateKey(self, root, path):
        assert (root, path) == ("HKCU", r"Software\Classes\AppUserModelId\CToD.CToD")
        return contextlib.nullcontext("key")

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_app_id_registration_sets_and_clears_the_icon(monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    register_app_id(r"C:\data\icon.png")
    assert registry.values == {"DisplayName": "CToD", "IconUri": r"C:\data\icon.png"}
    register_app_id()
    register_app_id()
    assert registry.values == {"DisplayName": "CToD"}
