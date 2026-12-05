from PySide6.QtCore import QSettings

from main import DB_NAME, migrate_legacy_data


def ini(path):
    return QSettings(str(path), QSettings.IniFormat)


def test_copies_legacy_db_and_language_once(tmp_path):
    legacy, current = tmp_path / "TodoApp", tmp_path / "CToD"
    legacy.mkdir()
    (legacy / DB_NAME).write_bytes(b"old db")
    legacy_settings, settings = ini(tmp_path / "old.ini"), ini(tmp_path / "new.ini")
    legacy_settings.setValue("language", "zh_CN")

    assert migrate_legacy_data(legacy, current, legacy_settings, settings) is True
    assert (current / DB_NAME).read_bytes() == b"old db"
    assert settings.value("language") == "zh_CN"
    assert (legacy / DB_NAME).exists()  # the old data is kept as a backup

    # Later starts keep the new data even if the legacy one changes.
    (legacy / DB_NAME).write_bytes(b"changed")
    assert migrate_legacy_data(legacy, current, legacy_settings, settings) is False
    assert (current / DB_NAME).read_bytes() == b"old db"


def test_nothing_to_migrate(tmp_path):
    assert migrate_legacy_data(tmp_path / "none", tmp_path / "CToD", ini(tmp_path / "a.ini"),
                               ini(tmp_path / "b.ini")) is False
    assert not (tmp_path / "CToD").exists()
