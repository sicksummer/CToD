import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Copies a todo to today or a later day (TodoListModel.copyTo): a locked row's "Copy", a search
// result's "Copy to" and the "Copy to" button of a read-only details page.
Dialog {
    id: copyDialog
    objectName: "copyDialog"

    required property var todoModel
    property date now: new Date()
    property int todoId: -1
    readonly property string today: Qt.formatDate(now, "yyyy-MM-dd")
    readonly property string day: copyToday.checked ? today : Qt.formatDate(copyCalendar.selectedDate, "yyyy-MM-dd")
    readonly property bool dayValid: day >= today

    // copyId: the new todo's id.
    signal copied(int copyId)

    function openFor(id) {
        todoId = id
        copyToday.checked = true
        copyCalendar.selectedDate = new Date(Date.now() + 86400000)
        open()
    }

    anchors.centerIn: parent
    width: Math.max(260, Math.min((parent ? parent.width : 400) - 32, 380))
    modal: true
    title: qsTr("Copy to")
    onAccepted: {
        const copyId = todoModel.copyTo(todoId, day)
        if (copyId >= 0)
            copied(copyId)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 4

        RadioButton {
            id: copyToday
            objectName: "copyToday"
            text: qsTr("Today")
            checked: true
        }
        RadioButton {
            id: copyOther
            objectName: "copyOther"
            text: qsTr("Another day")
        }
        CalendarPicker {
            id: copyCalendar
            objectName: "copyCalendar"
            visible: copyOther.checked
            Layout.fillWidth: true
            onPicked: function(date) { selectedDate = date }
        }
        Label {
            objectName: "copyPastLabel"
            visible: !copyDialog.dayValid
            text: qsTr("Choose today or a later day")
            color: "#FF3B30"
            font.pixelSize: 12
            Layout.alignment: Qt.AlignHCenter
        }
    }

    footer: DialogButtonBox {
        Button {
            text: qsTr("Cancel")
            flat: true
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
        Button {
            objectName: "saveCopyButton"
            text: qsTr("Copy")
            flat: true
            enabled: copyDialog.dayValid
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
