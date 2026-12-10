from pathlib import Path

import main


def test_notification_icon_is_a_copy_kept_up_to_date(tmp_path, monkeypatch):
    path = Path(main.notification_icon(tmp_path))
    assert path.parent == tmp_path and path.read_bytes() == main.ICON.read_bytes()
    path.write_bytes(b"older icon")
    assert main.notification_icon(tmp_path) == str(path) and path.read_bytes() == main.ICON.read_bytes()

    monkeypatch.setattr(main, "ICON", tmp_path / "missing.png")
    assert main.notification_icon(tmp_path / "other") == ""
