import QtQuick
import QtQuick.Controls

ListView {
    id: timeline
    property bool followLatest: true
    readonly property int scrollbarGutter: 16

    boundsBehavior: Flickable.StopAtBounds
    interactive: true

    ScrollBar.vertical: ScrollBar {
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
        if (followLatest)
            Qt.callLater(function() {
                if (timeline.followLatest && !timeline.moving && !scrollbar.pressed)
                    timeline.positionViewAtEnd()
            })
    }

    WheelHandler {
        target: null
        onWheel: function(event) {
            let delta = event.pixelDelta.y || event.angleDelta.y / 3
            let top = timeline.originY
            let bottom = top + Math.max(0, timeline.contentHeight - timeline.height)
            timeline.contentY = Math.max(top, Math.min(bottom, timeline.contentY - delta))
            timeline.followLatest = timeline.contentY >= bottom - 2
            event.accepted = true
        }
    }
}
