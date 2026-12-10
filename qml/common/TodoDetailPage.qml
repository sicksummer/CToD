pragma ComponentBehavior: Bound

import QtCore
import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Controls.Material
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window

// Details sheet for adding (todoId < 0) or editing a todo: ✕ cancels, ✓ saves.
Page {
    id: page

    required property var todoModel
    required property var notesEditor
    property var locationService: null
    property var amapService: null
    property var imagePaster: null
    // Android: the system image picker, run in its own activity (ctod/platform/android/picker.py); null elsewhere.
    property var imagePicker: null
    // The map picker's current-location button (Windows location service, iOS GPS; reports a failure
    // where no position source is available).
    property bool showLocateButton: true
    property int todoId: -1
    // Due date ("YYYY-MM-DD") of a new todo, e.g. the day selected in the date view.
    property string defaultDate: ""
    // New todos added from the address list are address entries.
    property bool defaultAddress: false

    signal closeRequested()
    signal imageRequested(string url)

    property string titleText: ""
    // Notes text and images in order: each image is one OBJECT character (U+FFFC) in notesText.
    // Both are read back from the notes editor whenever it changes.
    property string notesText: ""
    property var images: []  // image URLs: stored attachments or newly picked files
    property bool notesLoaded: false
    // Where "+" inserts images: the notes cursor if the notes have focus, else the end.
    property int imageInsertPosition: -1
    // The todo's day: today for new todos (or the day picked in the date view); changed in the
    // "Date & Time" card, to today or later (any day in test mode). Older todos may have none.
    property bool hasDate: false
    property date selectedDate: new Date()
    property bool dateExpanded: false
    // When it takes place that day ("Time" on): start and end. Off, it starts and ends when it is
    // created. Like the day, a time chosen here must be ahead (any in test mode).
    property bool hasSpan: false
    property int startHour: 9
    property int startMinute: 0
    property int endHour: 10
    property int endMinute: 0
    // The time picker shown: "start", "end" or "".
    property string spanEditing: ""
    readonly property bool testMode: todoModel.testMode
    readonly property bool dateInvalid: !testMode && hasDate && currentData().dueDate !== initialData.dueDate
                                        && currentData().dueDate < isoDate(now)
    readonly property bool endBeforeStart: hasSpan && endHour * 60 + endMinute < startHour * 60 + startMinute
    // A start or end chosen (or moved to another day) here before the current minute.
    readonly property bool spanInvalid: !testMode && hasSpan
                                        && ((spanChanged("startTime") && clockPassed(startHour, startMinute))
                                            || (spanChanged("endTime") && clockPassed(endHour, endMinute)))
    // Alarm: on when the todo has a time (on its day).
    property bool hasTime: false
    property int hour: 9
    property int minute: 0
    // "HH:MM" of the todo's latest alarm (also after it was turned off), or "".
    property string lastAlarm: ""
    property date now: new Date()
    readonly property bool alarmPassed: hasTime && new Date(isoDate(selectedDate) + "T" + pad(hour) + ":"
                                                            + pad(minute) + ":00") <= now
    // An alarm that was turned on or changed here must be in the future.
    readonly property bool alarmInvalid: alarmPassed
                                         && (currentData().dueTime !== initialData.dueTime
                                             || currentData().dueDate !== initialData.dueDate)
    // Starts again after its period (see TodoListModel.roll_repeats): every repeatEvery
    // "minute"s / "hour"s / "day"s, or every "year".
    property bool repeat: false
    property string repeatUnit: "day"
    property int repeatEvery: 1
    // 0 not urgent, 1 normal (default), 2 urgent
    property int priority: 1
    property bool hasLocation: false
    property string locationText: ""
    // The location field is always there for an address entry (it stands for a place, so it always
    // has one and shows no switch), otherwise only when the Location switch is on.
    readonly property bool locationShown: address || hasLocation
    // A diary entry: like a todo, but it cannot be completed.
    property bool diary: false
    // An address entry: a place; like a diary it cannot be completed.
    property bool address: false
    // A diary or address entry: a record rather than a task, so it has no alarm, repeat rule or
    // priority.
    readonly property bool plain: diary || address

    property bool timeExpanded: false
    property var initialData: ({})

    // How much of the page the on-screen keyboard covers (0 when it is closed). Android reports the
    // keyboard rectangle in physical pixels, while items are laid out in logical ones, and it may
    // leave out the keyboard's own toolbar above the keys: keep extra room for that.
    readonly property real keyboardOverlap: {
        // qmllint disable missing-property
        const keyboard = Qt.inputMethod.keyboardRectangle
        const shown = Qt.inputMethod.visible
        // qmllint enable missing-property
        if (!shown || keyboard.height <= 0)
            return 0
        const scale = Qt.platform.os === "android" ? Screen.devicePixelRatio : 1
        const headroom = Qt.platform.os === "android" ? 80 : 0
        return Math.max(0, height - keyboard.y / scale) + headroom
    }

    readonly property bool canSave: titleText.trim().length > 0 && !alarmInvalid && !dateInvalid
                                    && !spanInvalid && !endBeforeStart
                                    && !(repeat && !repeatEditor.valid) && !readOnly
    readonly property bool dirty: JSON.stringify(currentData()) !== JSON.stringify(initialData)
    // A todo completed on an earlier day can only be viewed (see TodoListModel._locked).
    property bool readOnly: false

    function pad(n) {
        return (n < 10 ? "0" : "") + n
    }

    function isoDate(d) {
        return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate())
    }

    function clock(h, m) {
        return pad(h) + ":" + pad(m)
    }

    // Before the current minute on the todo's day.
    function clockPassed(h, m) {
        return isoDate(selectedDate) + " " + clock(h, m) < isoDate(now) + " " + clock(now.getHours(), now.getMinutes())
    }

    // The start or end ("startTime" / "endTime") differs from the saved one, or the day does.
    function spanChanged(key) {
        const data = currentData()
        return data[key] !== initialData[key] || data.dueDate !== initialData.dueDate
    }

    // Turning the time on starts at the next full hour, for an hour (within the day).
    function setSpanEnabled(on) {
        hasSpan = on
        spanEditing = on ? "start" : ""
        if (!on)
            return
        now = new Date()
        const next = now.getHours() + 1
        if (next <= 23) {
            startHour = next
            startMinute = 0
        } else {
            startHour = 23
            startMinute = Math.min(59, now.getMinutes() + 1)
        }
        endHour = Math.min(23, startHour + 1)
        endMinute = startHour + 1 > 23 ? 59 : startMinute
    }

    // A new start keeps the duration (the end stays within the day).
    function setStart(h, m) {
        const duration = Math.max(0, endHour * 60 + endMinute - (startHour * 60 + startMinute))
        startHour = h
        startMinute = m
        const end = Math.min(23 * 60 + 59, h * 60 + m + duration)
        endHour = Math.floor(end / 60)
        endMinute = end % 60
    }

    function currentData() {
        return {
            title: titleText.trim(),
            notes: notesText,
            dueDate: hasDate ? isoDate(selectedDate) : "",
            dueTime: hasDate && hasTime && !plain ? pad(hour) + ":" + pad(minute) : "",
            urgent: false,
            repeat: repeat && !plain,
            repeatUnit: repeatUnit,
            repeatEvery: repeatEvery,
            repeatStart: repeat && !plain ? repeatEditor.start : "",
            priority: plain ? 1 : priority,
            location: locationShown ? locationText.trim() : "",
            images: images.slice(),
            diary: diary,
            address: address,
            startTime: hasDate && hasSpan && !address ? clock(startHour, startMinute) : "",
            endTime: hasDate && hasSpan && !address ? clock(endHour, endMinute) : ""
        }
    }

    function syncNotes() {
        if (!notesLoaded)
            return
        const c = notesEditor.content(notesArea.textDocument)
        notesText = c.notes
        images = c.images
    }

    // Inserts images into the notes text, replacing the text between start and end.
    function insertImages(urls, start, end) {
        const list = []
        for (let i = 0; i < urls.length; ++i)
            list.push(urls[i].toString())
        notesEditor.insertImages(notesArea.textDocument, start, end, list)
        syncNotes()
    }

    // Android picks images in its own activity; there the Qt dialog loses the result.
    function chooseImages() {
        if (imagePicker !== null && imagePicker.available)
            imagePicker.open()
        else
            imageDialog.open()
    }

    function addImages(urls) {
        const pos = imageInsertPosition >= 0 ? imageInsertPosition : notesArea.length
        imageInsertPosition = -1
        insertImages(urls, pos, pos)
    }

    function load() {
        if (todoId >= 0) {
            const t = todoModel.get(todoId)
            titleText = t.title
            notesEditor.load(notesArea.textDocument, t.notes, t.images)
            hasDate = t.dueDate !== ""
            if (hasDate)
                selectedDate = new Date(t.dueDate + "T00:00:00")
            hasTime = t.dueTime !== ""
            if (hasTime) {
                hour = parseInt(t.dueTime.substring(0, 2), 10)
                minute = parseInt(t.dueTime.substring(3, 5), 10)
            }
            repeat = t.repeat
            repeatUnit = t.repeatUnit
            repeatEvery = t.repeatEvery
            repeatEditor.setStart(t.repeatAt, t.dueDate)
            readOnly = t.locked
            priority = t.priority
            lastAlarm = t.lastAlarm
            locationText = t.location
            hasLocation = t.location !== ""
            diary = t.diary
            address = t.address
            hasSpan = t.startTime !== ""
            if (hasSpan) {
                startHour = parseInt(t.startTime.substring(0, 2), 10)
                startMinute = parseInt(t.startTime.substring(3, 5), 10)
                endHour = parseInt(t.endTime.substring(0, 2), 10)
                endMinute = parseInt(t.endTime.substring(3, 5), 10)
            }
        } else {
            hasDate = true
            selectedDate = defaultDate !== "" ? new Date(defaultDate + "T00:00:00") : new Date()
            repeatEditor.setStart("", isoDate(selectedDate))
            address = defaultAddress
            // A new address entry asks for its place: the location field starts open.
            hasLocation = defaultAddress
        }
        notesLoaded = true
        syncNotes()
        initialData = currentData()
    }

    function save() {
        if (canSave && todoModel.save(todoId, currentData()) >= 0)
            closeRequested()
    }

    function saveIfValid() {
        if (dirty && canSave)
            todoModel.save(todoId, currentData())
    }

    function cancel() {
        const picker = mapPickerLoader.item as MapPicker
        if (picker && picker.opened)
            picker.close()
        else if (dirty)
            discardDialog.open()
        else
            closeRequested()
    }

    // Ctrl+V with images (or image files) on the clipboard inserts them instead of pasting text.
    function pasteImages() {
        if (!imagePaster || readOnly)
            return false
        const urls = imagePaster.paste()
        if (urls.length === 0)
            return false
        insertImages(urls, notesArea.selectionStart, notesArea.selectionEnd)
        return true
    }

    // Turning the alarm on starts at the todo's last alarm time, else the current time (next
    // minute), on the todo's day (today if it has none).
    function setAlarmEnabled(on) {
        if (!on) {
            hasTime = false
            timeExpanded = false
            return
        }
        if (!hasDate) {
            hasDate = true
            selectedDate = new Date()
        }
        // Set the time before expanding: the time picker reads it once when created.
        if (lastAlarm !== "") {
            hour = parseInt(lastAlarm.substring(0, 2), 10)
            minute = parseInt(lastAlarm.substring(3, 5), 10)
        } else {
            const next = new Date(Date.now() + 60000)
            hour = next.getHours()
            minute = next.getMinutes()
        }
        now = new Date()
        hasTime = true
        timeExpanded = true
    }

    function setRepeat(on) {
        repeat = on
    }

    // The text control that has (or last had) focus: the page is scrolled to keep it above the
    // on-screen keyboard.
    property var typingItem: null

    function scrollToFocus(item) {
        if (item)
            typingItem = item
        else
            item = typingItem
        if (!item || page.keyboardOverlap <= 0 || flick.height <= 0)
            return
        const top = item.mapToItem(flick.contentItem, 0, 0).y
        const bottom = top + item.height + 12
        const visibleBottom = flick.contentY + flick.height - page.keyboardOverlap
        if (bottom > visibleBottom) {
            flick.contentY = Math.min(bottom + page.keyboardOverlap - flick.height,
                                      Math.max(0, flick.contentHeight - flick.height))
        } else if (top < flick.contentY + 8) {
            flick.contentY = Math.max(0, top - 12)
        }
    }

    // The keyboard may report its size once it is fully up.
    onKeyboardOverlapChanged: scrollFocusTimer.restart()

    Timer {
        id: scrollFocusTimer
        interval: 200
        onTriggered: page.scrollToFocus()
    }

    // Diary and address entries drop what such a record cannot have; the rows for these are hidden
    // while it is on. An address entry stands for a place, so it opens the location field.
    function setPlain(on, kind) {
        const asDiary = kind === "diary" && on
        const asAddress = kind === "address" && on
        diary = asDiary
        address = asAddress
        if (asAddress)
            hasLocation = true
        if (!asDiary && !asAddress)
            return
        hasTime = false
        timeExpanded = false
        repeat = false
        priority = 1
    }

    function repeatSummary() {
        return repeatUnit === "year" ? qsTr("Every year")
             : repeatUnit === "hour" ? qsTr("Every %1 hours").arg(repeatEvery)
             : repeatUnit === "minute" ? qsTr("Every %1 minutes").arg(repeatEvery)
             : repeatEvery === 1 ? qsTr("Every day") : qsTr("Every %1 days").arg(repeatEvery)
    }

    Timer {
        interval: 1000
        repeat: true
        running: page.hasTime || page.hasSpan || page.dateExpanded
        onTriggered: page.now = new Date()
    }

    Component.onCompleted: {
        load()
        if (todoId < 0)
            titleField.forceActiveFocus()
    }

    component Card: Rectangle {
        default property alias content: cardColumn.data
        Layout.fillWidth: true
        implicitHeight: cardColumn.implicitHeight
        radius: 12
        color: "white"

        ColumnLayout {
            id: cardColumn
            width: parent.width
            spacing: 0
        }
    }

    component Separator: Rectangle {
        Layout.fillWidth: true
        Layout.leftMargin: 16
        implicitHeight: 1
        color: "#E5E5EA"
    }

    component SectionHeader: Label {
        Layout.leftMargin: 16
        Layout.topMargin: 12
        color: "#8E8E93"
        font.pixelSize: 14
    }

    component ToggleRow: ItemDelegate {
        id: toggleRow
        property bool on: false
        property string subtitle: ""
        signal switched(bool on)

        Layout.fillWidth: true
        leftPadding: 16
        rightPadding: 12
        topPadding: 8
        bottomPadding: 8
        background: Rectangle {
            color: toggleRow.down ? "#E5E5EA" : "transparent"
            radius: 12
        }

        contentItem: RowLayout {
            ColumnLayout {
                spacing: 2
                Layout.fillWidth: true

                Label {
                    text: toggleRow.text
                    font.pixelSize: 16
                    // Lets the column (and so the row) stretch, keeping the switch right-aligned.
                    Layout.fillWidth: true
                }
                Label {
                    text: toggleRow.subtitle
                    visible: toggleRow.on && text !== ""
                    color: "#007AFF"
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
            Switch {
                objectName: toggleRow.objectName + "Switch"
                Material.accent: "#34C759"
                checked: toggleRow.on
                onToggled: {
                    toggleRow.switched(checked)
                    // Toggling breaks the binding; keep the page state as the source of truth.
                    checked = Qt.binding(() => toggleRow.on)
                }
            }
        }
    }

    background: Rectangle {
        color: "#F2F2F7"
    }

    // A label with its value on the right (blue while its picker is open); tapping toggles the picker.
    component ValueRow: ItemDelegate {
        id: valueRow
        property string value: ""
        property bool active: false

        Layout.fillWidth: true
        leftPadding: 16
        rightPadding: 16
        topPadding: 12
        bottomPadding: 12
        background: Rectangle {
            color: valueRow.down ? "#E5E5EA" : "transparent"
            radius: 12
        }
        contentItem: RowLayout {
            Label {
                text: valueRow.text
                font.pixelSize: 16
                Layout.fillWidth: true
            }
            Label {
                objectName: valueRow.objectName + "Value"
                text: valueRow.value
                font.pixelSize: 16
                color: valueRow.active ? "#007AFF" : "#8E8E93"
            }
        }
    }

    header: Item {
        implicitHeight: 64

        RoundButton {
            objectName: "cancelButton"
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 48
            height: 48
            text: "✕"
            font.pixelSize: 18
            Material.background: "white"
            onClicked: page.cancel()
        }
        Label {
            anchors.centerIn: parent
            text: qsTr("Details")
            font.pixelSize: 17
            font.bold: true
        }
        RoundButton {
            objectName: "saveButton"
            visible: !page.readOnly
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 48
            height: 48
            text: "✓"
            font.pixelSize: 20
            highlighted: true
            enabled: page.canSave
            onClicked: page.save()
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        // The on-screen keyboard covers the bottom of the page instead of resizing it, so the page
        // gets that much more content to scroll: everything below (the notes image button, the
        // location row, …) can be brought above the keyboard.
        contentHeight: column.implicitHeight + 32 + page.keyboardOverlap
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        ColumnLayout {
            id: column
            x: 16
            width: flick.width - 32
            spacing: 6
            // Rows appearing or growing (a switch opened, notes typed) move the field being typed in:
            // scroll again once the layout has caught up.
            onImplicitHeightChanged: if (page.keyboardOverlap > 0) scrollFocusTimer.restart()

            Label {
                objectName: "lockedHint"
                visible: page.readOnly
                text: qsTr("Completed on an earlier day: it can no longer be changed. Copy it to do it again.")
                color: "#8E8E93"
                font.pixelSize: 13
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Layout.leftMargin: 4
                Layout.bottomMargin: 4
            }

            // While read-only everything is disabled except the notes, whose images can still be viewed.
            ColumnLayout {
                spacing: 6
                Layout.fillWidth: true

                Card {
                    enabled: !page.readOnly
                    TextField {
                        id: titleField
                        objectName: "titleField"
                        text: page.titleText
                        onTextEdited: page.titleText = text
                        onActiveFocusChanged: if (activeFocus) page.scrollToFocus(titleField)
                        font.pixelSize: 22
                        font.bold: true
                        leftPadding: 16
                        rightPadding: 16
                        topPadding: 14
                        bottomPadding: 14
                        background: Item {}
                        Layout.fillWidth: true

                        // Material's placeholder floats above the text; use a plain hint instead.
                        Label {
                            x: titleField.leftPadding
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("Title")
                            font: titleField.font
                            color: "#C7C7CC"
                            visible: titleField.text.length === 0
                        }
                    }
                }

                Card {
                    objectName: "typeRowCard"
                    enabled: !page.readOnly
                    // An address entry keeps its type, so it shows no switch at all (a new one from
                    // the address list is already an address entry, and opening the switch on a
                    // normal task hides it right away).
                    visible: !page.address
                    Layout.topMargin: 18

                    ToggleRow {
                        objectName: "diaryRow"
                        text: qsTr("Diary Event Type")
                        subtitle: qsTr("A diary entry cannot be completed and has no alarm, repeat or priority")
                        on: page.diary
                        onSwitched: function(on) { page.setPlain(on, "diary") }
                        onClicked: page.setPlain(!page.diary, "diary")
                    }

                    // Only between the two switches: a diary entry has no Address one.
                    Separator {
                        visible: !page.plain
                    }

                    ToggleRow {
                        objectName: "addressRow"
                        visible: !page.diary
                        text: qsTr("Address Event Type")
                        subtitle: qsTr("An address entry cannot be completed and has no alarm, repeat or priority")
                        on: page.address
                        onSwitched: function(on) { page.setPlain(on, "address") }
                        onClicked: page.setPlain(!page.address, "address")
                    }
                }

                SectionHeader {
                    text: qsTr("Notes")
                }
                Card {
                    TextArea {
                        id: notesArea
                        objectName: "notesArea"
                        readOnly: page.readOnly
                        // Plain text plus inline images, inserted and read back by notesEditor.
                        textFormat: TextEdit.PlainText
                        onTextChanged: page.syncNotes()
                        onActiveFocusChanged: if (activeFocus) page.scrollToFocus(notesArea)
                        wrapMode: TextEdit.Wrap
                        leftPadding: 16
                        rightPadding: 16
                        topPadding: 12
                        bottomPadding: 4
                        background: Item {}
                        Layout.fillWidth: true
                        Layout.minimumHeight: 72
                        Keys.onPressed: function(event) {
                            if (event.matches(StandardKey.Paste) && page.pasteImages())
                                event.accepted = true
                        }

                        // Tapping an inline image shows it full size.
                        TapHandler {
                            onTapped: function(eventPoint) {
                                const url = page.notesEditor.imageAt(notesArea.textDocument,
                                                                     eventPoint.position.x - notesArea.leftPadding,
                                                                     eventPoint.position.y - notesArea.topPadding)
                                if (url !== "")
                                    page.imageRequested(url)
                            }
                        }

                        Label {
                            x: notesArea.leftPadding
                            y: notesArea.topPadding
                            text: qsTr("Notes")
                            font: notesArea.font
                            color: "#C7C7CC"
                            visible: notesArea.length === 0
                        }
                    }

                    // Inserts images at the notes cursor (or at the end); Ctrl+V pastes them too.
                    AbstractButton {
                        id: addImageButton
                        objectName: "addImageButton"
                        visible: !page.readOnly
                        focusPolicy: Qt.NoFocus
                        implicitWidth: 40
                        implicitHeight: 40
                        Layout.leftMargin: 8
                        Layout.bottomMargin: 4
                        onClicked: {
                            page.imageInsertPosition = notesArea.activeFocus ? notesArea.cursorPosition : notesArea.length
                            page.chooseImages()
                        }

                        QQC.ToolTip.visible: hovered
                        QQC.ToolTip.text: qsTr("Add image")

                        contentItem: Item {
                            Icon {
                                anchors.centerIn: parent
                                name: "addPhoto"
                                size: 24
                                color: "#007AFF"
                                opacity: addImageButton.down ? 0.5 : 1
                            }
                        }
                    }
                }

                // The day and, optionally, the start and end time. Address entries are places, not
                // events: they have neither.
                SectionHeader {
                    text: qsTr("Date & Time")
                    visible: !page.address
                }
                Card {
                    objectName: "dateTimeCard"
                    enabled: !page.readOnly
                    visible: !page.address

                    ValueRow {
                        objectName: "dateRow"
                        text: qsTr("Date")
                        value: page.hasDate ? page.selectedDate.toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.LongFormat)
                                            : qsTr("No date")
                        active: page.dateExpanded
                        onClicked: {
                            page.dateExpanded = !page.dateExpanded
                            page.spanEditing = ""
                        }
                    }
                    Loader {
                        Layout.fillWidth: true
                        active: page.dateExpanded
                        visible: active
                        sourceComponent: CalendarPicker {
                            objectName: "dateCalendar"
                            selectedDate: page.selectedDate
                            // Today or later; test mode allows earlier days.
                            minimumDay: page.testMode ? "" : page.isoDate(page.now)
                            onPicked: function(date) {
                                page.selectedDate = date
                                page.hasDate = true
                            }
                        }
                    }
                    Separator {}
                    ToggleRow {
                        objectName: "timeRow"
                        text: qsTr("Time")
                        on: page.hasSpan
                        subtitle: page.clock(page.startHour, page.startMinute) + " – " + page.clock(page.endHour, page.endMinute)
                        onSwitched: function(on) { page.setSpanEnabled(on) }
                        onClicked: page.setSpanEnabled(!page.hasSpan)
                    }
                    ValueRow {
                        objectName: "startRow"
                        visible: page.hasSpan
                        text: qsTr("Starts")
                        value: page.clock(page.startHour, page.startMinute)
                        active: page.spanEditing === "start"
                        onClicked: {
                            page.spanEditing = page.spanEditing === "start" ? "" : "start"
                            page.dateExpanded = false
                        }
                    }
                    Loader {
                        Layout.fillWidth: true
                        active: page.hasSpan && page.spanEditing === "start"
                        visible: active
                        sourceComponent: TimePicker {
                            objectName: "startPicker"
                            hour: page.startHour
                            minute: page.startMinute
                            onEdited: function(hour, minute) { page.setStart(hour, minute) }
                        }
                    }
                    ValueRow {
                        objectName: "endRow"
                        visible: page.hasSpan
                        text: qsTr("Ends")
                        value: page.clock(page.endHour, page.endMinute)
                        active: page.spanEditing === "end"
                        onClicked: {
                            page.spanEditing = page.spanEditing === "end" ? "" : "end"
                            page.dateExpanded = false
                        }
                    }
                    Loader {
                        Layout.fillWidth: true
                        active: page.hasSpan && page.spanEditing === "end"
                        visible: active
                        sourceComponent: TimePicker {
                            objectName: "endPicker"
                            hour: page.endHour
                            minute: page.endMinute
                            onEdited: function(hour, minute) {
                                page.endHour = hour
                                page.endMinute = minute
                            }
                        }
                    }
                }
                Label {
                    objectName: "dateTimeHint"
                    visible: !page.address && text !== ""
                    text: page.dateInvalid ? qsTr("Choose today or a later day")
                        : page.endBeforeStart ? qsTr("The end cannot be before the start")
                        : page.spanInvalid ? qsTr("This time has already passed")
                        : !page.hasSpan ? qsTr("Without a time, it starts and ends when it is created")
                        : ""
                    color: page.dateInvalid || page.endBeforeStart || page.spanInvalid ? "#FF3B30" : "#8E8E93"
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.leftMargin: 16
                    Layout.rightMargin: 16
                }

                // A diary or address entry has no alarm, repeat rule or priority.
                SectionHeader {
                    text: qsTr("Alarm")
                    visible: !page.plain
                }
                Card {
                    enabled: !page.readOnly
                    visible: !page.plain
                    ToggleRow {
                        objectName: "alarmRow"
                        text: qsTr("Alarm")
                        on: page.hasTime
                        subtitle: page.selectedDate.toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.LongFormat)
                                  + " " + page.pad(page.hour) + ":" + page.pad(page.minute)
                        onSwitched: function(on) { page.setAlarmEnabled(on) }
                        onClicked: {
                            if (!page.hasTime)
                                page.setAlarmEnabled(true)
                            else
                                page.timeExpanded = !page.timeExpanded
                        }
                    }
                    Loader {
                        Layout.fillWidth: true
                        active: page.hasTime && page.timeExpanded
                        visible: active
                        sourceComponent: TimePicker {
                            hour: page.hour
                            minute: page.minute
                            onEdited: function(hour, minute) {
                                page.hour = hour
                                page.minute = minute
                            }
                        }
                    }
                }
                Label {
                    objectName: "alarmPassedLabel"
                    visible: !page.plain && page.alarmInvalid
                    text: qsTr("This time has already passed")
                    color: "#FF3B30"
                    font.pixelSize: 12
                    Layout.leftMargin: 16
                }

                Card {
                    enabled: !page.readOnly
                    visible: !page.plain
                    Layout.topMargin: 18

                    ToggleRow {
                        objectName: "repeatRow"
                        text: qsTr("Repeat")
                        subtitle: page.repeatSummary()
                        on: page.repeat
                        onSwitched: function(on) { page.setRepeat(on) }
                        onClicked: page.setRepeat(!page.repeat)
                    }
                    RepeatEditor {
                        id: repeatEditor
                        objectName: "repeatEditor"
                        visible: page.repeat
                        unit: page.repeatUnit
                        every: page.repeatEvery
                        onUnitChanged: page.repeatUnit = unit
                        onEveryChanged: page.repeatEvery = every
                        Layout.fillWidth: true
                        Layout.leftMargin: 12
                        Layout.rightMargin: 12
                        Layout.bottomMargin: 10
                    }
                }

                SectionHeader {
                    text: qsTr("Priority")
                    visible: !page.plain
                }
                Card {
                    enabled: !page.readOnly
                    visible: !page.plain
                    RowLayout {
                        spacing: 8
                        Layout.fillWidth: true
                        Layout.margins: 10

                        Repeater {
                            model: [
                                { value: 2, name: qsTr("Urgent"), color: "#FF3B30" },
                                { value: 1, name: qsTr("Normal"), color: "#007AFF" },
                                { value: 0, name: qsTr("Not urgent"), color: "#8E8E93" }
                            ]

                            Button {
                                id: priorityChoice
                                required property var modelData
                                objectName: "priority_" + modelData.value
                                readonly property bool chosen: page.priority === modelData.value
                                text: modelData.name
                                flat: !chosen
                                highlighted: chosen
                                Material.accent: modelData.color
                                Layout.fillWidth: true
                                onClicked: page.priority = priorityChoice.modelData.value

                                contentItem: Label {
                                    text: priorityChoice.text
                                    font: priorityChoice.font
                                    color: priorityChoice.chosen ? "white" : priorityChoice.modelData.color
                                    // Read-only: the chosen one stays a solid (gray) button.
                                    opacity: priorityChoice.enabled || priorityChoice.chosen ? 1 : 0.35
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }
                }

                Card {
                    enabled: !page.readOnly
                    Layout.topMargin: 18

                    // An address entry always has a place, so it shows no Location switch: the field
                    // is always there instead.
                    ToggleRow {
                        objectName: "locationRow"
                        visible: !page.address
                        text: qsTr("Location")
                        on: page.hasLocation
                        onSwitched: function(on) { page.hasLocation = on }
                        onClicked: page.hasLocation = !page.hasLocation
                    }
                    RowLayout {
                        visible: page.locationShown
                        spacing: 0
                        Layout.fillWidth: true
                        Layout.bottomMargin: 6
                        Layout.rightMargin: 8

                        TextField {
                            id: locationField
                            objectName: "locationField"
                            text: page.locationText
                            onTextEdited: page.locationText = text
                            onActiveFocusChanged: if (activeFocus) page.scrollToFocus(locationField)
                            leftPadding: 16
                            rightPadding: 8
                            background: Item {}
                            Layout.fillWidth: true
                            onVisibleChanged: if (visible && text === "") forceActiveFocus()

                            Label {
                                x: locationField.leftPadding
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Address or place")
                                color: "#C7C7CC"
                                visible: locationField.text.length === 0
                            }
                        }

                        // Opens the map picker, which fills in the chosen address.
                        AbstractButton {
                            id: mapButton
                            objectName: "mapButton"
                            implicitWidth: 40
                            implicitHeight: 40
                            onClicked: page.openMapPicker()

                            QQC.ToolTip.visible: hovered
                            QQC.ToolTip.text: qsTr("Choose on map")

                            contentItem: Item {
                                Icon {
                                    anchors.centerIn: parent
                                    name: "map"
                                    size: 22
                                    color: "#007AFF"
                                    opacity: mapButton.down ? 0.5 : 1
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Created on first use: the map loads its plugin and tiles over the network.
    Loader {
        id: mapPickerLoader
        active: false
        sourceComponent: MapPicker {
            locationService: page.locationService
            amapService: page.amapService
            showLocateButton: page.showLocateButton
            onPicked: function(address) {
                page.locationText = address
                page.hasLocation = true
            }
        }
    }

    function openMapPicker() {
        mapPickerLoader.active = true
        const picker = mapPickerLoader.item as MapPicker
        picker.openWith(locationText)
    }

    FileDialog {
        id: imageDialog
        title: qsTr("Choose images")
        fileMode: FileDialog.OpenFiles
        nameFilters: [qsTr("Images") + " (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"]
        // The Android document picker chooses its own start folder.
        currentFolder: Qt.platform.os === "android"
            ? ""
            : StandardPaths.writableLocation(StandardPaths.PicturesLocation)
        onAccepted: page.addImages(selectedFiles)
    }

    // The Android picker copies the images into the data folder and tells us through a file.
    Connections {
        target: page.imagePicker

        function onPicked(files) {
            page.addImages(files)
        }
    }

    Dialog {
        id: discardDialog
        anchors.centerIn: parent
        modal: true
        title: qsTr("Discard changes?")
        onAccepted: page.closeRequested()

        footer: DialogButtonBox {
            Button {
                text: qsTr("Keep editing")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                objectName: "discardButton"
                text: qsTr("Discard")
                flat: true
                Material.foreground: "#FF3B30"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }
}

