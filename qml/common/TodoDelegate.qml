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
    required property int priority      // 0 low, 1 normal, 2 urgent
    required property bool carried      // a repeating todo's uncompleted day that moved on
    // A diary entry: like a todo, but it cannot be completed.
    required property bool diary
    // An address entry: a place; like a diary it cannot be completed.
    required property bool address
    // A diary or address entry: a record rather than a task, so it has no completion circle,
    // alarm, repeat rule or priority.
    readonly property bool plain: diary || address
    // Days an uncompleted todo has been put off (see delay_days in model.py).
    required property int delayDays
    required property string location
    required property string notesHtml  // one-line preview as StyledText with clickable links
    required property string notesRich  // full notes as RichText, whitespace kept as typed
    required property var images        // image file URLs
    // "YYYY-MM-DD HH:MM" (or only the day for older data) a completed todo was completed, else "".
    required property string doneAt
    // "YYYY-MM-DD HH:MM" an uncompleted todo was reopened after being completed, else "".
    required property string reopenedAt
    required property string createdAt  // "YYYY-MM-DD HH:MM"
    // "HH:MM" it starts / ends on its day (its creation time when none was chosen).
    required property string startTime
    required property string endTime
    required property int index          // row in the view
    // The date view shows the time in a column on the left, like a calendar's day.
    property bool showTime: false

    // When completed items are hidden, keep the filled circle visible briefly before hiding the row.
    property bool hideWhenDone: true
    property bool pendingDone: false
    readonly property bool shownDone: done || pendingDone
    // Collapsed rows show one line of notes; clicking the row shows all notes and images, and when the
    // todo was completed, reopened or created.
    property bool expanded: false
    // Updated by the list page so "Today"/overdue labels stay current.
    property date now: new Date()

    // The alarm is on when the todo has a time: green, or light gray once it has passed (or is off).
    // Completing the todo ends its alarm: crossed out, even before its time.
    readonly property bool hasAlarm: dueDate !== "" && dueTime !== ""
    readonly property bool alarmEnded: hasAlarm && done
    readonly property color alarmColor: hasAlarm && !done && !carried && dueDateTime() >= now ? "#34C759" : "#C7C7CC"
    // Whether the todo's day is before, on or after today: "past", "today", "future" ("" without a date).
    readonly property string timeTag: dueDate === "" ? ""
                                      : dueDate < Qt.formatDate(now, "yyyy-MM-dd") ? "past"
                                      : dueDate === Qt.formatDate(now, "yyyy-MM-dd") ? "today" : "future"
    // Completed on an earlier day: can no longer be reopened or changed, only viewed, copied or
    // deleted (except in test mode, see TodoListModel.testMode).
    property bool testMode: false
    readonly property bool locked: done && timeTag === "past" && !testMode

    readonly property color priorityColor: priority === 2 ? "#FF3B30" : priority === 1 ? "#007AFF" : "#8E8E93"
    readonly property string priorityName: priority === 2 ? qsTr("Urgent") : priority === 1 ? qsTr("Normal")
                                                                                          : qsTr("Not urgent")
    // Orange getting darker the longer it is put off.
    readonly property color delayColor: Qt.hsla(0.07, 0.85, Math.max(0.25, 0.78 - 0.06 * delayDays), 1)
    // Minute / hour repeats count missed occurrences instead of days.
    readonly property bool shortRepeat: repeat && (repeatUnit === "minute" || repeatUnit === "hour")
    readonly property color repeatColor: !repeat ? "#C7C7CC" : repeatColors[repeatUnit] || "#007AFF"
    readonly property var repeatColors: ({ minute: "#AF52DE", hour: "#FF9500", day: "#007AFF", year: "#34C759" })

    function repeatText() {
        if (!repeat)
            return qsTr("Repeat")
        const every = repeatUnit === "year" ? qsTr("Every year")
                    : repeatUnit === "hour" ? qsTr("Every %1 hours").arg(repeatEvery)
                    : repeatUnit === "minute" ? qsTr("Every %1 minutes").arg(repeatEvery)
                    : repeatEvery === 1 ? qsTr("Every day") : qsTr("Every %1 days").arg(repeatEvery)
        return qsTr("Repeat") + ": " + every
    }

    function dueDateTime() {
        return new Date(dueDate + "T" + dueTime + ":00")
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

    function historyLabel() {
        if (done && doneAt !== "")
            return qsTr("Completed: %1").arg(stampLabel(doneAt))
        if (!done && reopenedAt !== "")
            return qsTr("Reopened: %1").arg(stampLabel(reopenedAt))
        return createdAt !== "" ? qsTr("Created: %1").arg(stampLabel(createdAt)) : ""
    }

    signal editRequested()
    // Copy a locked todo to today or a later day.
    signal copyRequested()
    signal doneToggled(bool done)
    signal deleteRequested()
    signal imageRequested(string url)
    // on: turn the alarm on (pick a time) or off
    signal alarmToggled(bool on)
    signal navigateRequested()
    // Edit the repeat (type and interval) next to the row's repeat icon.
    signal repeatRequested(Item button)
    signal priorityRequested(Item button)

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

    // Small tappable icon shown next to the title.
    component IconButton: AbstractButton {
        id: iconButton
        property string iconName
        property color iconColor
        property string toolTip

        implicitWidth: 30
        implicitHeight: 30
        QQC.ToolTip.visible: hovered && toolTip !== ""
        QQC.ToolTip.text: toolTip

        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                name: iconButton.iconName
                color: iconButton.iconColor
                size: 20
                opacity: iconButton.down ? 0.5 : 1
            }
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
        else if (!onButton(doneButton) && !onButton(iconButtons))
            expanded = !expanded
    }

    // Disabled buttons (a completed todo's alarm, a carried-over day's circle) let clicks through to
    // the row; those must not expand it.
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

        // Start above end (the end only when it differs), level with the title.
        Column {
            objectName: "timeColumn"
            visible: delegate.showTime
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: 6
            Layout.preferredWidth: 40

            Label {
                objectName: "startTimeLabel"
                text: delegate.startTime
                font.pixelSize: 13
                font.features: { "tnum": 1 }
                color: delegate.shownDone || delegate.carried ? "#8E8E93" : Material.foreground
            }
            Label {
                objectName: "endTimeLabel"
                visible: delegate.endTime !== delegate.startTime
                text: delegate.endTime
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
                Icon {
                    anchors.centerIn: parent
                    visible: delegate.carried
                    name: "redo"
                    size: 20
                    color: "#FF9500"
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
                    } else if (!delegate.onButton(doneButton) && !delegate.onButton(iconButtons)) {
                        delegate.expanded = !delegate.expanded
                    }
                }
            }

            ColumnLayout {
                id: column
                width: parent.width
                spacing: 2

                RowLayout {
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

                    Tag {
                        objectName: "delayTag"
                        // A diary or address entry never completes, so it is not "delayed" either.
                        visible: delegate.delayDays > 0 && !delegate.plain
                        text: delegate.shortRepeat ? qsTr("Delayed %1 times").arg(delegate.delayDays)
                                                   : qsTr("Delayed %1 d").arg(delegate.delayDays)
                        color: delegate.delayColor
                        textColor: delegate.delayColor.hslLightness < 0.6 ? "white" : "#7A3300"
                    }

                    // "Carried over" on a repeating todo's uncompleted past day.
                    Tag {
                        objectName: "carriedTag"
                        visible: delegate.carried
                        text: qsTr("Carried over")
                        color: "#E5E5EA"
                        textColor: "#8E8E93"
                    }
                    // Only with a location; before the time tag, so the icons on the right stay lined
                    // up across rows.
                    IconButton {
                        objectName: "navigateButton"
                        visible: delegate.location !== ""
                        iconName: "navigation"
                        iconColor: "#007AFF"
                        toolTip: delegate.location
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: delegate.navigateRequested()
                    }
                    Tag {
                        objectName: "timeTag"
                        // Only the diary's or address entry's own day matters; it has no Today / Earlier
                        // / Upcoming tag.
                        visible: delegate.timeTag !== "" && !delegate.plain
                        text: delegate.timeTag === "past" ? qsTr("Earlier")
                            : delegate.timeTag === "today" ? qsTr("Today") : qsTr("Upcoming")
                        color: delegate.timeTag === "past" ? "#E5E5EA"
                             : delegate.timeTag === "today" ? "#E3F9E9" : "#E5F1FF"
                        textColor: delegate.timeTag === "past" ? "#636366"
                                 : delegate.timeTag === "today" ? "#248A3D" : "#007AFF"
                    }
                    Row {
                        id: iconButtons
                        spacing: 2
                        Layout.alignment: Qt.AlignVCenter

                        IconButton {
                            id: priorityButton
                            objectName: "priorityButton"
                            // A diary or address entry has no priority, repeat rule or alarm, so it gets
                            // none of these icons.
                            visible: !delegate.plain
                            iconName: "flag"
                            iconColor: delegate.priorityColor
                            enabled: !delegate.locked
                            toolTip: delegate.priorityName
                            onClicked: delegate.priorityRequested(priorityButton)
                        }

                        // Colored by repeat type (minutes purple, hours orange, days blue, yearly
                        // green), light gray when not repeating; opens the repeat editor.
                        IconButton {
                            id: repeatButton
                            objectName: "repeatButton"
                            visible: !delegate.plain
                            iconName: "repeat"
                            iconColor: delegate.repeatColor
                            enabled: !delegate.locked
                            toolTip: delegate.repeatText()
                            onClicked: delegate.repeatRequested(repeatButton)
                        }
                        IconButton {
                            objectName: "alarmButton"
                            visible: !delegate.plain
                            iconName: delegate.alarmEnded ? "alarmOff" : "alarm"
                            iconColor: delegate.alarmColor
                            // No alarm on completed todos or carried-over days.
                            enabled: !delegate.done && !delegate.carried
                            toolTip: delegate.hasAlarm ? delegate.dueLabel() : qsTr("Alarm")
                            onClicked: delegate.alarmToggled(!delegate.hasAlarm)
                        }
                    }
                }

                Label {
                    id: notesLabel
                    objectName: "notesLabel"
                    visible: delegate.notes !== ""
                    // StyledText elides the one-line preview; RichText (pre-wrap) keeps tabs and indentation.
                    text: delegate.expanded ? delegate.notesRich : delegate.notesHtml
                    textFormat: delegate.expanded ? Text.RichText : Text.StyledText
                    linkColor: "#007AFF"
                    color: "#8E8E93"
                    font.pixelSize: 13
                    wrapMode: delegate.expanded ? Text.Wrap : Text.NoWrap
                    maximumLineCount: delegate.expanded ? 10000 : 1
                    elide: delegate.expanded ? Text.ElideNone : Text.ElideRight
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
                    onLinkActivated: function(link) {
                        // Inline images link to "ctod-image:<index>" (see notes_rich_text).
                        if (link.startsWith("ctod-image:"))
                            delegate.imageRequested(delegate.images[parseInt(link.substring(11), 10)])
                        else
                            Qt.openUrlExternally(link)
                    }

                    HoverHandler {
                        cursorShape: notesLabel.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor
                    }
                }

                // Completed / reopened / created time, recorded automatically; read-only.
                Label {
                    objectName: "historyLabel"
                    visible: delegate.expanded && text !== ""
                    text: delegate.historyLabel()
                    color: "#8E8E93"
                    font.pixelSize: 12
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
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

                // A locked todo opens read-only ("View") and can be copied instead.
                SwipeAction {
                    labelName: "editAction"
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
