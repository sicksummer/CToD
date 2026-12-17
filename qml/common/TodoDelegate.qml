pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Controls.Material
import QtQuick.Layouts

SwipeDelegate {
    id: delegate

    required property int todoId
    required property string title
    required property string notes
    required property bool done
    required property string dueDate   // "YYYY-MM-DD" or ""
    required property string dueTime   // "HH:MM" or ""
    required property bool repeat       // repeating todo
    // "minute", "hour", "day" or "year", every repeatEvery of them (see TodoListModel.setRepeatRule)
    required property string repeatUnit
    required property int repeatEvery
    // Next point of a minute / hour repeat ("YYYY-MM-DD HH:MM"), or "".
    required property string repeatAt
    required property bool carried      // a repeating todo's uncompleted day that moved on
    // A diary entry: like a todo, but it cannot be completed.
    required property bool diary
    // An address entry: a place; like a diary it cannot be completed.
    required property bool address
    // A diary or address entry: a record rather than a task, so it has no completion circle,
    // alarm or repeat rule.
    readonly property bool plain: diary || address
    required property string location
    required property string notesRich  // notes as RichText, whitespace kept as typed
    required property var images        // image file URLs
    // "YYYY-MM-DD HH:MM" (or only the day for older data) a completed todo was completed, else "".
    required property string doneAt
    // "YYYY-MM-DD HH:MM" an uncompleted todo was reopened after being completed, else "".
    required property string reopenedAt
    required property string createdAt  // "YYYY-MM-DD HH:MM"
    // "HH:MM" it starts / ends on its day (its creation time when none was chosen).
    required property string startTime
    required property string endTime
    // "YYYY-MM-DD HH:MM" it was last changed on the details page (its creation time if never).
    required property string modifiedAt
    required property int index          // row in the view
    // The date view shows the time in a column on the left, like a calendar's day.
    property bool showTime: false
    // The diary list shows the entry's day in that column instead.
    property bool showDay: false
    // The address list: the row gets a navigation button at the right of its title, which opens
    // directions to the address's location (the AMap app on Android and iOS, the web page elsewhere).
    property bool navigable: false
    // The todo model and the notes clipboard (see copyNotes); given by the list page.
    property var todoModel: null
    property var notesEditor: null

    // When completed items are hidden, keep the filled circle visible briefly before hiding the row.
    property bool hideWhenDone: true
    property bool pendingDone: false
    readonly property bool shownDone: done || pendingDone
    // Whether the row shows its notes and its details (status icons, times). Remembered per todo
    // (TodoListModel.setExpanded): a todo without a choice shows them when it has notes, so a row
    // without notes starts as just its title. Clicking the row toggles it (a notes icon tells a
    // collapsed row has notes).
    required property bool expanded
    // Updated by the list page so the locked state stays current.
    property date now: new Date()

    // The alarm is on when the todo has a time; only then the row shows the (blue) alarm icon.
    readonly property bool hasAlarm: dueDate !== "" && dueTime !== ""
    // Completed on an earlier day (except in test mode, see TodoListModel.testMode), or a
    // carried-over day: can no longer be completed, reopened or changed, only copied or deleted
    // (a completed one also viewed).
    property bool testMode: false
    readonly property bool locked: carried || (done && dueDate !== "" && dueDate < Qt.formatDate(now, "yyyy-MM-dd")
                                               && !testMode)

    function repeatText() {
        if (!repeat)
            return qsTr("Repeat")
        const every = repeatUnit === "year" ? qsTr("Every year")
                    : repeatUnit === "hour" ? qsTr("Every %1 hours").arg(repeatEvery)
                    : repeatUnit === "minute" ? qsTr("Every %1 minutes").arg(repeatEvery)
                    : repeatEvery === 1 ? qsTr("Every day") : qsTr("Every %1 days").arg(repeatEvery)
        return qsTr("Repeat") + ": " + every
    }

    function dueLabel() {
        if (!dueDate)
            return ""
        const day = new Date(dueDate + "T00:00:00")
        const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
        const days = Math.round((day - today) / 86400000)
        let text
        if (days === 0)
            text = qsTr("Today")
        else if (days === 1)
            text = qsTr("Tomorrow")
        else if (days === -1)
            text = qsTr("Yesterday")
        else
            text = day.toLocaleDateString(Qt.locale(Qt.uiLanguage), day.getFullYear() === now.getFullYear() ? "M/d" : "yyyy/M/d")
        return dueTime ? text + " " + dueTime : text
    }

    // "yyyy/M/d HH:mm" of a "YYYY-MM-DD HH:MM" (or "YYYY-MM-DD") stamp.
    function stampLabel(stamp) {
        const day = new Date(stamp.substring(0, 10) + "T00:00:00")
        const text = day.toLocaleDateString(Qt.locale(Qt.uiLanguage), "yyyy/M/d")
        return stamp.length > 10 ? text + " " + stamp.substring(11, 16) : text
    }

    // Created, completed (or reopened) and last modified times, each shown when recorded.
    function historyLabel() {
        const parts = []
        if (createdAt !== "")
            parts.push(qsTr("Created: %1").arg(stampLabel(createdAt)))
        if (done && doneAt !== "")
            parts.push(qsTr("Completed: %1").arg(stampLabel(doneAt)))
        else if (!done && reopenedAt !== "")
            parts.push(qsTr("Reopened: %1").arg(stampLabel(reopenedAt)))
        if (modifiedAt !== "")
            parts.push(qsTr("Modified: %1").arg(stampLabel(modifiedAt)))
        return parts.join("  ")
    }

    // "yyyy/M/d" of the diary entry's day (its creation day if it has none), for the diary list;
    // the time goes below it (see diaryTime).
    function dayLabel() {
        const stamp = dueDate !== "" ? dueDate : createdAt
        if (stamp === "")
            return ""
        const day = new Date(stamp.substring(0, 10) + "T00:00:00")
        return day.toLocaleDateString(Qt.locale(Qt.uiLanguage), "yyyy/M/d")
    }

    // "HH:MM" it was written if that was on the diary entry's day, else "00:00" (an entry written
    // for an earlier or a later day).
    function diaryTime() {
        const day = dueDate !== "" ? dueDate : createdAt.substring(0, 10)
        return createdAt.substring(0, 10) === day ? createdAt.substring(11, 16) : "00:00"
    }

    signal editRequested()
    // Copy a locked todo to today or a later day.
    signal copyRequested()
    signal doneToggled(bool done)
    // Show or hide the row's notes; the list page remembers the choice.
    signal expandToggled(bool expanded)
    // Directions to the row's location (the address list's navigation button).
    signal navigateRequested()
    signal deleteRequested()
    signal imageRequested(string url)
    // A non-network link (🔗) tapped in the notes: show its content with a copy button.
    signal linkCopyRequested(string content)

    component Tag: Rectangle {
        property alias text: tagLabel.text
        property alias textColor: tagLabel.color
        radius: 4
        implicitWidth: tagLabel.implicitWidth + 10
        implicitHeight: tagLabel.implicitHeight + 4
        Layout.alignment: Qt.AlignVCenter

        Label {
            id: tagLabel
            anchors.centerIn: parent
            font.pixelSize: 11
        }
    }

    // A status icon (location, repeat, alarm) of an expanded row; hovering shows what it
    // means. Not a button: these are changed on the details page.
    component StatusIcon: Item {
        id: statusIcon
        property string iconName
        property color iconColor
        property string toolTip

        implicitWidth: 24
        implicitHeight: 24
        QQC.ToolTip.visible: hover.hovered && toolTip !== ""
        QQC.ToolTip.text: toolTip
        QQC.ToolTip.delay: 300

        HoverHandler {
            id: hover
        }
        Icon {
            anchors.centerIn: parent
            name: statusIcon.iconName
            color: statusIcon.iconColor
            size: 18
        }
    }

    onDoneChanged: pendingDone = false

    function toggleDone() {
        if (done) {
            doneToggled(false)
        } else if (!hideWhenDone) {
            doneToggled(true)
        } else {
            pendingDone = !pendingDone
            if (pendingDone)
                hideTimer.restart()
            else
                hideTimer.stop()
        }
    }

    onClicked: {
        if (swipe.position !== 0)
            swipe.close()
        else if (!onButton(doneButton) && onTitleLine(delegate, pressX, pressY))
            toggleExpanded()
    }

    function toggleExpanded() {
        delegate.expandToggled(!delegate.expanded)
    }

    // Copies the selected notes (or all of them): plain text, HTML with the images and links,
    // and CToD's own clipboard format so pasting into a note keeps the images and links
    // (plainClipboard is the fallback when no notes clipboard is available).
    function copyNotes(all) {
        const full = delegate.todoModel ? delegate.todoModel.get(delegate.todoId) : null
        if (delegate.notesEditor && full && full.notes) {
            const start = all ? -1 : notesText.selectionStart
            const end = all ? -1 : notesText.selectionEnd
            delegate.notesEditor.copyText(full.notes, full.images || [], full.notesFormat || "", start, end)
            return
        }
        const text = all ? notesText.getText(0, notesText.length) : notesText.selectedText
        if (text === "")
            return
        plainClipboard.text = text.replace(/\uFFFC/g, "").replace(/[\u2028\u2029]/g, "\n")
        plainClipboard.selectAll()
        plainClipboard.copy()
    }

    // Only a click on the title line shows or hides the notes (the notes themselves are for
    // reading and selecting); a collapsed row is all title line.
    function onTitleLine(item, x, y) {
        return !expanded || titleRow.mapFromItem(item, x, y).y <= titleRow.height
    }

    // A disabled completion circle (a carried-over day, a locked todo) lets clicks through to the
    // row; those must not expand or collapse it.
    function onButton(item) {
        return item.visible && item.contains(item.mapFromItem(delegate, pressX, pressY))
    }

    // Long press, then drag up or down: the row moves to that position (the list's model does the
    // move, see startDrag/dragTo/endDrag below). Off unless the view allows reordering.
    property bool reorderable: false
    property bool dragging: false
    property int dragId: -1
    // Pointer position while dragging, in the list's coordinates (the list may scroll under it).
    property real dragY: 0
    property var dragView: null

    readonly property var listView: ListView.view
    readonly property bool dragged: delegate.dragging && delegate.todoId === delegate.dragId
    // Above the rows sliding out of its way.
    z: dragged ? 1 : 0

    // A DragHandler cannot start after the press has begun, so the row tracks the pointer with a
    // MouseArea below its content (labels do not take presses; the buttons and the icons do).
    function startDrag(mouse) {
        const view = delegate.listView
        if (!delegate.reorderable || !view || !view.model || view.draggingId >= 0)
            return
        delegate.swipe.close()
        dragView = view
        dragId = delegate.todoId
        dragY = dragArea.mapToItem(view, mouse.x, mouse.y).y
        dragging = true
        view.draggingId = dragId
        view.interactive = false  // the list must not scroll while the row is dragged
    }

    function dragTo(mouse) {
        if (!dragging || !dragView)
            return
        dragY = dragArea.mapToItem(dragView, mouse.x, mouse.y).y
        reorder()
    }

    // Edge zone of the list in which a dragged row scrolls it, faster closer to the edge.
    readonly property real scrollZone: 56

    function edgeScroll() {
        const view = dragView
        if (!view)
            return false
        let step = 0
        if (dragY < scrollZone)
            step = -Math.min(1, (scrollZone - dragY) / scrollZone) * 14
        else if (dragY > view.height - scrollZone)
            step = Math.min(1, (dragY - view.height + scrollZone) / scrollZone) * 14
        if (step === 0)
            return false
        const top = view.originY - view.topMargin
        const bottom = Math.max(top, view.originY + view.contentHeight + view.bottomMargin - view.height)
        const contentY = Math.max(top, Math.min(bottom, view.contentY + step))
        if (contentY === view.contentY)
            return false
        view.contentY = contentY
        return true
    }

    // Moves the dragged todo to the row under the pointer. Rows of different heights: it only
    // swaps once the pointer would still be on it afterwards, so it does not flip back and forth.
    function reorder() {
        const view = dragView
        if (!view || view.count === 0)
            return
        const y = view.mapToItem(view.contentItem, 0, dragY).y
        let row = view.indexAt(view.width / 2, y)
        if (row < 0) {
            const first = view.itemAtIndex(0)
            const last = view.itemAtIndex(view.count - 1)
            if (last && y >= last.y + last.height)
                row = view.count - 1
            else if (first && y < first.y)
                row = 0
            else
                return  // between rows (spacing)
        }
        if (row === delegate.index)
            return
        const target = view.itemAtIndex(row)
        if (target) {
            if (row > delegate.index && y < target.y + target.height - delegate.height)
                return
            if (row < delegate.index && y >= target.y + delegate.height)
                return
        }
        view.model.moveTodoToRow(dragId, row)
    }

    function endDrag() {
        if (!dragging)
            return
        dragging = false
        dragId = -1
        const view = dragView
        dragView = null
        if (view) {
            view.draggingId = -1
            view.interactive = true
        }
    }

    // While dragging: scrolls the list when the pointer is held near its top or bottom edge, and
    // keeps moving the row under the pointer as rows scroll by or finish sliding.
    Timer {
        interval: 16
        repeat: true
        running: delegate.dragging
        onTriggered: {
            delegate.edgeScroll()
            delegate.reorder()
        }
    }

    // The row may go away while it is dragged (deleted, or moved to another day at midnight).
    Component.onDestruction: endDrag()

    Timer {
        id: hideTimer
        interval: 700
        onTriggered: delegate.doneToggled(true)
    }

    // The mouse is over the row (its title, notes or times): Ctrl+E edits it (see TodoListPage).
    // Passive, so it also sees the pointer over the notes text and the buttons.
    readonly property bool pointerOver: rowHover.hovered
    HoverHandler {
        id: rowHover
    }

    // Touchpad two-finger swipe left/right (and a mouse's horizontal wheel) opens / closes the
    // actions like dragging the row; vertical scrolling goes on to the list.
    SideWheelArea {
        anchors.fill: parent
        enabled: delegate.swipe.enabled
        onSwipedLeft: delegate.swipe.open(SwipeDelegate.Right)
        onSwipedRight: delegate.swipe.close()
    }

    // Highlight while this row is being dragged.
    background: Rectangle {
        color: delegate.dragged ? "#E8F1FF" : "transparent"
    }

    contentItem: RowLayout {
        spacing: 12

        // Start above end (the end only when it differs), level with the title; the diary list
        // shows the diary entry's day instead, with the time it was written on that day (or 00:00).
        Column {
            objectName: "timeColumn"
            visible: delegate.showTime || delegate.showDay
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: 6
            // The diary list: wide enough for any day, so the rows line up.
            Layout.preferredWidth: delegate.showDay ? dayMetrics.advanceWidth + 2 : 40

            TextMetrics {
                id: dayMetrics
                font.pixelSize: 13
                font.features: { "tnum": 1 }
                text: "0000/00/00"
            }

            Label {
                objectName: "startTimeLabel"
                text: delegate.showDay ? delegate.dayLabel() : delegate.startTime
                font.pixelSize: 13
                font.features: { "tnum": 1 }
                color: delegate.shownDone || delegate.carried ? "#8E8E93" : Material.foreground
            }
            Label {
                objectName: "endTimeLabel"
                visible: delegate.showDay ? text !== "" : delegate.endTime !== delegate.startTime
                text: delegate.showDay ? delegate.diaryTime() : delegate.endTime
                font.pixelSize: 12
                font.features: { "tnum": 1 }
                color: "#8E8E93"
            }
        }

        AbstractButton {
            id: doneButton
            objectName: "doneButton"
            implicitWidth: 32
            implicitHeight: 32
            Layout.alignment: Qt.AlignTop
            // A carried-over day can no longer be completed, nor a diary or address entry, nor a
            // locked todo reopened.
            enabled: !delegate.carried && !delegate.locked && !delegate.plain
            onClicked: delegate.toggleDone()

            background: Item {
                // A carried-over day shows a (gray) trash can: it stays as a record only (it is not
                // in the trash).
                Icon {
                    anchors.centerIn: parent
                    visible: delegate.carried
                    name: "delete"
                    size: 22
                    color: "#8E8E93"
                }
                // A diary gets a notebook and an address a map pin instead of the completion circle:
                // neither can be completed.
                Icon {
                    anchors.centerIn: parent
                    visible: delegate.diary && !delegate.carried
                    name: "book"
                    size: 22
                    color: "#8E8E93"
                }
                Icon {
                    anchors.centerIn: parent
                    visible: delegate.address && !delegate.diary && !delegate.carried
                    name: "place"
                    size: 22
                    color: "#8E8E93"
                }
                Rectangle {
                    visible: !delegate.carried && !delegate.plain
                    anchors.centerIn: parent
                    width: 22
                    height: 22
                    radius: width / 2
                    color: "transparent"
                    border.width: 1.5
                    border.color: delegate.shownDone ? "#007AFF" : "#C7C7CC"

                    Rectangle {
                        anchors.centerIn: parent
                        width: 14
                        height: 14
                        radius: width / 2
                        color: "#007AFF"
                        visible: delegate.shownDone
                    }
                }
            }
        }

        // Long press, then drag up or down: the row moves (a MouseArea, because a DragHandler
        // cannot start once the press has begun). The labels let presses through to it; the
        // buttons and icons handle their own, and a plain tap still expands the row.
        Item {
            Layout.fillWidth: true
            implicitHeight: column.implicitHeight

            MouseArea {
                id: dragArea
                objectName: "dragArea"
                anchors.fill: parent
                property real pressX: 0
                property real pressY: 0
                property bool swiping: false
                // The pointer went further than a tap allows: releasing it is not a click.
                property bool moved: false
                // Once a row is picked up, the list (or the swipe) must not take the drag over.
                preventStealing: delegate.dragging
                // Same long press on every platform (their defaults differ, e.g. 800 ms on Windows).
                pressAndHoldInterval: 500

                onPressed: (mouse) => {
                    pressX = mouse.x
                    pressY = mouse.y
                    swiping = false
                    moved = false
                }
                onPressAndHold: (mouse) => {
                    // Only when held still: not at the end of a swipe or another gesture.
                    if (!moved)
                        delegate.startDrag(mouse)
                }
                onPositionChanged: (mouse) => {
                    if (delegate.dragging) {
                        delegate.dragTo(mouse)
                        return
                    }
                    const dx = mouse.x - pressX
                    const dy = mouse.y - pressY
                    const drift = Application.styleHints.startDragDistance
                    if (Math.abs(dx) > drift || Math.abs(dy) > drift)
                        moved = true
                    // The swipe actions: the press never reaches SwipeDelegate's own swipe (this
                    // MouseArea takes it), so a sideways drag opens or closes them here.
                    if (swiping || !delegate.swipe.enabled)
                        return
                    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.5) {
                        swiping = true
                        if (dx < 0)
                            delegate.swipe.open(SwipeDelegate.Right)
                        else
                            delegate.swipe.close()
                    }
                }
                onReleased: {
                    swiping = false
                    delegate.endDrag()
                }
                onCanceled: {
                    swiping = false
                    delegate.endDrag()
                }
                onClicked: {
                    if (moved)
                        return
                    if (delegate.swipe.position !== 0) {
                        delegate.swipe.close()
                    } else if (!delegate.onButton(doneButton)
                               && delegate.onTitleLine(dragArea, pressX, pressY)) {
                        delegate.toggleExpanded()
                    }
                }
            }

            ColumnLayout {
                id: column
                width: parent.width
                spacing: 2

                RowLayout {
                    id: titleRow
                    objectName: "titleRow"
                    spacing: 8
                    Layout.fillWidth: true
                    Layout.minimumHeight: 32

                    Label {
                        text: delegate.title
                        font.pixelSize: 16
                        color: delegate.shownDone || delegate.carried ? "#8E8E93" : Material.foreground
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }

                    // "Carried over" on a repeating todo's uncompleted past day.
                    Tag {
                        objectName: "carriedTag"
                        visible: delegate.carried
                        text: qsTr("Carried over")
                        color: "#E5E5EA"
                        textColor: "#8E8E93"
                    }
                    // Collapsed: the todo has notes (tap the row to show them).
                    Icon {
                        objectName: "notesIndicator"
                        visible: !delegate.expanded && delegate.notes !== ""
                        name: "notes"
                        size: 18
                        color: "#8E8E93"
                        Layout.alignment: Qt.AlignVCenter
                    }
                    // The address list: directions to the location (the AMap app on the phone, the
                    // AMap web page in a browser on the desktop).
                    AbstractButton {
                        id: navigateButton
                        objectName: "navigateButton"
                        visible: delegate.navigable && delegate.location !== ""
                        implicitWidth: 32
                        implicitHeight: 32
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: delegate.navigateRequested()

                        QQC.ToolTip.visible: navigateButton.visible && navigateHover.hovered
                        QQC.ToolTip.text: delegate.location
                        QQC.ToolTip.delay: 300

                        HoverHandler {
                            id: navigateHover
                        }
                        background: Item {
                            Icon {
                                anchors.centerIn: parent
                                name: "navigation"
                                size: 20
                                color: "#007AFF"
                            }
                        }
                    }
                }

                // Read-only, but the text can be selected and copied (Ctrl+C; right click or long
                // press: Copy / Copy all). It takes its own presses, so clicking it does not hide it,
                // and the row is swiped or dragged by its title line.
                TextEdit {
                    id: notesText
                    objectName: "notesText"
                    visible: delegate.expanded && delegate.notes !== ""
                    readOnly: true
                    selectByMouse: true
                    // Kept while the Copy menu takes the focus; cleared when something else does.
                    persistentSelection: true
                    onActiveFocusChanged: if (!activeFocus && !notesMenu.visible) deselect()
                    // RichText (pre-wrap) keeps tabs and indentation.
                    text: delegate.notesRich
                    textFormat: TextEdit.RichText
                    color: "#8E8E93"
                    selectionColor: "#B3D4FF"
                    selectedTextColor: "#1C1C1E"
                    font.pixelSize: 13
                    wrapMode: TextEdit.Wrap
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
                    Keys.onPressed: function(event) {
                        if (event.matches(StandardKey.Copy)) {
                            delegate.copyNotes(false)
                            event.accepted = true
                        }
                    }
                    onLinkActivated: function(link) {
                        // Inline images link to "ctod-image:<index>" (see notes_rich_text).
                        if (link.startsWith("ctod-image:")) {
                            delegate.imageRequested(delegate.images[parseInt(link.substring(11), 10)])
                        } else if (delegate.notesEditor && !delegate.notesEditor.isNetworkAddress(link)) {
                            delegate.linkCopyRequested(link)
                        } else {
                            Qt.openUrlExternally(link)
                        }
                    }

                    HoverHandler {
                        cursorShape: notesText.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.IBeamCursor
                    }
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: function(eventPoint) { notesMenu.popup(notesText, eventPoint.position) }
                    }
                    TapHandler {
                        acceptedDevices: PointerDevice.TouchScreen
                        longPressThreshold: 0.5
                        onLongPressed: notesMenu.popup(notesText, point.position)
                    }

                    QQC.Menu {
                        id: notesMenu
                        objectName: "notesMenu"

                        QQC.MenuItem {
                            objectName: "notesCopyItem"
                            text: qsTr("Copy")
                            enabled: notesText.selectedText !== ""
                            onTriggered: delegate.copyNotes(false)
                        }
                        QQC.MenuItem {
                            objectName: "notesCopyAllItem"
                            text: qsTr("Copy all")
                            onTriggered: delegate.copyNotes(true)
                        }
                    }
                }

                // Copies go through here as plain text (no image placeholders, see copyNotes).
                TextEdit {
                    id: plainClipboard
                    visible: false
                    textFormat: TextEdit.PlainText
                }

                // Expanded, at the bottom: the status icons (location, repeat, alarm; for information
                // only, each shown only when set), then when the todo was created, completed (or
                // reopened) and modified.
                RowLayout {
                    objectName: "detailsRow"
                    visible: delegate.expanded
                    spacing: 8
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4

                    Row {
                        objectName: "statusIcons"
                        // Only what is set: a location, a repeat rule, an alarm (a diary or address
                        // entry has no repeat rule or alarm). The address list shows the location as
                        // its navigation button instead (see navigable).
                        visible: (delegate.location !== "" && !delegate.navigable)
                                 || (!delegate.plain && (delegate.repeat || delegate.hasAlarm))
                        spacing: 2
                        Layout.alignment: Qt.AlignVCenter

                        StatusIcon {
                            objectName: "locationIcon"
                            visible: delegate.location !== ""
                            iconName: "navigation"
                            iconColor: "#007AFF"
                            toolTip: delegate.location
                        }
                        StatusIcon {
                            objectName: "repeatIcon"
                            visible: !delegate.plain && delegate.repeat
                            iconName: "repeat"
                            iconColor: "#007AFF"
                            toolTip: delegate.repeatText()
                        }
                        StatusIcon {
                            objectName: "alarmIcon"
                            visible: !delegate.plain && delegate.hasAlarm
                            iconName: "alarm"
                            iconColor: "#007AFF"
                            toolTip: delegate.dueLabel()
                        }
                    }

                    // Recorded automatically; read-only. Wraps on narrow screens.
                    Label {
                        objectName: "historyLabel"
                        visible: text !== ""
                        text: delegate.historyLabel()
                        color: "#8E8E93"
                        font.pixelSize: 12
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                }
            }
        }
    }

    // Swiping left reveals Edit and Delete as rounded buttons.
    component SwipeAction: Rectangle {
        id: action
        property alias text: actionLabel.text
        property alias labelName: actionLabel.objectName
        property color baseColor
        property color pressedColor
        signal triggered()

        width: 72
        height: Math.min(parent.height - 12, 64)
        anchors.verticalCenter: parent.verticalCenter
        radius: 12
        color: actionLabel.SwipeDelegate.pressed ? pressedColor : baseColor

        Label {
            id: actionLabel
            anchors.fill: parent
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            color: "white"
            SwipeDelegate.onClicked: action.triggered()
        }
    }

    // The actions show only in the strip the row has uncovered: the row's background is
    // transparent, so while it slides back (e.g. dragged right from the buttons) its icons would
    // otherwise be drawn over them. The item keeps its full width, which sets the swipe distance.
    swipe.right: Item {
        x: delegate.width - width
        width: actions.width + 8
        height: delegate.height

        Item {
            objectName: "swipeActionsClip"
            anchors.right: parent.right
            width: Math.max(0, Math.min(1, -delegate.swipe.position)) * parent.width
            height: parent.height
            clip: true

            Row {
                id: actions
                anchors.right: parent.right
                anchors.rightMargin: 8
                height: parent.height
                spacing: 6

                // A locked todo opens read-only ("View") and can be copied instead; a carried-over
                // day only copied (or deleted).
                SwipeAction {
                    labelName: "editAction"
                    visible: !delegate.carried
                    text: delegate.locked ? qsTr("View") : qsTr("Edit")
                    baseColor: delegate.locked ? "#8E8E93" : "#007AFF"
                    pressedColor: delegate.locked ? "#636366" : "#0062CC"
                    onTriggered: {
                        delegate.swipe.close()
                        delegate.editRequested()
                    }
                }
                SwipeAction {
                    labelName: "copyAction"
                    visible: delegate.locked
                    text: qsTr("Copy")
                    baseColor: "#34C759"
                    pressedColor: "#248A3D"
                    onTriggered: {
                        delegate.swipe.close()
                        delegate.copyRequested()
                    }
                }
                SwipeAction {
                    labelName: "deleteAction"
                    text: qsTr("Delete")
                    baseColor: "#FF3B30"
                    pressedColor: "#D70015"
                    onTriggered: delegate.deleteRequested()
                }
            }
        }
    }
}
