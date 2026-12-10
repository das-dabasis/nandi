import QtQuick
import QtQuick.Effects

Item {
    id: orb
    objectName: "genieOrb"
    property string phase: "IDLE"
    property real inputLevel: 0
    property real waveLevel: 0
    property real phaseOffset: 0
    property bool compact: false
    property bool canStart: true
    property bool developmentActive: false
    signal activated()

    implicitWidth: compact ? 250 : 360
    implicitHeight: implicitWidth

    readonly property color accent: phase === "ERROR" ? "#ed806f"
                                    : phase === "SPEAKING" ? "#ffd08b"
                                    : phase === "THINKING" ? "#b0dbc5" : "#82ecda"
    readonly property real energy: Math.min(1, waveLevel)

    onInputLevelChanged: waveLevel = inputLevel
    onPhaseChanged: coreCanvas.requestPaint()
    onWaveLevelChanged: coreCanvas.requestPaint()
    Timer {
        interval: 50
        running: true
        repeat: true
        onTriggered: {
            orb.phaseOffset += orb.phase === "THINKING" ? 0.07 : 0.018
            coreCanvas.requestPaint()
        }
    }
    Timer {
        interval: 42
        running: orb.phase === "SPEAKING" || orb.phase === "LISTENING"
        repeat: true
        onTriggered: orb.waveLevel = Math.max(0, orb.waveLevel * 0.82)
    }

    Rectangle {
        id: aura
        anchors.centerIn: parent
        width: parent.width * (0.91 + orb.energy * 0.12)
        height: width
        radius: width / 2
        color: orb.accent
        opacity: orb.phase === "IDLE" ? 0.12 : 0.20 + orb.energy * 0.10
        layer.enabled: true
        layer.effect: MultiEffect {
            blurEnabled: true
            blur: 1.0
            blurMax: 64
        }
        SequentialAnimation on scale {
            running: orb.phase === "IDLE"
            loops: Animation.Infinite
            NumberAnimation { from: 0.94; to: 1.07; duration: 3800; easing.type: Easing.InOutSine }
            NumberAnimation { from: 1.07; to: 0.94; duration: 3800; easing.type: Easing.InOutSine }
        }
    }

    Repeater {
        model: 3
        delegate: Rectangle {
            required property int index
            anchors.centerIn: parent
            width: orb.width * (0.70 + index * 0.10) + orb.energy * 24
            height: width
            radius: width / 2
            color: "transparent"
            border.width: index === 0 ? 2 : 1
            border.color: orb.accent
            opacity: orb.phase === "LISTENING" ? 0.46 - index * 0.10
                     : orb.phase === "ERROR" ? 0.45 - index * 0.10
                     : 0.24 - index * 0.05
            SequentialAnimation on scale {
                running: orb.phase === "LISTENING"
                loops: Animation.Infinite
                PauseAnimation { duration: index * 280 }
                NumberAnimation { from: 0.90; to: 1.18; duration: 1700; easing.type: Easing.OutCubic }
                NumberAnimation { from: 1.18; to: 0.90; duration: 700; easing.type: Easing.InCubic }
            }
        }
    }

    Item {
        id: orbit
        anchors.centerIn: parent
        width: parent.width * 0.83
        height: width
        rotation: 0
        opacity: orb.phase === "THINKING" ? 0.92 : 0.38
        RotationAnimator on rotation {
            from: 0; to: 360
            duration: orb.phase === "THINKING" ? 2100 : 17000
            loops: Animation.Infinite
            running: orb.phase !== "ERROR"
        }
        Repeater {
            model: 32
            delegate: Item {
                required property int index
                anchors.centerIn: parent
                width: orbit.width
                height: orbit.height
                rotation: index * 11.25
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 0
                    width: index % 4 === 0 ? 3 : 1
                    height: orb.phase === "SPEAKING" ? 8 + orb.energy * (index % 5 + 2) * 5 : 6
                    radius: width / 2
                    color: orb.accent
                    opacity: index % 3 === 0 ? 0.92 : 0.42
                    Behavior on height { NumberAnimation { duration: 100 } }
                }
            }
        }
    }

    Rectangle {
        id: shell
        objectName: "genieOrbCore"
        anchors.centerIn: parent
        width: parent.width * (0.60 + orb.energy * 0.035)
        height: width
        radius: width / 2
        clip: true
        border.width: 1
        border.color: orb.phase === "ERROR" ? "#f1a495" : "#a8efe0"
        color: orb.phase === "ERROR" ? "#4b292c" : "#1f6259"
        SequentialAnimation on scale {
            running: orb.phase === "IDLE"
            loops: Animation.Infinite
            NumberAnimation { from: 0.985; to: 1.025; duration: 3700; easing.type: Easing.InOutSine }
            NumberAnimation { from: 1.025; to: 0.985; duration: 3700; easing.type: Easing.InOutSine }
        }
        Canvas {
            id: coreCanvas
            anchors.fill: parent
            onPaint: {
                const ctx = getContext("2d")
                const w = width
                const h = height
                const t = orb.phaseOffset
                ctx.reset()
                ctx.beginPath()
                ctx.arc(w / 2, h / 2, w / 2, 0, Math.PI * 2)
                ctx.clip()
                const base = ctx.createLinearGradient(0, 0, w, h)
                base.addColorStop(0, orb.phase === "ERROR" ? "#79403f" : "#4fcab5")
                base.addColorStop(0.43, orb.phase === "SPEAKING" ? "#a98b5d" : "#24786f")
                base.addColorStop(1, "#0a2630")
                ctx.fillStyle = base
                ctx.fillRect(0, 0, w, h)
                const x1 = w * (0.32 + Math.sin(t) * 0.075)
                const y1 = h * (0.25 + Math.cos(t * 0.8) * 0.07)
                const light = ctx.createRadialGradient(x1, y1, 2, x1, y1, w * 0.63)
                light.addColorStop(0, orb.phase === "ERROR" ? "#e9a090" : "#c4fff0")
                light.addColorStop(0.32, orb.phase === "SPEAKING" ? "rgba(244,198,143,0.60)" : "rgba(121,232,206,0.53)")
                light.addColorStop(1, "rgba(58,123,121,0)")
                ctx.fillStyle = light
                ctx.fillRect(0, 0, w, h)
                const x2 = w * (0.73 + Math.cos(t * 0.7) * 0.06)
                const y2 = h * (0.72 + Math.sin(t * 0.9) * 0.06)
                const warmth = ctx.createRadialGradient(x2, y2, 0, x2, y2, w * 0.52)
                warmth.addColorStop(0, orb.phase === "THINKING" ? "rgba(181,239,191,0.60)" : "rgba(227,165,160,0.47)")
                warmth.addColorStop(1, "rgba(177,100,103,0)")
                ctx.fillStyle = warmth
                ctx.fillRect(0, 0, w, h)
                const shadow = ctx.createRadialGradient(w / 2, h / 2, w * 0.18, w / 2, h / 2, w * 0.52)
                shadow.addColorStop(0, "rgba(9,27,26,0)")
                shadow.addColorStop(1, "rgba(8,20,20,0.72)")
                ctx.fillStyle = shadow
                ctx.fillRect(0, 0, w, h)
            }
        }
        Item {
            id: developmentActivity
            objectName: "developmentActivityOverlay"
            anchors.fill: parent
            visible: orb.developmentActive
            opacity: 0.36
            RotationAnimator on rotation {
                objectName: "developmentActivityRotation"
                from: 0; to: 360
                duration: 9000
                loops: Animation.Infinite
                running: orb.developmentActive
            }
            Canvas {
                anchors.fill: parent
                onPaint: {
                    const ctx = getContext("2d")
                    const center = width / 2
                    const radius = width * 0.36
                    ctx.reset()
                    ctx.lineCap = "round"
                    ctx.lineWidth = Math.max(2, width * 0.027)
                    for (let index = 0; index < 3; ++index) {
                        const start = index * Math.PI * 2 / 3 - Math.PI / 2
                        ctx.beginPath()
                        ctx.arc(center, center, radius, start, start + Math.PI * 0.42)
                        ctx.strokeStyle = index === 1 ? "#ffd08b" : "#d4fff1"
                        ctx.stroke()
                    }
                }
            }
        }
    }

    Rectangle {
        anchors.centerIn: parent
        width: shell.width * 1.03
        height: width
        radius: width / 2
        color: "transparent"
        border.width: 1
        border.color: orb.accent
        opacity: 0.35
    }

    MouseArea {
        anchors.fill: parent
        enabled: orb.canStart
        cursorShape: orb.canStart ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: orb.activated()
    }
}
