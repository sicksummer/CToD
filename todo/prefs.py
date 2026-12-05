"""User preferences shown in the ••• menu: the motto above the list view and the sort order."""

from PySide6.QtCore import Property, QObject, QSettings, Signal

MOTTO_KEY = "motto/text"
MOTTO_VISIBLE_KEY = "motto/visible"
SORT_KEY = "list/sort"
SORT_REVERSED_KEY = "list/sortReversed"
SORT_MODES = ("created", "priority")


def _bool(value) -> bool:
    # QSettings returns "true"/"false" strings from the registry and INI files.
    return value is True or str(value).lower() == "true"


class Preferences(QObject):
    mottoChanged = Signal()
    sortModeChanged = Signal()
    sortReversedChanged = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._motto = str(settings.value(MOTTO_KEY, "") or "")
        self._motto_visible = _bool(settings.value(MOTTO_VISIBLE_KEY, True))
        mode = str(settings.value(SORT_KEY, "created") or "created")
        self._sort_mode = mode if mode in SORT_MODES else "created"
        self._sort_reversed = _bool(settings.value(SORT_REVERSED_KEY, False))

    def _get_motto(self) -> str:
        return self._motto

    def _set_motto(self, text: str) -> None:
        text = (text or "").strip()
        if text != self._motto:
            self._motto = text
            self._settings.setValue(MOTTO_KEY, text)
            self.mottoChanged.emit()

    def _get_motto_visible(self) -> bool:
        return self._motto_visible

    def _set_motto_visible(self, visible: bool) -> None:
        visible = bool(visible)
        if visible != self._motto_visible:
            self._motto_visible = visible
            self._settings.setValue(MOTTO_VISIBLE_KEY, visible)
            self.mottoChanged.emit()

    def _get_sort_mode(self) -> str:
        return self._sort_mode

    def _set_sort_mode(self, mode: str) -> None:
        if mode in SORT_MODES and mode != self._sort_mode:
            self._sort_mode = mode
            self._settings.setValue(SORT_KEY, mode)
            self.sortModeChanged.emit()

    def _get_sort_reversed(self) -> bool:
        return self._sort_reversed

    def _set_sort_reversed(self, reversed_: bool) -> None:
        reversed_ = bool(reversed_)
        if reversed_ != self._sort_reversed:
            self._sort_reversed = reversed_
            self._settings.setValue(SORT_REVERSED_KEY, reversed_)
            self.sortReversedChanged.emit()

    motto = Property(str, _get_motto, _set_motto, notify=mottoChanged)
    mottoVisible = Property(bool, _get_motto_visible, _set_motto_visible, notify=mottoChanged)
    # "created" (creation order) or "priority" (urgent first)
    sortMode = Property(str, _get_sort_mode, _set_sort_mode, notify=sortModeChanged)
    # False: oldest / most urgent first; True: newest / least urgent first
    sortReversed = Property(bool, _get_sort_reversed, _set_sort_reversed, notify=sortReversedChanged)
