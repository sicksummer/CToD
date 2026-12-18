from PySide6.QtCore import QSettings

from ctod.common.view_state import CALENDAR_SETTING, COMPLETED_SETTING, ViewState


def settings(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)


def test_defaults_are_on_and_changes_are_saved(tmp_path):
    store = settings(tmp_path)
    state = ViewState(store)
    assert (state.calendarShown, state.showCompleted) == (True, True)
    calendars, completed = [], []
    state.calendarShownChanged.connect(lambda: calendars.append(state.calendarShown))
    state.showCompletedChanged.connect(lambda: completed.append(state.showCompleted))

    state.calendarShown = False
    state.showCompleted = False
    assert (calendars, completed) == ([False], [False])
    assert store.value(CALENDAR_SETTING) is False
    assert store.value(COMPLETED_SETTING) is False

    again = ViewState(settings(tmp_path))
    assert (again.calendarShown, again.showCompleted) == (False, False)
    again.calendarShown = True
    again.showCompleted = True
    restored = ViewState(settings(tmp_path))
    assert (restored.calendarShown, restored.showCompleted) == (True, True)


def test_saved_strings_are_read_as_booleans(tmp_path):
    store = settings(tmp_path)
    store.setValue(CALENDAR_SETTING, "false")
    store.setValue(COMPLETED_SETTING, "true")
    state = ViewState(store)
    assert state.calendarShown is False
    assert state.showCompleted is True
