from PySide6.QtCore import QSettings

from todo.prefs import Preferences


def make(tmp_path):
    return Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))


def test_defaults(tmp_path):
    p = make(tmp_path)
    assert (p.motto, p.mottoVisible, p.sortMode, p.sortReversed) == ("", True, "created", False)


def test_saved_and_signalled(tmp_path):
    p = make(tmp_path)
    motto, sort, reversed_ = [], [], []
    p.mottoChanged.connect(lambda: motto.append(1))
    p.sortModeChanged.connect(lambda: sort.append(p.sortMode))
    p.sortReversedChanged.connect(lambda: reversed_.append(p.sortReversed))
    p.motto = "  Keep going  "
    p.mottoVisible = False
    p.sortMode = "priority"
    p.sortMode = "bogus"  # ignored
    p.sortReversed = True
    p.sortReversed = True
    assert (len(motto), sort, reversed_) == (2, ["priority"], [True])

    again = make(tmp_path)
    assert (again.motto, again.mottoVisible, again.sortMode, again.sortReversed) == (
        "Keep going", False, "priority", True)
