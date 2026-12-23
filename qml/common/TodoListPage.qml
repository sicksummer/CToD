pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Main page: the date view, a calendar (dots mark days with todos: green when all are done, red
// otherwise) and the selected day's todos in the manual order, completed ones included unless hidden
// (the button next to the day's title). A todo not completed yet shows on every day from its date
// to today (it is carried over, see model.shown_until).
Page {
    id: page

    required property var todoModel
    required property var dayFilter
    // What the date view shows (the calendar and the day's completed todos), remembered between
    // runs (ViewState, QSettings); null when there is none, then the calendar is shown.
    property var viewState: null
    readonly property bool calendarShown: viewState ? viewState.calendarShown : true
    // Whether the day's completed todos are shown (the filter follows viewState, see main.py).
    readonly property bool showCompleted: viewState ? viewState.showCompleted : dayFilter.showCompleted
    required property var languageManager
    property var amapService: null
    // Notes clipboard (copying notes with their images; see ctod/common/notes.py).
    property var notesEditor: null
    // Manual sync with a CToD server account (SyncService); null without it.
    property var syncService: null
    // Brief summary of the last manual sync shown to the right of the sync button.
    property var syncResult: ({})
    property bool syncResultVisible: false
    readonly property var syncResultItems: {
        if (!page.syncResultVisible || !page.syncResult)
            return []
        const r = page.syncResult
        const items = []
        if (r.newFromServer > 0) {
            items.push({ key: "newFromServer", icon: "add", arrow: "arrowDown",
                         text: String(r.newFromServer), color: "#248A3D",
                         label: qsTr("%1 new from server").arg(r.newFromServer) })
        }
        if (r.newToServer > 0) {
            items.push({ key: "newToServer", icon: "add", arrow: "arrowUp",
                         text: String(r.newToServer), color: "#007AFF",
                         label: qsTr("%1 new to server").arg(r.newToServer) })
        }
        if (r.updatedFromServer > 0) {
            items.push({ key: "updatedFromServer", icon: "edit", arrow: "arrowDown",
                         text: String(r.updatedFromServer), color: "#248A3D",
                         label: qsTr("%1 updated from server").arg(r.updatedFromServer) })
        }
        if (r.updatedToServer > 0) {
            items.push({ key: "updatedToServer", icon: "edit", arrow: "arrowUp",
                         text: String(r.updatedToServer), color: "#007AFF",
                         label: qsTr("%1 updated to server").arg(r.updatedToServer) })
        }
        if (r.deletedLocalToServer > 0) {
            items.push({ key: "deletedLocalToServer", icon: "delete", arrow: "arrowUp",
                         text: String(r.deletedLocalToServer), color: "#FF9500",
                         label: qsTr("%1 deleted locally and synced to server").arg(r.deletedLocalToServer) })
        }
        if (r.deletedServerToLocal > 0) {
            items.push({ key: "deletedServerToLocal", icon: "delete", arrow: "arrowDown",
                         text: String(r.deletedServerToLocal), color: "#FF9500",
                         label: qsTr("%1 deleted on server and synced to local").arg(r.deletedServerToLocal) })
        }
        if (r.trashToServer > 0) {
            items.push({ key: "trashToServer", icon: "delete", arrow: "arrowUp",
                         text: String(r.trashToServer), color: "#FF9500",
                         label: qsTr("%1 trash change synced to server").arg(r.trashToServer) })
        }
        if (r.trashFromServer > 0) {
            items.push({ key: "trashFromServer", icon: "delete", arrow: "arrowDown",
                         text: String(r.trashFromServer), color: "#FF9500",
                         label: qsTr("%1 trash change synced from server").arg(r.trashFromServer) })
        }
        if (r.patternsToServer > 0) {
            items.push({ key: "patternsToServer", icon: "pattern", arrow: "arrowUp",
                         text: String(r.patternsToServer), color: "#5856D6",
                         label: qsTr("%1 title pattern change synced to server").arg(r.patternsToServer) })
        }
        if (r.patternsFromServer > 0) {
            items.push({ key: "patternsFromServer", icon: "pattern", arrow: "arrowDown",
                         text: String(r.patternsFromServer), color: "#5856D6",
                         label: qsTr("%1 title pattern change synced from server").arg(r.patternsFromServer) })
        }
        if (r.amapToServer > 0) {
            items.push({ key: "amapToServer", icon: "map", arrow: "arrowUp",
                         text: String(r.amapToServer), color: "#32ADE6",
                         label: qsTr("%1 AMap key change synced to server").arg(r.amapToServer) })
        }
        if (r.amapFromServer > 0) {
            items.push({ key: "amapFromServer", icon: "map", arrow: "arrowDown",
                         text: String(r.amapFromServer), color: "#32ADE6",
                         label: qsTr("%1 AMap key change synced from server").arg(r.amapFromServer) })
        }
        if (r.orderChanged === true) {
            items.push({ key: "orderChanged", icon: "swapVert", arrow: "",
                         text: qsTr("Order changed"), color: "#5856D6",
                         label: qsTr("Order changed") })
        }
        if (r.conflicts > 0) {
            items.push({ key: "conflicts", icon: "warning", arrow: "",
                         text: String(r.conflicts), color: "#FF3B30",
                         label: qsTr("%1 conflict(s)").arg(r.conflicts) })
        }
        if (items.length === 0) {
            items.push({ key: "upToDate", icon: "check", arrow: "",
                         text: qsTr("Up to date"), color: "#248A3D",
                         label: qsTr("Up to date") })
        }
        return items
    }
    Timer {
        id: syncResultTimer
        interval: 5000
        repeat: false
        onTriggered: page.syncResultVisible = false
    }
    Connections {
        target: page.syncService
        ignoreUnknownSignals: true
        function onSyncResult(newFromServer, newToServer, updatedFromServer, updatedToServer,
                              deletedLocalToServer, deletedServerToLocal, conflicts, orderChanged) {
            page.syncResult = {
                "newFromServer": newFromServer,
                "newToServer": newToServer,
                "updatedFromServer": updatedFromServer,
                "updatedToServer": updatedToServer,
                "deletedLocalToServer": deletedLocalToServer,
                "deletedServerToLocal": deletedServerToLocal,
                "conflicts": conflicts,
                "orderChanged": orderChanged
            }
            page.syncResultVisible = true
            syncResultTimer.restart()
        }
        function onSyncDetails(trashToServer, trashFromServer, patternsToServer,
                               patternsFromServer, amapToServer, amapFromServer) {
            page.syncResult = Object.assign({}, page.syncResult, {
                "trashToServer": trashToServer,
                "trashFromServer": trashFromServer,
                "patternsToServer": patternsToServer,
                "patternsFromServer": patternsFromServer,
                "amapToServer": amapToServer,
                "amapFromServer": amapFromServer
            })
            page.syncResultVisible = true
            syncResultTimer.restart()
        }
        function onStateChanged() {
            if (page.syncService && page.syncService.syncing && page.syncResultVisible) {
                syncResultTimer.stop()
                page.syncResultVisible = false
            }
        }
    }
    // Top-left sync button: clicking it tells the server a manual sync is requested and pushes
    // only the events changed since the last sync.
    readonly property string serverStatusText: {
        const s = page.syncService
        if (!s)
            return ""
        if (s.connecting)
            return qsTr("Connecting…")
        if (s.syncing)
            return qsTr("Syncing…")
        return qsTr("Sync")
    }
    // Blue normally; red when local events/order/patterns/AMap key have unsynced changes or the last sync failed.
    readonly property color serverStatusColor: {
        const s = page.syncService
        if (!s)
            return "#8E8E93"
        if (s.connecting)
            return "#FF9500"
        if (s.syncing)
            return "#007AFF"
        if (s.lastError !== "")
            return "#FF3B30"
        return s.hasLocalChanges === true ? "#FF3B30" : "#007AFF"
    }
    // Clicking the sync button performs a manual sync (or opens the login dialog).
    function refreshFromServer() {
        if (!page.syncService)
            return
        if (page.syncService.loggedIn)
            page.syncService.syncNow()
        else
            loginDialog.openDialog()
    }
    // Chinese lunar dates in the date view (LunarCalendar); optional.
    property var lunarCalendar: null
    // {version, author} for the About dialog.
    property var appInfo: ({})

    signal openRequested(int todoId)
    // A search result's "View": its details read-only, with Edit / Copy to buttons.
    signal viewRequested(int todoId)
    // The red conflict icon of a row: open the compare/merge view for that event.
    signal conflictRequested(int todoId)
    // date: the due date for the new todo ("YYYY-MM-DD", or "" for none)
    signal newRequested(string date)
    signal imageRequested(string url)
    signal trashRequested()

    property date now: new Date()

    StackView.onActivated: {
        now = new Date()
        resumeSearch()
    }

    Timer {
        interval: 30000
        running: true
        repeat: true
        onTriggered: page.now = new Date()
    }

    function isoDate(d) {
        return Qt.formatDate(d, "yyyy-MM-dd")
    }

    property string pendingSearchQuery: ""
    property bool searchReturnPending: false

    // Opens search from Ctrl+F or the menu with an empty query.
    function openSearch() {
        searchReturnPending = false
        searchDialog.openDialog()
    }

    // Opens a result's details (to edit it, or read-only with viewOnly) and remembers the query so
    // closing the details returns to the matches.
    function openSearchResult(todoId, viewOnly) {
        pendingSearchQuery = searchDialog.query
        searchReturnPending = true
        searchDialog.close()
        if (viewOnly)
            page.viewRequested(todoId)
        else
            page.openRequested(todoId)
    }

    function resumeSearch() {
        if (!searchReturnPending)
            return
        searchReturnPending = false
        searchDialog.openWithQuery(pendingSearchQuery)
    }

    // The row under the mouse (null when none), for Ctrl+E and Ctrl+D.
    property var hoveredRow: null

    // Opens the row under the mouse on the details page, like its swipe action "Edit" (read-only
    // "View" for a locked todo; nothing for a carried-over day, which has neither). Returns
    // whether a row was opened.
    function editHovered() {
        const row = hoveredRow as TodoDelegate
        if (!row || !row.pointerOver || row.carried || !row.ListView.view || !row.ListView.view.visible)
            return false
        openRequested(row.todoId)
        return true
    }

    // Asks to delete the row under the mouse (same confirmation as its swipe action "Delete"):
    // a search result while the search is open, otherwise a row of the date view.
    function deleteHovered() {
        if (searchDialog.opened) {
            const result = searchDialog.hoveredRow as TodoDelegate
            if (!result || !result.pointerOver)
                return false
            deleteDialog.ask(result)
            return true
        }
        const row = hoveredRow as TodoDelegate
        if (!row || !row.pointerOver || !row.ListView.view || !row.ListView.view.visible)
            return false
        deleteDialog.ask(row)
        return true
    }

    // Same action as the "+" button in the bottom-right corner.
    function addNew() {
        page.newRequested(page.isoDate(dayCalendar.selectedDate))
    }

    // The calendar and the day's completed todos: remembered for the next start (viewState).
    function toggleCalendar() {
        if (viewState)
            viewState.calendarShown = !viewState.calendarShown
    }

    // Shows the todos of the day before (delta -1) or after (1) the picked one, or of today (0).
    function showDay(delta) {
        now = new Date()
        const d = delta === 0 ? now : dayCalendar.selectedDate
        dayCalendar.selectedDate = new Date(d.getFullYear(), d.getMonth(), d.getDate() + delta)
    }

    function toggleCompleted() {
        if (viewState)
            viewState.showCompleted = !viewState.showCompleted
        else
            dayFilter.showCompleted = !dayFilter.showCompleted
    }

    // code "" follows the system language.
    function selectLanguage(code) {
        languageMenu.dismiss()
        languageManager.language = code
    }

    header: Item {
        implicitHeight: 56

        // Manual sync button at the far left of the top bar, on the same row as "•••".
        // Clicking it syncs with the server (or opens the login dialog when not logged in).
        AbstractButton {
            id: serverStatusButton
            objectName: "serverStatus"
            visible: page.serverStatusText !== ""
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            implicitWidth: serverStatusContent.implicitWidth + 18
            implicitHeight: 28
            leftPadding: 9
            rightPadding: 9
            topPadding: 4
            bottomPadding: 4
            enabled: page.syncService !== null && !page.syncService.connecting
                          && !page.syncService.syncing
            onClicked: page.refreshFromServer()

            background: Rectangle {
                radius: height / 2
                color: serverStatusButton.down ? "#D1D1D6"
                     : serverStatusButton.hovered ? "#E5E5EA" : "transparent"
                border.width: 1
                border.color: "#D1D1D6"
            }

            contentItem: Item {
                id: serverStatusContent
                implicitWidth: serverStatusLayout.implicitWidth
                implicitHeight: serverStatusLayout.implicitHeight

                Row {
                    id: serverStatusLayout
                    anchors.centerIn: parent
                    spacing: 4

                    Icon {
                        name: "sync"
                        size: 14
                        color: page.serverStatusColor
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Label {
                        objectName: "serverStatusText"
                        text: page.serverStatusText
                        color: page.serverStatusColor
                        font.pixelSize: 12
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }

        // Brief sync result immediately to the right of the sync button (icons + counts).
        Row {
            id: syncResultRow
            objectName: "syncResult"
            visible: page.syncResultVisible && page.syncResultItems.length > 0
            anchors.left: serverStatusButton.right
            anchors.leftMargin: 8
            anchors.right: moreButton.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            clip: true
            Repeater {
                model: page.syncResultItems
                delegate: Row {
                    id: syncToken
                    objectName: "syncResult-" + modelData.key
                    required property var modelData
                    spacing: 1
                    Icon {
                        name: syncToken.modelData.icon
                        size: 12
                        color: syncToken.modelData.color
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Icon {
                        visible: syncToken.modelData.arrow !== ""
                        name: syncToken.modelData.arrow
                        size: 8
                        color: syncToken.modelData.color
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Label {
                        objectName: "syncResultLabel-" + syncToken.modelData.key
                        text: syncToken.modelData.text
                        color: "#3A3A3C"
                        font.pixelSize: 11
                        font.bold: true
                        leftPadding: 1
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    HoverHandler {
                        id: syncTokenHover
                    }
                    ToolTip.text: syncToken.modelData.label
                    ToolTip.visible: syncTokenHover.hovered
                    ToolTip.delay: 250
                }
            }
        }

        // Shown while test mode is on (About -> tap the version 5 times; off after a restart).
        Label {
            objectName: "testModeTag"
            visible: page.todoModel.testMode
            anchors.left: serverStatusButton.visible ? serverStatusButton.right : parent.left
            anchors.leftMargin: serverStatusButton.visible ? 8 : 16
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Test mode")
            color: "white"
            font.pixelSize: 12
            font.bold: true
            leftPadding: 8
            rightPadding: 8
            topPadding: 3
            bottomPadding: 3
            background: Rectangle {
                color: "#FF9500"
                radius: 6
            }
        }

        RoundButton {
            id: moreButton
            objectName: "moreButton"
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: "•••"
            flat: true
            onClicked: moreMenu.open()

            Menu {
                id: moreMenu
                x: moreButton.width - width
                // Right under the button: the items are in this menu itself, not in a submenu, which
                // Qt would center on its item and move to the window's top (under the phone's status
                // bar) when it would stick out above.
                y: moreButton.height
                // Forget the item picked last time, so it is not highlighted again.
                onAboutToShow: currentIndex = -1

                MenuItem {
                    objectName: "trashItem"
                    text: qsTr("Trash")
                    onTriggered: page.trashRequested()
                }
                MenuItem {
                    objectName: "amapKeyItem"
                    text: qsTr("AMap key…")
                    visible: page.amapService !== null
                    height: visible ? implicitHeight : 0
                    onTriggered: amapDialog.openDialog()
                }

                Menu {
                    id: languageMenu
                    objectName: "languageMenu"
                    title: qsTr("Language")
                    onAboutToShow: currentIndex = -1

                    MenuItem {
                        objectName: "language_system"
                        text: qsTr("Follow system")
                        checkable: true
                        checked: page.languageManager.language === ""
                        onTriggered: {
                            // Clicking toggles `checked` and breaks the binding; restore it.
                            checked = Qt.binding(() => page.languageManager.language === "")
                            page.selectLanguage("")
                        }
                    }

                    Repeater {
                        model: page.languageManager.languages

                        MenuItem {
                            id: languageItem
                            required property var modelData
                            objectName: "language_" + modelData.code
                            text: modelData.name
                            checkable: true
                            checked: page.languageManager.language === modelData.code
                            onTriggered: {
                                checked = Qt.binding(() => page.languageManager.language === languageItem.modelData.code)
                                page.selectLanguage(modelData.code)
                            }
                        }
                    }
                }
                MenuItem {
                    objectName: "loginItem"
                    text: qsTr("Login…")
                    onTriggered: loginDialog.openDialog()
                }
                MenuItem {
                    objectName: "searchItem"
                    text: qsTr("Search…")
                    onTriggered: page.openSearch()
                }
                MenuItem {
                    objectName: "aboutItem"
                    text: qsTr("About")
                    onTriggered: aboutDialog.openDialog()
                }
            }
        }
    }

    // Row of both views.
    Component {
        id: rowDelegate

        TodoDelegate {
            id: row
            width: ListView.view.width
            now: page.now
            testMode: page.todoModel.testMode
            // Long press and drag reorders the day's todos (see the delegate).
            reorderable: true
            // Hiding completed todos drops a todo once it is completed.
            hideWhenDone: !page.showCompleted
            todoModel: page.todoModel
            notesEditor: page.notesEditor
            onEditRequested: page.openRequested(row.todoId)
            onConflictRequested: page.conflictRequested(row.todoId)
            onPointerOverChanged: {
                if (pointerOver)
                    page.hoveredRow = row
                else if (page.hoveredRow === row)
                    page.hoveredRow = null
            }
            onImageRequested: function(url) { page.imageRequested(url) }
            onDoneToggled: function(done) { page.todoModel.setDone(row.todoId, done) }
            onExpandToggled: function(expanded) { page.todoModel.setExpanded(row.todoId, expanded) }
            onDeleteRequested: deleteDialog.ask(row)
            onCopyRequested: copyDialog.openFor(row.todoId)
            onLinkCopyRequested: function(content) { linkCopyDialog.openWith(content) }
        }
    }

    // Progress of the day picked in the calendar, shown above its first row (see
    // TodoListModel.dayCounts).
    readonly property string statsDay: dayCalendar ? isoDate(dayCalendar.selectedDate) : ""
    readonly property var dayCounts: {
        page.todoModel.revision  // count again whenever a todo changes
        return page.todoModel.dayCounts(page.statsDay)
    }

    // "Completed 3 / 8" with a progress bar; hidden when the day has no tasks.
    component DayProgress: ColumnLayout {
        id: dayProgress
        property int done: 0
        property int total: 0
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Label {
                objectName: "dayProgressLabel"
                text: qsTr("Completed %1 / %2").arg(dayProgress.done).arg(dayProgress.total)
                color: "#8E8E93"
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            Label {
                objectName: "dayProgressPercent"
                text: dayProgress.total > 0 ? Math.round(100 * dayProgress.done / dayProgress.total) + "%" : ""
                color: dayProgress.done > 0 && dayProgress.done === dayProgress.total ? "#34C759" : "#8E8E93"
                font.pixelSize: 13
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            radius: 3
            color: "#E5E5EA"

            Rectangle {
                width: dayProgress.total > 0 ? parent.width * dayProgress.done / dayProgress.total : 0
                height: parent.height
                radius: 3
                color: "#34C759"
            }
        }
    }

    ColumnLayout {
        objectName: "dateView"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        spacing: 0

        CalendarPicker {
            id: dayCalendar
            objectName: "dayCalendar"
            visible: page.calendarShown
            markers: page.todoModel.dueDays
            lunar: page.lunarCalendar
            // The days grow with the window (readable when maximized) but take at most about half
            // of the height, so the day's tasks stay visible; a wide (e.g. maximized) window gives
            // them less, so the tasks start around the middle instead of far below.
            responsive: true
            heightBudget: page.height * (page.width > page.height ? 0.4 : 0.55)
            Layout.fillWidth: true
            onPicked: function(date) { selectedDate = date }
            // Holding a day adds a todo from that day, like "+": today or an earlier day creates
            // it today, a later day on that day (see TodoDetailPage.load()).
            onHeld: function(date) {
                selectedDate = date
                page.newRequested(page.isoDate(date))
            }
        }

        Rectangle {
            visible: page.calendarShown
            color: "#D1D1D6"
            implicitHeight: 1
            Layout.fillWidth: true
        }

        RowLayout {
            spacing: 8
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 8
            Layout.topMargin: 10
            Layout.bottomMargin: 4

            Item {
                Layout.fillWidth: true
            }
            // The selected day, immediately left of the day switching buttons.
            Label {
                objectName: "selectedDateLabel"
                text: Qt.formatDate(dayCalendar.selectedDate, "yyyy/MM/dd")
                color: "#3A3A3C"
                font.pixelSize: 14
                font.bold: true
                Layout.alignment: Qt.AlignVCenter
            }
            // Which day's todos are shown: the day before, today, the day after (the calendar
            // follows; also while it is hidden).
            Repeater {
                model: [
                    { name: "previousDayButton", icon: "chevronLeft", delta: -1, tip: QT_TR_NOOP("Previous day") },
                    { name: "todayDayButton", icon: "today", delta: 0, tip: QT_TR_NOOP("Today") },
                    { name: "nextDayButton", icon: "chevronRight", delta: 1, tip: QT_TR_NOOP("Next day") }
                ]

                ToolButton {
                    id: dayButton
                    required property var modelData
                    objectName: modelData.name
                    implicitWidth: 36
                    implicitHeight: 36
                    padding: 0
                    display: AbstractButton.IconOnly
                    text: qsTr(modelData.tip)
                    // Today: nothing to go back to while today is shown.
                    enabled: modelData.delta !== 0
                             || page.isoDate(dayCalendar.selectedDate) !== page.isoDate(page.now)
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: text
                    Layout.topMargin: -8
                    Layout.bottomMargin: -8
                    onClicked: page.showDay(modelData.delta)

                    contentItem: Item {
                        Icon {
                            anchors.centerIn: parent
                            name: dayButton.modelData.icon
                            color: "#007AFF"
                            opacity: dayButton.enabled ? 1 : 0.35
                            size: dayButton.modelData.delta === 0 ? 20 : 24
                        }
                    }
                }
            }
            // Hides the day's completed todos (and shows them again): white on blue while hidden.
            ToolButton {
                id: completedToggle
                objectName: "hideCompletedToggle"
                readonly property bool hiding: !page.showCompleted
                implicitWidth: 36
                implicitHeight: 36
                padding: 0
                display: AbstractButton.IconOnly
                text: hiding ? qsTr("Show completed") : qsTr("Hide completed")
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: text
                Layout.topMargin: -8
                Layout.bottomMargin: -8
                onClicked: page.toggleCompleted()

                contentItem: Item {
                    Rectangle {
                        anchors.centerIn: parent
                        width: 28
                        height: 28
                        radius: 14
                        color: "#007AFF"
                        visible: completedToggle.hiding
                    }
                    Icon {
                        anchors.centerIn: parent
                        name: "doneAll"
                        color: completedToggle.hiding ? "white" : "#007AFF"
                        size: 20
                    }
                }
            }
            // Hides the calendar (more room for the day's todos) and shows it again.
            ToolButton {
                id: calendarToggle
                objectName: "calendarToggle"
                implicitWidth: 36
                implicitHeight: 36
                padding: 0
                display: AbstractButton.IconOnly
                text: page.calendarShown ? qsTr("Hide calendar") : qsTr("Show calendar")
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: text
                Layout.topMargin: -8
                Layout.bottomMargin: -8
                onClicked: page.toggleCalendar()

                contentItem: Item {
                    Icon {
                        anchors.centerIn: parent
                        name: page.calendarShown ? "expandLess" : "calendar"
                        color: "#007AFF"
                        size: page.calendarShown ? 24 : 20
                    }
                }
            }
        }

        // The picked day's progress, above its first row.
        DayProgress {
            objectName: "dayProgress"
            visible: page.dayCounts.total > 0
            done: page.dayCounts.done
            total: page.dayCounts.total
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 6
        }

        ListView {
            id: dayList
            objectName: "dayList"
            property int draggingId: -1
            // Where the list was scrolled to before a model reset (see the Connections below).
            property real restoreContentY: -1
            clip: true
            model: page.dayFilter
            delegate: rowDelegate
            Layout.fillWidth: true
            Layout.fillHeight: true
            move: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }
            // Only animate rows moving out of the way while dragging: during hide/show filtering
            // this transition leaves variable-height (expanded) rows and the rows after them at
            // wrong positions once a completed row is inserted again.
            displaced: dayList.draggingId >= 0 ? dragDisplaced : null
            Transition {
                id: dragDisplaced
                NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic }
            }

            Label {
                anchors.centerIn: parent
                visible: dayList.count === 0
                text: qsTr("No tasks")
                opacity: 0.5
            }
        }
    }

    Binding {
        target: page.dayFilter
        property: "date"
        value: page.isoDate(dayCalendar.selectedDate)
    }

    // A sync that brings changes from elsewhere reloads the model (a reset); keep the list
    // scrolled where it was instead of jumping back to the top.
    Connections {
        target: page.dayFilter
        function onModelAboutToBeReset() {
            dayList.restoreContentY = dayList.contentY
        }
        function onModelReset() {
            if (dayList.restoreContentY < 0)
                return
            const y = dayList.restoreContentY
            dayList.restoreContentY = -1
            Qt.callLater(function() {
                const highest = Math.max(0, dayList.contentHeight - dayList.height)
                dayList.contentY = Math.min(y, highest)
            })
        }
    }

    // A locked row's "Copy" and a search result's "Copy to": copy it to today or a later day.
    CopyDialog {
        id: copyDialog
        todoModel: page.todoModel
        now: page.now
    }

    LinkCopyDialog {
        id: linkCopyDialog
        notesEditor: page.notesEditor
        showGoto: true
    }

    LoginDialog {
        id: loginDialog
        objectName: "loginDialog"
        syncService: page.syncService
    }

    // A tag of the search's filter: a rounded chip, blue while checked (on).
    component SearchTag: AbstractButton {
        id: searchTag
        property bool on: false
        implicitWidth: searchTagLabel.implicitWidth + 24
        implicitHeight: 28
        background: Rectangle {
            radius: height / 2
            color: searchTag.on ? "#007AFF" : "#E5E5EA"
        }
        contentItem: Label {
            id: searchTagLabel
            text: searchTag.text
            color: searchTag.on ? "white" : "#3A3A3C"
            font.pixelSize: 13
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    // Search titles and notes; matching events are listed below the input.
    Dialog {
        id: searchDialog
        objectName: "searchDialog"
        property string query: ""
        readonly property var searchResults: {
            page.todoModel.revision
            return page.todoModel.search(searchDialog.query)
        }
        // Tag filter (see ctod/common/search.py SEARCH_TAGS): a match is listed when it has any of
        // the checked tags; all are checked when the dialog opens (everything is listed). "In
        // title": the query is in the title, so checking only it lists only title matches.
        readonly property var allTags: ["inTitle", "achievable", "unachievable", "today", "previous", "future",
            "completed", "notCompleted", "location", "repeat", "alarm", "notes", "images"]
        property var checkedTags: allTags.slice()
        readonly property bool allChecked: checkedTags.length === allTags.length
        readonly property var shownResults: {
            const checked = checkedTags
            return searchResults.filter(item => item.tags.some(tag => checked.indexOf(tag) >= 0))
        }

        function tagLabel(tag) {
            switch (tag) {
            case "inTitle": return qsTr("In title")
            case "achievable": return qsTr("Achievable")
            case "unachievable": return qsTr("Unachievable")
            case "today": return qsTr("Today")
            case "previous": return qsTr("Previous")
            case "future": return qsTr("Future")
            case "completed": return qsTr("Completed")
            case "notCompleted": return qsTr("Not completed")
            case "location": return qsTr("Location")
            case "repeat": return qsTr("Repeat")
            case "alarm": return qsTr("Alarm")
            case "notes": return qsTr("Notes")
            case "images": return qsTr("Images")
            }
            return tag
        }

        function toggleTag(tag) {
            const next = checkedTags.slice()
            const at = next.indexOf(tag)
            if (at >= 0)
                next.splice(at, 1)
            else
                next.push(tag)
            checkedTags = next
        }

        // "All": checks every tag, or unchecks them all when they already are.
        function toggleAllTags() {
            checkedTags = allChecked ? [] : allTags.slice()
        }
        // As large as the main window (it follows the window's size).
        parent: Overlay.overlay
        x: 0
        y: 0
        width: parent ? parent.width : page.width
        height: parent ? parent.height : page.height
        modal: true
        // Like the details page and the web: the title in the middle, ✕ at the top right (Esc too).
        header: Item {
            implicitHeight: 64

            Label {
                anchors.centerIn: parent
                text: qsTr("Search")
                font.pixelSize: 17
                font.bold: true
            }
            RoundButton {
                objectName: "searchCloseButton"
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 48
                height: 48
                text: "✕"
                font.pixelSize: 18
                Material.background: "white"
                onClicked: searchDialog.close()
            }
        }

        // Esc closes the search (not while a dialog above it, e.g. the delete confirmation, is open).
        Shortcut {
            objectName: "searchEscShortcut"
            sequences: ["Esc", StandardKey.Back]
            enabled: searchDialog.opened
            onActivated: searchDialog.close()
        }
        onOpened: {
            searchField.forceActiveFocus()
            searchField.cursorPosition = searchField.text.length
        }

        // Results whose details were hidden (todo id -> true); kept when returning from details.
        property var collapsed: ({})
        // The result under the mouse (null when none), for Ctrl+D (see page.deleteHovered).
        property var hoveredRow: null

        // Ctrl+D deletes the hovered result after confirmation. The date view's Ctrl+D (Main.qml)
        // does not reach a modal popup, so the search has its own.
        Shortcut {
            objectName: "searchDeleteShortcut"
            sequence: "Ctrl+D"
            enabled: searchDialog.opened
            onActivated: page.deleteHovered()
        }

        function setCollapsed(todoId, hidden) {
            const next = Object.assign({}, collapsed)
            if (hidden)
                next[todoId] = true
            else
                delete next[todoId]
            collapsed = next
        }

        function openDialog() {
            query = ""
            searchField.text = ""
            collapsed = {}
            checkedTags = allTags.slice()
            open()
        }

        function openWithQuery(text) {
            query = text
            searchField.text = text
            open()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 8

            TextField {
                id: searchField
                objectName: "searchField"
                placeholderText: qsTr("Search title and notes")
                selectByMouse: true
                Layout.fillWidth: true
                onTextChanged: searchDialog.query = text
            }
            // Tag chips: All, then each tag; checked ones are blue.
            Flow {
                objectName: "searchTags"
                spacing: 6
                Layout.fillWidth: true

                SearchTag {
                    objectName: "searchTag_all"
                    text: qsTr("All")
                    on: searchDialog.allChecked
                    onClicked: searchDialog.toggleAllTags()
                }
                Repeater {
                    model: searchDialog.allTags
                    delegate: SearchTag {
                        required property string modelData
                        objectName: "searchTag_" + modelData
                        text: searchDialog.tagLabel(modelData)
                        on: searchDialog.checkedTags.indexOf(modelData) >= 0
                        onClicked: searchDialog.toggleTag(modelData)
                    }
                }
            }
            Label {
                objectName: "searchHint"
                visible: searchDialog.query.trim() === ""
                text: qsTr("Type to search")
                color: "#8E8E93"
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            Label {
                objectName: "searchEmpty"
                visible: searchDialog.query.trim() !== "" && searchDialog.shownResults.length === 0
                text: qsTr("No matching events")
                color: "#8E8E93"
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            // How many events match.
            Label {
                objectName: "searchCount"
                readonly property int count: searchDialog.shownResults.length
                visible: count > 0
                text: count === 1 ? qsTr("1 match") : qsTr("%1 matches").arg(count)
                color: "#8E8E93"
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            ListView {
                id: searchResultsList
                objectName: "searchResultsList"
                visible: searchDialog.shownResults.length > 0
                model: searchDialog.shownResults
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                spacing: 2
                Layout.fillWidth: true
                Layout.fillHeight: true

                // Rows like the date view's, with the matches highlighted: clicking the title shows
                // or hides the details (all shown at first); swiping left offers Edit (not for a
                // locked todo), Copy to, View (read-only details) and Delete.
                delegate: TodoDelegate {
                    id: searchRow
                    required property var modelData
                    objectName: "searchResult_" + index
                    width: ListView.view.width
                    searchMode: true
                    todoId: modelData.todoId
                    title: modelData.title
                    titleHtml: modelData.titleHtml
                    notes: modelData.notes
                    done: modelData.done
                    dueDate: modelData.dueDate
                    dueTime: modelData.dueTime
                    repeat: modelData.repeat
                    repeatUnit: modelData.repeatUnit
                    repeatEvery: modelData.repeatEvery
                    repeatAt: modelData.repeatAt
                    carried: modelData.carried
                    achievable: modelData.achievable
                    location: modelData.location
                    notesRich: modelData.notesRich
                    images: modelData.images
                    doneAt: modelData.doneAt
                    reopenedAt: modelData.reopenedAt
                    createdAt: modelData.createdAt
                    modifiedAt: modelData.modifiedAt
                    hasModified: modelData.hasModified
                    delayTimes: modelData.delayTimes
                    conflict: modelData.conflict
                    uuid: modelData.uuid
                    expanded: !searchDialog.collapsed[modelData.todoId]
                    now: page.now
                    testMode: page.todoModel.testMode
                    hideWhenDone: false
                    todoModel: page.todoModel
                    notesEditor: page.notesEditor
                    onEditRequested: page.openSearchResult(searchRow.todoId, false)
                    onViewRequested: page.openSearchResult(searchRow.todoId, true)
                    onCopyRequested: copyDialog.openFor(searchRow.todoId)
                    onDeleteRequested: deleteDialog.ask(searchRow)
                    onPointerOverChanged: {
                        if (pointerOver)
                            searchDialog.hoveredRow = searchRow
                        else if (searchDialog.hoveredRow === searchRow)
                            searchDialog.hoveredRow = null
                    }
                    onConflictRequested: page.conflictRequested(searchRow.todoId)
                    onImageRequested: function(url) { page.imageRequested(url) }
                    onDoneToggled: function(done) { page.todoModel.setDone(searchRow.todoId, done) }
                    onExpandToggled: function(expanded) { searchDialog.setCollapsed(searchRow.todoId, !expanded) }
                    onLinkCopyRequested: function(content) { linkCopyDialog.openWith(content) }
                }
            }
        }
    }

    // About: version and author. Tapping the version 5 times in a row turns on test mode (see
    // TodoListModel.testMode) until the app is restarted.
    Dialog {
        id: aboutDialog
        objectName: "aboutDialog"
        property int taps: 0
        readonly property int tapsNeeded: 5

        function openDialog() {
            taps = 0
            open()
        }

        function versionTapped() {
            tapReset.restart()
            if (page.todoModel.testMode || ++taps < tapsNeeded)
                return
            taps = 0
            page.todoModel.testMode = true
        }

        anchors.centerIn: parent
        width: Math.max(240, Math.min(page.width - 32, 320))
        modal: true
        title: "CToD"

        Timer {
            id: tapReset
            interval: 1500
            onTriggered: aboutDialog.taps = 0
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 6

            Label {
                objectName: "aboutVersion"
                text: qsTr("Version %1").arg(page.appInfo.version || "")
                Layout.fillWidth: true

                TapHandler {
                    onTapped: aboutDialog.versionTapped()
                }
            }
            Label {
                objectName: "aboutAuthor"
                text: qsTr("Author: %1").arg(page.appInfo.author || "")
                Layout.fillWidth: true
            }
            Label {
                objectName: "testModeLabel"
                visible: page.todoModel.testMode
                text: qsTr("Test mode is on until the app restarts: tasks can be added on earlier days, and completed tasks there can be edited or reopened.")
                color: "#FF9500"
                font.pixelSize: 12
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "aboutOkButton"
                text: qsTr("OK")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    // Deleting moves the todo to the trash, after confirmation.
    Dialog {
        id: deleteDialog
        objectName: "deleteDialog"
        property int todoId: -1
        property string todoTitle: ""
        property var row: null

        function ask(row) {
            deleteDialog.row = row
            todoId = row.todoId
            todoTitle = row.title
            open()
        }

        anchors.centerIn: parent
        width: Math.max(240, Math.min(page.width - 32, 360))
        modal: true
        title: qsTr("Delete task?")
        onAccepted: page.todoModel.remove(todoId)
        onRejected: {
            if (row)
                row.swipe.close()
        }
        onClosed: row = null

        // In a layout (not a direct child) so the wrapped text does not loop through the
        // dialog's implicitHeight.
        ColumnLayout {
            anchors.fill: parent

            Label {
                text: qsTr("“%1” will be moved to the trash, where it can be restored.").arg(deleteDialog.todoTitle)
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
                objectName: "confirmDeleteButton"
                text: qsTr("Delete")
                flat: true
                Material.foreground: "#FF3B30"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    RoundButton {
        objectName: "addButton"
        // Creates from the selected day: today when that is today or earlier, else on that day.
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 24
        width: 60
        height: 60
        text: "+"
        font.pixelSize: 30
        highlighted: true
        onClicked: page.addNew()
    }
    // AMap "Web服务" key (and the digital signature secret, if enabled for the key).
    Dialog {
        id: amapDialog
        objectName: "amapDialog"
        anchors.centerIn: parent
        width: Math.max(240, Math.min(page.width - 32, 400))
        modal: true
        title: qsTr("AMap key")
        onAccepted: page.amapService.setCredentials(keyField.text, secretField.text)

        function openDialog() {
            keyField.text = page.amapService.key
            secretField.text = page.amapService.secret
            open()
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 8

            Label {
                text: qsTr("Web service key from the AMap console, needed for place search and address lookup. Without it the map can still be dragged and navigation opens an AMap search.")
                wrapMode: Text.Wrap
                opacity: 0.7
                Layout.fillWidth: true
            }
            TextField {
                id: keyField
                objectName: "amapKeyField"
                placeholderText: qsTr("Web service key")
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                Layout.fillWidth: true
            }
            TextField {
                id: secretField
                objectName: "amapSecretField"
                placeholderText: qsTr("Signature secret (optional)")
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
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
                objectName: "saveAmapKeyButton"
                text: qsTr("Save")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }
}
