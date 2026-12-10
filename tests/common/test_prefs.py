from PySide6.QtCore import QSettings

from ctod.common.prefs import Preferences


def make(tmp_path):
    return Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))


def test_defaults(tmp_path):
    p = make(tmp_path)
    assert (p.motto, p.mottoVisible) == ("", True)


def test_saved_and_signalled(tmp_path):
    p = make(tmp_path)
    changed = []
    p.mottoChanged.connect(lambda: changed.append(1))
    p.motto = "  Keep going  "
    p.mottoVisible = False
    p.mottoVisible = False  # no change, no extra signal
    assert len(changed) == 2

    again = make(tmp_path)
    assert (again.motto, again.mottoVisible) == ("Keep going", False)
