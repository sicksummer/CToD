pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtLocation
import QtPositioning
import "maps.js" as Maps

// Full-window AMap (高德地图) for choosing a place: search, or drag the map under the pin;
// ✓ emits picked() with the pin's address (coordinates if no address is found).
// The map is GCJ-02; coordinates in and out of the picker ("lat, lon" text, GPS) are WGS-84.
// Search and address lookup need an AMap Web service key; the map tiles do not.
Popup {
    id: picker
    objectName: "mapPicker"

    property var locationService: null
    property var amapService: null
    readonly property bool hasKey: amapService !== null && amapService.enabled
    // Latest AMap requests; older answers are ignored.
    property int searchRequest: 0
    property int reverseRequest: 0
    property var reverseCoordinate: null
    // Current-location button (GPS); offered on iOS only.
    property bool showLocateButton: false

    // Address found for addressCoordinate; shown while the pin stays there.
    property string address: ""
    property var addressCoordinate: null
    // "", "searching", "lookingUp", "noResults", "lookupFailed", "locateFailed" or "noKey"
    property string status: ""
    // Why locating failed: "", "permission", "disabled", "timeout" or "unknown".
    property string locateReason: ""
    property bool confirmPending: false
    property bool locating: false

    readonly property bool addressAtPin: address !== "" && isAtCenter(addressCoordinate)
    readonly property string statusText: {
        if (status === "noKey")
            return qsTr("Set the AMap key in the ••• menu to search and look up addresses")
        if (confirmPending || status === "lookingUp" || lookupTimer.running)
            return qsTr("Looking up address…")
        if (status === "searching")
            return qsTr("Searching…")
        if (status === "noResults")
            return qsTr("No results")
        if (status === "locateFailed") {
            if (locateReason === "disabled")
                return qsTr("Turn on location services in the system settings, then try again")
            if (locateReason === "permission")
                return qsTr("CToD is not allowed to use the location; allow it in the system settings")
            if (locateReason === "timeout")
                return qsTr("No location yet; try again where the sky is visible")
            return qsTr("Could not get the current location")
        }
        if (status === "lookupFailed")
            return qsTr("Address lookup failed")
        if (addressAtPin)
            return address
        return qsTr("Drag the map to place the pin")
    }

    signal picked(string address)

    // The status bar of the phone is drawn over the popup (it fills the whole window), so the top
    // row is moved below it, and the bottom bar above the navigation bar. (Not `topInset` /
    // `bottomInset`: Popup has those, and they are final.)
    readonly property real safeTop: parent ? parent.SafeArea.margins.top : 0
    readonly property real safeBottom: parent ? parent.SafeArea.margins.bottom : 0

    function openWith(text) {
        text = (text || "").trim()
        searchField.text = text
        address = ""
        addressCoordinate = null
        status = ""
        confirmPending = false
        locating = false
        locateReason = ""
        open()
        const c = Maps.parseCoordinate(text)
        if (c) {
            moveTo(toMap(c[0], c[1]))
            lookUpPin()
        } else if (text !== "") {
            search(text)
        }
    }

    // A WGS-84 position (saved coordinates, GPS) on the map.
    function toMap(latitude, longitude) {
        const c = amapService ? amapService.toMap(latitude, longitude) : [latitude, longitude]
        return QtPositioning.coordinate(c[0], c[1])
    }

    function moveTo(coordinate) {
        mapView.map.center = coordinate
        mapView.map.zoomLevel = 16
    }

    // Zoom around the pin (the map center): the buttons and double-click / double-tap.
    function zoomBy(delta) {
        const map = mapView.map
        map.zoomLevel = Math.max(map.minimumZoomLevel,
                                 Math.min(map.maximumZoomLevel, map.zoomLevel + delta))
    }

    function search(text) {
        text = text.trim()
        if (text === "")
            return
        if (!hasKey) {
            status = "noKey"
            return
        }
        status = "searching"
        searchRequest = amapService.search(text)
    }

    function showFound(text, coordinate) {
        address = text
        addressCoordinate = coordinate
        status = ""
        moveTo(coordinate)
    }

    function lookUpPin() {
        lookupTimer.stop()
        const center = QtPositioning.coordinate(mapView.map.center.latitude, mapView.map.center.longitude)
        if (!hasKey) {
            status = "noKey"
            if (confirmPending)
                finish(coordinateText(center))
            return
        }
        status = "lookingUp"
        reverseCoordinate = center
        reverseRequest = amapService.reverseGeocode(center.latitude, center.longitude)
    }

    // text is "" when no address was found for coordinate.
    function reverseDone(coordinate, text) {
        const found = text !== ""
        address = text
        addressCoordinate = found ? coordinate : null
        status = found ? "" : "lookupFailed"
        if (confirmPending)
            finish(found ? text : coordinateText(coordinate))
    }

    function isAtCenter(coordinate) {
        return coordinate !== null && coordinate.distanceTo(mapView.map.center) < 5
    }

    // "lat, lon" (WGS-84) of a map coordinate.
    function coordinateText(c) {
        const w = amapService ? amapService.fromMap(c.latitude, c.longitude) : [c.latitude, c.longitude]
        return w[0].toFixed(5) + ", " + w[1].toFixed(5)
    }

    function confirm() {
        if (addressAtPin) {
            finish(address)
        } else {
            confirmPending = true
            if (status !== "lookingUp")
                lookUpPin()
        }
    }

    function finish(text) {
        confirmPending = false
        close()
        picked(text)
    }

    function openInMaps() {
        const place = searchField.text.trim() !== "" ? searchField.text
                    : addressAtPin ? address : coordinateText(mapView.map.center)
        if (amapService)
            amapService.openInMaps(place)
    }

    parent: Overlay.overlay
    x: 0
    y: 0
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0
    padding: 0
    modal: true
    closePolicy: Popup.CloseOnEscape
    background: Rectangle {
        color: "#F2F2F7"
    }

    onClosed: {
        lookupTimer.stop()
        confirmPending = false
    }

    // AMap road map tiles (no key needed) through Qt's generic tile plugin, which is named "osm".
    Plugin {
        id: mapPlugin
        name: "osm"

        PluginParameter {
            name: "osm.useragent"
            value: "CToD/1.0 (PySide6 to-do app)"
        }
        PluginParameter {
            name: "osm.mapping.providersrepository.disabled"
            value: true
        }
        PluginParameter {
            // Plain HTTP, so Qt fetches tiles over HTTP/1.1: with HTTPS it uses HTTP/2, where Qt 6.10
            // drops the connection (failing all pending tiles, "HEADERS on invalid stream") when the
            // server answers tile requests the map has just cancelled, e.g. after jumping to a place.
            name: "osm.mapping.custom.host"
            value: "http://webrd01.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x=%x&y=%y&z=%z"
        }
        PluginParameter {
            // Not the plugin's default folder, which may still hold OpenStreetMap tiles.
            name: "osm.mapping.cache.directory"
            value: picker.amapService ? picker.amapService.tileCacheDirectory : ""
        }
        PluginParameter {
            name: "osm.mapping.custom.mapcopyright"
            value: "<a href='https://www.amap.com/'>高德地图</a>"
        }
        PluginParameter {
            name: "osm.mapping.custom.datacopyright"
            value: "AutoNavi"
        }
    }

    Connections {
        target: picker.amapService
        ignoreUnknownSignals: true

        function onSearchFinished(requestId, result, label, latitude, longitude) {
            if (requestId !== picker.searchRequest)
                return
            if (result === "ok")
                picker.showFound(label, QtPositioning.coordinate(latitude, longitude))
            else
                picker.status = result === "noResults" ? "noResults" : "lookupFailed"
        }
        function onReverseFinished(requestId, text) {
            if (requestId === picker.reverseRequest)
                picker.reverseDone(picker.reverseCoordinate, text)
        }
    }

    // Looks up the address once the map stops moving.
    Timer {
        id: lookupTimer
        interval: 800
        onTriggered: {
            if (!picker.isAtCenter(picker.addressCoordinate))
                picker.lookUpPin()
        }
    }

    Connections {
        target: mapView.map

        function onCenterChanged() {
            if (!picker.opened || picker.isAtCenter(picker.addressCoordinate))
                return
            if (picker.status !== "searching")
                picker.status = ""
            lookupTimer.restart()
        }
    }

    Connections {
        target: picker.locationService
        ignoreUnknownSignals: true

        function onPositioned(latitude, longitude) {
            if (!picker.locating)
                return
            picker.locating = false
            picker.moveTo(picker.toMap(latitude, longitude))
        }
        function onFailed(reason) {
            if (!picker.locating)
                return
            picker.locating = false
            picker.locateReason = reason
            picker.status = "locateFailed"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: picker.safeTop
        anchors.bottomMargin: picker.safeBottom
        spacing: 0

        Item {
            Layout.fillWidth: true
            implicitHeight: 64

            RoundButton {
                objectName: "mapCancelButton"
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 48
                height: 48
                text: "✕"
                font.pixelSize: 18
                Material.background: "white"
                onClicked: picker.close()
            }
            Label {
                anchors.centerIn: parent
                text: qsTr("Choose location")
                font.pixelSize: 17
                font.bold: true
            }
            RoundButton {
                objectName: "mapConfirmButton"
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 48
                height: 48
                text: "✓"
                font.pixelSize: 20
                highlighted: true
                enabled: !picker.confirmPending
                onClicked: picker.confirm()
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 10
            implicitHeight: 40
            radius: 10
            color: "#E5E5EA"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 6
                spacing: 6

                Icon {
                    name: "search"
                    size: 20
                }
                TextField {
                    id: searchField
                    objectName: "mapSearchField"
                    background: Item {}
                    topPadding: 0
                    bottomPadding: 0
                    leftPadding: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    verticalAlignment: TextInput.AlignVCenter
                    onAccepted: picker.search(text)

                    Label {
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("Search for a place")
                        color: "#8E8E93"
                        visible: searchField.text.length === 0
                    }
                }

                // Searching does not need the keyboard's Enter key, which is easy to miss on a phone.
                Button {
                    id: searchButton
                    objectName: "mapSearchButton"
                    text: qsTr("Search")
                    flat: true
                    leftPadding: 10
                    rightPadding: 10
                    enabled: searchField.text.trim() !== ""
                    Material.foreground: enabled ? "#007AFF" : "#C7C7CC"
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: {
                        searchField.focus = false  // also hides the on-screen keyboard
                        picker.search(searchField.text)
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            MapView {
                id: mapView
                objectName: "mapView"
                anchors.fill: parent
                map.plugin: mapPlugin
                map.maximumZoomLevel: 18
                map.zoomLevel: 3
                map.center: QtPositioning.coordinate(30, 105)
                // The custom (AMap) map type is the last one the plugin offers.
                map.activeMapType: map.supportedMapTypes[map.supportedMapTypes.length - 1]

                // Double-click / double-tap zooms in (pinch does not work on every touch screen).
                TapHandler {
                    onDoubleTapped: picker.zoomBy(1)
                }
            }

            // Zoom controls: two fingers on the map do not zoom on all devices (MapView's drag
            // handler wins over its pinch handler), so the map has explicit buttons.
            Column {
                objectName: "zoomControls"
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: 16
                spacing: 10

                RoundButton {
                    objectName: "zoomInButton"
                    width: 44
                    height: 44
                    text: "+"
                    font.pixelSize: 22
                    Material.background: "white"
                    Material.foreground: "#007AFF"
                    enabled: mapView.map.zoomLevel < mapView.map.maximumZoomLevel
                    opacity: enabled ? 1 : 0.4
                    onClicked: picker.zoomBy(1)
                }
                RoundButton {
                    objectName: "zoomOutButton"
                    width: 44
                    height: 44
                    text: "−"
                    font.pixelSize: 24
                    Material.background: "white"
                    Material.foreground: "#007AFF"
                    enabled: mapView.map.zoomLevel > mapView.map.minimumZoomLevel
                    opacity: enabled ? 1 : 0.4
                    onClicked: picker.zoomBy(-1)
                }
            }

            // The pin's tip marks the map center.
            Icon {
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height / 2 - height
                name: "place"
                size: 40
                color: "#FF3B30"
            }

            RoundButton {
                id: locateButton
                objectName: "locateButton"
                visible: picker.showLocateButton && picker.locationService !== null
                enabled: !picker.locating
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 16
                width: 52
                height: 52
                Material.background: "white"
                onClicked: {
                    picker.locating = true
                    picker.status = ""
                    picker.locationService.findPosition()
                }

                contentItem: Item {
                    BusyIndicator {
                        anchors.centerIn: parent
                        width: 28
                        height: 28
                        running: picker.locating
                        visible: running
                    }
                    Icon {
                        anchors.centerIn: parent
                        visible: !picker.locating
                        name: "myLocation"
                        size: 24
                        color: "#007AFF"
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: bottomRow.implicitHeight + 24
            color: "white"

            RowLayout {
                id: bottomRow
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8

                Icon {
                    name: "place"
                    size: 22
                    color: "#FF3B30"
                    Layout.alignment: Qt.AlignVCenter
                }
                Label {
                    objectName: "mapAddressLabel"
                    text: picker.statusText
                    color: picker.addressAtPin ? Material.foreground : "#8E8E93"
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Button {
                    objectName: "openMapsButton"
                    flat: true
                    text: qsTr("Open in Maps")
                    Material.foreground: "#007AFF"
                    onClicked: picker.openInMaps()
                }
            }
        }
    }
}
