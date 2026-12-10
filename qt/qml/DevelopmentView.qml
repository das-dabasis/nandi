import QtQuick
import QtQuick.Controls

Item {
    id: view
    function submitRequest() {
        publishScreen()
        if (bridge.sendDevelopmentRequest(requestInput.text)) requestInput.clear()
    }
    function runQueuedTask(taskId) {
        if (bridge.runDevelopmentTask(taskId)) queueDialog.close()
    }
    function publishScreen() {
        var active = view.screenActive
        var tasks = []
        var controls = []
        var labels = []
        var selected = null
        var feedError = ""
        function control(label, item, shown) {
            controls.push({label: label, visible: active && shown && item.visible,
                           enabled: active && shown && item.visible && item.enabled})
        }
        function collectControls(item) {
            if (!item || !item.visible) return
            var label = ""
            if (item === runButton)
                label = "Run button (" + runButton.text + ")"
            else if (item instanceof Button)
                label = item.text
            else if (item instanceof ComboBox)
                label = "Project selector"
            else if (item === criteriaInput)
                label = "Completion criteria"
            else if (item === priorityInput)
                label = "Priority"
            else if (item === necessityInput)
                label = "Necessity"
            else if (item === valueInput)
                label = "Value"
            else if (item === urgencyInput)
                label = "Urgency"
            else if (item === effortInput)
                label = "Effort"
            else if (item instanceof TextField || item instanceof TextArea)
                label = item.placeholderText
            else if (item.hint !== undefined)
                label = item.hint
            if (label)
                control(label, item, true)
            if (item instanceof Text && item.text && labels.indexOf(item.text) < 0)
                labels.push(item.text)
            if (item.children) {
                for (var i = 0; i < item.children.length; ++i)
                    collectControls(item.children[i])
            }
        }
        try {
            if (active) {
                labels.push("Development")
                labels.push(projectChoice.text)
                if (queueDialog.visible) {
                    var rows = view.showArchivedTasks ? bridge.archivedDevelopmentTasks : bridge.developmentTasks
                    for (var j = 0; j < rows.length; ++j)
                        tasks.push({title: rows[j].title, status: rows[j].status})
                    labels.push(queueDialog.title)
                    collectControls(queueDialog.contentItem)
                }
                if (taskDialog.visible && view.selectedTask)
                    labels.push("Task details: " + view.selectedTask.title)
                if (renameTaskDialog.visible && view.selectedTask)
                    labels.push("Rename task: " + view.selectedTask.title)
                if (taskDialog.visible)
                    collectControls(taskDialog.contentItem)
                if (renameTaskDialog.visible)
                    collectControls(renameTaskDialog.contentItem)
                if (view.selectedTask) {
                    var allTasks = bridge.allDevelopmentTasks
                    for (var k = 0; k < allTasks.length; ++k) {
                        if (allTasks[k].id === view.selectedTask.id) {
                            selected = {title: allTasks[k].title, status: allTasks[k].status}
                            break
                        }
                    }
                }
                collectControls(header)
                collectControls(composer)
                collectControls(activityPanel)
            }
        } catch (error) {
            tasks = []
            controls = []
            labels = []
            selected = null
            feedError = String(error)
        }
        bridge.updateDevelopmentScreen({visible: active, status: bridge.developmentBusy ? "RUNNING" : "READY",
            selected_task: selected,
            tasks: tasks, controls: controls, labels: labels, loading: false, error: feedError})
    }
    Timer { interval: 200; running: true; repeat: true; onTriggered: view.publishScreen() }
    property bool compact: false
    property bool screenActive: visible
    property color foreground: "#e5f1ec"
    property color muted: "#89a39d"
    property color teal: "#79e2ca"
    property bool activityOpen: !compact
    property var selectedTask: null
    onScreenActiveChanged: publishScreen()
    onSelectedTaskChanged: publishScreen()
    property bool showArchivedTasks: false
    property string projectLabel: {
        var items = bridge.developmentProjects
        for (var i = 0; i < items.length; ++i)
            if (items[i].id === bridge.selectedDevelopmentProject) return items[i].name
        return "Projects"
    }
    signal backRequested()
    signal historyRequested()

    Connections {
        target: bridge
        function onDevelopmentTranscriptReady(text) {
            requestInput.text = requestInput.text.trim().length > 0
                ? requestInput.text + " " + text : text
            requestInput.forceActiveFocus()
        }
    }


    Rectangle {
        id: header
        width: parent.width
        height: view.compact ? 108 : 76
        color: "#14201f"
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#30433d" }
        IconButton {
            id: backButton
            visible: view.compact
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            glyph: "\u2190"; hint: "Back to chat"
            onClicked: view.backRequested()
        }
        Text {
            id: title
            anchors.left: view.compact ? backButton.right : parent.left
            anchors.leftMargin: view.compact ? 8 : 32
            anchors.verticalCenter: parent.verticalCenter
            text: "Development"
            color: view.foreground
            font.family: "Segoe UI Semibold"
            font.pixelSize: view.compact ? 17 : 22
        }
        Text {
            visible: !view.compact
            anchors.left: addProjectButton.right; anchors.leftMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            text: bridge.developmentBusy ? "RUNNING" : "READY"
            color: bridge.developmentBusy ? "#e6bf78" : view.teal
            font.family: "Consolas"; font.pixelSize: 11
        }
        Row {
            id: headerTools
            anchors.right: parent.right
            anchors.rightMargin: view.compact ? 12 : 26
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            IconButton {
                objectName: "developmentQueueButton"
                glyph: "\u2637"; hint: "Development task queue"
                onClicked: queueDialog.open()
            }
            IconButton {
                objectName: "copyDevelopmentChatButton"
                glyph: "\u2398"; hint: "Copy all Development chat"
                enabled: bridge.developmentMessages.length > 0
                onClicked: bridge.copyDevelopmentChat()
            }
            IconButton { glyph: "\u25b7"; hint: "Development history"; onClicked: view.historyRequested() }
            IconButton {
                glyph: "\u2637"; hint: "Development activity"
                active: view.activityOpen
                onClicked: view.activityOpen = !view.activityOpen
            }
            IconButton {
                glyph: "+"; hint: "New development chat"
                enabled: !bridge.developmentBusy
                onClicked: bridge.newDevelopmentChat()
            }
        }
        Button {
            id: projectChoice
            objectName: "developmentProjectChoice"
            anchors.left: view.compact ? parent.left : title.right
            anchors.leftMargin: view.compact ? 16 : 20
            anchors.right: view.compact ? addProjectButton.left : undefined
            anchors.rightMargin: 6
            anchors.top: view.compact ? parent.top : undefined
            anchors.topMargin: view.compact ? 65 : 0
            anchors.verticalCenter: view.compact ? undefined : parent.verticalCenter
            width: view.compact ? undefined : Math.min(280, view.width * 0.25)
            height: 34
            enabled: !bridge.developmentBusy
            text: view.projectLabel + "  ▾"
            contentItem: Text { text: projectChoice.text; color: view.foreground; font.pixelSize: 12; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
            onClicked: projectList.open()
            background: Rectangle { color: "#253632"; radius: 5; border.color: "#4a675b" }
        }
        IconButton {
            id: addProjectButton
            anchors.left: view.compact ? undefined : projectChoice.right
            anchors.leftMargin: view.compact ? 0 : 6
            anchors.right: view.compact ? parent.right : undefined
            anchors.rightMargin: view.compact ? 14 : 0
            anchors.top: view.compact ? parent.top : undefined
            anchors.topMargin: view.compact ? 63 : 0
            anchors.verticalCenter: view.compact ? undefined : parent.verticalCenter
            glyph: "\u2295"; hint: "Add local project"
            enabled: !bridge.developmentBusy
            onClicked: projectDialog.open()
        }
    }

    Popup {
        id: projectList
        parent: view
        x: projectChoice.x
        y: view.compact ? 101 : 60
        width: Math.min(projectChoice.width, view.width - 24)
        height: Math.min(320, projectRepeater.implicitHeight + 16)
        padding: 8
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: ScrollView {
            clip: true
            ScrollBar.vertical.policy: ScrollBar.AsNeeded
            Column {
                width: projectList.availableWidth
                spacing: 4
                Repeater {
                    id: projectRepeater
                    model: bridge.developmentProjects
                    delegate: Row {
                        required property var modelData
                        width: parent.width
                        spacing: 5
                        Button {
                            width: parent.width - (modelData.id === "genie" ? 0 : 38)
                            height: 36
                            text: modelData.name + (modelData.id === bridge.selectedDevelopmentProject ? "  ✓" : "")
                            onClicked: { bridge.selectDevelopmentProject(modelData.id); projectList.close() }
                            background: Rectangle { color: modelData.id === bridge.selectedDevelopmentProject ? "#304b42" : "#253632"; radius: 4 }
                        }
                        Button {
                            visible: modelData.id !== "genie"
                            width: visible ? 33 : 0
                            height: 36
                            text: "×"
                            enabled: !bridge.developmentBusy
                            ToolTip.visible: hovered
                            ToolTip.text: "Remove project from Nandi"
                            onClicked: {
                                if (bridge.removeDevelopmentProject(modelData.id)) projectList.close()
                            }
                            background: Rectangle { color: parent.hovered ? "#693d38" : "#352c2b"; radius: 4 }
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: queueDialog
        objectName: "developmentQueueDialog"
        parent: view
        anchors.centerIn: parent
        modal: true
        title: view.showArchivedTasks ? "Archived tasks" : "Development queue"
        width: Math.min(740, view.width - 20)
        height: Math.min(630, view.height - 20)
        standardButtons: Dialog.Close
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: ScrollView {
            clip: true
            Column {
                width: queueDialog.availableWidth - 12
                spacing: 12
                TextField {
                    width: parent.width
                    placeholderText: "Available tokens (0 if unknown)"
                    color: view.foreground
                    validator: IntValidator { bottom: 0 }
                    onEditingFinished: bridge.setDevelopmentAvailableTokens(Number(text || "0"))
                }
                Row {
                    width: parent.width; height: 36; spacing: 6
                    Button {
                        objectName: "activeDevelopmentTasksButton"
                        width: (parent.width - 6) / 2; height: parent.height
                        text: "Active tasks"
                        highlighted: !view.showArchivedTasks
                        onClicked: view.showArchivedTasks = false
                    }
                    Button {
                        objectName: "archivedDevelopmentTasksButton"
                        width: (parent.width - 6) / 2; height: parent.height
                        text: "Archived tasks"
                        highlighted: view.showArchivedTasks
                        onClicked: view.showArchivedTasks = true
                    }
                }
                Text {
                    width: parent.width
                    visible: view.showArchivedTasks ? bridge.archivedDevelopmentTasks.length === 0
                                                    : bridge.developmentTasks.length === 0
                    text: view.showArchivedTasks ? "No archived tasks" : "No active tasks"
                    color: view.muted
                }
                Repeater {
                    objectName: "developmentTaskList"
                    model: view.showArchivedTasks ? bridge.archivedDevelopmentTasks : bridge.developmentTasks
                    delegate: Rectangle {
                        required property var modelData
                        width: parent.width
                        height: taskColumn.implicitHeight + 18
                        color: "#253632"; radius: 5; border.color: "#4a675b"
                        Column {
                            id: taskColumn
                            x: 10; y: 9; width: parent.width - 20; spacing: 5
                            Text { text: modelData.title; width: parent.width; wrapMode: Text.Wrap; color: view.foreground; font.pixelSize: 13 }
                            Text {
                                text: (modelData.archived_at ? "ARCHIVED · " : "") + modelData.status.toUpperCase() + "  |  P" + modelData.priority +
                                      "  Necessity " + modelData.necessity + "  Value " + modelData.expected_value + "  Urgency " + modelData.urgency +
                                      "  Effort " + modelData.effort + "  Tokens ~" + modelData.estimated_tokens
                                width: parent.width; wrapMode: Text.Wrap; color: view.teal; font.pixelSize: 11
                            }
                            Text {
                                text: modelData.execution_rank ? "Queue #" + modelData.execution_rank + "  |  " + modelData.recommendation : modelData.recommendation
                                width: parent.width; wrapMode: Text.Wrap; color: view.muted; font.pixelSize: 11
                            }
                            Text {
                                visible: !!modelData.active_session
                                text: modelData.active_session ? "Active session started " + modelData.active_session.started_at : ""
                                width: parent.width; wrapMode: Text.Wrap; color: "#e6bf78"; font.pixelSize: 11
                            }
                            Text { text: "Next: " + modelData.next_step; width: parent.width; wrapMode: Text.Wrap; color: view.foreground; font.pixelSize: 11 }
                            Text { visible: !!modelData.blockers; text: "Blocker: " + modelData.blockers; width: parent.width; wrapMode: Text.Wrap; color: "#ed806f"; font.pixelSize: 11 }
                            Text { visible: !!modelData.verified_results; text: "Verified: " + modelData.verified_results; width: parent.width; wrapMode: Text.Wrap; color: view.teal; font.pixelSize: 11 }
                            Flow {
                                width: parent.width; spacing: 5
                                Button { text: "Details"; onClicked: { view.selectedTask = modelData; taskDialog.open() } }
                                Button {
                                    objectName: "renameDevelopmentTaskButton"
                                    text: "Rename"
                                    visible: !modelData.archived_at
                                    onClicked: { view.selectedTask = modelData; renameTaskDialog.open() }
                                }
                                Button { text: "Approve"; visible: !modelData.archived_at && (modelData.status === "idea" || modelData.status === "deferred"); onClicked: bridge.changeDevelopmentTask(modelData.id, "approve") }
                                Button {
                                    objectName: "runDevelopmentTaskButton"
                                    text: "Run"
                                    visible: !modelData.archived_at && modelData.status === "approved"
                                    enabled: visible && modelData.eligible && !bridge.developmentBusy
                                    onClicked: view.runQueuedTask(modelData.id)
                                }
                                Button { text: "Pause"; visible: !modelData.archived_at && (modelData.status === "approved" || modelData.status === "running"); onClicked: bridge.changeDevelopmentTask(modelData.id, "pause") }
                                Button { text: "Resume"; visible: !modelData.archived_at && modelData.status === "paused"; onClicked: bridge.changeDevelopmentTask(modelData.id, "resume") }
                                Button { text: "Continue"; visible: !modelData.archived_at && modelData.status === "needs_review"; onClicked: bridge.changeDevelopmentTask(modelData.id, "approve") }
                                Button { text: "Defer"; visible: !modelData.archived_at && (modelData.status === "idea" || modelData.status === "approved"); onClicked: bridge.changeDevelopmentTask(modelData.id, "defer") }
                                Button { text: "Cancel"; visible: !modelData.archived_at && modelData.status !== "complete" && modelData.status !== "cancelled" && modelData.status !== "running"; onClicked: bridge.changeDevelopmentTask(modelData.id, "cancel") }
                                Button { text: "Archive"; visible: !modelData.archived_at && modelData.status !== "running" && !modelData.active_session; onClicked: bridge.changeDevelopmentTask(modelData.id, "archive") }
                                Button { text: "Restore"; visible: !!modelData.archived_at; onClicked: bridge.changeDevelopmentTask(modelData.id, "restore") }
                                Button { text: "Up"; visible: !modelData.archived_at; onClicked: bridge.moveDevelopmentTask(modelData.id, -1) }
                                Button { text: "Down"; visible: !modelData.archived_at; onClicked: bridge.moveDevelopmentTask(modelData.id, 1) }
                            }
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: renameTaskDialog
        objectName: "renameDevelopmentTaskDialog"
        parent: view
        anchors.centerIn: parent
        modal: true
        title: "Rename task"
        width: Math.min(420, view.width - 24)
        standardButtons: Dialog.Cancel
        onOpened: {
            titleInput.text = view.selectedTask ? view.selectedTask.title : ""
            titleInput.selectAll()
            titleInput.forceActiveFocus()
        }
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: Column {
            spacing: 10
            TextField {
                id: titleInput
                objectName: "developmentTaskTitleInput"
                width: renameTaskDialog.width - 36
                placeholderText: "Task title"
                color: view.foreground; placeholderTextColor: view.muted
                onAccepted: {
                    if (view.selectedTask && text.trim().length > 0 &&
                            bridge.renameDevelopmentTask(view.selectedTask.id, text))
                        renameTaskDialog.close()
                }
            }
            Button {
                id: saveTitle
                text: "Save title"
                enabled: titleInput.text.trim().length > 0
                onClicked: {
                    if (view.selectedTask && bridge.renameDevelopmentTask(view.selectedTask.id, titleInput.text))
                        renameTaskDialog.close()
                }
            }
        }
    }

    Dialog {
        id: taskDialog
        objectName: "developmentTaskDetailsDialog"
        parent: view
        anchors.centerIn: parent
        modal: true
        title: "Task details"
        width: Math.min(520, view.width - 20)
        height: Math.min(570, view.height - 20)
        standardButtons: Dialog.Close
        onOpened: {
            if (!view.selectedTask) return
            criteriaInput.text = view.selectedTask.criteria
            priorityInput.value = view.selectedTask.priority
            necessityInput.value = view.selectedTask.necessity
            valueInput.value = view.selectedTask.expected_value
            urgencyInput.value = view.selectedTask.urgency
            effortInput.value = view.selectedTask.effort
            tokenInput.text = String(view.selectedTask.estimated_tokens)
            dependenciesInput.text = view.selectedTask.dependencies.join(", ")
            verificationInput.text = ""
        }
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: ScrollView {
            clip: true
            Column {
                width: taskDialog.availableWidth - 12; spacing: 8
                Text { text: "Goal"; color: view.foreground }
                Text { text: view.selectedTask ? view.selectedTask.goal : ""; width: parent.width; wrapMode: Text.Wrap; color: view.muted }
                Text { text: "Completion criteria"; color: view.foreground }
                TextArea { id: criteriaInput; width: parent.width; height: 60; wrapMode: TextEdit.Wrap; color: view.foreground }
                Row { spacing: 8; Text { text: "Priority"; color: view.foreground } SpinBox { id: priorityInput; from: 1; to: 5 } }
                Row { spacing: 8; Text { text: "Necessity"; color: view.foreground } SpinBox { id: necessityInput; from: 1; to: 5 } }
                Row { spacing: 8; Text { text: "Value"; color: view.foreground } SpinBox { id: valueInput; from: 1; to: 5 } }
                Row { spacing: 8; Text { text: "Urgency"; color: view.foreground } SpinBox { id: urgencyInput; from: 1; to: 5 } }
                Row { spacing: 8; Text { text: "Effort"; color: view.foreground } SpinBox { id: effortInput; from: 1; to: 5 } }
                TextField { id: tokenInput; width: parent.width; placeholderText: "Estimated tokens (0 if unknown)"; color: view.foreground; validator: IntValidator { bottom: 0 } }
                TextField { id: dependenciesInput; width: parent.width; placeholderText: "Dependency task IDs, comma separated"; color: view.foreground }
                Button {
                    text: "Save planning"
                    enabled: view.selectedTask && !view.selectedTask.archived_at && view.selectedTask.status !== "running"
                    onClicked: if (bridge.configureDevelopmentTask(view.selectedTask.id, criteriaInput.text,
                        priorityInput.value, necessityInput.value, valueInput.value, urgencyInput.value, effortInput.value,
                        Number(tokenInput.text || "0"), dependenciesInput.text)) taskDialog.close()
                }
                Text { text: "Session history"; color: view.foreground }
                Repeater {
                    model: view.selectedTask ? bridge.developmentTaskHistory(view.selectedTask.id) : []
                    delegate: Text {
                        required property var modelData
                        width: parent.width; wrapMode: Text.Wrap; color: view.muted; font.pixelSize: 11
                        text: modelData.started_at + " | " + modelData.status + "\n" +
                              "Investigated: " + modelData.investigated + "\nChanges: " + modelData.changes +
                              "\nTests: " + modelData.tests + "\nBlockers: " + modelData.blockers +
                              "\nNext: " + modelData.next_step + "\nResult: " + modelData.result
                    }
                }
                TextField { id: verificationInput; width: parent.width; visible: view.selectedTask && !view.selectedTask.archived_at && view.selectedTask.status === "needs_review"; placeholderText: "Verified result and tests"; color: view.foreground }
                Button { text: "Mark verified"; visible: view.selectedTask && !view.selectedTask.archived_at && view.selectedTask.status === "needs_review"; enabled: verificationInput.text.trim().length > 0; onClicked: { if (bridge.verifyDevelopmentTask(view.selectedTask.id, verificationInput.text)) taskDialog.close() } }
            }
        }
    }

    Dialog {
        id: projectDialog
        title: "Add local project"
        modal: true
        anchors.centerIn: parent
        width: Math.min(460, view.width - 24)
        standardButtons: Dialog.Cancel
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: Column {
            spacing: 10
            TextField {
                id: projectPath
                width: projectDialog.width - 36
                placeholderText: "Project folder path"
                color: view.foreground; placeholderTextColor: view.muted
                background: Rectangle { color: "#253632"; radius: 5; border.color: "#4a675b" }
                onAccepted: if (bridge.addDevelopmentProject(text)) { text = ""; projectDialog.close() }
            }
            Button {
                text: "Add project"
                enabled: projectPath.text.trim().length > 0
                onClicked: if (bridge.addDevelopmentProject(projectPath.text)) { projectPath.clear(); projectDialog.close() }
            }
        }
    }

    Popup {
        id: soundMenu
        objectName: "developmentSoundDialog"
        parent: view
        z: 6
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        width: 222
        padding: 8
        x: Math.max(12, Math.min(view.width - width - 12,
                                soundManagement.mapToItem(view, 0, 0).x + soundManagement.width - width))
        y: Math.max(8, Math.min(view.height - height - 8,
                               soundManagement.mapToItem(view, 0, 0).y - height - 8))
        background: Rectangle { color: "#1b2929"; radius: 7; border.color: "#4a675b" }
        contentItem: Column {
            spacing: 4
            Button {
                id: recordingFolderAction
                objectName: "openDevelopmentRecordingFolderButton"
                width: soundMenu.availableWidth; height: 36
                text: "Open recording folder"
                onClicked: { bridge.openDevelopmentRecordingFolder(); soundMenu.close() }
                background: Rectangle { radius: 5; color: recordingFolderAction.hovered ? "#304b42" : "#253632" }
                contentItem: Text { text: recordingFolderAction.text; color: view.foreground; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 10 }
            }
            Button {
                id: playRawAction
                objectName: "playDevelopmentRawButton"
                width: soundMenu.availableWidth; height: 36
                text: "Play raw"
                onClicked: { bridge.playDevelopmentRecording("raw"); soundMenu.close() }
                background: Rectangle { radius: 5; color: playRawAction.hovered ? "#304b42" : "#253632" }
                contentItem: Text { text: playRawAction.text; color: view.foreground; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 10 }
            }
            Button {
                id: playPreparedAction
                objectName: "playDevelopmentPreparedButton"
                width: soundMenu.availableWidth; height: 36
                text: "Play prepared"
                onClicked: { bridge.playDevelopmentRecording("prepared"); soundMenu.close() }
                background: Rectangle { radius: 5; color: playPreparedAction.hovered ? "#304b42" : "#253632" }
                contentItem: Text { text: playPreparedAction.text; color: view.foreground; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 10 }
            }
        }
    }

    DevelopmentTimeline {
        id: messages
        objectName: "developmentMessageList"
        anchors.top: header.bottom
        anchors.bottom: composer.top
        anchors.left: parent.left
        anchors.right: view.activityOpen && !view.compact ? activityPanel.left : parent.right
        anchors.leftMargin: view.compact ? 20 : 60
        anchors.rightMargin: view.compact ? 20 : 40
        anchors.topMargin: 18; anchors.bottomMargin: 12
        model: bridge.developmentMessages
        clip: true; spacing: 20
        delegate: Column {
            required property var modelData
            width: ListView.view.width - messages.scrollbarGutter
            spacing: 7
            Row {
                height: 28
                spacing: 6
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.speaker === "assistant" ? "NANDI / DEVELOPMENT" : "YOU"
                    color: modelData.speaker === "assistant" ? view.teal : view.muted
                    font.family: "Segoe UI Semibold"; font.pixelSize: 10
                }
                IconButton {
                    objectName: "developmentReadMessageButton"
                    width: 28; height: 28; radius: 14
                    glyph: "\uD83D\uDD0A"; hint: "Read this message aloud"
                    enabled: !bridge.readAloudBusy && !bridge.voiceActive && !bridge.developmentRecording
                    onClicked: bridge.readMessageAloud(modelData.text)
                }
            }
            Text {
                text: modelData.text
                color: view.foreground
                width: parent.width
                wrapMode: Text.Wrap
                font.family: "Segoe UI"; font.pixelSize: view.compact ? 13 : 15
                lineHeight: 1.3
            }
        }
    }

    Rectangle {
        id: composer
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: view.activityOpen && !view.compact ? activityPanel.left : parent.right
        height: view.compact ? 170 : 204
        color: "#10191a"
        Rectangle { width: parent.width; height: 1; color: "#30433d" }
        Text {
            anchors.left: entry.left
            anchors.top: parent.top; anchors.topMargin: 9
            text: bridge.developmentTranscribing ? "Transcribing" : bridge.developmentRecording ? "Recording" : ""
            color: view.muted
            font.family: "Segoe UI"
            font.pixelSize: 12
        }
        Rectangle {
            id: entry
            anchors.top: parent.top; anchors.topMargin: 34
            anchors.bottom: runButton.top; anchors.bottomMargin: 10
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: view.compact ? 16 : 60
            anchors.rightMargin: view.compact ? 16 : 40
            radius: 7; color: "#1b2929"
            border.width: 1; border.color: requestInput.activeFocus ? "#6ac9b5" : "#344a45"
            ScrollView {
                id: requestScroll
                objectName: "developmentRequestScroll"
                anchors.fill: parent; anchors.margins: 8
                clip: true
                ScrollBar.vertical.policy: ScrollBar.AsNeeded
                TextArea {
                    id: requestInput
                    objectName: "developmentRequestInput"
                    placeholderText: "Message Nandi"
                    color: view.foreground; placeholderTextColor: view.muted
                    font.family: "Segoe UI"; font.pixelSize: 14
                    wrapMode: TextEdit.Wrap
                    background: Item {}
                    Keys.onPressed: function(event) {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            if (!(event.modifiers & Qt.ShiftModifier)) {
                                view.submitRequest()
                                event.accepted = true
                            }
                        }
                    }
                }
            }
        }
        Button {
            id: runButton
            objectName: "runDevelopmentButton"
            anchors.bottom: parent.bottom; anchors.bottomMargin: 13
            anchors.right: entry.right
            width: view.compact ? 106 : 166; height: 38
            text: bridge.developmentBusy ? "Queue follow-up" : "Send"
            enabled: requestInput.text.trim().length > 0
            onClicked: view.submitRequest()
            background: Rectangle {
                radius: 7
                color: runButton.enabled ? "#347c68" : "#30413d"
                border.color: runButton.enabled ? "#65ad95" : "#46564f"
            }
            contentItem: Text {
                text: runButton.text
                color: view.foreground
                font.family: "Segoe UI Semibold"; font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        Button {
            id: accessModeButton
            objectName: "developmentAccessModeButton"
            anchors.right: screenshotButton.left; anchors.rightMargin: view.compact ? 4 : 8
            anchors.verticalCenter: runButton.verticalCenter
            width: view.compact ? 92 : 126; height: 38
            text: bridge.developmentFullAccess ? "Full access ▾" : "Read-only ▾"
            enabled: !bridge.developmentBusy
            onClicked: accessModeMenu.open()
            ToolTip.visible: hovered
            ToolTip.text: "Choose Development permissions"
            background: Rectangle { radius: 7; color: "#253632"; border.color: bridge.developmentFullAccess ? "#65ad95" : "#4a675b" }
            contentItem: Text { text: accessModeButton.text; color: view.foreground; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
            Menu {
                id: accessModeMenu
                y: -height
                MenuItem { objectName: "developmentFullAccessOption"; text: "Full access (default)"; checkable: true; checked: bridge.developmentFullAccess; onTriggered: bridge.setDevelopmentFullAccess(true) }
                MenuItem { objectName: "developmentReadOnlyOption"; text: "Read-only"; checkable: true; checked: !bridge.developmentFullAccess; onTriggered: bridge.setDevelopmentFullAccess(false) }
            }
        }
        Button {
            id: stopRunButton
            objectName: "stopDevelopmentRunButton"
            anchors.bottom: runButton.bottom
            anchors.right: runButton.left; anchors.rightMargin: 8
            width: developmentMicrophone.width; height: runButton.height
            visible: bridge.developmentBusy
            enabled: visible
            text: bridge.statusText === "Stopping development run" ? "Stopping" : "Stop"
            onClicked: bridge.stopDevelopmentRun()
            ToolTip.visible: hovered
            ToolTip.text: "Stop Development run"
            background: Rectangle {
                radius: 7
                color: "#793d38"
                border.color: "#d8877a"
            }
            contentItem: Text {
                text: stopRunButton.text
                color: view.foreground
                font.family: "Segoe UI Semibold"; font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        Button {
            id: developmentMicrophone
            visible: !bridge.developmentBusy
            objectName: "developmentMicrophoneButton"
            anchors.right: runButton.left
            anchors.rightMargin: 8
            anchors.bottom: runButton.bottom
            width: view.compact ? 44 : 72; height: 38
            text: bridge.developmentTranscribing ? "Wait" : bridge.developmentRecording ? "Stop" : "Mic"
            enabled: !bridge.developmentTranscribing &&
                     (bridge.developmentRecording || (!bridge.voiceActive && !bridge.developmentBusy))
            onClicked: bridge.toggleDevelopmentRecording()
            ToolTip.visible: hovered
            ToolTip.text: bridge.developmentRecording ? "Stop recording and review text" : "Record voice request"
            background: Rectangle {
                radius: 7
                color: bridge.developmentRecording ? "#793d38" : "#253632"
                border.color: bridge.developmentRecording ? "#d8877a" : "#4a675b"
            }
            contentItem: Text {
                text: developmentMicrophone.text
                color: view.foreground
                font.family: "Segoe UI Semibold"; font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        IconButton {
            id: soundManagement
            objectName: "developmentSoundManagementButton"
            anchors.right: developmentMicrophone.left; anchors.rightMargin: 8
            anchors.verticalCenter: developmentMicrophone.verticalCenter
            glyph: "\uD83D\uDD0A"; hint: "Sound management"
            active: soundMenu.visible
            onClicked: soundMenu.visible ? soundMenu.close() : soundMenu.open()
        }
        IconButton {
            id: screenshotButton
            objectName: "developmentScreenshotButton"
            anchors.right: soundManagement.left; anchors.rightMargin: 8
            anchors.verticalCenter: soundManagement.verticalCenter
            glyph: "\uD83D\uDCF7"; hint: "Capture screenshot"
            onClicked: {
                var path = bridge.captureDevelopmentScreenshot()
                if (path) {
                    requestInput.text += (requestInput.text.length ? "\n" : "") +
                        "Please inspect this screenshot: " + path
                    requestInput.forceActiveFocus()
                    requestInput.cursorPosition = requestInput.length
                }
            }
        }
    }

    DevelopmentActivity {
        id: activityPanel
        objectName: "developmentActivityPanel"
        visible: view.activityOpen
        z: 5
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        width: view.compact ? view.width : Math.min(390, view.width * 0.36)
        foreground: view.foreground
        muted: view.muted
        teal: view.teal
    }
}
