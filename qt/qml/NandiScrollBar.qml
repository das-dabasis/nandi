import QtQuick
import QtQuick.Controls

ScrollBar {
    id: bar
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    policy: ScrollBar.AsNeeded

    Keys.onUpPressed: if (orientation === Qt.Vertical) decrease()
    Keys.onDownPressed: if (orientation === Qt.Vertical) increase()

    contentItem: Rectangle {
        implicitWidth: bar.orientation === Qt.Vertical ? 9 : 34
        implicitHeight: bar.orientation === Qt.Vertical ? 34 : 9
        radius: 5
        color: bar.pressed || bar.activeFocus ? "#a2eed8" : bar.hovered || bar.active ? "#79e2ca" : "#52776b"
    }
    background: Rectangle {
        radius: 6
        color: bar.hovered || bar.activeFocus ? "#203b34" : "transparent"
        border.color: bar.activeFocus ? "#79e2ca" : "transparent"
    }
}
