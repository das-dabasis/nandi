import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool primary: false
    implicitHeight: 38
    leftPadding: 14; rightPadding: 14; topPadding: 8; bottomPadding: 8
    hoverEnabled: true
    font.family: "Segoe UI"; font.pixelSize: 12; font.bold: primary
    contentItem: Text {
        text: control.text; font: control.font
        color: !control.enabled ? "#8a9c96" : control.primary ? "white" : "#245347"
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 9
        color: !control.enabled ? "#e8edeb" : control.primary ? (control.down ? "#135c4f" : control.hovered ? "#216f60" : "#197e6c") : control.down ? "#d9eae2" : control.hovered ? "#e8f3ed" : "white"
        border.color: control.activeFocus ? "#197e6c" : control.primary ? "#197e6c" : "#cddfd6"
        border.width: control.activeFocus ? 2 : 1
    }
}
