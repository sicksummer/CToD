from ctod.platform.android.picker import ImagePicker


def make(qapp, tmp_path):
    return ImagePicker(tmp_path)


def test_picked_images_are_emitted_once(qapp, tmp_path):
    picker = make(qapp, tmp_path)
    picked = []
    picker.picked.connect(picked.append)
    folder = tmp_path / "picked"
    (folder / "a.jpg").write_bytes(b"image")

    picker._read()  # the picker has not finished yet (no ready marker)
    assert picked == []

    (folder / "ready.txt").write_text("1", encoding="utf-8")
    picker._read()
    assert picked == [[str(folder / "a.jpg")]]
    assert not (folder / "ready.txt").exists()

    picker._read()  # the marker is gone: nothing is emitted twice
    assert picked == [[str(folder / "a.jpg")]]


def test_images_left_from_an_abandoned_edit_are_cleared(qapp, tmp_path):
    folder = tmp_path / "picked"
    folder.mkdir()
    (folder / "old.jpg").write_bytes(b"image")
    make(qapp, tmp_path)
    assert list(folder.iterdir()) == []


def test_only_android_has_the_picker(qapp, tmp_path):
    assert make(qapp, tmp_path).available is False
