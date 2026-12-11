"""What the date view shows: the calendar and the day's completed todos, remembered between runs."""

from PySide6.QtCore import Property, QObject, QSettings, Signal

CALENDAR_SETTING = "view/calendarShown"
COMPLETED_SETTING = "view/showCompleted"


class ViewState(QObject):
    """Exposed to QML as viewState (see TodoListPage): whether the date view shows its calendar and
    the selected day's completed todos. Both are kept in QSettings, so the app starts as it was left."""

    calendarShownChanged = Signal()
    showCompletedChanged = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._calendar_shown = _flag(settings, CALENDAR_SETTING)
        self._show_completed = _flag(settings, COMPLETED_SETTING)

    def _get_calendar_shown(self) -> bool:
        return self._calendar_shown

    def _set_calendar_shown(self, value: bool) -> None:
        if bool(value) == self._calendar_shown:
            return
        self._calendar_shown = bool(value)
        self._settings.setValue(CALENDAR_SETTING, self._calendar_shown)
        self.calendarShownChanged.emit()

    calendarShown = Property(bool, _get_calendar_shown, _set_calendar_shown,
                             notify=calendarShownChanged)

    def _get_show_completed(self) -> bool:
        return self._show_completed

    def _set_show_completed(self, value: bool) -> None:
        if bool(value) == self._show_completed:
            return
        self._show_completed = bool(value)
        self._settings.setValue(COMPLETED_SETTING, self._show_completed)
        self.showCompletedChanged.emit()

    showCompleted = Property(bool, _get_show_completed, _set_show_completed,
                             notify=showCompletedChanged)


def _flag(settings: QSettings, key: str) -> bool:
    """A saved on / off switch; on unless it was turned off before."""
    return bool(settings.value(key, True, type=bool))
