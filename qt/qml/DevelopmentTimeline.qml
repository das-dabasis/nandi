import QtQuick
import QtQuick.Controls

ListView {
    id: timeline
    property bool followLatest: true
    property bool autoFollow: true
    readonly property int scrollbarGutter: 16

    boundsBehavior: Flickable.StopAtBounds
    interactive: true
    activeFocusOnTab: true
    keyNavigationEnabled: false

    function scrollBy(delta) {
        const top = originY
        const bottom = top + Math.max(0, contentHeight - height)
        contentY = Math.max(top, Math.min(bottom, contentY + delta))
        followLatest = contentY >= bottom - 2
    }

    Keys.onUpPressed: scrollBy(-40)
    Keys.onDownPressed: scrollBy(40)
    TapHandler { onTapped: timeline.forceActiveFocus() }

    ScrollBar.vertical: NandiScrollBar {
        id: scrollbar
        policy: ScrollBar.AlwaysOn
        width: timeline.scrollbarGutter
    }

    onContentYChanged: {
        if (dragging || flicking || scrollbar.pressed)
            followLatest = atYEnd
    }
    onMovementEnded: followLatest = atYEnd
    onCountChanged: {
        if (count === 0) followLatest = true
        if (autoFollow && followLatest)
            Qt.callLater(function() {
                if (timeline.followLatest && !timeline.moving && !scrollbar.pressed)
                    timeline.positionViewAtEnd()
            })
    }

    WheelHandler {
        target: null
        onWheel: function(event) {
            let delta = event.pixelDelta.y || event.angleDelta.y / 3
            timeline.scrollBy(-delta)
            event.accepted = true
        }
    }
}
