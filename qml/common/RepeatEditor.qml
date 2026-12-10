pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// Repeat type and interval: every `every` "minute"s (1-59), "hour"s (1-23) or "day"s (1-365), or
// every "year". Minute / hour repeats also need a start time in the future (on startDate); `valid`
// tells whether it is. Used by the details page and the row's repeat popup.
ColumnLayout {
    id: editor

    property string unit: "day"
    property int every: 1
    readonly property int maximum: unit === "minute" ? 59 : unit === "hour" ? 23 : unit === "day" ? 365 : 1
    readonly property bool shortUnit: unit === "minute" || unit === "hour"
    // Start of a minute / hour repeat.
    property string startDate: ""  // "YYYY-MM-DD"
    property int startHour: 9
    property int startMinute: 0
    // "YYYY-MM-DD HH:MM" for TodoListModel (only for minute / hour repeats), else "".
    readonly property string start: shortUnit ? startDate + " " + pad(startHour) + ":" + pad(startMinute) : ""
    property date now: new Date()
    readonly property bool startPassed: shortUnit
        && new Date(startDate + "T" + pad(startHour) + ":" + pad(startMinute) + ":00") <= now
    readonly property bool valid: !startPassed

    function pad(n) {
        return (n < 10 ? "0" : "") + n
    }

    // The current schedule's next point ("YYYY-MM-DD HH:MM", kept while ahead), else the next minute
    // (on `day`, the todo's day, when that is later than today).
    function setStart(stamp, day) {
        now = new Date()
        if (stamp !== "" && new Date(stamp.replace(" ", "T") + ":00") > now) {
            startDate = stamp.substring(0, 10)
            startHour = parseInt(stamp.substring(11, 13), 10)
            startMinute = parseInt(stamp.substring(14, 16), 10)
            return
        }
        const next = new Date(now.getTime() + 60000)
        const nextDay = Qt.formatDate(next, "yyyy-MM-dd")
        startDate = day && day > nextDay ? day : nextDay
        startHour = next.getHours()
        startMinute = next.getMinutes()
    }

    spacing: 6

    Timer {
        interval: 1000
        repeat: true
        running: editor.visible && editor.shortUnit
        onTriggered: editor.now = new Date()
    }

    RowLayout {
        spacing: 6
        Layout.fillWidth: true

        Repeater {
            model: [
                { value: "minute", name: qsTr("Minutes"), color: "#AF52DE" },
                { value: "hour", name: qsTr("Hours"), color: "#FF9500" },
                { value: "day", name: qsTr("Days"), color: "#007AFF" },
                { value: "year", name: qsTr("Yearly"), color: "#34C759" }
            ]

            Button {
                id: unitChoice
                required property var modelData
                readonly property bool chosen: editor.unit === modelData.value
                objectName: "repeatUnit_" + modelData.value
                text: modelData.name
                flat: !chosen
                highlighted: chosen
                Material.accent: modelData.color
                leftPadding: 4
                rightPadding: 4
                Layout.fillWidth: true
                onClicked: {
                    editor.unit = unitChoice.modelData.value
                    editor.every = Math.min(editor.every, editor.maximum)
                }

                contentItem: Label {
                    text: unitChoice.text
                    font: unitChoice.font
                    color: unitChoice.chosen ? "white" : unitChoice.modelData.color
                    opacity: unitChoice.enabled || unitChoice.chosen ? 1 : 0.35
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }

    // A year has no interval to choose.
    RowLayout {
        visible: editor.unit !== "year"
        spacing: 8
        Layout.alignment: Qt.AlignHCenter

        Label {
            text: qsTr("Every")
        }
        SpinBox {
            objectName: "repeatEverySpin"
            from: 1
            to: editor.maximum
            value: editor.every
            editable: true
            onValueModified: editor.every = value
        }
        Label {
            text: editor.unit === "minute" ? qsTr("minutes") : editor.unit === "hour" ? qsTr("hours") : qsTr("days")
        }
    }

    // Start time of a minute / hour repeat; it must be in the future.
    Label {
        visible: editor.shortUnit
        text: qsTr("Start time") + (editor.startDate !== Qt.formatDate(editor.now, "yyyy-MM-dd")
              ? " · " + new Date(editor.startDate + "T00:00:00").toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.ShortFormat)
              : "")
        color: "#8E8E93"
        font.pixelSize: 13
        Layout.alignment: Qt.AlignHCenter
    }
    TimePicker {
        objectName: "repeatStartPicker"
        visible: editor.shortUnit
        hour: editor.startHour
        minute: editor.startMinute
        Layout.fillWidth: true
        onEdited: function(hour, minute) {
            editor.startHour = hour
            editor.startMinute = minute
        }
    }
    Label {
        objectName: "repeatStartPassedLabel"
        visible: editor.startPassed
        text: qsTr("This time has already passed")
        color: "#FF3B30"
        font.pixelSize: 12
        Layout.alignment: Qt.AlignHCenter
    }
}
