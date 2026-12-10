import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Window {
    id: workspace
    objectName: "kamaSutraBrowserWindow"
    title: "KamaSutra Browser"
    width: 620
    height: 610
    minimumWidth: 540
    minimumHeight: 460
    color: "#101a19"
    readonly property color ink: "#e8f3ed"
    readonly property color muted: "#a7bdb4"
    readonly property color accent: "#8de3c6"
    property bool busy: false
    property bool recording: false
    property bool speakReplies: true
    property bool browserSpeaking: false
    property string lastReply: ""
    signal circleRequested()
    onActiveChanged: if (active) bridge.reloadBrowserLinks()

    component BrowserButton: Button {
        id: control
        property bool primary: false
        leftPadding: 13
        rightPadding: 13
        implicitHeight: 36
        contentItem: Text {
            text: control.text
            color: !control.enabled ? "#7a9287" : control.primary ? "#10251e" : workspace.ink
            font.pixelSize: 12
            font.weight: control.primary ? Font.DemiBold : Font.Normal
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 8
            color: !control.enabled ? "#1b2825" : control.primary
                ? (control.down ? "#65bd9f" : control.hovered ? "#a5efd6" : workspace.accent)
                : (control.down ? "#2a433a" : control.hovered ? "#263b34" : "#1c2c27")
            border.color: control.visualFocus ? workspace.accent : "#365148"
        }
    }

    component BrowserField: TextField {
        id: field
        implicitHeight: 42
        leftPadding: 13
        rightPadding: 13
        font.pixelSize: 13
        color: workspace.ink
        placeholderTextColor: workspace.muted
        selectionColor: "#347c68"
        background: Rectangle {
            radius: 9
            color: "#182723"
            border.color: field.activeFocus ? workspace.accent : "#365148"
        }
    }

    function start() {
        bridge.setBrowserCircleActive(false)
        show()
        raise()
        requestActivate()
        address.forceActiveFocus()
    }

    function submit(message) {
        if (busy || recording || !message) return false
        history.append({ speaker: "You", message: message })
        busy = true
        bridge.sendBrowserRequest(message)
        return true
    }

    function send() {
        if (submit(entry.text.trim())) entry.clear()
    }

    function go() {
        const url = address.text.trim()
        if (url && submit("open " + url)) bridge.saveBrowserLink(url, linkLabel.text)
    }

    ListModel { id: history }
    Connections {
        target: bridge
        function onBrowserWindowRequested() {
            workspace.show()
            workspace.raise()
            workspace.requestActivate()
        }
        function onBrowserReply(reply) {
            workspace.busy = false
            workspace.lastReply = reply
            history.append({ speaker: "Nandi", message: reply })
            if (bridge.browserVoiceAvailable && workspace.speakReplies && (workspace.visible || bridge.browserCircleActive))
                workspace.browserSpeaking = bridge.readBrowserReply(reply)
        }
        function onBrowserTranscript(text) {
            workspace.recording = false
            if (text) {
                if (bridge.browserCircleActive && workspace.submit(text.trim())) return
                entry.text = text
                if (workspace.visible) entry.forceActiveFocus()
            }
            else history.append({ speaker: "Nandi", message: "No voice text was received. Try again or type your request." })
        }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            BrowserButton { text: "Collect page links"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Collect links") }
            BrowserButton { text: "Summarize & save"; visible: bridge.nandiMode !== "browse"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Summarize and save this page") }
            BrowserButton { text: "Research links"; onClicked: { bridge.reloadBrowserLinks(); research.open() } }
        }
        Dialog {
            id: research
            anchors.centerIn: parent
            width: Math.min(workspace.width - 30, 570)
            height: Math.min(workspace.height - 30, 430)
            title: "Research links"
            standardButtons: Dialog.Close
            contentItem: ListView {
                clip: true
                model: bridge.browserLinks
                delegate: ColumnLayout {
                    required property var modelData
                    width: ListView.view.width - 16
                    Button {
                        Layout.fillWidth: true
                        text: modelData.label
                        enabled: !workspace.busy && !workspace.recording
                        onClicked: {
                            address.text = modelData.url
                            linkLabel.text = modelData.label
                            research.close()
                            workspace.go()
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.summary || "No summary saved yet."
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text { text: "KamaSutra Browser"; color: workspace.ink; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true }
            BrowserButton { text: "Taskbar"; onClicked: workspace.showMinimized() }
            BrowserButton {
                text: "Voice circle"
                visible: bridge.browserVoiceAvailable
                onClicked: {
                    bridge.setBrowserCircleActive(true)
                    workspace.hide()
                    workspace.circleRequested()
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            BrowserField {
                id: address
                objectName: "kamaSutraAddress"
                Layout.fillWidth: true
                placeholderText: "Website address"
                onTextEdited: linkLabel.clear()
                onAccepted: workspace.go()
            }
            BrowserButton {
                objectName: "kamaSutraGo"
                text: "Go"
                primary: true
                Layout.preferredHeight: address.implicitHeight
                enabled: !workspace.busy && !workspace.recording && !!address.text.trim()
                onClicked: workspace.go()
            }
            BrowserButton {
                text: "Open Tor"
                enabled: !workspace.busy && !workspace.recording
                onClicked: {
                    workspace.busy = true
                    bridge.sendBrowserRequest("")
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                id: savedLinks
                Layout.fillWidth: true
                model: bridge.browserLinks
                textRole: "label"
                currentIndex: -1
                displayText: "Saved links"
                enabled: count > 0 && !workspace.busy && !workspace.recording
                onActivated: function(index) {
                    const link = bridge.browserLinks[index]
                    address.text = link.url
                    linkLabel.text = link.label
                    workspace.go()
                    currentIndex = -1
                }
            }
            BrowserField {
                id: linkLabel
                Layout.fillWidth: true
                placeholderText: "Link label"
                onAccepted: workspace.go()
            }
        }
        Text {
            Layout.fillWidth: true
            text: bridge.nandiMode === "browse" ? "Shared research library"
                  : bridge.nandiMode === "local" ? "Local · page summaries stay in the local model"
                                              : "Online · page excerpts are sent to the configured Codex provider"
            wrapMode: Text.Wrap
            color: workspace.muted
            font.pixelSize: 12
        }
        DevelopmentTimeline {
            id: conversation
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: history
            spacing: 12
            clip: true
            delegate: Item {
                id: chatRow
                required property string speaker
                required property string message
                width: conversation.width - conversation.scrollbarGutter
                height: bubble.height
                Rectangle {
                    id: bubble
                    x: chatRow.speaker === "You" ? parent.width - width - 6 : 0
                    width: Math.min(parent.width - 6, Math.max(155, parent.width * 0.88))
                    height: messageBody.implicitHeight + 43
                    radius: 12
                    color: chatRow.speaker === "You" ? "#203c33" : "#182924"
                    border.color: chatRow.speaker === "You" ? "#3c6658" : "#2c473e"
                    Text {
                        x: 13; y: 10
                        text: chatRow.speaker
                        color: workspace.accent
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                    }
                    Text {
                        id: messageBody
                        x: 13; y: 27
                        width: parent.width - 26
                        text: chatRow.message
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: workspace.ink
                        font.pixelSize: 13
                    }
                }
            }
        }
        Text { visible: workspace.busy; text: "Working…"; color: "#79e2ca" }
        BrowserField {
            id: entry
            Layout.fillWidth: true
            placeholderText: "Ask about this page, or say open, back, forward, or reload"
            onAccepted: workspace.send()
        }
        RowLayout {
            BrowserButton { visible: bridge.browserVoiceAvailable; text: workspace.recording ? "Stop mic" : "Mic"; enabled: !workspace.busy; onClicked: workspace.recording = bridge.toggleBrowserRecording() }
            BrowserButton {
                visible: bridge.browserVoiceAvailable
                text: visible && workspace.browserSpeaking && bridge.readAloudBusy ? "Stop voice" : "Read aloud"
                enabled: visible && ((workspace.browserSpeaking && bridge.readAloudBusy)
                         || (!!workspace.lastReply && !bridge.readAloudBusy && !workspace.recording))
                onClicked: {
                    if (workspace.browserSpeaking && bridge.readAloudBusy) bridge.stopBrowserReply()
                    else workspace.browserSpeaking = bridge.readBrowserReply(workspace.lastReply)
                }
            }
            CheckBox {
                id: speakToggle
                visible: bridge.browserVoiceAvailable
                text: "Speak replies"
                checked: workspace.speakReplies
                indicator: Rectangle {
                    x: speakToggle.leftPadding
                    anchors.verticalCenter: parent.verticalCenter
                    implicitWidth: 30
                    implicitHeight: 17
                    radius: 9
                    color: speakToggle.checked ? "#356d59" : "#21332d"
                    border.color: speakToggle.visualFocus ? workspace.accent : "#527265"
                    Rectangle {
                        x: speakToggle.checked ? parent.width - width - 3 : 3
                        anchors.verticalCenter: parent.verticalCenter
                        width: 11; height: 11; radius: 6
                        color: speakToggle.checked ? workspace.accent : workspace.muted
                    }
                }
                contentItem: Text {
                    leftPadding: speakToggle.indicator.width + speakToggle.spacing
                    text: speakToggle.text
                    color: workspace.ink
                    font.pixelSize: 12
                    verticalAlignment: Text.AlignVCenter
                }
                onToggled: workspace.speakReplies = checked
            }
            BrowserButton { text: "Close browser"; enabled: !workspace.busy; onClicked: { workspace.busy = true; bridge.sendBrowserRequest("close browser") } }
            Item { Layout.fillWidth: true }
            BrowserButton { text: "Send"; primary: true; enabled: !workspace.busy && !workspace.recording && !!entry.text.trim(); onClicked: workspace.send() }
        }
    }
}
