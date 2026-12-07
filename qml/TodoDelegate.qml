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
    property real dragY: 0

    readonly property var listView: ListView.view
    readonly property bool dragged: delegate.dragging && delegate.todoId === delegate.dragId

    // A DragHandler cannot start after the press has begun, so the row tracks the pointer with a
    // MouseArea below its content (labels do not take presses; the buttons and the icons do).
    function startDrag() {
        const view = delegate.listView
        if (!delegate.reorderable || !view || !view.model || view.draggingId >= 0)
            return
        dragId = delegate.todoId
        dragging = true
        view.draggingId = dragId
        view.interactive = false  // the list must not scroll while the row is dragged
    }

    function dragTo(mouse) {
        if (!dragging)
            return
        const view = delegate.listView
        const point = delegate.mapToItem(view.contentItem, mouse.x, mouse.y)
        dragY = point.y
        if (point.y < 48)
            view.contentY = Math.max(0, view.contentY - 20)
        else if (point.y > view.height - 48)
            view.contentY = Math.min(Math.max(0, view.contentHeight - view.height), view.contentY + 20)
        const row = view.indexAt(view.width / 2, point.y)
        if (row >= 0)
            view.model.moveTodoToRow(dragId, row)
    }

    function endDrag() {
        if (!dragging)
            return
        dragging = false
        dragId = -1
        const view = delegate.listView
        if (view) {
            view.draggingId = -1
            view.interactive = true
        }
    }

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

                onPressed: (mouse) => {
                    pressX = mouse.x
                    pressY = mouse.y
                    swiping = false
                }
                onPressAndHold: delegate.startDrag()
                onPositionChanged: (mouse) => {
                    if (delegate.dragging) {
                        delegate.dragTo(mouse)
                        return
                    }
                    // The swipe actions: the press never reaches SwipeDelegate's own swipe (this
                    // MouseArea takes it), so a sideways drag opens or closes them here.
                    if (swiping || !delegate.swipe.enabled)
                        return
                    const dx = mouse.x - pressX
                    const dy = mouse.y - pressY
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

    swipe.right: Item {
        x: delegate.width - width
        width: actions.width + 8
        height: delegate.height

        Row {
            id: actions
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
