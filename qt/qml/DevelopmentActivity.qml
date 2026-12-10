import QtQuick
import QtQuick.Controls

Rectangle {
    id: panel
    property color foreground: "#e5f1ec"
    property color muted: "#89a39d"
    property color teal: "#79e2ca"

    color: "#172322"
    border.color: "#30433d"
    border.width: 1

    Text {
        id: heading
        x: 20; y: 17
        text: "Activity"
        color: panel.foreground
        font.family: "Segoe UI Semibold"; font.pixelSize: 14
    }
    Text {
        objectName: "developmentActivityEventCount"
        anchors.right: parent.right; anchors.rightMargin: 20
        anchors.verticalCenter: heading.verticalCenter
        text: bridge.developmentEvents.length + " EVENTS"
        color: panel.muted
        font.family: "Consolas"; font.pixelSize: 10
    }
    Rectangle { x: 0; y: 52; width: parent.width; height: 1; color: "#30433d" }

    DevelopmentTimeline {
        id: eventList
        objectName: "developmentActivityList"
        anchors.top: parent.top; anchors.topMargin: 61
        anchors.bottom: parent.bottom
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: 16; anchors.rightMargin: 16
        model: bridge.developmentEvents
        clip: true; spacing: 8
        delegate: Item {
            id: eventRow
            required property var modelData
            property bool expanded: false
            width: ListView.view.width - eventList.scrollbarGutter
            height: summaryText.implicitHeight + (expanded && modelData.detail ? detailText.implicitHeight + 17 : 0) + 31
            Rectangle {
                anchors.fill: parent; radius: 5
                color: "#20312e"; border.color: "#344b44"
            }
            Rectangle {
                x: 0; y: 5; width: 2; height: parent.height - 10
                color: modelData.kind === "error" ? "#ef927e" :
                       modelData.kind === "files_changed" ? "#e6bf78" : panel.teal
            }
            Text {
                x: 12; y: 9
                text: modelData.time + "  " + modelData.kind.toUpperCase().replace("_", " ")
                color: panel.teal
                font.family: "Consolas"; font.pixelSize: 10
            }
            Text {
                id: summaryText
                x: 12; y: 27; width: parent.width - 24
                text: modelData.summary
                color: panel.foreground
                wrapMode: Text.Wrap
                font.family: "Segoe UI"; font.pixelSize: 12
            }
            Text {
                id: detailText
                x: 12; y: summaryText.y + summaryText.implicitHeight + 8
                width: parent.width - 24
                visible: eventRow.expanded && modelData.detail.length > 0
                text: modelData.detail
                color: panel.muted
                wrapMode: Text.WrapAnywhere
                font.family: "Consolas"; font.pixelSize: 10
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: modelData.detail.length > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: eventRow.expanded = !eventRow.expanded
            }
        }
    }
}
