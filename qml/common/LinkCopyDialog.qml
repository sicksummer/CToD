import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// Shows the content of a non-network link (🔗) with a button that copies it.
Dialog {
    id: root

    property string linkText: ""
    property var notesEditor: null

    anchors.centerIn: parent
    width: Math.max(240, Math.min((parent ? parent.width : 400) - 32, 400))
    modal: true
    title: qsTr("Link")
    onClosed: linkText = ""

    function openWith(text) {
        linkText = text
        open()
    }

    ColumnLayout {
        anchors.fill: parent

        TextEdit {
            id: linkCopyText
            objectName: "linkCopyText"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, 160)
            readOnly: true
            selectByMouse: true
            persistentSelection: true
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            text: root.linkText
            color: "#1C1C1E"
            font.pixelSize: 15
        }
    }

    footer: DialogButtonBox {
        Button {
            objectName: "linkCopyButton"
            text: qsTr("Copy")
            flat: true
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                if (root.notesEditor)
                    root.notesEditor.copyPlainText(root.linkText)
                root.close()
            }
        }
        Button {
            objectName: "linkCloseButton"
            text: qsTr("Close")
            flat: true
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
