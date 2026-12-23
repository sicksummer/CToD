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
    // Reusable fixed texts for the notes toolbar's pattern button (PatternStore); optional.
    property var patternStore: null
    property var locationService: null
    property var amapService: null
    property var imagePaster: null
    // The map picker's current-location button (Windows location service; reports a failure where
    // no position source is available).
    property bool showLocateButton: true
    property int todoId: -1
    // The day chosen when creating a new todo ("YYYY-MM-DD", e.g. the day selected in the date
    // view): today or an earlier day creates it today, a later day on that day (see load()).
    property string defaultDate: ""

    signal closeRequested()
    signal imageRequested(string url)

    property string titleText: ""
    // Notes text and images in order: each image is one OBJECT character (U+FFFC) in notesText.
    // Both are read back from the notes editor whenever it changes.
    property string notesText: ""
    property var images: []  // image URLs: stored attachments or newly picked files
    // Links in the notes (JSON runs over notesText, see ctod/common/notes.py).
    property string notesFormat: ""
    property bool notesLoaded: false
    // Changes whenever the notes are read back, so cursorFormat follows format-only changes.
    property int notesRevision: 0
    // The link at the notes cursor (or the selection), for the notes toolbar.
    readonly property var cursorFormat: {
        notesRevision
        return notesLoaded
            ? notesEditor.formatAt(notesArea.textDocument, notesArea.selectionStart, notesArea.selectionEnd)
            : { href: "", linkStart: 0, linkEnd: 0 }
    }
    // Whether the notes cursor is right after a link, where typing must not continue the link.
    readonly property bool notesAtLinkEnd: notesLoaded
        && notesArea.selectionStart === notesArea.selectionEnd
        && cursorFormat.href !== ""
        && cursorFormat.linkEnd === notesArea.cursorPosition
        && cursorFormat.linkStart < cursorFormat.linkEnd
    // Where "+" inserts images: the notes cursor if the notes have focus, else the end.
    property int imageInsertPosition: -1
    // The todo's day: today for new todos (or the day picked in the date view when that is
    // later); changed in the "Date" card when editing, to today or later (any day in test mode).
    // Older todos may have none.
    property bool hasDate: false
    property date selectedDate: new Date()
    property bool dateExpanded: false
    readonly property bool testMode: todoModel.testMode
    // Today or later for a task (any day in test mode); a todo that cannot be completed (a record)
    // may be on any day.
    readonly property bool dateInvalid: !testMode && achievable && hasDate && currentData().dueDate !== initialData.dueDate
                                        && currentData().dueDate < isoDate(now)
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
    property bool hasLocation: false
    property string locationText: ""
    // The location field shows while the Location switch is on.
    readonly property bool locationShown: hasLocation
    // Whether the todo can be completed (on for new todos). One that cannot is a record rather
    // than a task: it has no alarm or repeat rule, may be on any day and is not carried over.
    property bool achievable: true
    readonly property bool plain: !achievable

    property bool timeExpanded: false
    property var initialData: ({})

    // How much of the page the on-screen keyboard covers (0 when it is closed).
    readonly property real keyboardOverlap: {
        // qmllint disable missing-property
        const keyboard = Qt.inputMethod.keyboardRectangle
        const shown = Qt.inputMethod.visible
        // qmllint enable missing-property
        if (!shown || keyboard.height <= 0)
            return 0
        return Math.max(0, height - keyboard.y)
    }

    readonly property bool canSave: titleText.trim().length > 0 && !alarmInvalid && !dateInvalid
                                    && !(repeat && !repeatEditor.valid) && !readOnly
    readonly property bool dirty: JSON.stringify(currentData()) !== JSON.stringify(initialData)
    // A todo completed on an earlier day can only be viewed (see TodoListModel._locked), or copied.
    property bool locked: false
    // Opened with "View" (a search result): read-only until Edit is pressed (not for a locked todo).
    property bool viewOnly: false
    readonly property bool readOnly: locked || viewOnly

    function pad(n) {
        return (n < 10 ? "0" : "") + n
    }

    function isoDate(d) {
        return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate())
    }

    function clock(h, m) {
        return pad(h) + ":" + pad(m)
    }

    function currentData() {
        return {
            title: titleText.trim(),
            notes: notesText,
            notesFormat: notesFormat,
            dueDate: hasDate ? isoDate(selectedDate) : "",
            dueTime: hasDate && hasTime && !plain ? pad(hour) + ":" + pad(minute) : "",
            urgent: false,
            repeat: repeat && !plain,
            repeatUnit: repeatUnit,
            repeatEvery: repeatEvery,
            repeatStart: repeat && !plain ? repeatEditor.start : "",
            location: locationShown ? locationText.trim() : "",
            images: images.slice(),
            achievable: achievable
        }
    }

    function syncNotes() {
        if (!notesLoaded)
            return
        const c = notesEditor.content(notesArea.textDocument)
        notesText = c.notes
        images = c.images
        notesFormat = notesEditor.format(notesArea.textDocument)
        notesRevision++
    }

    // Insert a link icon (🔗) at the notes cursor (replacing selected text).
    function insertNotesLink(start, end, url) {
        const icon = notesEditor.insertLink(notesArea.textDocument, start, end, url)
        syncNotes()
        notesArea.forceActiveFocus()
        if (icon !== "")
            notesArea.cursorPosition = start + icon.length
    }

    // Selecting an existing link icon and pressing the link button edits its address
    // (Copy / Save / Cancel); otherwise the button adds a new link.
    function openLinkTool() {
        const hasSelection = notesArea.selectionEnd > notesArea.selectionStart
        const f = cursorFormat
        if (hasSelection && f.href !== ""
                && notesArea.selectionStart >= f.linkStart && notesArea.selectionEnd <= f.linkEnd) {
            linkDialog.openFor(f.linkStart, f.linkEnd, f.href, true)
            return
        }
        linkDialog.openFor()
    }

    // Types text (a number, icon or fixed text) at the title cursor, replacing the selection.
    // A title is one line, so line breaks in a fixed text are inserted as spaces.
    function insertTitleText(text) {
        const value = String(text).replace(/\r\n|\r|\n/g, " ")
        const focused = titleField.activeFocus
        const start = focused ? titleField.selectionStart : titleField.length
        const end = focused ? titleField.selectionEnd : titleField.length
        if (end > start)
            titleField.remove(start, end)
        titleField.insert(start, value)
        page.titleText = titleField.text
        titleField.forceActiveFocus()
        titleField.cursorPosition = start + value.length
    }

    // Emoji such as 1️⃣ (digit + variation selector + combining enclosing keycap), ❤️, skin-tone
    // and ZWJ sequences are several code points. Qt's TextInput/TextEdit Backspace and Delete
    // remove one code point at a time, so find the whole user-perceived character to remove.
    function codePointBefore(text, pos) {
        if (pos <= 0)
            return { code: -1, start: pos }
        const low = text.charCodeAt(pos - 1)
        if (low >= 0xDC00 && low <= 0xDFFF && pos >= 2) {
            const high = text.charCodeAt(pos - 2)
            if (high >= 0xD800 && high <= 0xDBFF)
                return { code: ((high - 0xD800) << 10) + (low - 0xDC00) + 0x10000, start: pos - 2 }
        }
        return { code: text.charCodeAt(pos - 1), start: pos - 1 }
    }

    function codePointAt(text, pos) {
        if (pos >= text.length)
            return { code: -1, end: pos }
        const first = text.charCodeAt(pos)
        if (first >= 0xD800 && first <= 0xDBFF && pos + 1 < text.length) {
            const low = text.charCodeAt(pos + 1)
            if (low >= 0xDC00 && low <= 0xDFFF)
                return { code: ((first - 0xD800) << 10) + (low - 0xDC00) + 0x10000, end: pos + 2 }
        }
        return { code: first, end: pos + 1 }
    }

    function isVariationSelector(code) {
        return (code >= 0xFE00 && code <= 0xFE0F) || (code >= 0xE0100 && code <= 0xE01EF)
    }

    function isCombiningMark(code) {
        return (code >= 0x0300 && code <= 0x036F)
            || (code >= 0x1AB0 && code <= 0x1AFF)
            || (code >= 0x1DC0 && code <= 0x1DFF)
            || (code >= 0x20D0 && code <= 0x20FF)   // includes U+20E3 combining enclosing keycap
            || (code >= 0xFE20 && code <= 0xFE2F)
    }

    function isEmojiModifier(code) {
        return code >= 0x1F3FB && code <= 0x1F3FF
    }

    function isRegionalIndicator(code) {
        return code >= 0x1F1E6 && code <= 0x1F1FF
    }

    function clusterStartBefore(text, pos) {
        let i = pos
        while (i > 0) {
            while (i > 0) {
                const cp = codePointBefore(text, i)
                if (isVariationSelector(cp.code) || isCombiningMark(cp.code) || isEmojiModifier(cp.code))
                    i = cp.start
                else
                    break
            }
            if (i <= 0)
                break
            const base = codePointBefore(text, i)
            i = base.start
            if (isRegionalIndicator(base.code) && i > 0) {
                const prev = codePointBefore(text, i)
                if (isRegionalIndicator(prev.code))
                    i = prev.start
            }
            if (i > 0) {
                const joiner = codePointBefore(text, i)
                if (joiner.code === 0x200D) {
                    i = joiner.start
                    continue
                }
            }
            break
        }
        return i
    }

    function clusterEndAt(text, pos) {
        let i = pos
        while (i < text.length) {
            const base = codePointAt(text, i)
            if (base.code < 0)
                break
            i = base.end
            if (isRegionalIndicator(base.code)) {
                const next = codePointAt(text, i)
                if (isRegionalIndicator(next.code))
                    i = next.end
            }
            while (i < text.length) {
                const cp = codePointAt(text, i)
                if (isVariationSelector(cp.code) || isCombiningMark(cp.code) || isEmojiModifier(cp.code))
                    i = cp.end
                else
                    break
            }
            if (i < text.length) {
                const joiner = codePointAt(text, i)
                if (joiner.code === 0x200D) {
                    i = joiner.end
                    continue
                }
            }
            break
        }
        return i
    }

    function codePointCount(text, start, end) {
        let count = 0
        let i = start
        while (i < end) {
            const cp = codePointAt(text, i)
            if (cp.code < 0)
                break
            i = cp.end
            count++
        }
        return count
    }

    // Removes a whole multi-code-point character (e.g. 1️⃣) next to the cursor with one Backspace or
    // Delete; plain characters and single-code-point emoji keep Qt's default editing.
    function deleteEmojiCluster(field, event) {
        if (field.readOnly)
            return false
        if (event.key !== Qt.Key_Backspace && event.key !== Qt.Key_Delete)
            return false
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return false
        if (field.selectionStart !== field.selectionEnd)
            return false
        const text = field.text
        const cursor = field.cursorPosition
        const from = event.key === Qt.Key_Backspace ? clusterStartBefore(text, cursor) : cursor
        const to = event.key === Qt.Key_Backspace ? cursor : clusterEndAt(text, cursor)
        if (to <= from || codePointCount(text, from, to) <= 1)
            return false
        field.remove(from, to)
        field.cursorPosition = from
        if (field.objectName === "titleField")
            page.titleText = field.text
        else if (field.objectName === "notesArea")
            page.syncNotes()
        return true
    }

    // Types text (a number or an icon emoji) at the notes cursor, replacing the selection.
    function insertNotesText(text) {
        const start = notesArea.selectionStart
        if (notesArea.selectionEnd > start)
            notesArea.remove(start, notesArea.selectionEnd)
        notesArea.insert(start, text)
        notesArea.forceActiveFocus()
        notesArea.cursorPosition = start + text.length
    }

    // Inserts images into the notes text, replacing the text between start and end.
    function insertImages(urls, start, end) {
        const list = []
        for (let i = 0; i < urls.length; ++i)
            list.push(urls[i].toString())
        notesEditor.insertImages(notesArea.textDocument, start, end, list)
        syncNotes()
    }

    function chooseImages() {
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
            notesEditor.load(notesArea.textDocument, t.notes, t.images, t.notesFormat)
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
            locked = t.locked
            lastAlarm = t.lastAlarm
            locationText = t.location
            hasLocation = t.location !== ""
            achievable = t.achievable
        } else {
            hasDate = true
            // The date is not chosen here: created on the picked day when that is later, otherwise
            // today. It only shows up when that day arrives; "Created" is the actual creation time.
            const today = isoDate(new Date())
            selectedDate = new Date((defaultDate > today ? defaultDate : today) + "T00:00:00")
            repeatEditor.setStart("", isoDate(selectedDate))
            achievable = true
        }
        notesLoaded = true
        syncNotes()
        initialData = currentData()
    }

    // Undoing a link changes no text, so the notes are read back once more first.
    function save() {
        syncNotes()
        if (canSave && todoModel.save(todoId, currentData()) >= 0)
            closeRequested()
    }

    function saveIfValid() {
        syncNotes()
        if (dirty && canSave)
            todoModel.save(todoId, currentData())
    }

    function cancel() {
        syncNotes()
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

    // A todo that cannot be completed drops what such a record cannot have; the rows for these are
    // hidden while the switch is off.
    function setAchievable(on) {
        achievable = on
        if (on)
            return
        hasTime = false
        timeExpanded = false
        repeat = false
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
        running: page.hasTime || page.dateExpanded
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

    // A button of the notes toolbar: it leaves the focus (and the selection) in the notes.
    component NotesToolButton: AbstractButton {
        id: notesToolButton
        property string tip: ""
        focusPolicy: Qt.NoFocus
        implicitWidth: 36
        implicitHeight: 32
        opacity: enabled ? 1 : 0.35

        QQC.ToolTip.visible: hovered && tip !== ""
        QQC.ToolTip.text: tip
        QQC.ToolTip.delay: 500

        background: Rectangle {
            radius: 6
            color: notesToolButton.checked ? "#E1EDFF" : notesToolButton.down ? "#E5E5EA" : "transparent"
        }
    }

    // Text typed by a notes toolbar button: a grid of emoji, one tap types one at the notes cursor.
    component EmojiPopup: QQC.Popup {
        id: emojiPopup
        property var emojis: []
        property int columns: 5
        // Each emoji's button is named namePrefix + its index.
        property string namePrefix: ""
        signal picked(string text)
        padding: 6
        background: Rectangle {
            radius: 10
            color: "white"
            border.color: "#E5E5EA"
        }

        contentItem: Grid {
            columns: emojiPopup.columns
            spacing: 2

            Repeater {
                model: emojiPopup.emojis

                NotesToolButton {
                    id: emojiButton
                    required property int index
                    required property string modelData
                    objectName: emojiPopup.namePrefix + index
                    implicitWidth: 40
                    implicitHeight: 40
                    onClicked: {
                        emojiPopup.close()
                        emojiPopup.picked(modelData)
                    }

                    contentItem: Label {
                        text: emojiButton.modelData
                        font.pixelSize: 22
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }
    }

    component SectionHeader: Label {
        Layout.leftMargin: 16
        Layout.topMargin: 12
        color: "#8E8E93"
        font.pixelSize: 14
    }

    // Fixed texts for the notes toolbar's pattern button: click one to type it at the notes cursor,
    // long press to edit it, or press "Add" to add one.
    component PatternPopup: QQC.Popup {
        id: patternPopup
        property var patterns: []
        property string itemPrefix: "pattern"
        signal picked(string text)
        signal addRequested()
        signal editRequested(int index, string text)

        width: 292
        padding: 6
        background: Rectangle {
            radius: 10
            color: "white"
            border.color: "#E5E5EA"
        }

        contentItem: Column {
            width: patternPopup.availableWidth
            spacing: 2

            Label {
                objectName: patternPopup.itemPrefix + "EmptyLabel"
                visible: patternPopup.patterns.length === 0
                text: qsTr("No patterns")
                color: "#8E8E93"
                font.pixelSize: 13
                leftPadding: 10
                topPadding: 8
                bottomPadding: 8
            }
            ListView {
                id: patternList
                objectName: patternPopup.itemPrefix + "List"
                visible: patternPopup.patterns.length > 0
                width: parent.width
                height: Math.min(contentHeight, 240)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                model: patternPopup.patterns

                delegate: Rectangle {
                    id: patternRow
                    required property int index
                    required property string modelData
                    objectName: patternPopup.itemPrefix + "Item_" + patternRow.index
                    width: ListView.view.width
                    height: 40
                    radius: 6
                    color: patternMouse.pressed ? "#E5E5EA" : "transparent"

                    Label {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        text: patternRow.modelData
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: 15
                    }
                    MouseArea {
                        id: patternMouse
                        anchors.fill: parent
                        pressAndHoldInterval: 500
                        property bool held: false
                        onPressed: held = false
                        onPressAndHold: {
                            held = true
                            patternPopup.close()
                            patternPopup.editRequested(patternRow.index, patternRow.modelData)
                        }
                        onClicked: {
                            if (held)
                                return
                            patternPopup.close()
                            patternPopup.picked(patternRow.modelData)
                        }
                    }
                }
            }
            Rectangle {
                visible: patternPopup.patterns.length > 0
                width: parent.width
                height: 1
                color: "#E5E5EA"
            }
            NotesToolButton {
                objectName: patternPopup.itemPrefix + "AddButton"
                width: parent.width
                implicitWidth: width
                implicitHeight: 36
                onClicked: {
                    patternPopup.close()
                    patternPopup.addRequested()
                }
                contentItem: Label {
                    text: qsTr("Add")
                    color: "#007AFF"
                    font.pixelSize: 15
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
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
            objectName: "saveButton"
            visible: !page.readOnly
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 48
            height: 48
            text: "✓"
            font.pixelSize: 20
            highlighted: true
            enabled: page.canSave
            onClicked: page.save()
        }
        // Read-only details of an existing todo: Edit (not for a locked todo) and Copy to.
        Row {
            objectName: "viewActions"
            visible: page.readOnly && page.todoId >= 0
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6

            Button {
                objectName: "viewEditButton"
                visible: !page.locked
                text: qsTr("Edit")
                Material.background: "#007AFF"
                Material.foreground: "white"
                onClicked: page.viewOnly = false
            }
            Button {
                objectName: "viewCopyButton"
                text: qsTr("Copy to")
                Material.background: "#34C759"
                Material.foreground: "white"
                onClicked: copyDialog.openFor(page.todoId)
            }
        }
        Label {
            anchors.centerIn: parent
            text: qsTr("Details")
            font.pixelSize: 17
            font.bold: true
        }
        RoundButton {
            objectName: "cancelButton"
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 48
            height: 48
            text: "✕"
            font.pixelSize: 18
            Material.background: "white"
            onClicked: page.cancel()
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
                visible: page.locked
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
                        Keys.onPressed: function(event) {
                            if (page.deleteEmojiCluster(titleField, event))
                                event.accepted = true
                        }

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

                    Separator {
                        visible: !page.readOnly
                    }

                    RowLayout {
                        id: titleToolbar
                        objectName: "titleToolbar"
                        visible: !page.readOnly
                        spacing: 2
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        Layout.rightMargin: 8
                        Layout.topMargin: 4
                        Layout.bottomMargin: 4

                        NotesToolButton {
                            id: titleNumbersButton
                            objectName: "titleNumbersButton"
                            tip: qsTr("Insert a number")
                            checked: titleNumbersPopup.opened
                            onClicked: titleNumbersPopup.opened ? titleNumbersPopup.close() : titleNumbersPopup.open()

                            contentItem: Label {
                                text: "1\uFE0F\u20E3"
                                font.pixelSize: 18
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }

                            EmojiPopup {
                                id: titleNumbersPopup
                                objectName: "titleNumbersPopup"
                                namePrefix: "titleNumber_"
                                columns: 5
                                emojis: ["0\uFE0F\u20E3", "1\uFE0F\u20E3", "2\uFE0F\u20E3", "3\uFE0F\u20E3",
                                         "4\uFE0F\u20E3", "5\uFE0F\u20E3", "6\uFE0F\u20E3", "7\uFE0F\u20E3",
                                         "8\uFE0F\u20E3", "9\uFE0F\u20E3"]
                                y: titleNumbersButton.height + 4
                                onPicked: function(text) { page.insertTitleText(text) }
                            }
                        }

                        NotesToolButton {
                            id: titleIconsButton
                            objectName: "titleIconsButton"
                            tip: qsTr("Insert an icon")
                            checked: titleIconsPopup.opened
                            onClicked: titleIconsPopup.opened ? titleIconsPopup.close() : titleIconsPopup.open()

                            contentItem: Label {
                                text: "📌"
                                font.pixelSize: 18
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }

                            EmojiPopup {
                                id: titleIconsPopup
                                objectName: "titleIconsPopup"
                                namePrefix: "titleIcon_"
                                columns: 8
                                emojis: ["📌", "✅", "🆚", "❌", "❗", "❓", "❎", "🔁",
                                         "⏸️", "⭕", "🆕", "🔴", "🟢", "🟡", "⚫", "🕐"]
                                y: titleIconsButton.height + 4
                                onPicked: function(text) { page.insertTitleText(text) }
                            }
                        }

                        NotesToolButton {
                            id: titlePatternButton
                            objectName: "titlePatternButton"
                            tip: qsTr("Patterns")
                            enabled: !page.readOnly
                            checked: titlePatternPopup.opened
                            onClicked: titlePatternPopup.opened ? titlePatternPopup.close() : titlePatternPopup.open()

                            contentItem: Item {
                                Icon {
                                    anchors.centerIn: parent
                                    name: "pattern"
                                    size: 22
                                    color: "#3C3C43"
                                }
                            }

                            PatternPopup {
                                id: titlePatternPopup
                                objectName: "titlePatternPopup"
                                itemPrefix: "titlePattern"
                                patterns: page.patternStore ? page.patternStore.patterns : []
                                x: -Math.max(0, titlePatternButton.mapToItem(page, 0, 0).x - 12)
                                y: titlePatternButton.height + 4
                                onPicked: function(text) { page.insertTitleText(text) }
                                onAddRequested: patternDialog.openAdd()
                                onEditRequested: function(index, text) { patternDialog.openEdit(index) }
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                        }
                    }
                }

                Card {
                    objectName: "typeRowCard"
                    enabled: !page.readOnly
                    Layout.topMargin: 18

                    ToggleRow {
                        objectName: "achievableRow"
                        text: qsTr("Achievable")
                        subtitle: qsTr("Can be completed; until then it also shows on every later day")
                        on: page.achievable
                        onSwitched: function(on) { page.setAchievable(on) }
                        onClicked: page.setAchievable(!page.achievable)
                    }
                }

                SectionHeader {
                    text: qsTr("Notes")
                }
                Card {
                    // While editing: a link on the selected text, the number emoji 0️⃣–9️⃣ and a set
                    // of built-in icons (emoji), typed at the cursor.
                    RowLayout {
                        id: notesToolbar
                        objectName: "notesToolbar"
                        visible: !page.readOnly
                        spacing: 2
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        Layout.rightMargin: 8
                        Layout.topMargin: 6

                        NotesToolButton {
                            id: linkButton
                            objectName: "notesLinkButton"
                            tip: qsTr("Add link")
                            enabled: !page.readOnly
                            onClicked: page.openLinkTool()

                            contentItem: Item {
                                Icon {
                                    anchors.centerIn: parent
                                    name: "link"
                                    size: 22
                                    color: "#3C3C43"
                                }
                            }
                        }

                        NotesToolButton {
                            id: numbersButton
                            objectName: "notesNumbersButton"
                            tip: qsTr("Insert a number")
                            checked: numbersPopup.opened
                            onClicked: numbersPopup.opened ? numbersPopup.close() : numbersPopup.open()

                            contentItem: Label {
                                text: "1\uFE0F\u20E3"
                                font.pixelSize: 18
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }

                            // 0️⃣ ... 9️⃣, typed at the notes cursor.
                            EmojiPopup {
                                id: numbersPopup
                                objectName: "notesNumbersPopup"
                                namePrefix: "notesNumber_"
                                columns: 5
                                emojis: ["0\uFE0F\u20E3", "1\uFE0F\u20E3", "2\uFE0F\u20E3", "3\uFE0F\u20E3",
                                         "4\uFE0F\u20E3", "5\uFE0F\u20E3", "6\uFE0F\u20E3", "7\uFE0F\u20E3",
                                         "8\uFE0F\u20E3", "9\uFE0F\u20E3"]
                                y: numbersButton.height + 4
                                onPicked: function(text) { page.insertNotesText(text) }
                            }
                        }

                        NotesToolButton {
                            id: iconsButton
                            objectName: "notesIconsButton"
                            tip: qsTr("Insert an icon")
                            checked: iconsPopup.opened
                            onClicked: iconsPopup.opened ? iconsPopup.close() : iconsPopup.open()

                            contentItem: Label {
                                text: "📌"
                                font.pixelSize: 18
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }

                            // Built-in icons for marking up notes (pinned, done, versus, wrong, important,
                            // question, repeat, paused, new, status colors, time), typed at the cursor.
                            EmojiPopup {
                                id: iconsPopup
                                objectName: "notesIconsPopup"
                                namePrefix: "notesIcon_"
                                columns: 8
                                emojis: ["📌", "✅", "🆚", "❌", "❗", "❓", "❎", "🔁",
                                         "⏸️", "⭕", "🆕", "🔴", "🟢", "🟡", "⚫", "🕐"]
                                y: iconsButton.height + 4
                                onPicked: function(text) { page.insertNotesText(text) }
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                        }
                    }

                    Separator {
                        visible: notesToolbar.visible
                        Layout.topMargin: 6
                        Layout.rightMargin: 16
                    }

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
                            if (page.deleteEmojiCluster(notesArea, event)) {
                                event.accepted = true
                            } else if (event.matches(StandardKey.Copy) && notesArea.selectionEnd > notesArea.selectionStart) {
                                if (page.notesEditor.copySelection(notesArea.textDocument,
                                                                   notesArea.selectionStart,
                                                                   notesArea.selectionEnd))
                                    event.accepted = true
                            } else if (event.matches(StandardKey.Paste) && !notesArea.readOnly) {
                                if (page.notesEditor.pasteNotes(notesArea.textDocument,
                                                                notesArea.selectionStart,
                                                                notesArea.selectionEnd)) {
                                    page.syncNotes()
                                    event.accepted = true
                                } else if (page.pasteImages()) {
                                    event.accepted = true
                                }
                            } else if (event.key === Qt.Key_Tab
                                       && event.modifiers === Qt.NoModifier && !notesArea.readOnly) {
                                // Tab types 4 spaces (replacing the selection), not a tab.
                                page.insertNotesText("    ")
                                event.accepted = true
                            } else if (page.notesAtLinkEnd && !notesArea.readOnly
                                       && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
                                // Typing (space, Enter, letters...) right after a link is inserted
                                // unlinked instead of letting Qt continue the link format.
                                let text = ""
                                if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                                    text = "\n"
                                else if (event.text.length > 0 && event.text.charCodeAt(0) >= 32)
                                    text = event.text
                                if (text !== "") {
                                    page.notesEditor.insertPlainText(notesArea.textDocument,
                                                                     notesArea.cursorPosition, text)
                                    notesArea.cursorPosition += text.length
                                    event.accepted = true
                                }
                            }
                        }

                        // Tapping an inline image shows it full size; a link opens with Ctrl+click
                        // while editing (a plain click places the cursor), with a tap when read-only.
                        TapHandler {
                            id: notesTap
                            onTapped: function(eventPoint) {
                                const x = eventPoint.position.x - notesArea.leftPadding
                                const y = eventPoint.position.y - notesArea.topPadding
                                const url = page.notesEditor.imageAt(notesArea.textDocument, x, y)
                                if (url !== "") {
                                    page.imageRequested(url)
                                    return
                                }
                                const link = page.notesEditor.linkAt(notesArea.textDocument, x, y)
                                if (link !== "") {
                                    if (page.readOnly) {
                                        linkCopyDialog.openWith(link)
                                    } else if (notesTap.point.modifiers & Qt.ControlModifier) {
                                        // Ctrl+click on a browser-openable address opens it directly.
                                        const url = page.notesEditor.gotoUrl(link)
                                        if (url !== "")
                                            Qt.openUrlExternally(url)
                                    }
                                }
                            }
                        }

                        HoverHandler {
                            id: notesHover
                            readonly property bool overLink: page.notesEditor.linkAt(
                                notesArea.textDocument, point.position.x - notesArea.leftPadding,
                                point.position.y - notesArea.topPadding) !== ""
                            cursorShape: overLink && (page.readOnly || (point.modifiers & Qt.ControlModifier))
                                         ? Qt.PointingHandCursor : Qt.IBeamCursor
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

                // The day, when editing an existing todo (a new todo has no date to choose here,
                // see load(); a todo that cannot be completed may be on any day, earlier too).
                SectionHeader {
                    text: qsTr("Date")
                    visible: page.todoId >= 0
                }
                Card {
                    objectName: "dateTimeCard"
                    visible: page.todoId >= 0
                    enabled: !page.readOnly

                    ValueRow {
                        objectName: "dateRow"
                        text: qsTr("Date")
                        value: page.hasDate ? page.selectedDate.toLocaleDateString(Qt.locale(Qt.uiLanguage), Locale.LongFormat)
                                            : qsTr("No date")
                        active: page.dateExpanded
                        onClicked: page.dateExpanded = !page.dateExpanded
                    }
                    Loader {
                        Layout.fillWidth: true
                        active: page.dateExpanded
                        visible: active
                        sourceComponent: CalendarPicker {
                            objectName: "dateCalendar"
                            selectedDate: page.selectedDate
                            // Today or later; test mode and records allow earlier days.
                            minimumDay: page.testMode || page.plain ? "" : page.isoDate(page.now)
                            onPicked: function(date) {
                                page.selectedDate = date
                                page.hasDate = true
                            }
                        }
                    }
                }
                Label {
                    objectName: "dateTimeHint"
                    visible: page.todoId >= 0 && !page.plain && text !== ""
                    text: page.dateInvalid ? qsTr("Choose today or a later day") : ""
                    color: page.dateInvalid ? "#FF3B30" : "#8E8E93"
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.leftMargin: 16
                    Layout.rightMargin: 16
                }

                // A todo that cannot be completed has no alarm or repeat rule.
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

                Card {
                    enabled: !page.readOnly
                    Layout.topMargin: 18

                    ToggleRow {
                        objectName: "locationRow"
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
        currentFolder: StandardPaths.writableLocation(StandardPaths.PicturesLocation)
        onAccepted: page.addImages(selectedFiles)
    }

    // Adds a new link icon at the notes cursor, or edits the address of a selected link icon.
    // The range is taken when the dialog opens: the notes lose their selection meanwhile.
    Dialog {
        id: linkDialog
        objectName: "linkDialog"
        property int start: 0
        property int end: 0
        property bool editing: false
        anchors.centerIn: parent
        width: Math.max(240, Math.min(page.width - 32, 400))
        modal: true
        title: editing ? qsTr("Edit link") : qsTr("Add link")
        onOpened: {
            urlField.forceActiveFocus()
            urlField.selectAll()
        }
        onAccepted: {
            page.insertNotesLink(start, end, urlField.text)
            linkDialog.close()
        }

        function openFor(linkStart, linkEnd, linkText, editExisting) {
            const hasSelection = notesArea.selectionEnd > notesArea.selectionStart
            editing = Boolean(editExisting)
            start = editExisting ? linkStart : (hasSelection ? notesArea.selectionStart : notesArea.cursorPosition)
            end = editExisting ? linkEnd : (hasSelection ? notesArea.selectionEnd : notesArea.cursorPosition)
            urlField.text = editExisting ? String(linkText || "") : ""
            open()
        }

        ColumnLayout {
            anchors.fill: parent

            TextField {
                id: urlField
                objectName: "linkUrlField"
                placeholderText: "https://"
                selectByMouse: true
                Layout.fillWidth: true
                onAccepted: if (text.trim() !== "") linkDialog.accept()
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "linkEditCopyButton"
                visible: linkDialog.editing
                text: qsTr("Copy")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: {
                    if (page.notesEditor)
                        page.notesEditor.copyPlainText(urlField.text)
                    linkDialog.close()
                }
            }
            Button {
                objectName: "linkOkButton"
                text: linkDialog.editing ? qsTr("Save") : qsTr("OK")
                flat: true
                enabled: urlField.text.trim() !== ""
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: if (urlField.text.trim() !== "") linkDialog.accept()
            }
            Button {
                objectName: "linkCancelButton"
                text: qsTr("Cancel")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: linkDialog.close()
            }
        }
    }

    // "Copy to" of the read-only details: the copy is made and the details close.
    CopyDialog {
        id: copyDialog
        todoModel: page.todoModel
        now: page.now
        onCopied: page.closeRequested()
    }

    LinkCopyDialog {
        id: linkCopyDialog
        notesEditor: page.notesEditor
        // Read-only details show Copy / Go / Cancel; while editing Ctrl+click goes directly.
        showGoto: page.readOnly
    }

    // Adds a fixed text for the notes toolbar's pattern button, or edits (and deletes) one.
    Dialog {
        id: patternDialog
        objectName: "patternDialog"
        property int editIndex: -1
        anchors.centerIn: parent
        width: Math.max(260, Math.min(page.width - 32, 400))
        modal: true
        title: editIndex >= 0 ? qsTr("Edit pattern") : qsTr("Add pattern")
        onOpened: patternTextArea.forceActiveFocus()
        onAccepted: {
            if (!page.patternStore || patternTextArea.text.trim() === "")
                return
            if (editIndex >= 0)
                page.patternStore.updatePattern(editIndex, patternTextArea.text)
            else
                page.patternStore.addPattern(patternTextArea.text)
        }

        function openAdd() {
            editIndex = -1
            patternTextArea.text = ""
            open()
        }

        function openEdit(index) {
            editIndex = index
            const list = page.patternStore ? page.patternStore.patterns : []
            patternTextArea.text = index >= 0 && index < list.length ? list[index] : ""
            open()
        }

        ColumnLayout {
            anchors.fill: parent

            TextArea {
                id: patternTextArea
                objectName: "patternTextArea"
                placeholderText: qsTr("Fixed text")
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                Layout.fillWidth: true
                Layout.minimumHeight: 90
                Layout.preferredHeight: Math.min(implicitHeight, 200)
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Return
                            && (event.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))
                            && text.trim() !== "") {
                        patternDialog.accept()
                        event.accepted = true
                    }
                }
            }
        }

        footer: DialogButtonBox {
            Button {
                objectName: "patternCancelButton"
                text: qsTr("Cancel")
                flat: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                objectName: "patternDeleteButton"
                visible: patternDialog.editIndex >= 0
                text: qsTr("Delete")
                flat: true
                Material.foreground: "#FF3B30"
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: {
                    if (page.patternStore)
                        page.patternStore.removePattern(patternDialog.editIndex)
                    patternDialog.close()
                }
            }
            Button {
                objectName: "patternOkButton"
                text: qsTr("OK")
                flat: true
                enabled: patternTextArea.text.trim() !== ""
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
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

