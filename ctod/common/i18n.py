from pathlib import Path
from typing import Optional, Union

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QLocale,
    QObject,
    QSettings,
    QTranslator,
    Signal,
)

from . import translations_rc  # noqa: F401  (registers :/i18n)

# UI strings in QML are written in English; other languages come from ctod_<code>.qm, which is
# embedded as a Qt resource (translations_rc.py) because iOS deployment only copies .py and QML files.
SOURCE_LANGUAGE = "en"
LANGUAGES = [("zh_CN", "简体中文"), ("en", "English")]
SETTINGS_KEY = "language"
I18N_RESOURCE_DIR = ":/i18n"

_CODES = [code for code, _ in LANGUAGES]


def resolve_language(language: str, system_locale: QLocale) -> str:
    """Map a saved choice ("" = follow system) to one of the supported language codes."""
    if language in _CODES:
        return language
    by_language = {QLocale(code).language(): code for code in _CODES}
    # uiLanguages() is the user's ordered preference list (Windows display languages / iOS preferred languages).
    for name in system_locale.uiLanguages():
        code = by_language.get(QLocale(name).language())
        if code:
            return code
    return SOURCE_LANGUAGE


class LanguageManager(QObject):
    languageChanged = Signal()

    def __init__(
        self,
        settings: QSettings,
        i18n_dir: Union[str, Path] = I18N_RESOURCE_DIR,
        system_locale: Optional[QLocale] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._settings = settings
        # Kept as str: Path would turn the resource path ":/i18n" into ":\i18n" on Windows.
        self._i18n_dir = str(i18n_dir)
        self._system_locale = system_locale or QLocale.system()
        self._engine = None
        self._translator = None
        saved = settings.value(SETTINGS_KEY, "", type=str)
        self._language = saved if saved in _CODES else ""
        self._apply()

    def set_engine(self, engine) -> None:
        """Engine to retranslate when the language changes."""
        self._engine = engine
        if engine is not None:
            engine.setUiLanguage(self._get_effective_language())

    def _get_language(self) -> str:
        return self._language

    def _set_language(self, language: str) -> None:
        if language != "" and language not in _CODES:
            return
        if language == self._language:
            return
        self._language = language
        self._settings.setValue(SETTINGS_KEY, language)
        self._settings.sync()
        self._apply()
        self.languageChanged.emit()

    language = Property(str, _get_language, _set_language, notify=languageChanged)

    def _get_effective_language(self) -> str:
        return resolve_language(self._language, self._system_locale)

    effectiveLanguage = Property(str, _get_effective_language, notify=languageChanged)

    def _get_languages(self):
        return [{"code": code, "name": name} for code, name in LANGUAGES]

    languages = Property("QVariantList", _get_languages, constant=True)

    def _apply(self) -> None:
        app = QCoreApplication.instance()
        if self._translator is not None:
            app.removeTranslator(self._translator)
            self._translator = None
        code = self._get_effective_language()
        # Default locale drives Qt.locale() in QML (date names, calendar).
        QLocale.setDefault(QLocale(code))
        if code != SOURCE_LANGUAGE:
            translator = QTranslator(self)
            if translator.load(f"ctod_{code}", self._i18n_dir):
                app.installTranslator(translator)
                self._translator = translator
        if self._engine is not None:
            # QML formats dates with Qt.locale(Qt.uiLanguage): changing it re-evaluates those
            # bindings (retranslate() only refreshes the ones that call qsTr()).
            self._engine.setUiLanguage(code)
            self._engine.retranslate()
