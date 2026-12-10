pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Main page: the date view, a calendar (dots mark days with todos: green when all are done, red
// otherwise) and the selected day's todos in time order, completed ones included unless filtered
// out. ••• -> More -> Address list shows the address entries (places) instead, which the date
// view does not show; ✕ (or Back) returns to the date view.
Page {
    id: page

    required property var todoModel
    required property var dayFilter
    // The address entries, for the address list.
    required property var addressFilter
    required property var languageManager
    property var amapService: null
    // Motto (Preferences); optional.
    property var preferences: null
    readonly property bool mottoShown: preferences !== null && preferences.mottoVisible && preferences.motto !== ""
    // Chinese lunar dates in the date view (LunarCalendar); optional.
    property var lunarCalendar: null
    // The address list is shown instead of the date view.
    property bool addressListShown: false
    // {version, author} for the About dialog.
    property var appInfo: ({})

    signal openRequested(int todoId)
    // date: the due date for the new todo ("YYYY-MM-DD", or "" for none); address: a new address
    // entry (added from the address list)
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

    // Conditions of the Filter menu (see TodoFilterModel.filters), and their short names. The date
    // view shows a single day (picked in the calendar), so there are no conditions on the day.
    readonly property var filterNames: ({
        uncompleted: qsTr("Uncompleted"),
        delayed: qsTr("Delayed"),
        diary: qsTr("Diary")
    })
    readonly property var filterKeys: ["uncompleted", "delayed", "diary"]
    // The one condition of an "Only" filter, else "".
    readonly property string onlyFilter: dayFilter.filters.length === 1 ? dayFilter.filters[0] : ""

    // Back from the address list to the date view; false when already there.
    function goBack() {
        if (!addressListShown)
            return false
        addressListShown = false
        return true
    }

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
            visible: page.todoModel.testMode && !page.addressListShown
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

        // The address list's title bar: ✕ back to the date view.
        RoundButton {
            objectName: "addressListCloseButton"
            visible: page.addressListShown
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: "✕"
            flat: true
            onClicked: page.goBack()
        }
        Label {
            objectName: "addressListTitle"
            visible: page.addressListShown
            anchors.centerIn: parent
            text: qsTr("Address list")
            font.pixelSize: 17
            font.bold: true
        }

        RoundButton {
            id: moreButton
            objectName: "moreButton"
            visible: !page.addressListShown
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

                // Only (one condition, replacing the others) / Multiple… (several, in a dialog).
                // The active conditions show in a bar above the day's todos, whose ✕ shows all
                // of them again.
                Menu {
                    objectName: "filterMenu"
                    title: qsTr("Filter")
                    onAboutToShow: currentIndex = -1

                    Menu {
                        objectName: "onlyMenu"
                        title: qsTr("Only")
                        onAboutToShow: currentIndex = -1

                        Repeater {
                            model: [
                                { value: "uncompleted", name: qsTr("Only uncompleted") },
                                { value: "delayed", name: qsTr("Only delayed") },
                                { value: "diary", name: qsTr("Only diary") }
                            ]

                            MenuItem {
                                id: onlyItem
                                required property var modelData
                                objectName: "filter_" + modelData.value
                                text: modelData.name
                                checkable: true
                                checked: page.onlyFilter === modelData.value
                                onTriggered: {
                                    checked = Qt.binding(() => page.onlyFilter === onlyItem.modelData.value)
                                    page.dayFilter.filterOnly(onlyItem.modelData.value)
                                }
                            }
                        }
                    }

                    MenuItem {
                        objectName: "filter_multiple"
                        text: qsTr("Multiple…")
                        checkable: true
                        checked: page.dayFilter.filters.length > 1
                        onTriggered: {
                            checked = Qt.binding(() => page.dayFilter.filters.length > 1)
                            filterDialog.openDialog()
                        }
                    }
                }
                MenuSeparator {}

                Menu {
                    objectName: "moreSubMenu"
                    title: qsTr("More")
                    onAboutToShow: currentIndex = -1

                    MenuItem {
                        objectName: "addressListItem"
                        text: qsTr("Address list")
                        onTriggered: page.addressListShown = true
                    }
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
            // The address list may be reordered by long press and drag (see the delegate); the
            // date view is in time order, with the times in a column on the left.
            reorderable: ListView.view === addressList
            showTime: ListView.view === dayList
            // A filter of the date view (uncompleted, delayed) drops a todo once it is completed.
            hideWhenDone: ListView.view === dayList && page.dayFilter.filters.length > 0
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

    // The motto, shown like a large title above the calendar of the date view; it stays at the top
    // while the day's todos scroll. The label sits in a container so hiding it does not feed its
    // height back into its own text layout.
    Item {
        id: mottoBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: page.mottoShown && visible ? mottoLabel.implicitHeight : 0
        visible: !page.addressListShown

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

    ColumnLayout {
        objectName: "dateView"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: mottoBar.bottom
        anchors.bottom: parent.bottom
        visible: !page.addressListShown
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

    // Filter -> Multiple…: several conditions, a todo of the day meeting any (or all) of them is
    // shown. Nothing changes until "Filter" is pressed.
    Dialog {
        id: filterDialog
        objectName: "filterDialog"
        anchors.centerIn: parent
        width: Math.max(260, Math.min(page.width - 32, 380))
        modal: true
        title: qsTr("Filter")
        readonly property var target: page.dayFilter
        property var keys: []
        property bool matchAll: false

        function openDialog() {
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
                text: qsTr("Shown above the calendar")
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
        // No new tasks on a past day in the date view; the address list adds address entries.
        visible: page.addressListShown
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
        onClicked: page.newRequested(page.addressListShown ? "" : page.isoDate(dayCalendar.selectedDate),
                                     page.addressListShown)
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
