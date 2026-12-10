pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Opened from a row's (off) alarm icon: pick a time and "Done" turns the alarm on, on the todo's
// day (today if it has none). Starts at the todo's last alarm time, else the current time (next
// minute); a time that has already passed cannot be set.
Popup {
    id: popup
    objectName: "reminderPopup"

    property var todoModel: null
    property int todoId: -1
    property string todoTitle: ""
    property string dueDate: ""
    property int hour: 9
    property int minute: 0
    property date now: new Date()
    readonly property bool passed: new Date(dueDate + "T" + pad(hour) + ":" + pad(minute) + ":00") <= now

    function pad(n) {
        return (n < 10 ? "0" : "") + n
    }

    function openFor(id) {
        const t = todoModel.get(id)
        if (t.title === undefined)
            return
        todoId = id
        todoTitle = t.title
        dueDate = t.dueDate !== "" ? t.dueDate : Qt.formatDate(new Date(), "yyyy-MM-dd")
        now = new Date()
        if (t.lastAlarm !== "") {
            hour = parseInt(t.lastAlarm.substring(0, 2), 10)
            minute = parseInt(t.lastAlarm.substring(3, 5), 10)
        } else {
            const next = new Date(now.getTime() + 60000)
            hour = next.getHours()
            minute = next.getMinutes()
        }
        open()
    }

    function save() {
        if (passed)
            return
        todoModel.setReminder(todoId, dueDate, pad(hour) + ":" + pad(minute), false)
        close()
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? Math.min(parent.width - 32, 340) : 340
    padding: 0
    modal: true
    // Needed for Esc to close the popup.
    focus: true
    background: Rectangle {
        radius: 14
        color: "white"
    }

    Timer {
        interval: 1000
        repeat: true
        running: popup.visible
        onTriggered: popup.now = new Date()
    }

    contentItem: ColumnLayout {
        spacing: 4

        Label {
            text: popup.todoTitle
            font.pixelSize: 17
            font.bold: true
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 14
        }
        Label {
            text: qsTr("Alarm") + " · " + new Date(popup.dueDate + "T00:00:00").toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.LongFormat)
            color: "#8E8E93"
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
        }

        Loader {
            Layout.fillWidth: true
            active: popup.visible
            sourceComponent: TimePicker {
                hour: popup.hour
                minute: popup.minute
                onEdited: function(hour, minute) {
                    popup.hour = hour
                    popup.minute = minute
                }
            }
        }

        Label {
            objectName: "alarmPassedLabel"
            visible: popup.passed
            text: qsTr("This time has already passed")
            color: "#FF3B30"
            font.pixelSize: 13
            Layout.leftMargin: 16
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 6

            Item {
                Layout.fillWidth: true
            }
            Button {
                flat: true
                text: qsTr("Cancel")
                onClicked: popup.close()
            }
            Button {
                objectName: "saveReminderButton"
                flat: true
                text: qsTr("Done")
                enabled: !popup.passed
                font.bold: true
                Material.foreground: "#007AFF"
                onClicked: popup.save()
            }
        }
    }
}