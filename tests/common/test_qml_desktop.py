"""Real-window QML checks for the desktop search state and shortcut helpers."""

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[2]
UI_TESTS = ROOT / "tests" / "ui"
if str(UI_TESTS) not in sys.path:
    sys.path.insert(0, str(UI_TESTS))

from ui_full_test import UiTest  # noqa: E402


def test_desktop_qml_shortcut_helpers_and_search_return(qapp):
    t = UiTest("en")
    try:
        t.window.requestActivate()
        content = t.window.property("contentItem")
        if content is not None:
            content.forceActiveFocus()
        t.wait(200)
        page = t.page()
        dialog = t.find("searchDialog")
        delete_dialog = t.find("deleteDialog")

        # openSearch opens the empty search dialog.
        t.qml(page, "openSearch")
        t.wait(250)
        assert dialog.property("visible") is True
        assert t.find("searchField").property("text") == ""

        # A result opens its details and closing them resumes the search with the query.
        t.find("searchField").setProperty("text", "Task with notes")
        t.wait(300)
        results = dialog.property("searchResults")
        assert len(results) == 1 and results[0]["todoId"] == t.ids["notes"]
        row = next(iter(t.delegates(t.find("searchResultsList"))), None)
        assert row is not None
        t.emit(row, "editRequested")
        t.wait(400)
        assert t.find("searchDialog").property("visible") is False
        assert t.detail() is not None and t.detail().property("todoId") == t.ids["notes"]
        t.click(t.find("cancelButton"))
        t.wait(450)
        assert t.detail() is None
        assert dialog.property("visible") is True
        assert t.find("searchField").property("text") == "Task with notes"
        assert len(dialog.property("searchResults")) == 1
        t.qml(dialog, "close")
        t.wait(250)
        assert dialog.property("visible") is False

        # addNew uses the selected day, exactly like the "+" button.
        t.select_day(t.tomorrow)
        t.qml(page, "addNew")
        t.wait(400)
        detail = t.detail()
        assert detail is not None and detail.property("todoId") == -1
        assert detail.property("defaultDate") == t.tomorrow.isoformat()
        # Date-view shortcuts do not trigger while the details page is open.
        QTest.keyClick(t.window, Qt.Key_F, Qt.ControlModifier)
        QTest.keyClick(t.window, Qt.Key_N, Qt.ControlModifier)
        QTest.keyClick(t.window, Qt.Key_D, Qt.ControlModifier)
        t.wait(250)
        assert dialog.property("visible") is False
        assert delete_dialog.property("visible") is False
        assert t.stack().property("depth") == 2
        QTest.keyClick(t.window, Qt.Key_Escape)
        t.wait(350)
        assert t.detail() is None

        # deleteHovered does nothing without a hovered row and asks for the hovered row.
        QTest.mouseMove(t.window, QPoint(5, 5))
        t.wait(300)
        assert page.property("hoveredRow") is None
        t.qml(page, "deleteHovered")
        t.wait(150)
        assert delete_dialog.property("visible") is False
        view = t.find("dayList")
        row = t.delegate(view, "T1")
        assert row is not None
        QTest.mouseMove(t.window, t.center(row.findChild(QObject, "titleRow")).toPoint())
        t.wait(350)
        assert page.property("hoveredRow") is not None
        QTest.keyClick(t.window, Qt.Key_D, Qt.ControlModifier)
        t.wait(300)
        assert delete_dialog.property("visible") is True
        assert delete_dialog.property("todoId") == t.ids["t1"]
        QTest.keyClick(t.window, Qt.Key_Escape)
        t.wait(250)
        assert delete_dialog.property("visible") is False
        assert any(todo.id == t.ids["t1"] for todo in t.model.todos())

        # Shortcuts are inactive outside the date view (in the trash).
        t.qml(t.window, "showView", "trash")
        t.wait(350)
        assert t.stack().property("depth") == 2
        QTest.keyClick(t.window, Qt.Key_F, Qt.ControlModifier)
        QTest.keyClick(t.window, Qt.Key_N, Qt.ControlModifier)
        QTest.keyClick(t.window, Qt.Key_D, Qt.ControlModifier)
        QTest.keyClick(t.window, Qt.Key_M, Qt.ControlModifier)
        t.wait(250)
        assert dialog.property("visible") is False and delete_dialog.property("visible") is False
        assert t.stack().property("depth") == 2 and t.detail() is None
        QTest.keyClick(t.window, Qt.Key_Escape)
        t.wait(300)
        assert t.stack().property("depth") == 1
    finally:
        t.shutdown()
