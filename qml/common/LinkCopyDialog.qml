import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// Shows the content of a link (🔗) with Copy (and, where the link can be opened from here,
// Goto: try its content as a web address).
Dialog {
    id: root

    property string linkText: ""
    property var notesEditor: null
    // Show the Goto button (main list / read-only view); off in the notes editor.
    property bool showGoto: false

    anchors.centerIn: parent
    width: Math.max(240, Math.min((parent ? parent.width : 400) - 32, 400))
    modal: true
    title: qsTr("Link")
    onClosed: linkText = ""

    function openWith(text) {
        linkText = text
        open()
    }

    function gotoText() {
        const text = String(root.linkText || "").trim()
        if (text === "")
            return ""
        if (root.notesEditor && root.notesEditor.gotoUrl)
            return root.notesEditor.gotoUrl(text)
        return /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(text) ? text : "https://" + text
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
            objectName: "linkGotoButton"
            visible: root.showGoto
            text: qsTr("Goto")
            flat: true
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                const url = root.gotoText()
                if (url !== "")
                    Qt.openUrlExternally(url)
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
