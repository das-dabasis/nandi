import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Dialogs

Window {
    id: win
    width: 1100
    height: 800
    minimumWidth: Math.min(compact ? 380 : 900, Screen.width)
    minimumHeight: Math.min(compact ? 510 : 650, Screen.height)
    visible: false
    title: "Nandi (নন্দী)"
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint
    signal circleRequested()
    KamaSutraBrowser { id: browserChat; onCircleRequested: win.circleRequested() }
    LeadAlerts { id: leadAlertInbox }
    Connections {
        target: bridge
        ignoreUnknownSignals: true
        function onLeadAlertReceived() { leadAlertInbox.open() }
        function onFacebookInboxRequested() { win.developmentView=false; win.pane="community_ai"; win.show(); win.raise(); win.requestActivate() }
    }
    FileDialog {
        id: restoreBackupDialog
        title: "Choose a Nandi backup to restore on restart"
        nameFilters: ["Nandi memory backups (*.zip)"]
        onAccepted: bridge.restoreMemory(selectedFile.toString())
    }

    property bool compact: false
    property string pane: ""
    property bool showArchivedTasks: false
    property bool showArchivedPrompts: false
    property string editingPromptId: ""
    property bool developmentView: false
    property bool chatCopied: false
    property bool conversationDraftOpen: false
    property bool replayWithAudio: false
    property string editingTaskId: ""
    property string draftSourceSessionId: ""
    property int draftMessageIndex: -1
    property color foreground: "#e5f1ec"
    property color muted: "#89a39d"
    property color teal: "#79e2ca"

    function openConversationTaskDraft(messageIndex) {
        var draft = bridge.conversationTaskDraft(messageIndex)
        if (!draft || !draft.nextAction) return
        draftTitle.text = draft.title
        draftAction.text = draft.nextAction
        draftContext.text = draft.context
        draftSourceSessionId = draft.sourceSessionId
        draftMessageIndex = draft.sourceMessageIndex
        editingTaskId = ""
        conversationDraftOpen = true
        pane = "tasks"
        draftTitle.forceActiveFocus()
    }

    function openSavedTaskEdit(task) {
        if (task.status !== "draft") return
        draftTitle.text = task.title
        draftAction.text = task.nextAction
        draftContext.text = task.context
        editingTaskId = task.id
        conversationDraftOpen = true
        pane = "tasks"
        draftTitle.forceActiveFocus()
    }

    Dialog {
        id: renameChatDialog
        objectName: "renameChatDialog"
        title: "Rename conversation"
        modal: true
        width: Math.min(420, win.width - 32)
        x: (win.width - width) / 2
        y: (win.height - height) / 2
        standardButtons: Dialog.Save | Dialog.Cancel
        onAccepted: {
            if (!bridge.renameSelectedSession(chatTitleEditor.text)) open()
        }
        contentItem: TextField {
            id: chatTitleEditor
            objectName: "chatTitleEditor"
            maximumLength: 120
            placeholderText: "Conversation title"
            color: win.foreground
            selectByMouse: true
            background: Rectangle { color: "#1c2c29"; border.color: "#3d5950"; radius: 5 }
        }
    }

    Dialog {
        id: editPromptDialog
        objectName: "editPromptDialog"
        title: "Edit saved prompt"
        modal: true
        width: Math.min(560, win.width - 32)
        height: Math.min(440, win.height - 32)
        x: (win.width - width) / 2
        y: (win.height - height) / 2
        standardButtons: Dialog.Save | Dialog.Cancel
        onAccepted: {
            if (!bridge.editPrompt(win.editingPromptId, promptEditor.text)) open()
        }
        contentItem: ScrollView {
            TextArea {
                id: promptEditor
                objectName: "savedPromptEditor"
                wrapMode: TextEdit.Wrap
                color: win.foreground
                background: Rectangle { color: "#1c2c29"; border.color: "#3d5950"; radius: 5 }
            }
        }
    }

    Dialog {
        id: addPromptDialog
        objectName: "addPromptDialog"
        title: "Add saved prompt"
        modal: true
        width: Math.min(560, win.width - 32)
        height: Math.min(440, win.height - 32)
        x: (win.width - width) / 2
        y: (win.height - height) / 2
        standardButtons: Dialog.Save | Dialog.Cancel
        onOpened: { promptTitle.text = ""; promptText.text = ""; promptText.forceActiveFocus() }
        onAccepted: {
            if (!bridge.addPrompt(promptText.text, promptTitle.text, "en")) open()
        }
        contentItem: Column {
            spacing: 10
            TextField {
                id: promptTitle
                objectName: "newPromptTitle"
                placeholderText: "Optional title"
                color: win.foreground
                background: Rectangle { color: "#1c2c29"; border.color: "#3d5950"; radius: 5 }
            }
            ScrollView {
                width: parent.width
                height: parent.height - promptTitle.height - 10
                TextArea {
                    id: promptText
                    objectName: "newPromptEditor"
                    wrapMode: TextEdit.Wrap
                    color: win.foreground
                    background: Rectangle { color: "#1c2c29"; border.color: "#3d5950"; radius: 5 }
                }
            }
        }
    }

    Shortcut {
        sequence: "Ctrl+Shift+D"
        context: Qt.WindowShortcut
        onActivated: bridge.readLatestReplyAloud(win.developmentView)
    }

    Dialog {
        id: changePasswordDialog
        objectName: "changePasswordDialog"
        title: "Change Password"
        modal: true
        width: Math.min(320, win.width - 32)
        x: (win.width - width) / 2
        y: (win.height - height) / 2
        padding: 20
        background: Rectangle { color: "#14201f"; border.color: "#3d5950"; radius: 7 }
        header: Label { text: "Change Password"; color: win.foreground; font.pixelSize: 17; padding: 20 }
        onOpened: { newPassword.text = ""; passwordError.text = ""; newPassword.forceActiveFocus() }
        contentItem: Column {
            spacing: 12
            TextField {
                id: newPassword
                objectName: "newPasswordInput"
                width: changePasswordDialog.availableWidth
                placeholderText: "New password"
                echoMode: TextInput.Password
                color: win.foreground; placeholderTextColor: win.muted
                background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                onAccepted: savePassword.clicked()
            }
            Text { id: passwordError; width: parent.width; wrapMode: Text.Wrap; color: "#ef9b8c"; font.pixelSize: 12 }
            Button {
                id: savePassword
                objectName: "savePasswordButton"
                text: "Save password"
                width: parent.width
                contentItem: Text { text: savePassword.text; color: win.foreground; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.pixelSize: 13 }
                background: Rectangle { color: savePassword.down ? "#285f51" : "#347c68"; radius: 7 }
                onClicked: {
                    var error = bridge.changePassword(newPassword.text)
                    if (error) passwordError.text = error
                    else changePasswordDialog.close()
                }
            }
        }
    }

    Timer { id: copiedTimer; interval: 1800; onTriggered: win.chatCopied = false }
    Connections {
        target: bridge
        function onDevelopmentHistoryRequested() { win.pane = "development_history" }
        function onChatDraftRestored(text) { if (!input.text.trim()) input.text = text }
    }

    onCompactChanged: {
        if (compact) pane = ""
        Qt.callLater(function() {
            if (win.compact) {
                win.showNormal()
                win.width = Math.min(390, Screen.desktopAvailableWidth)
                win.height = Math.min(540, Screen.desktopAvailableHeight)
            } else {
                win.showMaximized()
            }
        })
    }

    Rectangle {
        id: frame
        anchors.fill: parent
        radius: win.compact ? 22 : 18
        clip: true
        border.width: 1
        border.color: "#344641"
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#111b1b" }
            GradientStop { position: 0.56; color: "#0b1314" }
            GradientStop { position: 1.0; color: "#090e10" }
        }

        Rectangle {
            id: titleBar
            width: parent.width
            height: 62
            color: "#111b1b"
            MouseArea {
                anchors.left: parent.left
                anchors.right: tools.left
                height: parent.height
                onPressed: win.startSystemMove()
            }
            Text {
                id: wordmark
                objectName: "genieWordmark"
                anchors.left: parent.left
                anchors.leftMargin: win.compact ? 12 : 30
                anchors.verticalCenter: parent.verticalCenter
                text: "NANDI · নন্দী"
                color: win.foreground
                font.family: "Segoe UI Semibold"
                font.pixelSize: 16
                font.letterSpacing: 0
            }
            Rectangle {
                id: statusDot
                width: 6; height: 6; radius: 3
                color: bridge.state === "ERROR" ? "#e88979" : win.teal
                anchors.left: wordmark.right
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                opacity: 0.8
            }
            Button {
                id: modeToggle
                objectName: "genieModeToggle"
                property bool modeOnline: bridge.nandiMode !== "local"
                anchors.left: statusDot.right
                anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                width: win.compact ? 70 : 80; height: 30
                text: modeOnline ? "ONLINE" : "OFFLINE"
                hoverEnabled: true
                ToolTip.visible: hovered
                ToolTip.text: modeOnline ? "Online mode - switch to local offline model" : "Local offline model - switch to online mode"
                ToolTip.delay: 550
                contentItem: Row {
                    anchors.centerIn: parent
                    spacing: 5
                    Text {
                        text: modeToggle.modeOnline ? "\u21c4" : "\u2298"
                        color: modeToggle.modeOnline ? "#91e7b4" : "#b4c0bd"
                        font.family: "Segoe UI Symbol"
                        font.pixelSize: 14
                    }
                    Text {
                        text: modeToggle.text
                        color: modeToggle.modeOnline ? "#b8f4d0" : "#c4cfcc"
                        font.family: "Segoe UI Semibold"
                        font.pixelSize: 10
                    }
                }
                background: Rectangle {
                    radius: 6
                    color: modeToggle.modeOnline ? "#1b4234" : "#303a3a"
                    border.color: modeToggle.modeOnline ? "#408965" : "#60706d"
                }
                onClicked: bridge.setNandiMode(modeOnline ? "local" : "online")
            }
            Row {
                id: tools
                anchors.right: parent.right
                anchors.rightMargin: win.compact ? 12 : 20
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Button {
                    id: facebookInboxShortcut
                    objectName: "facebookInboxButton"
                    visible: bridge.communityAiAvailable
                    width: 40; height: 38; padding: 3
                    hoverEnabled: true
                    Accessible.name: "Facebook inbox"
                    ToolTip.visible: hovered
                    ToolTip.text: "Facebook inbox · review replies"
                    ToolTip.delay: 350
                    contentItem: FacebookInboxIcon { objectName: "facebookInboxToolbarIcon" }
                    background: Rectangle { color: win.pane === "community_ai" ? "#254842" : facebookInboxShortcut.hovered ? "#203033" : "transparent"; border.color: win.pane === "community_ai" ? "#4b9b8b" : "transparent"; radius: 10 }
                    onClicked: { win.developmentView = false; win.pane = "community_ai" }
                }
                IconButton {
                    visible: !win.compact
                    glyph: "</>"; hint: win.developmentView ? "Back to chat" : "Development"
                    active: win.developmentView
                    onClicked: { win.developmentView = !win.developmentView; win.pane = "" }
                }
                IconButton {
                    objectName: "copyChatButton"
                    visible: !win.compact && !win.developmentView
                    glyph: win.chatCopied ? "\u2713" : "\u2398"
                    hint: win.chatCopied ? "Copied to clipboard" : "Copy all chat"
                    enabled: bridge.messages.length > 0
                    active: win.chatCopied
                    onClicked: {
                        if (bridge.copyChat()) {
                            win.chatCopied = true
                            copiedTimer.restart()
                        }
                    }
                }
                IconButton { visible: !win.compact; glyph: "\u2328"; hint: "Live console"; active: win.pane === "console"; onClicked: win.pane = win.pane === "console" ? "" : "console" }
                IconButton { visible: !win.compact; glyph: "◷"; hint: "History"; active: win.pane === "history"; onClicked: win.pane = win.pane === "history" ? "" : "history" }
                IconButton { visible: !win.compact; objectName: "projectIntegrationsButton"; glyph: "▤"; hint: "Project Integrations"; active: win.pane === "projects"; onClicked: win.pane = win.pane === "projects" ? "" : "projects" }
                IconButton { width: win.compact ? 32 : 38; objectName: "browserChatShortcut"; glyph: "\u25ce"; hint: "Open KamaSutra Browser Chat"; active: browserChat.visible; onClicked: browserChat.start() }
                IconButton { visible: !win.compact && bridge.tradingAvailable; objectName: "kuberasTradingButton"; glyph: "↗"; hint: "Kuberas Lotus Trading"; active: win.pane === "trading"; onClicked: win.pane = win.pane === "trading" ? "" : "trading" }
                IconButton { objectName: "allToolsButton"; width: win.compact ? 32 : 38; glyph: "⋯"; hint: "All tools"; active: win.pane === "navigation"; onClicked: win.pane = win.pane === "navigation" ? "" : "navigation" }
                IconButton { visible: !win.compact; glyph: "◇"; hint: "Memory"; active: win.pane === "memory"; onClicked: win.pane = win.pane === "memory" ? "" : "memory" }
                IconButton { visible: !win.compact; glyph: "☷"; hint: "Tasks"; active: win.pane === "tasks"; onClicked: win.pane = win.pane === "tasks" ? "" : "tasks" }
                IconButton { visible: !win.compact; glyph: "✦"; hint: "Saved prompts"; active: win.pane === "prompts"; onClicked: { bridge.refreshPrompts(); win.pane = win.pane === "prompts" ? "" : "prompts" } }
                IconButton { visible: !win.compact; glyph: "⚙"; hint: "Settings"; active: win.pane === "settings"; onClicked: win.pane = win.pane === "settings" ? "" : "settings" }
                Rectangle { width: 1; height: 22; color: "#34413f"; anchors.verticalCenter: parent.verticalCenter }
                IconButton { width: win.compact ? 32 : 38; glyph: win.compact ? "▣" : "◱"; hint: win.compact ? "Expand" : "Compact mode"; onClicked: win.compact = !win.compact }
                IconButton { width: win.compact ? 32 : 38; glyph: "−"; hint: "Voice companion"; onClicked: win.circleRequested() }
                IconButton { width: win.compact ? 32 : 38; glyph: "×"; hint: "Close"; onClicked: win.close() }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#283835" }
        }

        Item {
            id: stage
            visible: !win.developmentView
            anchors.top: titleBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: win.compact ? 130 : Math.min(320, Math.max(170, frame.height * 0.4))

            Orb {
                id: orb
                width: win.compact ? Math.min(250, stage.height * 0.76) : Math.min(400, stage.height * 0.83)
                height: width
                anchors.horizontalCenter: parent.horizontalCenter
                y: Math.max(8, (stage.height - height - 43) / 2)
                compact: win.compact
                canStart: bridge.microphoneEnabled && !bridge.voiceActive
                phase: bridge.state
                inputLevel: bridge.level
                onActivated: { if (bridge.microphoneEnabled && !bridge.voiceActive) bridge.toggleVoice() }
            }
            Text {
                id: stateLabel
                anchors.horizontalCenter: parent.horizontalCenter
                y: orb.y + orb.height + 8
                text: !bridge.microphoneEnabled ? "Microphone off" : bridge.state === "IDLE" ? "Ready" : bridge.statusText
                color: bridge.state === "ERROR" ? "#ef9b8c" : win.foreground
                font.family: "Segoe UI Semibold"
                font.pixelSize: win.compact ? 18 : 21
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: stateLabel.bottom
                anchors.topMargin: 5
                text: bridge.state === "LISTENING" ? "VOICE INPUT" :
                      bridge.state === "SPEAKING" ? "VOICE OUTPUT" :
                      bridge.state === "THINKING" ? "PROCESSING" : ""
                color: win.muted
                font.family: "Segoe UI"
                font.pixelSize: 10
                font.letterSpacing: 0
            }
        }

        Item {
            id: conversation
            visible: !win.developmentView
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: stage.bottom
            anchors.bottom: composer.top
            clip: true
            Row {
                id: chatTitleBar
                visible: bridge.selectedSessionTitle !== "" && !bridge.replayActive
                height: visible ? 38 : 0
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: win.compact ? 24 : Math.max(110, parent.width * 0.19)
                anchors.rightMargin: win.compact ? 24 : Math.max(110, parent.width * 0.19)
                spacing: 8
                Text {
                    width: Math.max(0, chatTitleBar.width - renameChatButton.width - chatTitleBar.spacing)
                    anchors.verticalCenter: parent.verticalCenter
                    text: bridge.selectedSessionTitle
                    color: win.foreground
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    font.family: "Segoe UI Semibold"
                }
                Button {
                    id: renameChatButton
                    objectName: "renameChatButton"
                    width: 75; height: 28
                    text: "Rename"
                    hoverEnabled: true
                    enabled: !bridge.voiceActive && !bridge.replayActive
                    contentItem: Text {
                        text: renameChatButton.text
                        color: !renameChatButton.enabled ? win.muted :
                               renameChatButton.hovered ? win.foreground : "#a5b8b3"
                        font.family: "Segoe UI"
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        color: renameChatButton.down ? "#254842" :
                               renameChatButton.hovered ? "#203033" : "transparent"
                        border.width: renameChatButton.hovered || renameChatButton.activeFocus ? 1 : 0
                        border.color: "#4b9b8b"
                        radius: 5
                    }
                    onClicked: {
                        chatTitleEditor.text = bridge.selectedSessionTitle
                        renameChatDialog.open()
                        chatTitleEditor.forceActiveFocus()
                        chatTitleEditor.selectAll()
                    }
                }
            }
            Row {
                id: replayBar
                visible: bridge.replayActive
                height: visible ? 38 : 0
                anchors.top: parent.top
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 10
                Text { anchors.verticalCenter: parent.verticalCenter; text: "Replaying conversation"; color: win.foreground; font.pixelSize: 12 }
                IconButton {
                    objectName: "stopHistoryReplayButton"
                    width: 28; height: 28; glyph: "\u25a0"; hint: "Stop replay"
                    onClicked: bridge.stopReplay()
                }
            }
            ListView {
                id: messageList
                anchors.left: parent.left; anchors.right: parent.right
                anchors.top: bridge.replayActive ? replayBar.bottom : chatTitleBar.bottom
                anchors.bottom: parent.bottom
                anchors.leftMargin: win.compact ? 24 : Math.max(110, parent.width * 0.19)
                anchors.rightMargin: win.compact ? 24 : Math.max(110, parent.width * 0.19)
                model: bridge.messages
                spacing: 13
                clip: true
                onCountChanged: Qt.callLater(function() { messageList.positionViewAtEnd() })
                delegate: Column {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    spacing: 5
                    Row {
                        height: 28
                        spacing: 6
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.speaker === "assistant"
                                  ? "NANDI" + (modelData.provider ? " / " + modelData.provider.toUpperCase() : "")
                                  : "YOU"
                            color: modelData.speaker === "assistant" ? win.teal : win.muted
                            font.family: "Segoe UI Semibold"
                            font.pixelSize: 10
                        }
                        IconButton {
                            objectName: "chatReadMessageButton"
                            width: 28; height: 28; radius: 14
                            glyph: "\uD83D\uDD0A"; hint: "Read this message aloud"
                            enabled: !bridge.readAloudBusy && !bridge.voiceActive && !bridge.developmentRecording
                            onClicked: bridge.readMessageAloud(modelData.text)
                        }
                        IconButton {
                            objectName: "chatSaveTaskButton"
                            width: 28; height: 28; radius: 4
                            glyph: "+"; hint: "Draft task from this conversation"
                            onClicked: win.openConversationTaskDraft(index)
                        }
                    }
                    Text {
                        text: modelData.text
                        color: win.foreground
                        width: parent.width
                        wrapMode: Text.Wrap
                        font.family: "Segoe UI"
                        font.pixelSize: win.compact ? 12 : 14
                        lineHeight: 1.25
                    }
                }
            }
        }

        Rectangle {
            id: composer
            visible: !win.developmentView
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: win.compact ? 162 : 190
            color: "#10191a"
            Rectangle { width: parent.width; height: 1; color: "#293b38" }
            Rectangle {
                id: entrySurface
                anchors.left: parent.left
                anchors.leftMargin: win.compact ? 16 : Math.max(100, parent.width * 0.18)
                anchors.right: parent.right
                anchors.rightMargin: win.compact ? 16 : Math.max(100, parent.width * 0.18)
                anchors.top: parent.top
                anchors.topMargin: 17
                height: win.compact ? 86 : 108
                radius: 7
                color: "#1b2929"
                border.width: 1
                border.color: input.activeFocus ? "#6ac9b5" : "#344a45"
                ScrollView {
                    id: chatInputScroll
                    objectName: "mainChatInputScroll"
                    anchors.left: parent.left
                    anchors.leftMargin: 15
                    anchors.right: microphoneButton.left
                    anchors.rightMargin: 8
                    anchors.top: parent.top
                    anchors.topMargin: 7
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 7
                    clip: true
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    TextArea {
                        id: input
                        objectName: "mainChatInput"
                        placeholderText: "Ask Nandi"
                        color: win.foreground
                        placeholderTextColor: "#78918a"
                        font.family: "Segoe UI"
                        font.pixelSize: 14
                        wrapMode: TextEdit.Wrap
                        background: Item {}
                        Keys.onReturnPressed: function(event) {
                            if (event.modifiers & Qt.ShiftModifier) return
                            if (bridge.sendMessage(text)) text = ""
                            event.accepted = true
                        }
                        Keys.onEnterPressed: function(event) {
                            if (event.modifiers & Qt.ShiftModifier) return
                            if (bridge.sendMessage(text)) text = ""
                            event.accepted = true
                        }
                    }
                }
                IconButton {
                    id: microphoneButton
                    objectName: "microphoneToggle"
                    width: win.compact ? 32 : 38
                    anchors.right: sendButton.left
                    anchors.rightMargin: 4
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 8
                    glyph: "\uD83C\uDFA4"
                    hint: bridge.microphoneEnabled ? "Microphone on - turn off" : "Microphone off - turn on"
                    active: bridge.microphoneEnabled
                    onClicked: bridge.toggleMicrophone()
                }
                IconButton {
                    id: sendButton
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 8
                    glyph: "↑"
                    hint: "Send message"
                    active: input.text.trim().length > 0
                    enabled: input.text.trim().length > 0
                    onClicked: if (bridge.sendMessage(input.text)) input.text = ""
                }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: entrySurface.bottom
                anchors.topMargin: 11
                spacing: 12
                Rectangle {
                    id: voiceButton
                    objectName: "voiceConversationButton"
                    width: win.compact ? 114 : 135; height: 36; radius: 18
                    color: !bridge.microphoneEnabled ? "#303736" : bridge.voiceActive && !bridge.recordingActive ? "#286d5d" : "#1c3230"
                    border.color: "#3f7369"; border.width: 1
                    Text { anchors.centerIn: parent; text: !bridge.microphoneEnabled ? "Mic off" : bridge.voiceActive && !bridge.recordingActive ? "End voice" : bridge.canContinueVoice ? "Continue voice" : "Start voice"; color: win.foreground; font.family: "Segoe UI Semibold"; font.pixelSize: 12 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.toggleVoice() }
                }
                Rectangle {
                    objectName: "sendVoiceButton"
                    visible: bridge.voiceListening
                    width: win.compact ? 100 : 110; height: 36; radius: 5
                    color: "#286d5d"
                    border.color: "#3f7369"; border.width: 1
                    Text { anchors.centerIn: parent; text: "Send voice"; color: win.foreground; font.family: "Segoe UI Semibold"; font.pixelSize: 12 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.sendVoiceTurn() }
                }
                Rectangle {
                    width: win.compact ? 114 : 135; height: 36; radius: 18
                    color: bridge.recordingActive ? "#6c493a" : "#252e2b"
                    border.color: "#68594a"; border.width: 1
                    Text { anchors.centerIn: parent; text: bridge.recordingActive ? "Stop recording" : "Record note"; color: win.foreground; font.family: "Segoe UI"; font.pixelSize: 12 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.toggleRecording() }
                }
                Rectangle {
                    visible: !win.compact || !bridge.voiceListening
                    width: win.compact ? 85 : 105; height: 36; radius: 18
                    color: "#252e2b"
                    border.color: "#485650"; border.width: 1
                    Text { anchors.centerIn: parent; text: "New chat"; color: win.foreground; font.family: "Segoe UI"; font.pixelSize: 12 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.newChat() }
                }
            }
        }

        DevelopmentView {
            objectName: "developmentView"
            visible: win.developmentView
            screenActive: win.visible && win.developmentView && win.pane === ""
            anchors.top: titleBar.bottom
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: parent.bottom
            compact: win.compact
            foreground: win.foreground
            muted: win.muted
            teal: win.teal
            onBackRequested: win.developmentView = false
            onHistoryRequested: win.pane = "development_history"
        }

        Rectangle {
            anchors.fill: parent
            visible: win.pane !== ""
            color: "#b9000000"
            z: 10
            MouseArea { anchors.fill: parent; onClicked: win.pane = "" }
        }

        Rectangle {
            id: drawer
            objectName: "genieDrawer"
            width: (win.pane === "projects" || win.pane === "trading" || win.pane === "community_ai") ? frame.width : win.pane === "console" ? Math.min(980, frame.width - (win.compact ? 16 : 56)) : Math.min(410, frame.width * 0.88)
            height: win.pane === "console" ? Math.min(frame.height - titleBar.height - 24, win.compact ? frame.height * 0.72 : 470) : frame.height - titleBar.height
            y: win.pane === "console" ? frame.height - height - 14 : titleBar.height
            anchors.right: parent.right
            anchors.rightMargin: win.pane === "console" ? (frame.width - width) / 2 : 0
            opacity: 1
            visible: win.pane !== ""
            z: 11
            radius: win.pane === "console" ? 8 : 0
            color: win.pane === "console" ? "#d9142020" : "#14201f"
            border.width: 1
            border.color: "#344a43"
            clip: true

            Text {
                id: drawerTitle
                visible: win.pane !== "trading"
                anchors.left: parent.left; anchors.leftMargin: 25
                anchors.top: parent.top; anchors.topMargin: 24
                text: win.pane === "history" ? "Conversations" :
                      win.pane === "development_history" ? "Development history" :
                      win.pane === "navigation" ? "Tools" :
                      win.pane === "memory" ? "Memory" :
                      win.pane === "tasks" ? "Tasks" :
                      win.pane === "prompts" ? "Saved prompts" :
                      win.pane === "projects" ? "Project Integrations" :
                      win.pane === "trading" ? "Kuberas Lotus Trading" :
                      win.pane === "community_ai" ? "Facebook inbox" :
                      win.pane === "git_backup" ? "GitHub code backup" :
                      win.pane === "settings" ? "Settings" :
                      win.pane === "providers" ? "AI Providers / Models" :
                      win.pane === "local_models" ? "Local Models" :
                      win.pane === "console" ? "Terminal" : ""
                color: win.foreground
                font.family: "Segoe UI Semibold"
                font.pixelSize: win.pane === "console" ? 16 : 22
            }
            IconButton {
                objectName: "tasksAddButton"
                visible: win.pane === "tasks"
                anchors.left: drawerTitle.right; anchors.leftMargin: 8
                anchors.top: parent.top; anchors.topMargin: 20
                glyph: "+"; hint: "Draft task from current conversation"
                enabled: bridge.messages.length > 0
                onClicked: win.openConversationTaskDraft(-1)
            }
            IconButton {
                visible: win.pane === "console"
                anchors.right: parent.right; anchors.rightMargin: 54
                anchors.top: parent.top; anchors.topMargin: 18
                glyph: "\u232b"; hint: "Clear terminal"
                onClicked: bridge.clearConsole()
            }
            IconButton { anchors.right: parent.right; anchors.rightMargin: 16; anchors.top: parent.top; anchors.topMargin: 18; glyph: "×"; hint: "Close panel"; onClicked: win.pane = "" }
            Rectangle { visible: win.pane !== "trading"; x: 24; y: 71; width: parent.width - 48; height: 1; color: "#32443f" }

            Item {
                anchors.left: parent.left; anchors.right: parent.right
                anchors.top: parent.top; anchors.topMargin: win.pane === "trading" ? 50 : 86
                anchors.bottom: parent.bottom; anchors.bottomMargin: win.pane === "trading" ? 0 : 16

                ScrollView {
                    id: toolsNavigation
                    objectName: "toolsNavigationScroll"
                    visible: win.pane === "navigation"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    clip: true; contentWidth: availableWidth
                    Column {
                    width: toolsNavigation.availableWidth; spacing: 4
                    Repeater {
                        model: [
                            { label: "Chat", target: "chat" },
                            { label: "Facebook inbox", target: "community_ai" },
                            { label: "Development", target: "development" },
                            { label: "History", target: "history" },
                            { label: "Copy chat", target: "copy_chat" },
                            { label: "Project Integrations", target: "projects" },
                            { label: "Kuberas Lotus Trading", target: "trading" },
                            { label: "Memory", target: "memory" },
                            { label: "Tasks", target: "tasks" },
                            { label: "Saved prompts", target: "prompts" },
                            { label: "Settings", target: "settings" },
                            { label: "AI Providers / Models", target: "providers" },
                            { label: "Download Model", target: "local_models" },
                            { label: "Live console", target: "console" }
                        ]
                        delegate: Rectangle {
                            required property var modelData
                            objectName: "navigation_" + modelData.target
                            visible: (modelData.target !== "trading" || bridge.tradingAvailable) && (modelData.target !== "community_ai" || bridge.communityAiAvailable)
                            width: parent.width; height: visible ? 48 : 0
                            color: navMouse.containsMouse ? "#203430" : "transparent"
                            radius: 6
                            FacebookInboxIcon { visible: modelData.target === "community_ai"; anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter; width: 30; height: 30 }
                            Text { anchors.left: parent.left; anchors.leftMargin: modelData.target === "community_ai" ? 50 : 12; anchors.verticalCenter: parent.verticalCenter; text: modelData.label; color: win.foreground; font.pixelSize: 14 }
                            MouseArea { id: navMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { if (modelData.target === "copy_chat") { if (bridge.copyChat()) { win.chatCopied = true; copiedTimer.restart() }; return } if (modelData.target === "trading") { win.compact = false; win.developmentView = false; win.pane = "trading"; return } if (modelData.target === "prompts") bridge.refreshPrompts(); if (modelData.target === "local_models") bridge.refreshLocalModels(); if (modelData.target === "chat" || modelData.target === "development") { win.developmentView = modelData.target === "development"; win.pane = "" } else win.pane = modelData.target } }
                        }
                    }
                    }
                }

                Item {
                    visible: win.pane === "history"
                    anchors.fill: parent
                    CheckBox {
                        id: replayAudioCheck
                        objectName: "replayAudioCheck"
                        x: 22; y: 0
                        text: "Read aloud"
                        palette.text: win.foreground
                        checked: win.replayWithAudio
                        onToggled: win.replayWithAudio = checked
                    }
                    ListView {
                        anchors.left: parent.left; anchors.right: parent.right
                        anchors.top: replayAudioCheck.bottom; anchors.bottom: parent.bottom
                        anchors.leftMargin: 22; anchors.rightMargin: 22
                        model: bridge.sessions
                        clip: true; spacing: 0
                        delegate: Item {
                            required property var modelData
                            width: ListView.view.width; height: 68
                            Text { x: 4; y: 8; width: parent.width - 46; text: modelData.title; elide: Text.ElideRight; color: win.foreground; font.family: "Segoe UI Semibold"; font.pixelSize: 13 }
                            Text { x: 4; y: 34; text: modelData.date; color: win.muted; font.pixelSize: 11 }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#293a35" }
                            MouseArea { anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom; width: parent.width - 42; cursorShape: Qt.PointingHandCursor; onClicked: { bridge.selectSession(modelData.id); win.pane = "" } }
                            IconButton {
                                objectName: "replayHistoryButton"
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                width: 32; height: 32; glyph: "\u25b6"; hint: "Replay this conversation"
                                enabled: !bridge.replayActive && !bridge.readAloudBusy && !bridge.voiceActive
                                onClicked: { if (bridge.replaySession(modelData.id, win.replayWithAudio)) win.pane = "" }
                            }
                        }
                    }
                }

                ListView {
                    visible: win.pane === "development_history"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    model: bridge.developmentSessions
                    clip: true; spacing: 0
                    delegate: Item {
                        required property var modelData
                        width: ListView.view.width; height: 68
                        Text { x: 4; y: 8; width: parent.width - 8; text: modelData.title; elide: Text.ElideRight; color: win.foreground; font.family: "Segoe UI Semibold"; font.pixelSize: 13 }
                        Text { x: 4; y: 34; text: modelData.date; color: win.muted; font.pixelSize: 11 }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#293a35" }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { bridge.selectDevelopmentSession(modelData.id); win.pane = "" } }
                    }
                }

                Column {
                    visible: win.pane === "memory"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    spacing: 12
                    TextField {
                        id: memoryQuery
                        width: parent.width; height: 42
                        placeholderText: "Search memory"
                        color: win.foreground; placeholderTextColor: win.muted
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                        onAccepted: bridge.searchMemory(text)
                    }
                    ListView {
                        width: parent.width
                        height: parent.height - memoryQuery.height - 12
                        model: bridge.memoryResults
                        clip: true; spacing: 12
                        delegate: Column {
                            required property var modelData
                            width: ListView.view.width; spacing: 5
                            Text { text: modelData.kind + "  /  " + modelData.title; color: win.teal; font.family: "Segoe UI Semibold"; font.pixelSize: 11; width: parent.width; elide: Text.ElideRight }
                            Text { text: modelData.text; color: win.foreground; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 5; elide: Text.ElideRight; font.pixelSize: 12 }
                        }
                    }
                }

                Column {
                    visible: win.pane === "tasks"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    spacing: 9
                    TextField {
                        id: draftTitle
                        objectName: "conversationTaskTitle"
                        visible: win.conversationDraftOpen
                        width: parent.width; height: 39
                        placeholderText: "Task title"
                        color: win.foreground; placeholderTextColor: win.muted
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                    }
                    TextArea {
                        id: draftAction
                        objectName: "conversationTaskAction"
                        visible: win.conversationDraftOpen
                        width: parent.width; height: 72
                        placeholderText: "Next action"
                        color: win.foreground; placeholderTextColor: win.muted; wrapMode: TextEdit.Wrap
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                    }
                    TextArea {
                        id: draftContext
                        objectName: "conversationTaskContext"
                        visible: win.conversationDraftOpen
                        width: parent.width; height: 130
                        placeholderText: "Conversation context"
                        color: win.foreground; placeholderTextColor: win.muted; wrapMode: TextEdit.Wrap
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                    }
                    Row {
                        visible: win.conversationDraftOpen
                        width: parent.width; height: 37; spacing: 6
                        Button {
                            objectName: "saveConversationTaskButton"
                            width: (parent.width - 6) / 2; height: 37
                            text: win.editingTaskId ? "Save changes" : "Save task"
                            enabled: draftAction.text.trim().length > 0
                                     && (!win.editingTaskId || draftTitle.text.trim().length > 0)
                            onClicked: {
                                var saved = win.editingTaskId
                                    ? bridge.editTask(win.editingTaskId, draftTitle.text, draftAction.text, draftContext.text)
                                    : bridge.saveConversationTask(draftTitle.text, draftAction.text,
                                                                  draftContext.text, win.draftSourceSessionId,
                                                                  win.draftMessageIndex)
                                if (saved) {
                                    win.conversationDraftOpen = false
                                    win.editingTaskId = ""
                                }
                            }
                        }
                        Button {
                            objectName: "discardConversationTaskButton"
                            width: (parent.width - 6) / 2; height: 37
                            text: "Cancel"
                            onClicked: { win.conversationDraftOpen = false; win.editingTaskId = "" }
                        }
                    }
                    TextField {
                        id: taskTitle
                        visible: !win.conversationDraftOpen
                        width: parent.width; height: 39
                        placeholderText: "Task title"
                        color: win.foreground; placeholderTextColor: win.muted
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                    }
                    TextArea {
                        id: taskInstructions
                        visible: !win.conversationDraftOpen
                        width: parent.width; height: 94
                        placeholderText: "Task instructions"
                        color: win.foreground; placeholderTextColor: win.muted; wrapMode: TextEdit.Wrap
                        background: Rectangle { color: "#1c2c29"; radius: 7; border.color: "#3d5950" }
                    }
                    Row {
                        visible: !win.conversationDraftOpen
                        width: parent.width; height: 37; spacing: 6
                        Button {
                            objectName: "saveTaskButton"
                            width: (parent.width - 12) / 3; height: 37
                            text: "Save task"
                            enabled: taskInstructions.text.trim().length > 0
                            onClicked: if (bridge.saveTask(taskTitle.text, taskInstructions.text)) { taskTitle.clear(); taskInstructions.clear() }
                        }
                        Button {
                            width: (parent.width - 12) / 3; height: 37
                            text: "Queue task"
                            enabled: taskInstructions.text.trim().length > 0
                            onClicked: if (bridge.queueTask(taskTitle.text, taskInstructions.text)) { taskTitle.clear(); taskInstructions.clear() }
                        }
                        Button {
                            objectName: "runAllTasksButton"
                            width: (parent.width - 12) / 3; height: 37
                            text: "Run all"
                            enabled: bridge.tasks.some(function(task) { return task.status === "draft" })
                            onClicked: bridge.runAllSavedTasks()
                        }
                    }
                    Row {
                        width: parent.width; height: 32; spacing: 6
                        Button { objectName: "activeTasksButton"; text: "Active tasks"; highlighted: !win.showArchivedTasks; onClicked: win.showArchivedTasks = false }
                        Button { objectName: "archivedTasksButton"; text: "Archived tasks"; highlighted: win.showArchivedTasks; onClicked: win.showArchivedTasks = true }
                    }
                    Text {
                        visible: (win.showArchivedTasks ? bridge.archivedTasks : bridge.tasks).length === 0
                        width: parent.width; height: visible ? 18 : 0
                        text: win.showArchivedTasks ? "No archived tasks" : "No active tasks"
                        color: win.muted; font.pixelSize: 12
                    }
                    ListView {
                        width: parent.width; height: Math.max(80, parent.height - (win.conversationDraftOpen ? 361 : 250))
                        model: win.showArchivedTasks ? bridge.archivedTasks : bridge.tasks; clip: true; spacing: 6
                        delegate: Item {
                            required property var modelData
                            width: ListView.view.width; height: 79
                            Text { x: 0; y: 5; width: parent.width - taskActions.width - 8; text: modelData.title; color: win.foreground; elide: Text.ElideRight; font.pixelSize: 13; font.family: "Segoe UI Semibold" }
                            Text { objectName: "taskStatusLabel"; x: 0; y: 29; text: modelData.status === "draft" ? "TO DO" : modelData.status.toUpperCase(); color: modelData.status === "failed" ? "#ed806f" : win.teal; font.pixelSize: 10 }
                            Text { x: 0; y: 47; width: parent.width - taskActions.width - 8; text: modelData.summary; color: win.muted; elide: Text.ElideRight; font.pixelSize: 11 }
                            Row {
                                id: taskActions
                                anchors.right: parent.right; y: 25; spacing: 4
                                IconButton {
                                    objectName: "copyTaskButton"
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u2398"; hint: "Copy task and result"
                                    onClicked: bridge.copyTask(modelData.id)
                                }
                                IconButton {
                                    objectName: "editTaskButton"
                                    visible: !win.showArchivedTasks && modelData.status === "draft"
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u270e"; hint: "Edit saved task"
                                    onClicked: win.openSavedTaskEdit(modelData)
                                }
                                IconButton {
                                    objectName: "runTaskButton"
                                    visible: !win.showArchivedTasks && modelData.status === "draft"
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u25b6"; hint: "Run saved task"
                                    onClicked: bridge.runTask(modelData.id)
                                }
                                IconButton {
                                    objectName: "planDevelopmentTaskButton"
                                    visible: !win.showArchivedTasks && modelData.status === "draft"
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u2699"; hint: "Plan for Development (approval required)"
                                    onClicked: bridge.planTaskForDevelopment(modelData.id)
                                }
                                IconButton {
                                    visible: !win.showArchivedTasks && (modelData.status === "draft" || modelData.status === "pending")
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u00d7"; hint: "Cancel task"
                                    onClicked: bridge.cancelTask(modelData.id)
                                }
                                IconButton {
                                    objectName: "archiveTaskButton"
                                    visible: !win.showArchivedTasks && modelData.status !== "running"
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u2193"; hint: "Archive task"
                                    onClicked: bridge.archiveTask(modelData.id)
                                }
                                IconButton {
                                    objectName: "restoreTaskButton"
                                    visible: win.showArchivedTasks
                                    width: 28; height: 28; radius: 4
                                    glyph: "\u21b6"; hint: "Restore task"
                                    onClicked: bridge.restoreTask(modelData.id)
                                }
                            }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#293a35" }
                        }
                    }
                }

                Column {
                    visible: win.pane === "prompts"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    spacing: 8
                    Row {
                        spacing: 8
                        Button { objectName: "activePromptsButton"; text: "Saved prompts"; highlighted: !win.showArchivedPrompts; onClicked: win.showArchivedPrompts = false }
                        Button { objectName: "archivedPromptsButton"; text: "Archived prompts"; highlighted: win.showArchivedPrompts; onClicked: win.showArchivedPrompts = true }
                        Button { objectName: "addPromptButton"; visible: !win.showArchivedPrompts; text: "Add prompt"; onClicked: addPromptDialog.open() }
                    }
                    Label {
                        visible: (win.showArchivedPrompts ? bridge.archivedPrompts : bridge.prompts).length === 0
                        text: win.showArchivedPrompts ? "No archived prompts" : "No saved prompts"
                        color: win.muted
                    }
                    ListView {
                        width: parent.width; height: parent.height - y
                        model: win.showArchivedPrompts ? bridge.archivedPrompts : bridge.prompts; clip: true; spacing: 12
                        delegate: Item {
                            required property var modelData
                            width: ListView.view.width; height: 99
                            Text { x: 0; y: 3; width: parent.width; text: modelData.title; color: win.foreground; font.family: "Segoe UI Semibold"; font.pixelSize: 13; elide: Text.ElideRight }
                            Text { x: 0; y: 29; width: parent.width; text: modelData.text; color: win.muted; font.pixelSize: 11; maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight }
                            Text { x: 0; y: 72; text: modelData.status; color: win.teal; font.pixelSize: 10 }
                            Button {
                                objectName: "archivePromptButton"
                                anchors.right: parent.right; anchors.rightMargin: win.showArchivedPrompts ? 0 : 70
                                y: 64; height: 30; text: win.showArchivedPrompts ? "Restore" : "Archive"
                                onClicked: win.showArchivedPrompts ? bridge.restorePrompt(modelData.id) : bridge.archivePrompt(modelData.id)
                            }
                            Button {
                                objectName: "editPromptButton"
                                visible: !win.showArchivedPrompts
                                anchors.right: parent.right; anchors.rightMargin: 150
                                y: 64; height: 30; text: "Edit"
                                onClicked: {
                                    win.editingPromptId = modelData.id
                                    promptEditor.text = modelData.text
                                    editPromptDialog.open()
                                    promptEditor.forceActiveFocus()
                                }
                            }
                            Text { visible: !win.showArchivedPrompts; anchors.right: parent.right; y: 71; text: "Queue"; color: win.teal; font.family: "Segoe UI Semibold"; font.pixelSize: 12
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.queuePrompt(modelData.id) }
                            }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#293a35" }
                        }
                    }
                }

                ScrollView {
                    id: memorySettingsScroll
                    visible: win.pane === "settings"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    clip: true
                    contentWidth: availableWidth
                    Column {
                    width: memorySettingsScroll.availableWidth
                    spacing: 17
                    Text {
                        width: parent.width; wrapMode: Text.Wrap
                        text: "MEMORY BACKUP · E:/GenieBackups\nNightly at midnight (Bangladesh time), while Nandi is open.\n" + bridge.backupStatus
                        color: win.muted; font.pixelSize: 11
                    }
                    Row {
                        spacing: 10
                        Button { objectName: "backupNowButton"; text: "Back up now"; onClicked: bridge.backupMemory() }
                        Button { objectName: "openBackupFolderButton"; text: "Open backup folder"; onClicked: bridge.openBackupFolder() }
                    }
                    Row {
                        spacing: 10
                        Button { objectName: "restoreBackupButton"; text: "Restore backup…"; onClicked: restoreBackupDialog.open() }
                        Button { objectName: "restartNandiButton"; text: "Restart Nandi"; onClicked: bridge.restartNandi() }
                    }
                    Button {
                        objectName: "gitBackupSettingsButton"; text: "GitHub code backup"
                        onClicked: { win.pane = "git_backup"; bridge.refreshDevelopmentProjects() }
                    }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "Project Integrations"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.pane = "projects" }
                    }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "AI Providers / Models"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.pane = "providers" }
                    }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "Download Model"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { win.pane = "local_models"; bridge.refreshLocalModels() } }
                    }
                    Text { text: "LANGUAGE"; color: win.muted; font.pixelSize: 10; font.family: "Segoe UI Semibold" }
                    ComboBox {
                        width: parent.width; model: ["Auto", "English", "Bengali"]
                        currentIndex: model.indexOf(bridge.language)
                        onActivated: bridge.setLanguage(currentText)
                    }
                    Text { text: "MICROPHONE"; color: win.muted; font.pixelSize: 10; font.family: "Segoe UI Semibold" }
                    ComboBox {
                        width: parent.width; model: bridge.microphones
                        textRole: "label"; valueRole: "id"
                        currentIndex: indexOfValue(bridge.microphoneIndex)
                        onActivated: bridge.setMicrophone(currentValue)
                    }
                    Rectangle { width: parent.width; height: 1; color: "#344a43" }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "Open Voice Memory"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bridge.openVoiceMemory() }
                    }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "Change Password"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: changePasswordDialog.open() }
                    }
                    Rectangle {
                        width: parent.width; height: 43; radius: 7; color: "#1d302c"
                        Text { anchors.centerIn: parent; text: "Live console"; color: win.foreground; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.pane = "console" }
                    }
                }

                    }

                GitBackupView {
                    visible: win.pane === "git_backup"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                }

                CommunityAiView {
                    visible: win.pane === "community_ai"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    onDevelopmentRequested: { win.developmentView = true; win.pane = "" }
                }
                ProjectIntegrationsView {
                    onBrowserRequested: browserChat.start()
                    visible: win.pane === "projects"
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 22
                    onDevelopmentRequested: { win.developmentView = true; win.pane = "" }
                    onTradingRequested: { win.compact = false; win.pane = "trading" }
                }
                TradingView {
                    visible: win.pane === "trading"
                    anchors.fill: parent
                    controller: bridge.trading
                }
                ProvidersView {
                    visible: win.pane === "providers"
                    anchors.fill: parent
                    anchors.leftMargin: 20; anchors.rightMargin: 20
                }

                LocalModelsView {
                    visible: win.pane === "local_models"
                    anchors.fill: parent
                    anchors.leftMargin: 20; anchors.rightMargin: 20
                }

                Item {
                    visible: win.pane === "console"
                    anchors.fill: parent
                    anchors.leftMargin: 20; anchors.rightMargin: 20
                    Rectangle {
                        id: liveDot
                        width: 7; height: 7; radius: 4
                        anchors.top: parent.top; anchors.topMargin: 6
                        color: win.teal
                    }
                    Text {
                        anchors.left: liveDot.right; anchors.leftMargin: 9
                        anchors.verticalCenter: liveDot.verticalCenter
                        text: "LIVE  /  NANDI ACTIVITY"
                        color: win.muted
                        font.family: "Consolas"; font.pixelSize: 10
                    }
                    ListView {
                        id: consoleList
                        objectName: "genieConsoleList"
                        anchors.top: parent.top; anchors.topMargin: 30
                        anchors.bottom: parent.bottom
                        anchors.left: parent.left; anchors.right: parent.right
                        model: bridge.consoleLines
                        clip: true; spacing: 3
                        onCountChanged: Qt.callLater(function() { consoleList.positionViewAtEnd() })
                        delegate: Item {
                            required property int index
                            required property var modelData
                            width: ListView.view.width
                            height: consoleText.implicitHeight + 15
                            Rectangle { anchors.fill: parent; radius: 4; color: index % 2 ? "#281a2c2c" : "transparent" }
                            Rectangle {
                                x: 0; y: 5; width: 2; height: parent.height - 10
                                color: modelData.level === "ERROR" || modelData.level === "CRITICAL" ? "#ef927e" :
                                       modelData.level === "WARNING" ? "#e6bf78" : "#4ebda6"
                            }
                            Text {
                                id: consoleText
                                x: 10; y: 6; width: parent.width - 18
                                text: modelData.time + "  " + modelData.level + "  " + modelData.message
                                color: modelData.level === "ERROR" || modelData.level === "CRITICAL" ? "#f2ad9f" :
                                       modelData.level === "WARNING" ? "#f0d298" : "#c7ded5"
                                wrapMode: Text.WrapAnywhere
                                font.family: "Consolas"; font.pixelSize: 11; lineHeight: 1.22
                            }
                        }
                    }
                }
            }
        }

        Rectangle {
            visible: bridge.errorText.length > 0
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: win.compact ? 16 : 190
            anchors.rightMargin: win.compact ? 16 : 190
            anchors.bottom: composer.top; anchors.bottomMargin: 12
            height: errorMessage.implicitHeight + 22
            radius: 8; color: "#49302d"; border.color: "#b67161"; z: 20
            Text { id: errorMessage; x: 14; y: 11; width: parent.width - 52; text: bridge.errorText; color: "#ffe7db"; font.pixelSize: 12; wrapMode: Text.Wrap }
            Text { anchors.right: parent.right; anchors.rightMargin: 13; anchors.verticalCenter: parent.verticalCenter; text: "×"; color: "#ffe7db"; font.pixelSize: 18
                MouseArea { anchors.fill: parent; onClicked: bridge.clearError() }
            }
        }
    }
}
