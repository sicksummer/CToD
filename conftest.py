import pytest
from PySide6.QtGui import QGuiApplication


@pytest.fixture(scope="session")
def qapp():
    # A GUI application: laying out text with images (notes) needs fonts.
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app
