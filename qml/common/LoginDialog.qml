import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// Logs in to a CToD server account (server address + port, username, password) and syncs the
// todos. The server address, port and username are kept after logging out or when connecting
// fails; the password is never saved. The session token is kept until logging out.
Dialog {
    id: root
    property var syncService: null
    property string errorCode: ""

    readonly property bool loggedIn: syncService !== null && syncService.loggedIn
    readonly property bool connecting: syncService !== null && syncService.connecting
    readonly property bool syncing: syncService !== null && syncService.syncing

    anchors.centerIn: parent
    width: Math.max(280, Math.min((parent ? parent.width : 400) - 32, 420))
    modal: true
    title: qsTr("Login")

    function errorText() {
        if (errorCode === "invalid_input")
            return qsTr("Enter the server address, port, username and password")
        if (errorCode === "network")
            return qsTr("Could not connect to the server")
        if (errorCode === "invalid_credentials")
            return qsTr("Wrong username or password")
        if (errorCode === "too_many_attempts")
            return qsTr("Too many attempts; try again later")
        if (errorCode === "unauthorized")
            return qsTr("Login expired; log in again")
        if (errorCode === "server_error")
            return qsTr("Server error")
        if (errorCode === "local_error")
            return qsTr("Could not update the local data")
        return ""
    }

    function submit() {
        if (!syncService || root.connecting)
            return
        errorCode = ""
        syncService.login(hostField.text, portField.text, userField.text, passwordField.text)
    }

    function openDialog() {
        if (!syncService)
            return
        hostField.text = syncService.host
        portField.text = syncService.port !== "" ? syncService.port : "8080"
        userField.text = syncService.username
        passwordField.text = ""
        errorCode = syncService.lastError
        open()
        Qt.callLater(function() {
            if (root.loggedIn)
                return
            if (hostField.text.trim() !== "" && portField.text.trim() !== ""
                    && userField.text.trim() !== "")
                passwordField.forceActiveFocus()
            else
                hostField.forceActiveFocus()
        })
    }

    Connections {
        target: root.syncService

        function onLoginSucceeded() {
            root.errorCode = ""
            root.close()
        }

        function onLoginFailed(code) {
            root.errorCode = code
        }

        function onSyncFinished(ok) {
            if (!ok && root.syncService && root.syncService.lastError !== "" && root.visible)
                root.errorCode = root.syncService.lastError
        }

        function onStateChanged() {
            if (!root.visible || root.loggedIn)
                return
            if (root.syncService && root.syncService.lastError !== "")
                root.errorCode = root.syncService.lastError
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 6

        ColumnLayout {
            visible: !root.loggedIn
            Layout.fillWidth: true
            spacing: 4

            Label { text: qsTr("Server IP address") }
            TextField {
                id: hostField
                objectName: "syncHostField"
                Layout.fillWidth: true
                placeholderText: "192.168.1.100"
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
                selectByMouse: true
            }
            Label { text: qsTr("Port") }
            TextField {
                id: portField
                objectName: "syncPortField"
                Layout.fillWidth: true
                placeholderText: "8080"
                inputMethodHints: Qt.ImhDigitsOnly
                validator: IntValidator { bottom: 1; top: 65535 }
                selectByMouse: true
            }
            Label { text: qsTr("Username") }
            TextField {
                id: userField
                objectName: "syncUserField"
                Layout.fillWidth: true
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                selectByMouse: true
            }
            Label { text: qsTr("Password") }
            TextField {
                id: passwordField
                objectName: "syncPasswordField"
                Layout.fillWidth: true
                echoMode: TextInput.Password
                selectByMouse: true
                onAccepted: if (loginButton.enabled) root.submit()
            }
        }

        ColumnLayout {
            visible: root.loggedIn
            Layout.fillWidth: true
            spacing: 6

            Label {
                objectName: "syncLoggedInLabel"
                text: qsTr("Logged in as %1").arg(root.syncService ? root.syncService.username : "")
                font.bold: true
                Layout.fillWidth: true
            }
            Label {
                objectName: "syncServerLabel"
                text: root.syncService
                      ? root.syncService.host + ":" + root.syncService.port
                      : ""
                color: "#8E8E93"
                Layout.fillWidth: true
            }
            Label {
                objectName: "syncStatusLabel"
                visible: text !== ""
                text: root.syncing ? qsTr("Syncing…")
                      : root.syncService && root.syncService.lastSync !== ""
                        ? qsTr("Last sync: %1").arg(root.syncService.lastSync)
                        : ""
                color: "#8E8E93"
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Label {
            objectName: "syncBusyLabel"
            visible: !root.loggedIn && root.connecting
            text: qsTr("Connecting…")
            color: "#8E8E93"
            Layout.fillWidth: true
        }
        Label {
            objectName: "syncErrorLabel"
            visible: text !== ""
            text: root.errorText()
            color: "#FF3B30"
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }

    footer: DialogButtonBox {
        Button {
            objectName: "syncSyncNowButton"
            visible: root.loggedIn
            text: qsTr("Sync now")
            flat: true
            enabled: !root.syncing && !root.connecting
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                root.errorCode = ""
                if (root.syncService)
                    root.syncService.syncNow()
            }
        }
        Button {
            objectName: "syncLogoutButton"
            visible: root.loggedIn
            text: qsTr("Log out")
            flat: true
            Material.foreground: "#FF3B30"
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                root.errorCode = ""
                passwordField.text = ""
                if (root.syncService)
                    root.syncService.logout()
            }
        }
        Button {
            id: loginButton
            objectName: "syncLoginButton"
            visible: !root.loggedIn
            text: qsTr("Login")
            flat: true
            enabled: root.syncService !== null && !root.connecting
                     && hostField.text.trim() !== "" && portField.text.trim() !== ""
                     && userField.text.trim() !== "" && passwordField.text !== ""
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            onClicked: root.submit()
        }
        Button {
            objectName: "syncCloseButton"
            text: qsTr("Close")
            flat: true
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
