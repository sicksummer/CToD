pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts
// Windows only: TrayIcon, loaded on demand (see trayLoader).
import "../platform/windows"

ApplicationWindow {
    id: root

    required property var todoModel
    required property var dayFilter
    // What the date view shows (calendar, completed todos), remembered between runs (ViewState).
    property var viewState: null
    required property var languageManager
    required property var notesEditor
    // Reusable fixed texts for the notes toolbar's pattern button (PatternStore); optional.
    property var patternStore: null
    property var locationService: null
    property var imagePaster: null
    // AMap services (search, address lookup, navigation links, coordinate conversion).
    property var amapService: null
    // Login and manual sync with a CToD server account (SyncService).
    property var syncService: null
    // Deleted todos (TrashModel).
    property var trashModel: null
    // Chinese lunar dates for the date view (LunarCalendar).
    property var lunarCalendar: null
    // Windows: an icon in the notification area, and closing the window asks whether to
    // minimize to it or quit.
    property bool trayEnabled: false
    readonly property bool trayReady: trayLoader.item !== null && (trayLoader.item as TrayIcon).available
    property bool quitting: false
    // {version, author} for the About dialog.
    property var appInfo: ({})

    width: 420
    height: 720
    visible: true
    title: "CToD"

    Material.accent: "#007AFF"

    // defaultDate ("YYYY-MM-DD" or "") is the day picked when creating a todo: today or an
    // earlier day creates it today, a later day on that day (see TodoDetailPage.load()).
    function openDetail(todoId, defaultDate) {
        stack.push(detailComponent, { todoId: todoId, defaultDate: defaultDate || "" })
    }

    // An existing todo's details read-only, with Edit / Copy to buttons (a search result's "View").
    function viewDetail(todoId) {
        stack.push(detailComponent, { todoId: todoId, viewOnly: true })
    }

    // Open the compare/merge view for a conflict uuid (red ! icon or right after a manual sync).
    function openConflictUuid(uuid) {
        if (!root.syncService || !uuid)
            return
        uuid = String(uuid)
        if (typeof root.syncService.prepareConflict === "function")
            root.syncService.prepareConflict(uuid)
        const list = root.syncService.conflicts || []
        let found = false
        for (let i = 0; i < list.length; ++i) {
            if (list[i].uuid === uuid) {
                found = true
                break
            }
        }
        if (!found)
            return
        conflictDialog.targetUuid = uuid
        if (conflictDialog.opened)
            conflictDialog.prepare()
        else
            conflictDialog.open()
    }

    // The red exclamation icon on a conflicted event: open the compare/merge view for it.
    function openConflict(todoId) {
        const item = root.todoModel.get(todoId)
        const uuid = item && item.uuid ? String(item.uuid) : ""
        if (uuid)
            root.openConflictUuid(uuid)
    }

    function showFromTray() {
        if (root.visibility === Window.Minimized || !root.visible)
            root.showNormal()
        root.raise()
        root.requestActivate()
    }

    function saveOpenDetail() {
        const detail = stack.currentItem as TodoDetailPage
        if (detail)
            detail.saveIfValid()
    }

    function goBack() {
        const detail = stack.currentItem as TodoDetailPage
        if (imageViewer.opened)
            imageViewer.close()
        else if (detail)
            detail.cancel()
        else if (stack.depth > 1)
            stack.pop()
    }

    // view "" (the date view) or "trash" (the keyboard shortcuts below).
    function showView(view) {
        if (view === "trash") {
            if (stack.depth === 1)
                stack.push(trashComponent)
            return
        }
        if (stack.depth > 1)
            stack.pop()
    }

    function quitApp() {
        closeDialog.close()
        root.quitting = true
        root.saveOpenDetail()
        Qt.quit()
    }

    // Closing the window while editing keeps the edits, as long as they can be saved.
    onClosing: function(close) {
        if (root.trayReady && !root.quitting) {
            close.accepted = false
            closeDialog.open()
            return
        }
        root.saveOpenDetail()
        // With the tray, the app does not quit by itself when its last window closes.
        if (root.trayEnabled)
            Qt.quit()
    }

    Loader {
        id: trayLoader
        active: root.trayEnabled
        source: "../platform/windows/TrayIcon.qml"
    }

    Connections {
        target: trayLoader.item
        ignoreUnknownSignals: true
        function onOpenRequested() { root.showFromTray() }
        function onQuitRequested() { root.quitApp() }
    }

    Dialog {
        id: closeDialog
        objectName: "closeDialog"
        anchors.centerIn: parent
        width: Math.max(240, Math.min(root.width - 32, 360))
        modal: true
        title: qsTr("Close CToD")

        ColumnLayout {
            anchors.fill: parent

            Label {
                text: qsTr("Minimize CToD to the notification area, or quit?")
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "closeCancelButton"
                text: qsTr("Cancel")
                flat: true
                onClicked: closeDialog.close()
            }
            Button {
                objectName: "closeMinimizeButton"
                text: qsTr("Minimize")
                flat: true
                onClicked: {
                    closeDialog.close()
                    root.hide()
                }
            }
            Button {
                objectName: "closeQuitButton"
                text: qsTr("Quit")
                flat: true
                Material.foreground: "#FF3B30"
                onClicked: root.quitApp()
            }
        }
    }

    Shortcut {
        sequences: ["Esc", StandardKey.Back]
        enabled: imageViewer.opened || stack.depth > 1
        onActivated: root.goBack()
    }

    // Off while a todo is open (its edits are not left behind).
    readonly property bool viewShortcutsEnabled: (stack.currentItem as TodoDetailPage) === null
    // Date view only: Ctrl+Q / Ctrl+W toggle calendar / completed todos, Ctrl+F opens search,
    // Ctrl+N adds like the "+" button and Ctrl+D deletes the hovered row after confirmation.
    readonly property bool dateViewShortcutsEnabled: root.viewShortcutsEnabled && stack.depth === 1
    Shortcut {
        objectName: "searchShortcut"
        sequence: "Ctrl+F"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.openSearch()
    }
    Shortcut {
        objectName: "newShortcut"
        sequence: "Ctrl+N"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.addNew()
    }
    Shortcut {
        objectName: "deleteShortcut"
        sequence: "Ctrl+D"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.deleteHovered()
    }
    // Windows: Ctrl+E edits the todo under the mouse (its title or notes) in the date view (not
    // over the trash).
    Shortcut {
        objectName: "editShortcut"
        sequence: "Ctrl+E"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.editHovered()
    }
    // Ctrl+Q / Ctrl+W: show or hide the calendar / the day's completed todos, like the buttons
    // next to the day title.
    Shortcut {
        objectName: "calendarShortcut"
        sequence: "Ctrl+Q"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.toggleCalendar()
    }
    Shortcut {
        objectName: "completedShortcut"
        sequence: "Ctrl+W"
        enabled: root.dateViewShortcutsEnabled
        onActivated: listPage.toggleCompleted()
    }

    StackView {
        id: stack
        anchors.fill: parent

        // The details page slides up like a sheet.
        pushEnter: Transition {
            YAnimator { from: stack.height; to: 0; duration: 250; easing.type: Easing.OutCubic }
        }
        pushExit: Transition {}
        popEnter: Transition {}
        popExit: Transition {
            YAnimator { from: 0; to: stack.height; duration: 200; easing.type: Easing.InCubic }
        }

        initialItem: TodoListPage {
            id: listPage
            todoModel: root.todoModel
            dayFilter: root.dayFilter
            viewState: root.viewState
            languageManager: root.languageManager
            amapService: root.amapService
            syncService: root.syncService
            lunarCalendar: root.lunarCalendar
            notesEditor: root.notesEditor
            appInfo: root.appInfo
            onOpenRequested: function(todoId) { root.openDetail(todoId) }
            onViewRequested: function(todoId) { root.viewDetail(todoId) }
            onConflictRequested: function(todoId) { root.openConflict(todoId) }
            onNewRequested: function(date) { root.openDetail(-1, date) }
            onImageRequested: function(url) { imageViewer.show(url) }
            onTrashRequested: stack.push(trashComponent)
        }
    }

    Component {
        id: detailComponent

        TodoDetailPage {
            todoModel: root.todoModel
            locationService: root.locationService
            amapService: root.amapService
            imagePaster: root.imagePaster
            notesEditor: root.notesEditor
            patternStore: root.patternStore
            onCloseRequested: stack.pop()
            onImageRequested: function(url) { imageViewer.show(url) }
        }
    }

    // Deleted todos: tap one to restore it on its own day or today; "Clear all" deletes them for good.
    Component {
        id: trashComponent

        Page {
            id: trashPage
            objectName: "trashPage"

            function dateText(dueDate) {
                return new Date(dueDate + "T00:00:00").toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.ShortFormat)
            }

            background: Rectangle {
                color: "#F2F2F7"
            }

            header: Item {
                implicitHeight: 64

                RoundButton {
                    objectName: "trashCloseButton"
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    width: 48
                    height: 48
                    text: "✕"
                    font.pixelSize: 18
                    Material.background: "white"
                    onClicked: stack.pop()
                }
                Label {
                    anchors.centerIn: parent
                    text: qsTr("Trash")
                    font.pixelSize: 17
                    font.bold: true
                }
                Button {
                    objectName: "emptyTrashButton"
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    flat: true
                    text: qsTr("Clear all")
                    enabled: root.trashModel !== null && root.trashModel.count > 0
                    Material.foreground: "#FF3B30"
                    onClicked: emptyDialog.open()
                }
            }

            ListView {
                id: trashList
                objectName: "trashList"
                anchors.fill: parent
                clip: true
                model: root.trashModel

                delegate: ItemDelegate {
                    id: trashRow
                    required property int todoId
                    required property string title
                    required property string dueDate
                    required property string dueTime
                    required property bool done
                    width: ListView.view.width

                    contentItem: ColumnLayout {
                        spacing: 2

                        Label {
                            text: trashRow.title
                            elide: Text.ElideRight
                            font.strikeout: trashRow.done
                            Layout.fillWidth: true
                        }
                        Label {
                            text: (trashRow.dueDate !== ""
                                   ? trashPage.dateText(trashRow.dueDate) + (trashRow.dueTime ? " " + trashRow.dueTime : "")
                                   : qsTr("No date"))
                                  + (trashRow.done ? " · " + qsTr("Completed") : "")
                            color: "#8E8E93"
                            font.pixelSize: 12
                            Layout.fillWidth: true
                        }
                    }
                    onClicked: restoreMenu.openFor(trashRow, todoId, dueDate)
                }

                Label {
                    anchors.centerIn: parent
                    visible: trashList.count === 0
                    text: qsTr("Trash is empty")
                    opacity: 0.5
                }
            }

            Menu {
                id: restoreMenu
                objectName: "restoreMenu"
                property int todoId: -1
                property string dueDate: ""
                onAboutToShow: currentIndex = -1

                function openFor(item, id, date) {
                    todoId = id
                    dueDate = date
                    popup(item, item.width - width - 8, item.height / 2)
                }

                MenuItem {
                    objectName: "restoreSameDayItem"
                    text: restoreMenu.dueDate !== "" ? qsTr("Restore to %1").arg(trashPage.dateText(restoreMenu.dueDate))
                                                     : qsTr("Restore")
                    onTriggered: root.todoModel.restore(restoreMenu.todoId, false)
                }
                MenuItem {
                    objectName: "restoreTodayItem"
                    text: qsTr("Restore to today")
                    onTriggered: root.todoModel.restore(restoreMenu.todoId, true)
                }
            }

            Dialog {
                id: emptyDialog
                objectName: "emptyTrashDialog"
                anchors.centerIn: parent
                width: Math.max(240, Math.min(trashPage.width - 32, 360))
                modal: true
                title: qsTr("Clear all")
                onAccepted: root.todoModel.emptyTrash()

                // In a layout (not a direct child) so the wrapped text does not loop through the
                // dialog's implicitHeight.
                ColumnLayout {
                    anchors.fill: parent

                    Label {
                        text: qsTr("Permanently delete all %1 tasks in the trash? This cannot be undone.")
                              .arg(root.trashModel ? root.trashModel.count : 0)
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }

                footer: DialogButtonBox {
                    Button {
                        text: qsTr("Cancel")
                        flat: true
                        DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
                    }
                    Button {
                        objectName: "confirmEmptyTrashButton"
                        text: qsTr("Delete")
                        flat: true
                        Material.foreground: "#FF3B30"
                        DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
                    }
                }
            }
        }
    }

    // Full-size view of an image attachment: wheel / pinch / double-click to zoom, drag to pan.
    Popup {
        id: imageViewer
        objectName: "imageViewer"
        property url source
        property real zoom: 1
        readonly property real maxZoom: 8

        function show(url) {
            source = url
            zoom = 1
            open()
        }

        // Zoom to z while keeping the viewport point (vx, vy) under the cursor or fingers.
        function zoomAt(z, vx, vy) {
            z = Math.max(1, Math.min(maxZoom, z))
            const factor = z / zoom
            const px = flick.contentX + vx
            const py = flick.contentY + vy
            zoom = z
            flick.contentX = Math.max(0, Math.min(px * factor - vx, flick.contentWidth - flick.width))
            flick.contentY = Math.max(0, Math.min(py * factor - vy, flick.contentHeight - flick.height))
        }

        parent: Overlay.overlay
        x: 0
        y: 0
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0
        padding: 0
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        background: Rectangle {
            color: "black"
        }

        Flickable {
            id: flick
            objectName: "imageFlick"
            anchors.fill: parent
            contentWidth: width * imageViewer.zoom
            contentHeight: height * imageViewer.zoom
            boundsBehavior: Flickable.StopAtBounds
            clip: true

            PinchArea {
                property real startZoom: 1
                width: flick.contentWidth
                height: flick.contentHeight
                onPinchStarted: startZoom = imageViewer.zoom
                onPinchUpdated: function(pinch) {
                    imageViewer.zoomAt(startZoom * pinch.scale, pinch.center.x - flick.contentX,
                                       pinch.center.y - flick.contentY)
                }

                Image {
                    anchors.fill: parent
                    anchors.margins: 8
                    source: imageViewer.source
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    mipmap: true
                }
                MouseArea {
                    anchors.fill: parent
                    onDoubleClicked: function(mouse) {
                        imageViewer.zoomAt(imageViewer.zoom > 1 ? 1 : 2.5, mouse.x - flick.contentX,
                                           mouse.y - flick.contentY)
                    }
                    onWheel: function(wheel) {
                        imageViewer.zoomAt(imageViewer.zoom * Math.pow(1.2, wheel.angleDelta.y / 120),
                                           wheel.x - flick.contentX, wheel.y - flick.contentY)
                    }
                }
            }

            // Right click on the image: "Copy" puts the image on the clipboard.
            TapHandler {
                objectName: "imageViewerRightClick"
                acceptedButtons: Qt.RightButton
                onTapped: imageMenu.popup()
            }
        }

        RoundButton {
            objectName: "closeImageButton"
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 12
            width: 44
            height: 44
            text: "✕"
            font.pixelSize: 16
            Material.background: "#80FFFFFF"
            onClicked: imageViewer.close()
        }
    }

    Menu {
        id: imageMenu
        objectName: "imageMenu"
        MenuItem {
            objectName: "copyImageItem"
            text: qsTr("Copy")
            onTriggered: if (root.imagePaster) root.imagePaster.copyImage(imageViewer.source)
        }
    }

    Connections {
        target: root.syncService
        ignoreUnknownSignals: true
        function onConflictsChanged() { Qt.callLater(conflictDialog.refreshState) }
        function onConflictsDetected(count) {
            const list = root.syncService && root.syncService.conflicts ? root.syncService.conflicts : []
            if (list.length > 0)
                root.openConflictUuid(String(list[0].uuid || ""))
        }
    }

    Dialog {
        id: conflictDialog
        objectName: "syncConflictDialog"
        anchors.centerIn: parent
        width: Math.max(300, Math.min(root.width - 24, 620))
        height: Math.min(root.height - 48, 650)
        modal: true
        closePolicy: Popup.CloseOnEscape
        title: qsTr("Sync conflict")
        property string targetUuid: ""
        property var conflict: {
            const list = root.syncService && root.syncService.conflicts ? root.syncService.conflicts : []
            for (let i = 0; i < list.length; ++i) {
                if (list[i].uuid === targetUuid)
                    return list[i]
            }
            return null
        }
        property var localRow: conflict ? conflict.local : null
        property var serverRow: conflict ? conflict.server : null
        readonly property bool localDeleted: localRow === null
                                            || Boolean(localRow && localRow.deleted_at)
        readonly property bool serverDeleted: serverRow === null
                                             || Boolean(serverRow && serverRow.deleted_at)
        readonly property bool deleteConflict: localDeleted && !serverDeleted
        readonly property bool showStatus: !localDeleted && !serverDeleted
                                             && Boolean(localRow.done) !== Boolean(serverRow.done)

        function refreshState() {
            if (opened && !conflict)
                close()
        }

        function notesText(row) {
            const notes = row && row.notes ? String(row.notes) : ""
            return notes !== "" ? notes : "—"
        }

        function scheduleText(row) {
            if (!row)
                return "—"
            const date = row.due_date ? String(row.due_date) : ""
            const time = row.due_time ? String(row.due_time) : ""
            const text = (date + " " + time).trim()
            return text !== "" ? text : "—"
        }

        function prepare() {
            const c = conflict
            if (!c)
                return
            const base = c.local ? c.local : c.server
            titleField.text = base ? String(base.title || "") : ""
            notesArea.text = base ? String(base.notes || "") : ""
            dateField.text = base ? String(base.due_date || "") : ""
            timeField.text = base ? String(base.due_time || "") : ""
        }

        function useServer() {
            const c = conflict
            if (!c)
                return
            if (root.syncService.resolveConflict(c.uuid, { source: "server" }))
                close()
        }

        function useLocal() {
            const c = conflict
            if (!c || !c.local)
                return
            if (root.syncService.resolveConflict(c.uuid, { source: "local" }))
                close()
        }

        function submit() {
            const c = conflict
            if (!c || localDeleted || deleteConflict)
                return
            if (root.syncService.resolveConflict(c.uuid, {
                source: "merged",
                title: titleField.text,
                notes: notesArea.text,
                dueDate: dateField.text.trim(),
                dueTime: timeField.text.trim()
            }))
                close()
        }

        function removeEvent() {
            const c = conflict
            if (!c)
                return
            if (root.syncService.resolveConflict(c.uuid, { delete: true }))
                close()
        }

        onOpened: prepare()

        ColumnLayout {
            anchors.fill: parent
            spacing: 8

            Label {
                objectName: "conflictIntro"
                text: conflictDialog.deleteConflict
                      ? qsTr("Deleted locally, but the event was changed on the server.")
                      : (conflictDialog.serverDeleted
                         ? qsTr("The event was deleted on the server.")
                         : qsTr("This event was changed on the server. Choose a version or merge them."))
                color: "#8E8E93"
                font.pixelSize: 12
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }

            RowLayout {
                spacing: 10
                Layout.fillWidth: true

                Rectangle {
                    objectName: "conflictLocalCard"
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    Layout.minimumWidth: 0
                    implicitHeight: localCard.implicitHeight + 20
                    radius: 10
                    color: "#FFF7F6"
                    border.color: "#FFD0CC"

                    ColumnLayout {
                        id: localCard
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4

                        Label {
                            text: qsTr("Local version")
                            font.pixelSize: 13
                            font.bold: true
                            Layout.fillWidth: true
                        }
                        Label {
                            objectName: "conflictLocalDeleted"
                            visible: conflictDialog.localDeleted
                            text: qsTr("Deleted locally")
                            color: "#FF3B30"
                            font.pixelSize: 13
                            font.bold: true
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.localDeleted
                            text: qsTr("Title")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictLocalTitle"
                            visible: !conflictDialog.localDeleted
                            text: conflictDialog.localRow ? String(conflictDialog.localRow.title || "") : ""
                            font.pixelSize: 13
                            font.bold: true
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.localDeleted
                            text: qsTr("Notes")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictLocalNotes"
                            visible: !conflictDialog.localDeleted
                            text: conflictDialog.notesText(conflictDialog.localRow)
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            maximumLineCount: 6
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.localDeleted
                            text: qsTr("Date")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictLocalDate"
                            visible: !conflictDialog.localDeleted
                            text: conflictDialog.scheduleText(conflictDialog.localRow)
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.localDeleted && conflictDialog.showStatus
                            text: qsTr("Status")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictLocalStatus"
                            visible: !conflictDialog.localDeleted && conflictDialog.showStatus
                            text: conflictDialog.localRow && conflictDialog.localRow.done
                                  ? qsTr("Completed") : qsTr("Not completed")
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                }

                Rectangle {
                    objectName: "conflictServerCard"
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    Layout.minimumWidth: 0
                    implicitHeight: serverCard.implicitHeight + 20
                    radius: 10
                    color: "#F6FAFF"
                    border.color: "#CFE3FF"

                    ColumnLayout {
                        id: serverCard
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4

                        Label {
                            text: qsTr("Server version")
                            font.pixelSize: 13
                            font.bold: true
                            Layout.fillWidth: true
                        }
                        Label {
                            objectName: "conflictServerDeleted"
                            visible: conflictDialog.serverDeleted
                            text: qsTr("Deleted on server")
                            color: "#FF3B30"
                            font.pixelSize: 13
                            font.bold: true
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.serverDeleted
                            text: qsTr("Title")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictServerTitle"
                            visible: !conflictDialog.serverDeleted
                            text: conflictDialog.serverRow ? String(conflictDialog.serverRow.title || "") : ""
                            font.pixelSize: 13
                            font.bold: true
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.serverDeleted
                            text: qsTr("Notes")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictServerNotes"
                            visible: !conflictDialog.serverDeleted
                            text: conflictDialog.notesText(conflictDialog.serverRow)
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            maximumLineCount: 6
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.serverDeleted
                            text: qsTr("Date")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictServerDate"
                            visible: !conflictDialog.serverDeleted
                            text: conflictDialog.scheduleText(conflictDialog.serverRow)
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: !conflictDialog.serverDeleted && conflictDialog.showStatus
                            text: qsTr("Status")
                            color: "#8E8E93"
                            font.pixelSize: 11
                        }
                        Label {
                            objectName: "conflictServerStatus"
                            visible: !conflictDialog.serverDeleted && conflictDialog.showStatus
                            text: conflictDialog.serverRow && conflictDialog.serverRow.done
                                  ? qsTr("Completed") : qsTr("Not completed")
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                }
            }

            ColumnLayout {
                visible: !conflictDialog.deleteConflict && !conflictDialog.localDeleted
                spacing: 4
                Layout.fillWidth: true

                Label {
                    text: qsTr("Merged version")
                    font.pixelSize: 13
                    font.bold: true
                    Layout.fillWidth: true
                }
                Label { text: qsTr("Title"); color: "#8E8E93"; font.pixelSize: 11 }
                TextField {
                    id: titleField
                    objectName: "conflictMergedTitle"
                    placeholderText: qsTr("Title")
                    Layout.fillWidth: true
                }
                Label { text: qsTr("Notes"); color: "#8E8E93"; font.pixelSize: 11 }
                TextArea {
                    id: notesArea
                    objectName: "conflictMergedNotes"
                    placeholderText: qsTr("Notes")
                    wrapMode: TextEdit.Wrap
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 70
                }
                RowLayout {
                    spacing: 10
                    Layout.fillWidth: true
                    ColumnLayout {
                        spacing: 2
                        Layout.fillWidth: true
                        Label { text: qsTr("Date"); color: "#8E8E93"; font.pixelSize: 11 }
                        TextField {
                            id: dateField
                            objectName: "conflictMergedDate"
                            placeholderText: "YYYY-MM-DD"
                            Layout.fillWidth: true
                        }
                    }
                    ColumnLayout {
                        spacing: 2
                        Layout.fillWidth: true
                        Label { text: qsTr("Time"); color: "#8E8E93"; font.pixelSize: 11 }
                        TextField {
                            id: timeField
                            objectName: "conflictMergedTime"
                            placeholderText: "HH:MM"
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }

        footer: ColumnLayout {
            width: conflictDialog.width - 32
            spacing: 4

            RowLayout {
                spacing: 4
                Layout.alignment: Qt.AlignRight
                Button {
                    objectName: "conflictUseServerButton"
                    text: qsTr("Use server version")
                    flat: true
                    onClicked: conflictDialog.useServer()
                }
                Button {
                    objectName: "conflictUseLocalButton"
                    text: qsTr("Use local version")
                    flat: true
                    visible: !conflictDialog.localDeleted
                    onClicked: conflictDialog.useLocal()
                }
                Button {
                    objectName: "conflictSaveButton"
                    text: qsTr("Save merged")
                    flat: true
                    highlighted: true
                    visible: !conflictDialog.deleteConflict && !conflictDialog.localDeleted
                    enabled: titleField.text.trim().length > 0
                    onClicked: conflictDialog.submit()
                }
                Button {
                    objectName: "conflictDeleteButton"
                    text: qsTr("Delete on server")
                    flat: true
                    Material.foreground: "#FF3B30"
                    visible: conflictDialog.deleteConflict
                    onClicked: conflictDialog.removeEvent()
                }
            }
            Button {
                objectName: "conflictLaterButton"
                text: qsTr("Close")
                flat: true
                Layout.alignment: Qt.AlignRight
                onClicked: conflictDialog.close()
            }
        }
    }
}
