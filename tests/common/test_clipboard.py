from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QColor, QImage

from ctod.common.clipboard import ImagePaster


class FakeClipboard:
    def __init__(self, mime, image=None):
        self._mime = mime
        self._image = image if image is not None else QImage()

    def mimeData(self):
        return self._mime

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


def test_copied_content_uri_used_as_is(qapp, tmp_path):
    url = QUrl("content://media/external/images/media/42")
    mime = QMimeData()
    mime.setUrls([url])
    assert paster(tmp_path, mime).paste() == [url.toString()]


def test_text_is_pasted_as_text(qapp, tmp_path):
    mime = QMimeData()
    mime.setText("hello")
    mime.setImageData(red_image())  # e.g. Office adds a picture of the copied text
    assert paster(tmp_path, mime, red_image()).paste() == []
    assert not (tmp_path / "pasted").exists()
    assert paster(tmp_path, QMimeData()).paste() == []
