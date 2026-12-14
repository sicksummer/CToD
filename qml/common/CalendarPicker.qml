pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Controls.Material
import QtQuick.Layouts

// Month calendar: ‹ ›, swiping left / right (drag or touchpad) change the month, tapping a day
// emits picked(date), holding it held(date).
// With markers ("YYYY-MM-DD" -> all done), days get a dot: green when all done, red otherwise.
// With lunar (a LunarCalendar), days also show the lunar date, solar term or festival in Chinese.
// With minimumDay ("YYYY-MM-DD"), earlier days are grayed out and cannot be picked or held.
ColumnLayout {
    id: calendar

    property date selectedDate: new Date()
    property int viewYear: selectedDate.getFullYear()
    property int viewMonth: selectedDate.getMonth()
    property var markers: null
    property var lunar: null
    property string minimumDay: ""
    // The main page's calendar: its days grow with the window and stop at a comfortable size, so a
    // small window still shows the list below and a maximized one stays readable (see cellSize).
    // Off in the dialogs, where the days keep their default size.
    property bool responsive: false
    // Room the calendar may take (the page gives about half of its height); 0: only the width limits.
    property real heightBudget: 0

    readonly property real sideMargin: 8
    // Space a day needs below its number: the lunar date and the dot.
    readonly property real rowExtra: (lunar ? 8 : 0) + (markers ? 6 : 0)
    // The gap between the weeks, where their separator line runs.
    readonly property real rowGap: grid.spacing
    readonly property real circleRatio: lunar ? 1.1 : 0.9
    // A day is as tall as its contents: with markers, the circle at the top and the dot below it
    // (kept inside the day, clear of the line between the weeks); otherwise the size plus room for
    // the lunar date.
    readonly property real cellHeight: markers
        ? Math.max(cellSize + rowExtra,
                   Math.ceil(1 + circleSize + markerGap + markerSize + 2))
        : cellSize + rowExtra
    // The month row and the weekday row above the days.
    readonly property real headerHeight: 44 + 18 + 2 * spacing
    readonly property real cellSize: {
        if (!responsive)
            return 38
        let size = (width - 2 * sideMargin) / 7
        if (heightBudget > 0) {
            // The tallest size whose six weeks (see cellHeight) fit into the budget.
            const room = (heightBudget - headerHeight - 5 * rowGap) / 6
            size = Math.min(size, markers ? (room - 4) / (circleRatio + 0.21) : room - rowExtra)
        }
        return Math.max(34, Math.min(64, size))
    }
    // Everything inside a day scales with its size, so the numbers stay legible at any window size.
    readonly property real circleSize: cellSize * circleRatio
    readonly property real circleRadius: lunar ? circleSize * 0.29 : circleSize / 2
    readonly property int dayFontSize: Math.round(cellSize * 0.42)
    readonly property int lunarFontSize: Math.max(8, Math.round(cellSize * 0.26))
    readonly property int weekFontSize: Math.max(11, Math.round(cellSize * 0.31))
    readonly property int monthFontSize: Math.max(15, Math.round(cellSize * 0.45))
    readonly property int markerSize: Math.max(6, Math.round(cellSize * 0.16))
    readonly property int markerGap: Math.round(cellSize * 0.05)
    // The days (and the weekday row above them) as one block at the left, never wider than the window.
    readonly property real blockWidth: 7 * cellSize + 2 * sideMargin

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

    // The month, Today and the arrows; with the days below them (and as wide as them) when the
    // calendar grows with the window.
    Item {
        Layout.fillWidth: true
        implicitHeight: monthRow.implicitHeight

        RowLayout {
            id: monthRow
            anchors.left: parent.left
            anchors.leftMargin: 16
            width: calendar.responsive ? Math.min(parent.width - 24, Math.max(calendar.blockWidth, 340))
                                       : parent.width - 24
            spacing: 8

            Label {
                text: new Date(calendar.viewYear, calendar.viewMonth, 1).toLocaleDateString(Qt.locale(Qt.uiLanguage), "MMMM yyyy")
                font.bold: true
                font.pixelSize: calendar.monthFontSize
                elide: Text.ElideRight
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
    }

    QQC.DayOfWeekRow {
        locale: grid.locale
        Layout.fillWidth: !calendar.responsive
        Layout.preferredWidth: calendar.responsive ? calendar.blockWidth : -1
        Layout.alignment: Qt.AlignLeft
        Layout.leftMargin: 8
        Layout.rightMargin: 8

        delegate: Label {
            required property string shortName
            text: shortName
            horizontalAlignment: Text.AlignHCenter
            color: "#8E8E93"
            font.pixelSize: calendar.weekFontSize
        }
    }

    QQC.MonthGrid {
        id: grid
        objectName: "monthGrid"
        year: calendar.viewYear
        month: calendar.viewMonth
        locale: Qt.locale(Qt.uiLanguage)
        Layout.fillWidth: !calendar.responsive
        Layout.preferredWidth: calendar.responsive ? calendar.blockWidth : -1
        // Six weeks of cellHeight and the five gaps between them, so each day gets its full height.
        Layout.preferredHeight: 6 * calendar.cellHeight + 5 * calendar.rowGap
        Layout.alignment: Qt.AlignLeft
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
            // {text, kind}: kind "festival", "term", "month" or "day"
            readonly property var lunarDay: calendar.lunar ? calendar.lunar.dayLabel(model.year, model.month + 1, model.day)
                                                           : null
            implicitWidth: calendar.cellSize
            implicitHeight: calendar.cellHeight

            // A light gray line between the weeks, in the middle of the gap above every row but the
            // first; it runs on through the gaps between the days, so each row's line is continuous.
            Rectangle {
                objectName: "weekSeparator"
                readonly property int column: dayCell.model.index % 7
                visible: dayCell.model.index >= 7
                x: column === 0 ? 0 : -grid.spacing / 2
                y: -Math.round(grid.spacing / 2) - 1
                width: dayCell.width + (column === 0 || column === 6 ? grid.spacing / 2 : grid.spacing)
                height: 1
                color: "#E5E5EA"
            }
            Rectangle {
                id: dayCircle
                anchors.horizontalCenter: parent.horizontalCenter
                y: calendar.markers ? 1 : (parent.height - height) / 2
                width: calendar.circleSize
                height: calendar.circleSize
                radius: calendar.circleRadius
                color: dayCell.selected ? "#007AFF" : "transparent"
            }
            Label {
                id: dayNumber
                anchors.horizontalCenter: dayCircle.horizontalCenter
                anchors.verticalCenter: calendar.lunar ? undefined : dayCircle.verticalCenter
                y: dayCircle.y + Math.round(calendar.cellSize * 0.08)
                text: dayCell.model.day
                font.pixelSize: calendar.dayFontSize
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
                font.pixelSize: calendar.lunarFontSize
                color: dayCell.selected ? "white"
                     : !dayCell.inMonth ? "#D1D1D6"
                     : dayCell.lunarDay && dayCell.lunarDay.kind === "festival" ? "#FF3B30"
                     : dayCell.lunarDay && dayCell.lunarDay.kind === "term" ? "#FF9500" : "#8E8E93"
            }
            Rectangle {
                objectName: "dayMarker"
                visible: dayCell.allDone !== undefined
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: dayCircle.bottom
                anchors.topMargin: calendar.markerGap
                width: calendar.markerSize
                height: calendar.markerSize
                radius: calendar.markerSize / 2
                color: dayCell.allDone ? "#34C759" : "#FF3B30"
                opacity: dayCell.inMonth ? 1 : 0.4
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
