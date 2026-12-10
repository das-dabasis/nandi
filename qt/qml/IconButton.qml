import QtQuick
import QtQuick.Controls

Rectangle {
    id: button
    property string glyph: ""
    property string hint: ""
    property bool active: false
    signal clicked()

    width: 38
    height: 38
    radius: 19
    color: active ? "#254842" : (mouse.containsMouse ? "#203033" : "transparent")
    border.width: active ? 1 : 0
    border.color: "#4b9b8b"
    Behavior on color { ColorAnimation { duration: 160 } }

    Text {
        anchors.centerIn: parent
        text: button.glyph
        color: button.active ? "#a7f4df" : "#a5b8b3"
        font.family: "Segoe UI Symbol"
        font.pixelSize: 19
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
    ToolTip.visible: mouse.containsMouse && hint.length > 0
    ToolTip.text: hint
    ToolTip.delay: 550
}
