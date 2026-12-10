pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts

// Hour and minute tumblers; turning one emits edited(hour, minute).
RowLayout {
    id: picker

    property int hour: 0
    property int minute: 0

    signal edited(int hour, int minute)

    function pad(n) {
        return (n < 10 ? "0" : "") + n
    }

    onHourChanged: if (hourTumbler.ready && hourTumbler.currentIndex !== hour) hourTumbler.currentIndex = hour
    onMinuteChanged: if (minuteTumbler.ready && minuteTumbler.currentIndex !== minute) minuteTumbler.currentIndex = minute

    spacing: 0

    component TimeTumbler: Tumbler {
        // currentIndex is set once the tumbler is complete; earlier changes are not user edits.
        property bool ready: false
        visibleItemCount: 3
        implicitHeight: 120
        delegate: Label {
            required property int index
            text: picker.pad(index)
            font.pixelSize: 20
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            opacity: 1.0 - Math.abs(Tumbler.displacement) / 2
        }
    }

    Item { Layout.fillWidth: true }
    TimeTumbler {
        id: hourTumbler
        objectName: "hourTumbler"
        model: 24
        Component.onCompleted: {
            currentIndex = picker.hour
            ready = true
        }
        onCurrentIndexChanged: if (ready && currentIndex !== picker.hour) picker.edited(currentIndex, picker.minute)
    }
    Label {
        text: ":"
        font.pixelSize: 20
    }
    TimeTumbler {
        id: minuteTumbler
        objectName: "minuteTumbler"
        model: 60
        Component.onCompleted: {
            currentIndex = picker.minute
            ready = true
        }
        onCurrentIndexChanged: if (ready && currentIndex !== picker.minute) picker.edited(picker.hour, currentIndex)
    }
    Item { Layout.fillWidth: true }
}
