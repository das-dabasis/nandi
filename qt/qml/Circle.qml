import QtQuick
import QtQuick.Controls
import QtQuick.Window

Window {
    id: circle
    objectName: "genieCircleWindow"
    width: 208
    height: 208
    visible: false
    color: "transparent"
    title: "Nandi"
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
    opacity: hover.hovered || bridge.state !== "IDLE" ? 1.0 : 0.82
    Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.InOutQuad } }

    signal expandRequested()
    signal minimizeRequested()
    signal quitRequested()

    function expand() {
        const browserActive = bridge.browserCircleActive
        expandRequested()
        if (browserActive) bridge.restoreBrowserWindow()
    }

    onVisibleChanged: {
        if (!visible && !bridge.developmentBusy)
            bridge.clearMinimizedDevelopmentStatus()
        else if (visible && !bridge.developmentBusy && bridge.minimizedDevelopmentStatus.label.length)
            settleTimer.restart()
    }

    property double lastSignalAtMs: 0
    property int signalScore: 0
    property string signalThreshold: ""

    Connections {
        target: bridge.trading
        function onChanged() {
            const snapshot = bridge.trading.state
            const runtime = snapshot.runtime || ({})
            const stamp = Number(runtime.live_signal_at_ms || 0)
            if (stamp <= circle.lastSignalAtMs || !runtime.running)
                return
            circle.lastSignalAtMs = stamp
            if (!circle.visible || Date.now() - stamp > 30000 || runtime.live_signal === undefined)
                return
            circle.signalScore = Number(runtime.live_signal)
            const decision = runtime.latest_decision || ({})
            const threshold = Number(decision.score) === circle.signalScore && decision.threshold !== undefined
                ? decision.threshold : (snapshot.preferences || {}).signal_threshold
            circle.signalThreshold = threshold === undefined || threshold === null ? "" : String(threshold)
            signalPulse.visible = true
            signalPulseTimer.restart()
        }
    }

    Timer {
        id: signalPulseTimer
        interval: 1200
        onTriggered: signalPulse.visible = false
    }

    Shortcut {
        sequence: "Ctrl+Shift+D"
        context: Qt.WindowShortcut
        onActivated: bridge.readLatestReplyAloud(false)
    }

    HoverHandler { id: hover }

    Orb {
        id: orb
        width: 196
        height: 196
        anchors.centerIn: parent
        compact: true
        canStart: true
        phase: bridge.state
        inputLevel: bridge.level
        developmentActive: bridge.developmentBusy
        onActivated: {
            if (bridge.browserCircleActive) bridge.toggleBrowserRecording()
            else circle.expand()
        }
    }

    Rectangle {
        visible: bridge.browserCircleActive
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 29
        width: browsingLabel.implicitWidth + 18
        height: 24
        radius: 12
        color: "#15332b"
        border.color: "#4b9b8b"
        Text {
            id: browsingLabel
            anchors.centerIn: parent
            text: "Private Browsing"
            color: "#e5f1ec"
            font.pixelSize: 12
            font.weight: Font.DemiBold
        }
    }

    Timer {
        id: settleTimer
        interval: 2400
        onTriggered: if (!bridge.developmentBusy) bridge.clearMinimizedDevelopmentStatus()
    }

    Connections {
        target: bridge
        function onMinimizedDevelopmentStatusChanged() {
            const status = bridge.minimizedDevelopmentStatus
            settleTimer.stop()
            if (!status.label) {
                recentLines.clear()
                consoleStatus.previousLabel = ""
                consoleStatus.previousDetail = ""
                return
            }
            if (status.label === "DEVELOPING" && status.detail === "Starting Development run")
                recentLines.clear()
            else if (consoleStatus.previousLabel &&
                     (consoleStatus.previousLabel !== status.label || consoleStatus.previousDetail !== status.detail)) {
                recentLines.append({summary: consoleStatus.previousLabel + "  " + consoleStatus.previousDetail})
                if (recentLines.count > 2)
                    recentLines.remove(0)
            }
            consoleStatus.previousLabel = status.label
            consoleStatus.previousDetail = status.detail
            consoleStatus.currentAlpha = 0
            appear.restart()
            if (circle.visible && !bridge.developmentBusy)
                settleTimer.restart()
        }
        function onDevelopmentChanged() {
            if (!bridge.developmentBusy && circle.visible && bridge.minimizedDevelopmentStatus.label.length)
                settleTimer.restart()
        }
    }

    ListModel { id: recentLines }

    Rectangle {
        id: consoleStatus
        objectName: "minimizedDevelopmentConsoleStatus"
        property string previousLabel: ""
        property string previousDetail: ""
        property real currentAlpha: 1
        property real breath: 1
        visible: circle.visible && (bridge.minimizedDevelopmentStatus.label.length > 0 || opacity > 0)
        opacity: bridge.minimizedDevelopmentStatus.label.length ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 420; easing.type: Easing.InOutQuad } }
        width: 176
        height: 176
        radius: width / 2
        anchors.centerIn: parent
        clip: true
        color: "transparent"

        SequentialAnimation {
            id: appear
            NumberAnimation { target: consoleStatus; property: "currentAlpha"; from: 0; to: 1; duration: 420; easing.type: Easing.OutCubic }
        }
        SequentialAnimation on breath {
            running: bridge.developmentBusy
            loops: Animation.Infinite
            NumberAnimation { from: 0.82; to: 1; duration: 2600; easing.type: Easing.InOutSine }
            NumberAnimation { from: 1; to: 0.82; duration: 2600; easing.type: Easing.InOutSine }
        }

        Rectangle {
            width: 152; height: 88
            radius: height / 2
            anchors.centerIn: parent
            color: "#13243a36"
        }

        ListView {
            id: oldLog
            objectName: "minimizedDevelopmentRecentLines"
            x: 17; y: 48
            width: 142; height: 43
            model: recentLines
            clip: true
            interactive: false
            spacing: 3
            displaced: Transition { NumberAnimation { property: "y"; duration: 400; easing.type: Easing.InOutQuad } }
            delegate: Text {
                required property int index
                required property string summary
                width: oldLog.width; height: 20
                text: summary
                color: "#c5ded5"
                opacity: index === recentLines.count - 1 ? 0.28 : 0.20
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                font.family: "Segoe UI"; font.pixelSize: 10
                elide: Text.ElideRight
                Behavior on opacity { NumberAnimation { duration: 400 } }
            }
        }

        Text {
            id: statusLabel
            objectName: "minimizedDevelopmentConsoleLabel"
            x: 17; y: 95; width: 142; height: 18
            text: bridge.minimizedDevelopmentStatus.label
            color: bridge.minimizedDevelopmentStatus.tone === "error" ? "#eac8b8" : "#d0ebdf"
            opacity: 0.48 * consoleStatus.currentAlpha * consoleStatus.breath
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            font.family: "Segoe UI Semibold"
            font.pixelSize: 10
            elide: Text.ElideRight
        }
        Text {
            objectName: "minimizedDevelopmentConsoleDetail"
            x: 17; y: 113; width: 142; height: 33
            text: bridge.minimizedDevelopmentStatus.detail
            color: "#c5ded5"
            opacity: 0.39 * consoleStatus.currentAlpha * consoleStatus.breath
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignTop
            font.family: "Segoe UI"
            font.pixelSize: 11
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }

    Item {
        id: signalPulse
        objectName: "genieCircleSignalPulse"
        anchors.centerIn: parent
        width: 132
        height: 132
        visible: false
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: "#e919302c"
            border.color: "#a8efe0"
            border.width: 1
        }
        Column {
            anchors.centerIn: parent
            spacing: 2
            Text {
                width: 124
                text: "SIGNAL"
                color: "#c5ded5"
                font.family: "Segoe UI Semibold"
                font.pixelSize: 10
                horizontalAlignment: Text.AlignHCenter
            }
            Text {
                objectName: "genieCircleSignalValue"
                width: 124
                text: (circle.signalScore > 0 ? "+" : "") + circle.signalScore
                color: circle.signalScore < 0 ? "#ffd08b" : "#e5f1ec"
                font.family: "Segoe UI Semibold"
                font.pixelSize: 30
                horizontalAlignment: Text.AlignHCenter
            }
            Text {
                objectName: "genieCircleSignalThreshold"
                width: 124
                text: circle.signalThreshold ? "THRESHOLD " + circle.signalThreshold : ""
                color: "#c5ded5"
                font.family: "Segoe UI"
                font.pixelSize: 10
                horizontalAlignment: Text.AlignHCenter
            }
        }
    }

    DragHandler {
        target: null
        onActiveChanged: { if (active) circle.startSystemMove() }
    }

    Rectangle {
        id: minimizeButton
        objectName: "minimizeCircleButton"
        width: 34
        height: 34
        radius: 17
        anchors.left: parent.left
        anchors.leftMargin: 12
        anchors.top: parent.top
        anchors.topMargin: 12
        color: minimizeMouse.containsMouse ? "#347c68" : "#1a3935"
        border.color: "#9cebd7"
        border.width: 1
        opacity: hover.hovered ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Text {
            anchors.centerIn: parent
            text: "\u2212"
            color: "#e5f1ec"
            font.family: "Segoe UI Symbol"
            font.pixelSize: 19
        }
        MouseArea {
            id: minimizeMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: circle.minimizeRequested()
        }
        ToolTip.visible: minimizeMouse.containsMouse
        ToolTip.text: "Minimize to taskbar"
        ToolTip.delay: 500
    }

    Rectangle {
        id: expandButton
        objectName: "expandCircleButton"
        width: 34
        height: 34
        radius: 17
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.top: parent.top
        anchors.topMargin: 12
        color: expandMouse.containsMouse ? "#347c68" : "#1a3935"
        border.color: "#9cebd7"
        border.width: 1
        opacity: hover.hovered ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Text {
            anchors.centerIn: parent
            text: "\u2922"
            color: "#e5f1ec"
            font.family: "Segoe UI Symbol"
            font.pixelSize: 19
        }
        MouseArea {
            id: expandMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: circle.expand()
        }
        ToolTip.visible: expandMouse.containsMouse
        ToolTip.text: "Expand Nandi"
        ToolTip.delay: 500
    }

    Menu {
        id: companionMenu
        MenuItem { text: "Start / stop browser mic"; visible: bridge.browserCircleActive; onTriggered: bridge.toggleBrowserRecording() }
        MenuItem { text: "Open browser chat"; visible: bridge.browserCircleActive; onTriggered: circle.expand() }
        MenuItem { text: "Stop browser voice"; visible: bridge.browserCircleActive; onTriggered: bridge.stopBrowserReply() }
        MenuItem { text: "Expand Nandi"; visible: !bridge.browserCircleActive; onTriggered: circle.expand() }
        MenuItem { text: "Minimize to taskbar"; onTriggered: circle.minimizeRequested() }
        MenuItem { text: "End voice"; enabled: bridge.voiceActive; onTriggered: bridge.toggleVoice() }
        MenuSeparator {}
        MenuItem { text: "Quit Nandi"; onTriggered: circle.quitRequested() }
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: companionMenu.popup()
    }
}
