from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QColor, QImage

from ctod.common.clipboard import ImagePaster


class FakeClipboard:
    def __init__(self, mime=None, image=None):
        self._mime = mime if mime is not None else QMimeData()
        self._image = image if image is not None else QImage()

    def mimeData(self):
        return self._mime

    def setMimeData(self, mime):
        self._mime = mime

    def image(self):
        return self._image


def red_image():
    image = QImage(4, 3, QImage.Format_RGB32)
    image.fill(QColor("red"))
    return image


def paster(tmp_path, mime, image=None):
    return ImagePaster(tmp_path / "pasted", FakeClipboard(mime, image))


def test_image_data_saved_as_png(qapp, tmp_path):
    mime = QMimeData()
    mime.setImageData(red_image())
    urls = paster(tmp_path, mime, red_image()).paste()
    assert len(urls) == 1
    saved = QImage(QUrl(urls[0]).toLocalFile())
    assert saved.size() == red_image().size() and urls[0].endswith(".png")


def test_copied_image_files_used_as_is(qapp, tmp_path):
    photo = tmp_path / "photo.JPG"
    photo.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(photo)), QUrl.fromLocalFile(str(tmp_path / "a.txt")),
                  QUrl("https://example.com/b.png")])
    assert paster(tmp_path, mime).paste() == [QUrl.fromLocalFile(str(photo)).toString()]


def test_text_is_pasted_as_text(qapp, tmp_path):
    mime = QMimeData()
    mime.setText("hello")
    mime.setImageData(red_image())  # e.g. Office adds a picture of the copied text
    assert paster(tmp_path, mime, red_image()).paste() == []
    assert not (tmp_path / "pasted").exists()
    assert paster(tmp_path, QMimeData()).paste() == []


def test_copy_image_sets_image_data_and_file_url(qapp, tmp_path):
    path = tmp_path / "picture.png"
    red_image().save(str(path))
    clipboard = FakeClipboard()
    image_paster = ImagePaster(tmp_path / "pasted", clipboard)
    assert image_paster.copyImage(QUrl.fromLocalFile(str(path)).toString()) is True
    mime = clipboard.mimeData()
    assert mime.hasImage() and mime.imageData().size() == red_image().size()
    assert [url.toLocalFile() for url in mime.urls()] == [path.as_posix()] or \
        [url.toLocalFile() for url in mime.urls()] == [str(path)]
    # A plain file path works as well.
    clipboard2 = FakeClipboard()
    assert ImagePaster(tmp_path / "pasted", clipboard2).copyImage(str(path)) is True
    assert clipboard2.mimeData().hasImage()
    # Missing or empty paths fail without touching the clipboard.
    clipboard3 = FakeClipboard()
    image_paster = ImagePaster(tmp_path / "pasted", clipboard3)
    assert image_paster.copyImage(str(tmp_path / "missing.png")) is False
    assert image_paster.copyImage("") is False
    assert not clipboard3.mimeData().hasImage()
