pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Main page: the date view, a calendar (dots mark days with todos: green when all are done, red
// otherwise) and the selected day's todos in the manual order, completed ones included unless hidden
// (the button next to the day's title). ••• -> More -> Address list / Diary list shows the address
// entries (places) or the diary entries instead, which the date view does not show; ✕ (or Back)
// returns to the date view.
Page {
    id: page

    required property var todoModel
    required property var dayFilter
    // The address entries, for the address list.
    required property var addressFilter
    // The diary entries, for the diary list.
    required property var diaryFilter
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
    // Login and automatic sync with a CToD server account (SyncService); null without it.
    property var syncService: null
    // Server connection shown after the lunar date in the selected day's header.
    readonly property string serverStatus: {
        const s = page.syncService
        if (!s)
            return ""
        if (s.connecting)
            return "connecting"
        if (!s.loggedIn)
            return "disconnected"
        if (s.syncing)
            return "syncing"
        if (s.lastError === "network" || s.lastError === "server_error" || s.lastError === "unauthorized")
            return "disconnected"
        return "connected"
    }
    readonly property string serverStatusText: {
        if (page.serverStatus === "connecting")
            return qsTr("Connecting…")
        if (page.serverStatus === "syncing")
            return qsTr("Syncing…")
        if (page.serverStatus === "connected")
            return qsTr("Connected")
        if (page.serverStatus === "disconnected")
            return qsTr("Disconnected")
        return ""
    }
    readonly property color serverStatusColor: {
        if (page.serverStatus === "connected")
            return "#34C759"
        if (page.serverStatus === "syncing")
            return "#007AFF"
        if (page.serverStatus === "connecting")
            return "#FF9500"
        if (page.syncService && page.syncService.lastError !== "")
            return "#FF3B30"
        return "#8E8E93"
    }
    // Clicking the connection status button syncs with the server (or opens the login dialog).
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
    // "address" / "diary": the address or diary list is shown instead of the date view.
    property string subList: ""
    readonly property bool addressListShown: subList === "address"
    readonly property bool diaryListShown: subList === "diary"
    // {version, author} for the About dialog.
    property var appInfo: ({})

    signal openRequested(int todoId)
    // date: the due date for the new todo ("YYYY-MM-DD", or "" for none); kind "address" / "diary":
    // a new address or diary entry (added from the address or diary list), "" a task
    signal newRequested(string date, string kind)
    signal imageRequested(string url)
    signal trashRequested()

    property date now: new Date()

    StackView.onActivated: now = new Date()

    Timer {
        interval: 30000
        running: true
        repeat: true
        onTriggered: page.now = new Date()
    }

    function isoDate(d) {
        return Qt.formatDate(d, "yyyy-MM-dd")
    }

    // "yyyy/M/d HH:mm" of a "YYYY-MM-DD HH:MM" (or "YYYY-MM-DD") stamp, as in TodoDelegate.
    function historyStampLabel(stamp) {
        const day = new Date(stamp.substring(0, 10) + "T00:00:00")
        const text = day.toLocaleDateString(Qt.locale(Qt.uiLanguage), "yyyy/M/d")
        return stamp.length > 10 ? text + " " + stamp.substring(11, 16) : text
    }

    // The same history attributes as an expanded row, under each search result.
    function searchHistoryLabel(item) {
        const parts = []
        if (item.createdAt)
            parts.push(qsTr("Created: %1").arg(historyStampLabel(item.createdAt)))
        if (item.modifiedAt)
            parts.push(qsTr("Modified: %1").arg(historyStampLabel(item.modifiedAt)))
        if (item.done && item.doneAt)
            parts.push(qsTr("Completed: %1").arg(historyStampLabel(item.doneAt)))
        if (item.delayTimes > 0)
            parts.push(qsTr("Delayed %1 times").arg(item.delayTimes))
        return parts.join("\n")
    }

    // The row under the mouse (null when none), for Ctrl+E.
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

    // Back from the address list to the date view; false when already there.
    function goBack() {
        if (subList === "")
            return false
        subList = ""
        return true
    }

    // The address list's navigation button: directions to the place on the AMap web page.
    function navigate(place) {
        if (place !== "" && amapService)
            amapService.navigate(place)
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

        // Server connection button at the far left of the top bar, on the same row as "•••".
        // Clicking it syncs with the server (or opens the login dialog when not logged in).
        AbstractButton {
            id: serverStatusButton
            objectName: "serverStatus"
            visible: page.serverStatusText !== "" && page.subList === ""
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            implicitWidth: serverStatusContent.implicitWidth + 18
            implicitHeight: 28
            leftPadding: 9
            rightPadding: 9
            topPadding: 4
            bottomPadding: 4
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

                    Rectangle {
                        width: 6
                        height: 6
                        radius: 3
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

        // Shown while test mode is on (About -> tap the version 5 times; off after a restart).
        Label {
            objectName: "testModeTag"
            visible: page.todoModel.testMode && page.subList === ""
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

        // The address / diary list's title bar: ✕ (top right, on a round background) back to the
        // date view.
        RoundButton {
            objectName: "addressListCloseButton"
            visible: page.subList !== ""
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 40
            height: 40
            text: "✕"
            font.pixelSize: 16
            Material.background: "white"
            onClicked: page.goBack()
        }
        Label {
            objectName: "addressListTitle"
            visible: page.subList !== ""
            anchors.centerIn: parent
            text: page.diaryListShown ? qsTr("Diary list") : qsTr("Address list")
            font.pixelSize: 17
            font.bold: true
        }

        RoundButton {
            id: moreButton
            objectName: "moreButton"
            visible: page.subList === ""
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
                    objectName: "addressListItem"
                    text: qsTr("Address list")
                    onTriggered: page.subList = "address"
                }
                MenuItem {
                    objectName: "diaryListItem"
                    text: qsTr("Diary list")
                    onTriggered: page.subList = "diary"
                }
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
                    onTriggered: searchDialog.openDialog()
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
            // The date view and the address list may be reordered by long press and drag (see the
            // delegate); the diary list keeps its order (newest first). Only the diary list shows
            // the entry's day in a column on the left.
            reorderable: ListView.view !== diaryList
            showDay: ListView.view === diaryList
            // Hiding completed todos drops a todo once it is completed.
            hideWhenDone: ListView.view === dayList && !page.showCompleted
            // The address list: the row's navigation button opens the address in the map app (or the
            // AMap web page in a browser).
            navigable: ListView.view === addressList
            todoModel: page.todoModel
            notesEditor: page.notesEditor
            onEditRequested: page.openRequested(row.todoId)
            onPointerOverChanged: {
                if (pointerOver)
                    page.hoveredRow = row
                else if (page.hoveredRow === row)
                    page.hoveredRow = null
            }
            onImageRequested: function(url) { page.imageRequested(url) }
            onDoneToggled: function(done) { page.todoModel.setDone(row.todoId, done) }
            onExpandToggled: function(expanded) { page.todoModel.setExpanded(row.todoId, expanded) }
            onNavigateRequested: page.navigate(row.location)
            onDeleteRequested: deleteDialog.ask(row)
            onCopyRequested: copyDialog.openFor(row)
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
        visible: page.subList === ""
        spacing: 0

        CalendarPicker {
            id: dayCalendar
            objectName: "dayCalendar"
            visible: page.calendarShown
            markers: page.todoModel.dueDays
            lunar: page.lunarCalendar
            // The days grow with the window (readable when maximized) but take at most about half
            // of the height, so the day's tasks stay visible.
            responsive: true
            heightBudget: page.height * 0.55
            Layout.fillWidth: true
            onPicked: function(date) { selectedDate = date }
            // Holding a day adds a todo on it: today or later, like "+" (any day in test mode).
            onHeld: function(date) {
                selectedDate = date
                if (page.isoDate(date) >= page.isoDate(new Date()) || page.todoModel.testMode)
                    page.newRequested(page.isoDate(date), "")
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
            clip: true
            model: page.dayFilter
            delegate: rowDelegate
            Layout.fillWidth: true
            Layout.fillHeight: true
            move: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }
            displaced: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }

            Label {
                anchors.centerIn: parent
                visible: dayList.count === 0
                text: qsTr("No tasks")
                opacity: 0.5
            }
        }
    }
    // Address entries, whatever their day (they are not tasks, so the date view does not show them).
    // Long press, then drag a row up or down to reorder (the model saves the new order).
    ListView {
        id: addressList
        objectName: "addressList"
        property int draggingId: -1
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        visible: page.addressListShown
        clip: true
        model: page.addressFilter
        delegate: rowDelegate
        move: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }
        displaced: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }

        Label {
            anchors.centerIn: parent
            visible: addressList.count === 0
            text: qsTr("No addresses")
            opacity: 0.5
        }
    }
    // Diary entries, whatever their day (the date view does not show them); each row shows its day
    // in the column on the left. Long press, then drag a row up or down to reorder.
    ListView {
        id: diaryList
        objectName: "diaryList"
        property int draggingId: -1
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        visible: page.diaryListShown
        clip: true
        model: page.diaryFilter
        delegate: rowDelegate
        move: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }
        displaced: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }

        Label {
            anchors.centerIn: parent
            visible: diaryList.count === 0
            text: qsTr("No diary entries")
            opacity: 0.5
        }
    }

    Binding {
        target: page.dayFilter
        property: "date"
        value: page.isoDate(dayCalendar.selectedDate)
    }

    // Opened from a locked (completed, earlier day) row: copy it to today or a later day.
    Dialog {
        id: copyDialog
        objectName: "copyDialog"
        property int todoId: -1
        readonly property string today: page.isoDate(page.now)
        readonly property string day: copyToday.checked ? today : page.isoDate(copyCalendar.selectedDate)
        readonly property bool dayValid: day >= today

        function openFor(row) {
            todoId = row.todoId
            copyToday.checked = true
            copyCalendar.selectedDate = new Date(Date.now() + 86400000)
            open()
        }

        anchors.centerIn: parent
        width: Math.max(260, Math.min(page.width - 32, 380))
        modal: true
        title: qsTr("Copy to")
        onAccepted: page.todoModel.copyTo(todoId, day)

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

    // Search titles and notes; matching events are listed below the input.
    Dialog {
        id: searchDialog
        objectName: "searchDialog"
        property string query: ""
        readonly property var searchResults: {
            page.todoModel.revision
            return page.todoModel.search(searchDialog.query)
        }
        anchors.centerIn: parent
        width: Math.max(280, Math.min(page.width - 32, 420))
        height: Math.min(page.height - 100, 560)
        modal: true
        title: qsTr("Search")
        onOpened: searchField.forceActiveFocus()

        function openDialog() {
            query = ""
            searchField.text = ""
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
                visible: searchDialog.query.trim() !== "" && searchDialog.searchResults.length === 0
                text: qsTr("No matching events")
                color: "#8E8E93"
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            ListView {
                id: searchResultsList
                objectName: "searchResultsList"
                visible: searchDialog.searchResults.length > 0
                model: searchDialog.searchResults
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                spacing: 2
                Layout.fillWidth: true
                Layout.fillHeight: true

                delegate: Rectangle {
                    id: searchResultRow
                    required property int index
                    required property var modelData
                    objectName: "searchResult_" + searchResultRow.index
                    width: ListView.view.width
                    height: searchResultColumn.implicitHeight + 20
                    radius: 8
                    color: searchResultMouse.pressed ? "#E5E5EA" : "transparent"

                    ColumnLayout {
                        id: searchResultColumn
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2

                        Label {
                            objectName: "searchResultTitle_" + searchResultRow.index
                            text: searchResultRow.modelData.title
                            font.pixelSize: 16
                            font.bold: true
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            objectName: "searchResultNotes_" + searchResultRow.index
                            visible: text !== ""
                            text: searchResultRow.modelData.notesSnippet
                            color: "#8E8E93"
                            font.pixelSize: 13
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Label {
                            objectName: "searchResultHistory_" + searchResultRow.index
                            visible: text !== ""
                            text: page.searchHistoryLabel(searchResultRow.modelData)
                            color: "#8E8E93"
                            font.pixelSize: 12
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                    MouseArea {
                        id: searchResultMouse
                        anchors.fill: parent
                        onClicked: {
                            searchDialog.close()
                            page.openRequested(searchResultRow.modelData.todoId)
                        }
                    }
                }
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "searchCloseButton"
                text: qsTr("Close")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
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
        // No new tasks on a past day in the date view; the address / diary list adds address / diary
        // entries (dated today).
        visible: page.subList !== ""
                 || page.isoDate(dayCalendar.selectedDate) >= page.isoDate(page.now)
                 || page.todoModel.testMode
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 24
        width: 60
        height: 60
        text: "+"
        font.pixelSize: 30
        highlighted: true
        onClicked: page.newRequested(page.subList !== "" ? "" : page.isoDate(dayCalendar.selectedDate),
                                     page.subList)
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
