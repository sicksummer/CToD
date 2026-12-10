pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Controls.Material
import QtQuick.Layouts

// Month calendar: ‹ ›, swiping left / right (drag or touchpad) change the month, tapping a day
// emits picked(date), holding it held(date).
// With markers ("YYYY-MM-DD" -> all done), days get a dot: green when all done, red otherwise.
// Days with diary entries (diaryDays, "YYYY-MM-DD" -> true) get a blue dot beside it.
// With lunar (a LunarCalendar), days also show the lunar date, solar term or festival in Chinese.
// With minimumDay ("YYYY-MM-DD"), earlier days are grayed out and cannot be picked or held.
ColumnLayout {
    id: calendar

    property date selectedDate: new Date()
    property int viewYear: selectedDate.getFullYear()
    property int viewMonth: selectedDate.getMonth()
    property var markers: null
    property var diaryDays: null
    property var lunar: null
    property string minimumDay: ""
    readonly property int cellHeight: (lunar ? 46 : 38) + (markers ? 6 : 0)

    signal picked(date date)
    signal held(date date)

    spacing: 4

    // Show the month of a newly selected date (the ‹ › buttons break the bindings above).
    onSelectedDateChanged: {
        viewYear = selectedDate.getFullYear()
        viewMonth = selectedDate.getMonth()
    }

    function shiftMonth(delta) {
        const d = new Date(viewYear, viewMonth + delta, 1)
        viewYear = d.getFullYear()
        viewMonth = d.getMonth()
    }

    // Change the month with the new one sliding in from the side it comes from.
    function slideMonth(delta) {
        shiftMonth(delta)
        slide.from = delta > 0 ? slideDistance : -slideDistance
        slide.restart()
    }

    // Back to the current month, sliding in from its side, and pick today.
    function goToday() {
        today = new Date()
        const delta = (today.getFullYear() - viewYear) * 12 + today.getMonth() - viewMonth
        if (delta !== 0)
            slideMonth(delta)
        picked(new Date(today.getFullYear(), today.getMonth(), today.getDate()))
    }

    // Kept current (the app can stay open for days) for the Today button.
    property date today: new Date()

    Timer {
        interval: 60 * 1000
        running: true
        repeat: true
        onTriggered: calendar.today = new Date()
    }

    // Horizontal offset of the days while dragging or sliding.
    property real dragX: 0
    readonly property real slideDistance: 60

    NumberAnimation {
        id: slide
        target: calendar
        property: "dragX"
        to: 0
        duration: 180
        easing.type: Easing.OutCubic
    }

    // Drag left / right (mouse or touch) for the next / previous month; the days follow the drag.
    // Only horizontal drags: vertical ones still scroll a surrounding page.
    DragHandler {
        id: monthDrag
        target: null
        yAxis.enabled: false
        onActiveTranslationChanged: {
            if (active)
                calendar.dragX = activeTranslation.x
        }
        onActiveChanged: {
            if (active) {
                slide.stop()
                return
            }
            if (calendar.dragX <= -40) {
                calendar.slideMonth(1)
            } else if (calendar.dragX >= 40) {
                calendar.slideMonth(-1)
            } else {
                slide.from = calendar.dragX
                slide.restart()
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: 16
        Layout.rightMargin: 8

        Label {
            text: new Date(calendar.viewYear, calendar.viewMonth, 1).toLocaleDateString(Qt.locale(Qt.uiLanguage), "MMMM yyyy")
            font.bold: true
            Layout.fillWidth: true
        }
        ToolButton {
            objectName: "todayButton"
            text: qsTr("Today")
            font.pixelSize: 14
            Material.foreground: "#007AFF"
            // Already on today (shown and selected): nothing to go back to.
            enabled: !(calendar.viewYear === calendar.today.getFullYear()
                       && calendar.viewMonth === calendar.today.getMonth()
                       && calendar.selectedDate.toDateString() === calendar.today.toDateString())
            onClicked: calendar.goToday()
        }
        ToolButton {
            text: "‹"
            font.pixelSize: 20
            onClicked: calendar.slideMonth(-1)
        }
        ToolButton {
            text: "›"
            font.pixelSize: 20
            onClicked: calendar.slideMonth(1)
        }
    }

    QQC.DayOfWeekRow {
        locale: grid.locale
        Layout.fillWidth: true
        Layout.leftMargin: 8
        Layout.rightMargin: 8

        delegate: Label {
            required property string shortName
            text: shortName
            horizontalAlignment: Text.AlignHCenter
            color: "#8E8E93"
            font.pixelSize: 12
        }
    }

    QQC.MonthGrid {
        id: grid
        objectName: "monthGrid"
        year: calendar.viewYear
        month: calendar.viewMonth
        locale: Qt.locale(Qt.uiLanguage)
        Layout.fillWidth: true
        Layout.preferredHeight: 6 * calendar.cellHeight
        Layout.leftMargin: 8
        Layout.rightMargin: 8
        Layout.bottomMargin: 8
        transform: Translate { x: calendar.dragX }
        opacity: 1 - Math.min(Math.abs(calendar.dragX) / 300, 0.5)

        // Touchpad two-finger swipe (and a mouse's horizontal wheel), like dragging.
        SideWheelArea {
            anchors.fill: parent
            onSwipedLeft: calendar.slideMonth(1)
            onSwipedRight: calendar.slideMonth(-1)
        }

        delegate: Item {
            id: dayCell
            required property var model
            readonly property bool inMonth: model.month === grid.month
            readonly property bool selected: calendar.selectedDate.getFullYear() === model.year
                && calendar.selectedDate.getMonth() === model.month
                && calendar.selectedDate.getDate() === model.day
            readonly property string key: model.year + "-" + (model.month < 9 ? "0" : "") + (model.month + 1)
                + "-" + (model.day < 10 ? "0" : "") + model.day
            readonly property bool allowed: calendar.minimumDay === "" || key >= calendar.minimumDay
            // undefined: no todos that day; true: all done.
            readonly property var allDone: calendar.markers ? calendar.markers[key] : undefined
            readonly property bool hasDiary: calendar.diaryDays ? calendar.diaryDays[key] === true : false
            // {text, kind}: kind "festival", "term", "month" or "day"
            readonly property var lunarDay: calendar.lunar ? calendar.lunar.dayLabel(model.year, model.month + 1, model.day)
                                                           : null
            implicitWidth: 38
            implicitHeight: calendar.cellHeight

            Rectangle {
                id: dayCircle
                anchors.horizontalCenter: parent.horizontalCenter
                y: calendar.markers ? 1 : (parent.height - height) / 2
                width: calendar.lunar ? 42 : 34
                height: calendar.lunar ? 42 : 34
                radius: calendar.lunar ? 12 : 17
                color: dayCell.selected ? "#007AFF" : "transparent"
            }
            Label {
                id: dayNumber
                anchors.horizontalCenter: dayCircle.horizontalCenter
                anchors.verticalCenter: calendar.lunar ? undefined : dayCircle.verticalCenter
                y: dayCircle.y + 3
                text: dayCell.model.day
                color: dayCell.selected ? "white"
                     : !dayCell.inMonth || !dayCell.allowed ? "#C7C7CC"
                     : dayCell.model.today ? "#007AFF" : Material.foreground
                font.bold: dayCell.model.today
            }
            Label {
                objectName: "lunarLabel"
                visible: dayCell.lunarDay !== null && dayCell.lunarDay.text !== ""
                anchors.horizontalCenter: dayCircle.horizontalCenter
                anchors.top: dayNumber.bottom
                text: dayCell.lunarDay ? dayCell.lunarDay.text : ""
                font.pixelSize: 10
                color: dayCell.selected ? "white"
                     : !dayCell.inMonth ? "#D1D1D6"
                     : dayCell.lunarDay && dayCell.lunarDay.kind === "festival" ? "#FF3B30"
                     : dayCell.lunarDay && dayCell.lunarDay.kind === "term" ? "#FF9500" : "#8E8E93"
            }
            Row {
                objectName: "dayMarkers"
                visible: dayCell.allDone !== undefined || dayCell.hasDiary
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: dayCircle.bottom
                anchors.topMargin: 2
                spacing: 3

                Rectangle {
                    objectName: "dayMarker"
                    visible: dayCell.allDone !== undefined
                    width: 6
                    height: 6
                    radius: 3
                    color: dayCell.allDone ? "#34C759" : "#FF3B30"
                    opacity: dayCell.inMonth ? 1 : 0.4
                }
                // Diary entries never complete, so they get their own dot.
                Rectangle {
                    objectName: "diaryMarker"
                    visible: dayCell.hasDiary
                    width: 6
                    height: 6
                    radius: 3
                    color: "#007AFF"
                    opacity: dayCell.inMonth ? 1 : 0.4
                }
            }
            TapHandler {
                enabled: dayCell.allowed
                // Same long press as a list row (the platforms' defaults differ).
                longPressThreshold: 0.5
                onTapped: calendar.picked(new Date(dayCell.model.year, dayCell.model.month, dayCell.model.day))
                onLongPressed: calendar.held(new Date(dayCell.model.year, dayCell.model.month, dayCell.model.day))
            }
        }
    }
}
