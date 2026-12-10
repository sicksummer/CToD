"""User preferences shown in the ••• menu: the motto above the date view's calendar."""

from PySide6.QtCore import Property, QObject, QSettings, Signal

MOTTO_KEY = "motto/text"
MOTTO_VISIBLE_KEY = "motto/visible"


def _bool(value) -> bool:
    # QSettings returns "true"/"false" strings from the registry and INI files.
    return value is True or str(value).lower() == "true"


class Preferences(QObject):
    mottoChanged = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._motto = str(settings.value(MOTTO_KEY, "") or "")
        self._motto_visible = _bool(settings.value(MOTTO_VISIBLE_KEY, True))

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

    motto = Property(str, _get_motto, _set_motto, notify=mottoChanged)
    mottoVisible = Property(bool, _get_motto_visible, _set_motto_visible, notify=mottoChanged)
