import QtQuick
import QtQuick.Controls

// Every native form keeps a visible scrolling affordance. Its body supplies an
// explicit content height, independent of popup/dialog children and StackLayout.
ScrollView {
    id: scroll
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: ScrollBar {
        objectName: "tradingVerticalScrollBar"
        policy: ScrollBar.AlwaysOn
        interactive: true
        width: 12
        x: scroll.width-width
        y: scroll.topPadding
        height: scroll.availableHeight
        contentItem: Rectangle {
            implicitWidth: 8; implicitHeight: 36; radius: 4
            color: parent.pressed ? "#9ff3dc" : parent.hovered ? "#79e2ca" : "#52776b"
        }
        background: Rectangle { color: "#132322"; radius: 5 }
    }
}
