import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QLocale, QSettings

from ctod.common.i18n import LanguageManager, resolve_language

I18N_DIR = Path(__file__).resolve().parents[2] / "i18n"


def tr(text, context="TodoListPage"):
    return QCoreApplication.translate(context, text)


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)


@pytest.fixture
def make_manager(qapp, settings):
    managers = []

    def make(system="zh_CN"):
        m = LanguageManager(settings, system_locale=QLocale(system))
        managers.append(m)
        return m

    yield make
    for m in managers:
        m.language = "en"  # uninstall translators so other tests see source strings


@pytest.mark.parametrize(
    "saved, system, expected",
    [
        ("", "zh_CN", "zh_CN"),
        ("", "zh_TW", "zh_CN"),
        ("", "en_US", "en"),
        ("", "de_DE", "en"),
        ("en", "zh_CN", "en"),
        ("zh_CN", "en_US", "zh_CN"),
        ("fr", "en_US", "en"),
    ],
)
def test_resolve_language(saved, system, expected):
    assert resolve_language(saved, QLocale(system)) == expected


def test_follows_system_by_default(make_manager):
    m = make_manager("zh_CN")
    assert m.language == ""
    assert m.effectiveLanguage == "zh_CN"
    assert tr("Trash") == "垃圾箱"


def test_switch_language_persists_and_retranslates(make_manager, settings):
    m = make_manager("zh_CN")
    changed = []
    m.languageChanged.connect(lambda: changed.append(m.language))

    m.language = "en"
    assert changed == ["en"]
    assert tr("Trash") == "Trash"
    assert settings.value("language") == "en"

    m.language = "fr"  # unsupported: ignored
    assert m.language == "en" and changed == ["en"]

    restored = make_manager("zh_CN")
    assert restored.language == "en"

    m.language = ""
    assert settings.value("language") == ""
    assert tr("Trash") == "垃圾箱"


def test_translation_file_is_complete():
    root = ET.parse(I18N_DIR / "ctod_zh_CN.ts").getroot()
    unfinished = [
        m.findtext("source")
        for m in root.iter("message")
        if m.find("translation").get("type") in ("unfinished", "obsolete")
        or not m.findtext("translation")
    ]
    assert unfinished == []


def test_embedded_translations_match_qm_files():
    # translations_rc.py must be regenerated (pyside6-rcc) whenever a .qm file changes.
    from PySide6.QtCore import QFile, QIODevice

    for qm in I18N_DIR.glob("*.qm"):
        f = QFile(f":/i18n/{qm.name}")
        assert f.open(QIODevice.ReadOnly), qm.name
        assert bytes(f.readAll()) == qm.read_bytes(), f"{qm.name} is stale in translations_rc.py"
        f.close()
