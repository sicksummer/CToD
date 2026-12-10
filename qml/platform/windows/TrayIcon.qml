import QtQuick
import Qt.labs.platform as Platform

// Windows notification-area icon: click it (or "Open") to show the window again after it was
// minimized to the tray; "Quit" exits the app.
Platform.SystemTrayIcon {
    id: tray

    signal openRequested()
    signal quitRequested()

    visible: true
    icon.source: Qt.resolvedUrl("../../../res/wawaj.png")
    tooltip: "CToD"

    onActivated: function(reason) {
        if (reason !== Platform.SystemTrayIcon.Context)
            tray.openRequested()
    }

    menu: Platform.Menu {
        Platform.MenuItem {
            text: qsTr("Open CToD")
            onTriggered: tray.openRequested()
        }
        Platform.MenuItem {
            text: qsTr("Quit")
            onTriggered: tray.quitRequested()
        }
    }
}
