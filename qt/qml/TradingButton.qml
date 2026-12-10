import QtQuick
import QtQuick.Controls
Button {
    id: control
    contentItem: Text { text: control.text; color: control.enabled ? "#e5f1ec" : "#697f78"; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
    background: Rectangle { implicitHeight: 38; implicitWidth: 145; radius: 7; color: control.down ? "#2a6659" : control.hovered ? "#2d5146" : "#213c35"; border.color: "#496e5f" }
}
