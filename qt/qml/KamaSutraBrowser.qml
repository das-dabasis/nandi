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
    color: glassMode ? Qt.rgba(0.06, 0.10, 0.09, tint.value) : "#101a19"
    opacity: browserPeek.down ? 0.03 : 1.0
    property bool showResearch: false
    Dialog {
        id: renameLink
        property string addressToRename: ""
        title: "Rename research link"
        anchors.centerIn: parent
        modal: true
        standardButtons: Dialog.Save | Dialog.Cancel
        onOpened: renameField.forceActiveFocus()
        onAccepted: {
            const label = renameField.text.trim()
            if (label) bridge.saveBrowserLink(addressToRename, label)
        }
        contentItem: BrowserField {
            id: renameField
            placeholderText: "Link name"
            onAccepted: renameLink.accept()
        }
    }
    property bool glassMode: true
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

    component BrowserTab: TabButton {
        id: tab
        implicitHeight: 39
        contentItem: Text {
            text: tab.text
            color: tab.checked ? workspace.accent : workspace.ink
            font.weight: tab.checked ? Font.DemiBold : Font.Normal
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 8
            color: tab.checked ? "#254439" : tab.hovered ? "#213630" : "#182723"
            border.color: tab.checked || tab.visualFocus ? workspace.accent : "#365148"
        }
    }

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
            color: workspace.glassMode ? "#b8182723" : "#182723"
            border.color: field.activeFocus ? workspace.accent : workspace.glassMode ? "#a78aa99c" : "#365148"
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
        function onBrowserLoginRequested() {
            if (bridge.browserCircleActive) bridge.restoreBrowserWindow()
            loginDialog.prepare()
        }
        function onBrowserHttpApprovalRequested(url) {
            if (bridge.browserCircleActive) bridge.restoreBrowserWindow()
            httpAddress.text = url
            httpApproval.open()
        }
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
    Dialog {
        id: httpApproval
        title: "Open an HTTP page?"
        anchors.centerIn: parent
        width: Math.min(workspace.width - 32, 480)
        modal: true
        standardButtons: Dialog.Open | Dialog.Cancel
        onAccepted: bridge.confirmBrowserHttp(true, rememberHttp.checked)
        onRejected: bridge.confirmBrowserHttp(false, false)
        onClosed: rememberHttp.checked = false
        contentItem: ColumnLayout {
            Text {
                id: httpAddress
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            CheckBox { id: rememberHttp; text: "Remember approval for this site" }
        }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        TabBar {
            Layout.fillWidth: true
            spacing: 6
            background: Item {}
            currentIndex: workspace.showResearch ? 1 : 0
            onCurrentIndexChanged: {
                const next = currentIndex === 1
                if (next === workspace.showResearch) return
                workspace.showResearch = next
                if (next) bridge.reloadBrowserLinks()
            }
            BrowserTab { text: "Browser Chat" }
            BrowserTab { text: "Research Links" }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: workspace.showResearch ? 1 : 0
    ColumnLayout {

        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            BrowserButton { text: "Collect page links"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Collect links") }
            BrowserButton { text: "Summarize & save"; visible: bridge.nandiMode !== "browse"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Summarize and save this page") }
            BrowserButton { text: "Research links"; onClicked: { bridge.reloadBrowserLinks(); workspace.showResearch = true } }
            BrowserButton { text: "Last page"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Last page") }
        }
        RowLayout {
            BrowserButton { text: "Save login"; enabled: !workspace.busy && !workspace.recording; onClicked: loginDialog.prepare() }
            BrowserButton { text: "Sign in"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Sign in with saved login") }
            BrowserButton { text: "Research saved pages"; visible: bridge.nandiMode !== "browse"; enabled: !workspace.busy && !workspace.recording; onClicked: workspace.submit("Research saved pages") }
        }
        Dialog {
            id: loginDialog
            property string origin: ""
            function prepare() {
                origin = bridge.browserLoginOrigin()
                if (origin) open()
                else history.append({speaker: "Nandi", message: "Open an HTTPS sign-in page first."})
            }
            title: "Save login for the current site"
            anchors.centerIn: parent
            modal: true
            standardButtons: Dialog.Save | Dialog.Cancel
            onAccepted: bridge.saveBrowserLogin(origin, loginUser.text, loginPassword.text)
            onClosed: { loginUser.clear(); loginPassword.clear() }
            contentItem: ColumnLayout {
                Text { text: "Save credentials for " + loginDialog.origin; textFormat: Text.PlainText }
                TextField { id: loginUser; Layout.fillWidth: true; placeholderText: "Username or email" }
                TextField { id: loginPassword; Layout.fillWidth: true; placeholderText: "Password"; echoMode: TextInput.Password }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text { text: "KamaSutra Browser"; color: workspace.ink; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
            BrowserButton {
                id: browserPeek
                objectName: "browserPeekButton"
                text: "Peek"
                ToolTip.visible: hovered && !down
                ToolTip.text: "Hold to see the browser underneath. Release to return to chat."
                Accessible.name: "Hold to see the browser underneath"
            }
            BrowserButton {
                text: workspace.glassMode ? "Solid" : "Transparent"
                ToolTip.visible: hovered
                ToolTip.text: workspace.glassMode ? "Use a solid background" : "See the browser behind this window"
                onClicked: workspace.glassMode = !workspace.glassMode
            }
            BrowserButton {
                text: workspace.visibility === Window.Maximized ? "Restore" : "Maximize"
                onClicked: workspace.visibility === Window.Maximized ? workspace.showNormal() : workspace.showMaximized()
            }
            BrowserButton { text: "Taskbar"; onClicked: workspace.showMinimized() }
            BrowserButton {
                text: "To circle"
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
                Layout.preferredWidth: 165
                Layout.preferredHeight: 42
                model: bridge.browserLinks
                textRole: "label"
                currentIndex: -1
                displayText: "Saved links"
                palette.button: "#1c2c27"
                palette.buttonText: workspace.ink
                palette.base: "#182723"
                palette.text: workspace.ink
                delegate: ItemDelegate {
                    required property int index
                    required property var modelData
                    width: savedLinks.popup.availableWidth
                    highlighted: savedLinks.highlightedIndex === index
                    contentItem: Text {
                        text: modelData.label
                        textFormat: Text.PlainText
                        color: workspace.ink
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle { color: parent.highlighted || parent.hovered ? "#305247" : "transparent" }
                }
                popup: Popup {
                    y: savedLinks.height + 4
                    width: Math.min(360, workspace.width - 40)
                    height: Math.min(250, popupList.contentHeight + verticalPadding * 2)
                    padding: 5
                    background: Rectangle {
                        radius: 8
                        color: "#182723"
                        border.color: "#4b7265"
                    }
                    contentItem: ListView {
                        id: popupList
                        clip: true
                        implicitHeight: contentHeight
                        model: savedLinks.delegateModel
                        currentIndex: savedLinks.highlightedIndex
                        ScrollBar.vertical: NandiScrollBar {}
                    }
                }
                background: Rectangle {
                    radius: 8
                    color: "#1c2c27"
                    border.color: savedLinks.activeFocus ? workspace.accent : "#365148"
                }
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
        RowLayout {
            visible: workspace.glassMode
            Text { text: "Overlay tint"; color: workspace.ink; style: Text.Outline; styleColor: "#101a19" }
            Slider {
                id: tint
                Accessible.name: "Overlay tint"
                from: 0.12
                to: 0.85
                value: 0.48
                stepSize: 0.01
                Layout.preferredWidth: 135
                Layout.preferredHeight: 22
            }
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
                    width: Math.min(680, parent.width * 0.88)
                    height: messageBody.implicitHeight + 43
                    radius: 12
                    color: workspace.glassMode
                        ? (chatRow.speaker === "You" ? "#b8203c33" : "#b8182924")
                        : (chatRow.speaker === "You" ? "#203c33" : "#182924")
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
        ColumnLayout {
            BrowserField {
                id: researchSearch
                Layout.fillWidth: true
                placeholderText: "Search saved labels, addresses, and summaries"
            }
            DevelopmentTimeline {
                autoFollow: false
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 12
                clip: true
                model: {
                    const query = researchSearch.text.trim().toLowerCase()
                    return bridge.browserLinks.filter(link =>
                        [link.label, link.url, link.summary || ""].some(value => value.toLowerCase().includes(query)))
                }
                delegate: ColumnLayout {
                    required property var modelData
                    width: ListView.view.width - 16
                    Text {
                        Layout.fillWidth: true
                        text: modelData.label
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        font.bold: true
                        color: workspace.ink
                    }
                    Text {
                        Layout.fillWidth: true
                        text: modelData.url
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        color: workspace.muted
                    }
                    BrowserButton {
                        text: "Go"
                        enabled: !workspace.busy && !workspace.recording
                        onClicked: {
                            address.text = modelData.url
                            linkLabel.text = modelData.label
                            workspace.showResearch = false
                            workspace.go()
                        }
                    }
                    BrowserButton {
                        text: "Rename"
                        onClicked: {
                            renameLink.addressToRename = modelData.url
                            renameField.text = modelData.label
                            renameLink.open()
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        color: workspace.ink
                        text: modelData.summary || "No summary saved yet."
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                    BrowserButton {
                        text: "Summary"
                        visible: !!modelData.summary && !modelData.summary.startsWith("Listed on ")
                        enabled: !workspace.busy && !workspace.recording
                        onClicked: {
                            workspace.showResearch = false
                            workspace.submit("Saved research: " + modelData.url)
                        }
                    }
                    BrowserButton {
                        text: "Research"
                        visible: bridge.nandiMode !== "browse" && bridge.canApproveResearch(modelData.url)
                                 && (!modelData.summary || modelData.summary.startsWith("Listed on "))
                        enabled: !workspace.busy && !workspace.recording && bridge.isResearchApproved(modelData)
                        onClicked: {
                            workspace.showResearch = false
                            workspace.submit("Research saved page: " + modelData.url)
                        }
                    }
                    CheckBox {
                        visible: bridge.canApproveResearch(modelData.url)
                        text: "Approve for batch research"
                        checked: bridge.isResearchApproved(modelData)
                        enabled: !workspace.busy
                        onClicked: bridge.setResearchApproved(modelData.url, checked)
                    }
                }

            }
        }
        }
    }
}
