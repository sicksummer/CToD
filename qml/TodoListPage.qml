pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Main page with three views, switched in the ••• menu:
// list view: all uncompleted todos, any date; date view: a calendar (dots mark days with todos:
// green when all are done, red otherwise) and the selected day's todos, completed ones included
// unless hidden from the menu; address view: the address entries (places), which no other view
// shows. Completed todos are deleted one by one from the date view.
Page {
    id: page

    required property var todoModel
    required property var todoFilter
    required property var dayFilter
    // The address entries, for the address view.
    required property var addressFilter
    required property var languageManager
    property var amapService: null
    // Motto (Preferences); optional.
    property var preferences: null
    readonly property bool mottoShown: preferences !== null && preferences.mottoVisible && preferences.motto !== ""
    // Chinese lunar dates in the date view (LunarCalendar); optional.
    property var lunarCalendar: null
    // "list", "date" or "address"
    property string viewMode: "list"
    // {version, author} for the About dialog.
    property var appInfo: ({})

    signal openRequested(int todoId)
    // date: the due date for the new todo ("YYYY-MM-DD", or "" for none); address: a new address
    // entry (added from the address view)
    signal newRequested(string date, bool address)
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

    // Conditions of the Filter menu (see TodoFilterModel.filters), and their short names.
    readonly property var filterNames: ({
        today: qsTr("Today"),
        earlier: qsTr("Earlier"),
        future: qsTr("Future"),
        uncompleted: qsTr("Uncompleted"),
        delayed: qsTr("Delayed"),
        diary: qsTr("Diary")
    })
    // The Filter menu applies to the view shown; each view keeps its own filter. The date view
    // shows a single day (picked in the calendar), so the conditions on the day are not offered
    // there; the list view shows no completed todos, so "uncompleted" is only offered in the date view.
    readonly property var activeFilter: viewMode === "date" ? dayFilter : todoFilter
    readonly property var filterKeys: viewMode === "date" ? ["uncompleted", "delayed", "diary"]
                                                          : ["today", "earlier", "future", "delayed", "diary"]
    // The one condition of an "Only" filter, else "".
    readonly property string onlyFilter: activeFilter.filters.length === 1 ? activeFilter.filters[0] : ""

    // "Today or Delayed", "Earlier and Diary"... for the bar above a filtered list.
    function filterSummary(filter) {
        const keys = filter.filters
        const names = []
        for (let i = 0; i < keys.length; ++i)
            names.push(filterNames[keys[i]])
        return names.join(filter.matchAll ? qsTr(" and ") : qsTr(" or "))
    }

    // code "" follows the system language.
    function selectLanguage(code) {
        languageMenu.dismiss()
        languageManager.language = code
    }

    // Driving directions in AMap (the AMap app on phones).
    function navigate(place) {
        if (amapService)
            amapService.navigate(place)
    }

    header: Item {
        implicitHeight: 56

        // Shown while test mode is on (About -> tap the version 5 times; off after a restart).
        Label {
            objectName: "testModeTag"
            visible: page.todoModel.testMode
            anchors.left: parent.left
            anchors.leftMargin: 16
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
                y: moreButton.height
                // Forget the item picked last time, so it is not highlighted again.
                onAboutToShow: currentIndex = -1

                MenuItem {
                    objectName: "listViewItem"
                    text: qsTr("List view")
                    checkable: true
                    checked: page.viewMode === "list"
                    onTriggered: {
                        checked = Qt.binding(() => page.viewMode === "list")
                        page.viewMode = "list"
                    }
                }
                MenuItem {
                    objectName: "dateViewItem"
                    text: qsTr("Date view")
                    checkable: true
                    checked: page.viewMode === "date"
                    onTriggered: {
                        checked = Qt.binding(() => page.viewMode === "date")
                        page.viewMode = "date"
                    }
                }
                MenuItem {
                    objectName: "addressViewItem"
                    text: qsTr("Address view")
                    checkable: true
                    checked: page.viewMode === "address"
                    onTriggered: {
                        checked = Qt.binding(() => page.viewMode === "address")
                        page.viewMode = "address"
                    }
                }
                // List and date views (not the address view): Only (one condition, replacing the
                // others) / Multiple… (several, in a dialog). The active conditions show in a bar
                // above the list, whose ✕ shows all todos again.
                Menu {
                    objectName: "filterMenu"
                    title: qsTr("Filter")
                    enabled: page.viewMode !== "address"
                    onAboutToShow: currentIndex = -1

                    Menu {
                        objectName: "onlyMenu"
                        title: qsTr("Only")
                        onAboutToShow: currentIndex = -1

                        Repeater {
                            model: [
                                { value: "today", name: qsTr("Only today") },
                                { value: "earlier", name: qsTr("Only earlier") },
                                { value: "future", name: qsTr("Only future") },
                                { value: "uncompleted", name: qsTr("Only uncompleted") },
                                { value: "delayed", name: qsTr("Only delayed") },
                                { value: "diary", name: qsTr("Only diary") }
                            ]

                            MenuItem {
                                id: onlyItem
                                required property var modelData
                                objectName: "filter_" + modelData.value
                                text: modelData.name
                                visible: page.filterKeys.indexOf(modelData.value) >= 0
                                height: visible ? implicitHeight : 0
                                checkable: true
                                checked: page.onlyFilter === modelData.value
                                onTriggered: {
                                    checked = Qt.binding(() => page.onlyFilter === onlyItem.modelData.value)
                                    page.activeFilter.filterOnly(onlyItem.modelData.value)
                                }
                            }
                        }
                    }

                    MenuItem {
                        objectName: "filter_multiple"
                        text: qsTr("Multiple…")
                        checkable: true
                        checked: page.activeFilter.filters.length > 1
                        onTriggered: {
                            checked = Qt.binding(() => page.activeFilter.filters.length > 1)
                            filterDialog.openDialog()
                        }
                    }
                }
                MenuSeparator {}

                Menu {
                    objectName: "moreSubMenu"
                    title: qsTr("More")
                    onAboutToShow: currentIndex = -1

                    Menu {
                        objectName: "mottoMenu"
                        title: qsTr("Motto")
                        enabled: page.preferences !== null
                        onAboutToShow: currentIndex = -1

                        MenuItem {
                            objectName: "setMottoItem"
                            text: qsTr("Set…")
                            onTriggered: mottoDialog.openDialog()
                        }
                        MenuItem {
                            objectName: "toggleMottoItem"
                            text: page.mottoShown ? qsTr("Hide") : qsTr("Show")
                            enabled: page.preferences !== null && page.preferences.motto !== ""
                            onTriggered: page.preferences.mottoVisible = !page.preferences.mottoVisible
                        }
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
                        objectName: "aboutItem"
                        text: qsTr("About")
                        onTriggered: aboutDialog.openDialog()
                    }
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
            // The list and address views may be reordered by long press and drag (see the
            // delegate); the date view is in time order, with the times in a column on the left.
            reorderable: ListView.view !== dayList
            showTime: ListView.view === dayList
            // The list view never shows completed todos; in the date view, a filter (uncompleted,
            // delayed) drops a todo once it is completed.
            hideWhenDone: ListView.view === listView || page.dayFilter.filters.length > 0
            onEditRequested: page.openRequested(row.todoId)
            onImageRequested: function(url) { page.imageRequested(url) }
            onDoneToggled: function(done) { page.todoModel.setDone(row.todoId, done) }
            onDeleteRequested: deleteDialog.ask(row)
            onAlarmToggled: function(on) {
                if (on)
                    reminderPopup.openFor(row.todoId)
                else
                    page.todoModel.setReminder(row.todoId, row.dueDate, "", false)
            }
            onNavigateRequested: page.navigate(row.location)
            onRepeatRequested: function(button) { repeatDialog.openFor(row) }
            onCopyRequested: copyDialog.openFor(row)
            onPriorityRequested: function(button) { priorityMenu.openFor(row.todoId, row.priority, button) }
        }
    }

    // The motto, shown like a large title above the list view only; it stays at the top while the
    // list scrolls. The label sits in a container so hiding it does not feed its height back into
    // its own text layout.
    Item {
        id: mottoBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: page.mottoShown ? mottoLabel.implicitHeight : 0
        visible: page.viewMode === "list"

        // Centered in a warm gold, a guiding line rather than an alert; it may contain explicit line
        // breaks (every line is centered) and long lines wrap.
        Label {
            id: mottoLabel
            objectName: "mottoLabel"
            width: parent.width
            visible: page.mottoShown
            text: page.preferences ? page.preferences.motto : ""
            font.pixelSize: 26
            font.bold: true
            color: "#B7791F"
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            leftPadding: 16
            rightPadding: 16
            topPadding: 4
            bottomPadding: 8
        }
    }

    // Progress of the day shown above the first row: today in the list view, the day picked in the
    // calendar in the date view (see TodoListModel.dayCounts).
    readonly property string statsDay: viewMode !== "date" ? isoDate(now)
                                                                  : dayCalendar ? isoDate(dayCalendar.selectedDate) : ""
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

    // The list view's progress bar, above the first row and below the motto.
    Item {
        id: statsBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: mottoBar.bottom
        visible: page.viewMode === "list" && page.dayCounts.total > 0
        height: visible ? dayProgress.implicitHeight + 16 : 0

        DayProgress {
            id: dayProgress
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 16
            anchors.topMargin: 8
            done: page.dayCounts.done
            total: page.dayCounts.total
        }
    }

    // The active filter conditions of a view ("Filter: Today or Delayed"): tap it to change them
    // (openRequested), ✕ to show all todos again.
    component FilterBar: Item {
        id: bar
        property var filter: null
        property string summary: ""
        signal openRequested()
        implicitHeight: 36

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 8
            spacing: 4

            Label {
                objectName: "filterSummary"
                text: qsTr("Filter: %1").arg(bar.summary)
                color: "#007AFF"
                font.pixelSize: 13
                elide: Text.ElideRight
                Layout.fillWidth: true

                TapHandler {
                    onTapped: bar.openRequested()
                }
            }
            ToolButton {
                objectName: "clearFilterButton"
                text: "✕"
                font.pixelSize: 13
                implicitWidth: 36
                implicitHeight: 36
                onClicked: bar.filter.filterOnly("")
            }
        }
    }

    // The list view's filter, below the progress bar.
    FilterBar {
        id: filterBar
        objectName: "filterBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: statsBar.bottom
        visible: page.viewMode === "list" && page.todoFilter.filters.length > 0
        height: visible ? implicitHeight : 0
        filter: page.todoFilter
        summary: page.filterSummary(page.todoFilter)
        onOpenRequested: filterDialog.openDialog()
    }

    // Long press, then drag a row up or down: the rows reorder (the model saves the new order).
    // `draggingId` is set while a row of this list is dragged.
    ListView {
        id: listView
        objectName: "todoList"
        property int draggingId: -1
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: filterBar.bottom
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        visible: page.viewMode === "list"
        clip: true
        model: page.todoFilter
        delegate: rowDelegate
        // Rows sliding to their new place while one is dragged past them.
        move: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }
        displaced: Transition { NumberAnimation { properties: "x,y"; duration: 150; easing.type: Easing.OutCubic } }

        Label {
            anchors.centerIn: parent
            visible: listView.count === 0
            text: qsTr("No tasks")
            opacity: 0.5
        }
    }

    ColumnLayout {
        objectName: "dateView"
        anchors.fill: parent
        visible: page.viewMode === "date"
        spacing: 0

        CalendarPicker {
            id: dayCalendar
            objectName: "dayCalendar"
            markers: page.todoModel.dueDays
            diaryDays: page.todoModel.diaryDays
            lunar: page.lunarCalendar
            Layout.fillWidth: true
            onPicked: function(date) { selectedDate = date }
            // Holding a day adds a todo on it: today or later, like "+" (any day in test mode).
            onHeld: function(date) {
                selectedDate = date
                if (page.isoDate(date) >= page.isoDate(new Date()) || page.todoModel.testMode)
                    page.newRequested(page.isoDate(date), false)
            }
        }

        Rectangle {
            color: "#D1D1D6"
            implicitHeight: 1
            Layout.fillWidth: true
        }

        RowLayout {
            spacing: 8
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 10
            Layout.bottomMargin: 4

            Label {
                objectName: "dayTitle"
                text: dayCalendar.selectedDate.toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.LongFormat)
                font.bold: true
                color: "#8E8E93"
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            // Always in Chinese, whatever the app language.
            Label {
                objectName: "dayLunar"
                visible: text !== ""
                text: page.lunarCalendar ? page.lunarCalendar.fullText(dayCalendar.selectedDate.getFullYear(),
                                                                       dayCalendar.selectedDate.getMonth() + 1,
                                                                       dayCalendar.selectedDate.getDate()) : ""
                color: "#8E8E93"
                font.pixelSize: 13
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

        // The date view's filter, above the day's first row.
        FilterBar {
            objectName: "dayFilterBar"
            visible: page.dayFilter.filters.length > 0
            filter: page.dayFilter
            summary: page.filterSummary(page.dayFilter)
            Layout.fillWidth: true
            onOpenRequested: filterDialog.openDialog()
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
    // Address entries, whatever their day (they are not tasks, so they show in no other view).
    ListView {
        id: addressList
        objectName: "addressList"
        property int draggingId: -1
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        visible: page.viewMode === "address"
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

    Binding {
        target: page.dayFilter
        property: "date"
        value: page.isoDate(dayCalendar.selectedDate)
    }

    ReminderPopup {
        id: reminderPopup
        todoModel: page.todoModel
    }

    // Opened from a row's flag icon.
    Menu {
        id: priorityMenu
        objectName: "priorityMenu"
        property int todoId: -1
        property int current: 1
        onAboutToShow: currentIndex = -1

        function openFor(id, priority, button) {
            todoId = id
            current = priority
            popup(button, 0, button.height)
        }

        Repeater {
            model: [
                { value: 2, name: qsTr("Urgent"), color: "#FF3B30" },
                { value: 1, name: qsTr("Normal"), color: "#007AFF" },
                { value: 0, name: qsTr("Not urgent"), color: "#8E8E93" }
            ]

            MenuItem {
                id: priorityItem
                required property var modelData
                objectName: "priorityItem_" + modelData.value
                text: modelData.name
                checkable: true
                checked: priorityMenu.current === modelData.value
                Material.foreground: modelData.color
                onTriggered: page.todoModel.setPriority(priorityMenu.todoId, priorityItem.modelData.value)
            }
        }
    }

    // Opened from a row's repeat icon: repeat on/off, its type and interval.
    Dialog {
        id: repeatDialog
        objectName: "repeatDialog"
        property int todoId: -1

        function openFor(row) {
            todoId = row.todoId
            repeatSwitch.checked = row.repeat
            repeatEditor.unit = row.repeatUnit
            repeatEditor.every = row.repeatEvery
            repeatEditor.setStart(row.repeatAt, row.dueDate)
            open()
        }

        anchors.centerIn: parent
        width: Math.max(260, Math.min(page.width - 32, 380))
        modal: true
        title: qsTr("Repeat")
        onAccepted: page.todoModel.setRepeatRule(todoId, repeatSwitch.checked ? repeatEditor.unit : "",
                                                 repeatEditor.every, repeatEditor.start)

        ColumnLayout {
            anchors.fill: parent
            spacing: 8

            Switch {
                id: repeatSwitch
                objectName: "repeatSwitch"
                text: qsTr("Repeat")
            }
            RepeatEditor {
                id: repeatEditor
                enabled: repeatSwitch.checked
                opacity: enabled ? 1 : 0.4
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
                objectName: "saveRepeatButton"
                text: qsTr("Done")
                flat: true
                // A minute / hour repeat needs a start time in the future.
                enabled: !repeatSwitch.checked || repeatEditor.valid
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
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

    // Filter -> Multiple…: several conditions, a todo meeting any (or all) of them is shown, in the
    // view the dialog was opened from. Nothing changes until "Filter" is pressed.
    Dialog {
        id: filterDialog
        objectName: "filterDialog"
        anchors.centerIn: parent
        width: Math.max(260, Math.min(page.width - 32, 380))
        modal: true
        title: qsTr("Filter")
        property var target: page.todoFilter
        property var keys: []
        property bool matchAll: false

        function openDialog() {
            target = page.activeFilter
            const current = target.filters
            const copy = []
            for (let i = 0; i < current.length; ++i)
                copy.push(current[i])
            keys = copy
            matchAll = target.matchAll
            open()
        }

        function has(key) {
            return keys.indexOf(key) >= 0
        }

        function setKey(key, on) {
            const next = keys.filter(k => k !== key)
            if (on)
                next.push(key)
            keys = next
        }

        onAccepted: {
            target.matchAll = matchAll
            target.filters = keys
        }
        onReset: keys = []

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Repeater {
                model: page.filterKeys

                CheckBox {
                    id: keyBox
                    required property string modelData
                    objectName: "filterCheck_" + modelData
                    text: page.filterNames[modelData]
                    checked: filterDialog.has(modelData)
                    onToggled: {
                        filterDialog.setKey(modelData, checked)
                        checked = Qt.binding(() => filterDialog.has(keyBox.modelData))
                    }
                }
            }

            Label {
                text: qsTr("Show tasks that meet")
                color: "#8E8E93"
                font.pixelSize: 13
                topPadding: 8
                Layout.fillWidth: true
            }
            RowLayout {
                spacing: 8
                Layout.fillWidth: true

                // Checked from matchAll (kept as bindings, so reopening the dialog shows the
                // current choice).
                RadioButton {
                    objectName: "filterMatchAny"
                    text: qsTr("Any condition")
                    autoExclusive: false
                    checked: !filterDialog.matchAll
                    onClicked: {
                        filterDialog.matchAll = false
                        checked = Qt.binding(() => !filterDialog.matchAll)
                    }
                }
                RadioButton {
                    objectName: "filterMatchAll"
                    text: qsTr("All conditions")
                    autoExclusive: false
                    checked: filterDialog.matchAll
                    onClicked: {
                        filterDialog.matchAll = true
                        checked = Qt.binding(() => filterDialog.matchAll)
                    }
                }
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "filterClearButton"
                text: qsTr("Clear")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.ResetRole
            }
            Button {
                text: qsTr("Cancel")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                objectName: "filterApplyButton"
                text: qsTr("Filter")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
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

    Dialog {
        id: mottoDialog
        objectName: "mottoDialog"
        anchors.centerIn: parent
        width: Math.max(240, Math.min(page.width - 32, 400))
        modal: true
        title: qsTr("Motto")
        // Dialog does not size itself from a plain content item, so keep the editor height explicit.
        contentHeight: mottoEditor.height
        onAccepted: {
            page.preferences.motto = mottoField.text
            page.preferences.mottoVisible = true
        }

        function openDialog() {
            mottoField.text = page.preferences.motto
            open()
            mottoField.forceActiveFocus()
        }

        // Multi-line so Enter starts a new line; grows with the text and scrolls after a few lines.
        Item {
            id: mottoEditor
            width: parent.width
            height: Math.min(mottoField.implicitHeight, 140)

            // The editor scrolls inside this frame, so the frame is drawn here instead of using the
            // style's own text field background (which would be clipped with the text).
            Rectangle {
                anchors.fill: parent
                color: "transparent"
                border.width: 1
                border.color: mottoField.activeFocus ? "#2196F3" : "#C7C7CC"
                radius: 4
            }

            ScrollView {
                id: mottoArea
                anchors.fill: parent
                anchors.margins: 1
                clip: true

                TextArea {
                    id: mottoField
                    objectName: "mottoField"
                    width: mottoArea.availableWidth
                    background: null
                    wrapMode: TextEdit.Wrap
                    leftPadding: 11
                    rightPadding: 11
                    topPadding: 7
                    bottomPadding: 7
                }
            }

            // Material's placeholder floats above the text; use a plain hint instead.
            Label {
                x: mottoField.leftPadding + 1
                y: mottoField.topPadding + 1
                text: qsTr("Shown above the list view")
                font: mottoField.font
                color: "#C7C7CC"
                visible: mottoField.length === 0
            }
        }

        footer: DialogButtonBox {
            Button {
                text: qsTr("Cancel")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                objectName: "saveMottoButton"
                text: qsTr("Save")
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
        // No new tasks on a past day in the date view.
        visible: page.viewMode !== "date"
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
        onClicked: page.newRequested(page.viewMode === "date" ? page.isoDate(dayCalendar.selectedDate) : "",
                                     page.viewMode === "address")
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
