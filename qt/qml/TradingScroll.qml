import QtQuick
import QtQuick.Controls

// Every native form keeps a visible scrolling affordance. Its body supplies an
// explicit content height, independent of popup/dialog children and StackLayout.
ScrollView {
    id: scroll
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: NandiScrollBar {
        objectName: "tradingVerticalScrollBar"
        policy: ScrollBar.AlwaysOn
        interactive: true
        width: 12
        x: scroll.width-width
        y: scroll.topPadding
        height: scroll.availableHeight

    }
}
