import QtQuick

// Touchpad two-finger swipe left/right (and a mouse's horizontal wheel): emits swipedLeft (the
// content moves left, as when dragging to the left) or swipedRight once per swipe. Windows reports
// no start/end of the gesture, so a short pause ends it. Mostly vertical scrolling is passed on to
// the items below (e.g. a list); clicks, drags and hovering are not handled here.
MouseArea {
    id: area

    property real threshold: 40
    property real travel: 0
    property bool used: false

    signal swipedLeft()
    signal swipedRight()

    acceptedButtons: Qt.NoButton
    onWheel: function(wheel) {
        const dx = wheel.pixelDelta.x !== 0 ? wheel.pixelDelta.x : wheel.angleDelta.x / 2
        const dy = wheel.pixelDelta.y !== 0 ? wheel.pixelDelta.y : wheel.angleDelta.y / 2
        if (Math.abs(dx) <= Math.abs(dy)) {
            wheel.accepted = false
            return
        }
        swipeEnd.restart()
        if (used)
            return
        travel += dx
        if (travel <= -threshold) {
            used = true
            area.swipedLeft()
        } else if (travel >= threshold) {
            used = true
            area.swipedRight()
        }
    }

    Timer {
        id: swipeEnd
        interval: 250
        onTriggered: {
            area.travel = 0
            area.used = false
        }
    }
}
