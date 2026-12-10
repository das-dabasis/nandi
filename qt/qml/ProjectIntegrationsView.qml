import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: view
    objectName: "projectIntegrationsPanel"
    spacing: 12
    component ProjectButton: Button {
        id: control
        contentItem: Text {
            text: control.text; color: control.enabled ? "#e5f1ec" : "#89a39d"
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            font.pixelSize: 13
        }
        background: Rectangle {
            implicitHeight: 36; implicitWidth: 90; radius: 6
            color: control.down ? "#285f51" : control.enabled ? "#347c68" : "#22362f"
        }
    }
    signal developmentRequested()
    signal tradingRequested()
    signal browserCircleRequested()
    KamaSutraBrowser { id: kamaSutraBrowser; onCircleRequested: view.browserCircleRequested() }
    onVisibleChanged: if (visible) { bridge.refreshDevelopmentProjects(); ensureSelection() }
    Connections {
        target: bridge
        function onIntegrationProjectAdded(projectId) { view.selectedId = projectId }
        function onProjectIntegrationsChanged() { view.ensureSelection() }
    }
    property string selectedId: ""
    function ensureSelection() {
        var items = bridge.projectIntegrations
        for (var i = 0; i < items.length; ++i)
            if (items[i].id === selectedId) return
        for (var j = 0; j < items.length; ++j)
            if (items[j].id === "community_ai") { selectedId = items[j].id; return }
        selectedId = items.length ? items[0].id : ""
    }
    property string formError: ""
    FacebookConversation { id: fullConversation; parent: view }
    AtlasBusinessReport { id: businessReportDialog }
    AtlasMarketing { id: marketingWindow }
    AdsReporting { id: adsReportingWindow }
    property var selectedProject: {
        var items = bridge.projectIntegrations
        for (var i = 0; i < items.length; ++i) if (items[i].id === selectedId) return items[i]
        return items.length ? items[0] : null
    }
    property int runningCount: {
        var count = 0
        for (var i = 0; i < bridge.projectIntegrations.length; ++i)
            if (bridge.projectIntegrations[i].running) ++count
        return count
    }
    FolderDialog {
        id: folderDialog
        title: "Add a project to Nandi"
        onAccepted: { projectFolder.text = selectedFolder.toString(); view.addProject() }
    }
    function addProject() {
        formError = bridge.addIntegrationProject(projectFolder.text)
        if (!formError) projectFolder.text = ""
    }
    function removeProject(projectId) {
        if (bridge.removeDevelopmentProject(projectId)) {
            formError = ""
            if (selectedId === projectId) {
                var items = bridge.projectIntegrations
                selectedId = items.length ? items[0].id : ""
            }
        } else {
            formError = "Finish the current activity before removing this project."
        }
    }
    Text { text: view.runningCount + " running · " + bridge.projectIntegrations.length + " projects"; color: "#79e2ca"; font.pixelSize: 18 }
    RowLayout {
        Layout.fillWidth: true
        TextField {
            id: projectFolder
            objectName: "integrationProjectFolder"
            Layout.fillWidth: true
            placeholderText: "Project folder"
            color: "#e5f1ec"; placeholderTextColor: "#89a39d"
            background: Rectangle { color: "#1c2c29"; border.color: "#3d5950"; radius: 7 }
            onAccepted: view.addProject()
        }
        ProjectButton { text: "Browse"; onClicked: folderDialog.open() }
        ProjectButton { text: "Add project"; onClicked: view.addProject() }
    }
    Text { visible: !!view.formError; text: view.formError; color: "#ef9b8c"; wrapMode: Text.Wrap; Layout.fillWidth: true }
    SplitView {
        id: split
        Layout.fillWidth: true; Layout.fillHeight: true
        orientation: width < 650 ? Qt.Vertical : Qt.Horizontal
        handle: Rectangle { implicitWidth: 14; implicitHeight: 14; color: "#14201f" }
        ListView {
            id: projects
            objectName: "integratedProjectsList"
            SplitView.preferredWidth: 300; SplitView.preferredHeight: 150
            SplitView.minimumWidth: 210; SplitView.minimumHeight: 100
            clip: true; spacing: 8
            boundsBehavior: Flickable.StopAtBounds
            model: bridge.projectIntegrations
            delegate: Rectangle {
                required property var modelData
                width: projects.width - 16; height: projectCard.implicitHeight + 24
                radius: 8; color: modelData.id === view.selectedId ? "#24443b" : "#1c2c29"
                border.color: modelData.id === view.selectedId ? "#79e2ca" : "#3d5950"
                MouseArea { anchors.fill: parent; onClicked: view.selectedId = modelData.id; cursorShape: Qt.PointingHandCursor }
                Column {
                    id: projectCard
                    anchors.left: parent.left; anchors.right: parent.right
                    anchors.top: parent.top; anchors.margins: 12; spacing: 7
                    Text { width: parent.width; text: modelData.name; color: "#e5f1ec"; font.pixelSize: 16; wrapMode: Text.Wrap }
                    Text {
                        width: parent.width; text: modelData.running ? "Running · " + modelData.status : modelData.status
                        color: modelData.running ? "#79e2ca" : "#89a39d"; wrapMode: Text.Wrap; font.pixelSize: 12
                    }
                    Text { visible: modelData.connected && !modelData.supports_connection; text: "Sent this session: " + modelData.sent; color: "#b4c7bf"; font.pixelSize: 12 }
                    ProjectButton {
                        objectName: "removeIntegrationProject_" + modelData.id
                        text: "Remove"
                        visible: !!modelData.can_remove
                        onClicked: view.removeProject(modelData.id)
                        ToolTip.visible: hovered
                        ToolTip.text: "Remove from Nandi. Project files and conversations are kept."
                    }
                }
            }
            ScrollBar.vertical: ScrollBar {
                objectName: "integratedProjectsScrollBar"
                policy: ScrollBar.AlwaysOn
            }
        }
        ScrollView {
            id: detail
            SplitView.fillWidth: true; SplitView.fillHeight: true
            clip: true
            ColumnLayout {
                width: detail.availableWidth
                spacing: 12
                Text { Layout.fillWidth: true; text: view.selectedProject ? view.selectedProject.name : "Add your first project"; color: "#e5f1ec"; font.pixelSize: 22; wrapMode: Text.Wrap }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"; text: view.selectedProject ? view.selectedProject.purpose : "Connect project folders to develop them in Nandi." }
                Text {
                    objectName: "integrationProjectStatus"
                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 16; color: "#79e2ca"
                    text: view.selectedProject ? view.selectedProject.status : "No projects"
                }
                Text {
                    visible: !!view.selectedProject && !!view.selectedProject.last_error
                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#ef9b8c"
                    text: view.selectedProject ? (view.selectedProject.last_error || "") : ""
                }
                RowLayout {
                    visible: !!view.selectedProject && view.selectedProject.connected && !view.selectedProject.supports_connection && !view.selectedProject.remote_control
                    ProjectButton { text: "Start"; enabled: !!view.selectedProject && !view.selectedProject.running; onClicked: bridge.startProjectIntegration(view.selectedProject.id) }
                    ProjectButton { text: "Stop"; enabled: !!view.selectedProject && view.selectedProject.running; onClicked: bridge.stopProjectIntegration(view.selectedProject.id) }
                }
                RowLayout {
                    visible: !!view.selectedProject && !!view.selectedProject.supports_connection
                    ProjectButton { text: "Connect"; enabled: !!view.selectedProject && !view.selectedProject.connected; onClicked: bridge.startProjectIntegration(view.selectedProject.id) }
                    ProjectButton { text: "Disconnect"; enabled: !!view.selectedProject && view.selectedProject.connected && !view.selectedProject.stopping; onClicked: bridge.stopProjectIntegration(view.selectedProject.id) }
                    ProjectButton { text: "Open trading workspace"; onClicked: view.tradingRequested() }
                }
                Text {
                    visible: view.selectedId === "community_ai"
                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#79e2ca"
                    text: "Facebook replies require your approval for every message. Previews expire after two minutes."
                }
                Repeater {
                    model: view.selectedId === "community_ai" ? bridge.facebookReplyApprovals : []
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true; spacing: 8
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: "#e5f1ec"; font.bold: true; text: "From Page: " + modelData.page + "\nTo: " + modelData.recipient + " (" + modelData.recipient_id + ")" }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: "#b4c7bf"; text: "Customer message:\n" + modelData.incoming }
                        ProjectButton { text: "Full conversation"; onClicked: fullConversation.showHistory(modelData.id) }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: "#79e2ca"; text: modelData.stage ? "Journey stage: " + modelData.stage.replace(/_/g," ") + " · " + (modelData.journey_action || "Community AI rules") : "Existing rule draft · journey context unavailable" }
                        ReplyCopyButton { objectName: "facebookReplyCopy"; draftId: modelData.id }
                        TextArea {
                            objectName: "facebookReplyPreview"
                            Layout.fillWidth: true; readOnly: true; selectByMouse: true
                            textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
                            text: modelData.reply; color: "#e5f1ec"
                            background: Rectangle { color: "#1c2c29"; border.color: "#79e2ca"; radius: 7 }
                        }
                        RowLayout {
                            ProjectButton { objectName: "facebookApproveSend"; text: "Approve and send"; onClicked: bridge.decideFacebookReply(modelData.id, true) }
                            ProjectButton { objectName: "facebookRejectReply"; text: "Reject"; onClicked: bridge.decideFacebookReply(modelData.id, false) }
                        }
                    }
                }
                CheckBox {
                    visible: !!view.selectedProject && !view.selectedProject.remote_control && (view.selectedProject.connected || !!view.selectedProject.supports_connection)
                    text: view.selectedProject && view.selectedProject.auto_start_label ? view.selectedProject.auto_start_label : "Start when Nandi opens"
                    checked: !!view.selectedProject && view.selectedProject.enabled
                    onClicked: bridge.setProjectIntegrationAutoStart(view.selectedProject.id, checked)
                    contentItem: Text { text: parent.text; color: "#e5f1ec"; leftPadding: 30; verticalAlignment: Text.AlignVCenter }
                }
                RowLayout {
                    visible: !!view.selectedProject && !!view.selectedProject.remote_control
                    ProjectButton { objectName: "atlasBotStatusButton"; text: "Check status"; enabled: !!view.selectedProject && !view.selectedProject.busy; onClicked: bridge.refreshProjectIntegration(view.selectedProject.id) }
                    ProjectButton { objectName: "atlasBotOnButton"; text: "Bot on"; enabled: !!view.selectedProject && !!view.selectedProject.state_known && !view.selectedProject.bot_enabled && !view.selectedProject.busy; onClicked: bridge.startProjectIntegration(view.selectedProject.id) }
                    ProjectButton { objectName: "atlasBotOffButton"; text: "Bot off"; enabled: !!view.selectedProject && !!view.selectedProject.state_known && !!view.selectedProject.bot_enabled && !view.selectedProject.busy; onClicked: bridge.stopProjectIntegration(view.selectedProject.id) }
                }
                Text { visible: !!view.selectedProject && !!view.selectedProject.remote_control; Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"; text: view.selectedProject ? view.selectedProject.detail || "" : "" }
                RowLayout {
                    visible: !!view.selectedProject && !!view.selectedProject.remote_control
                    ProjectButton { objectName: "atlasReportRefresh"; text: "Refresh business report"; onClicked: bridge.refreshAtlasBusinessReport() }
                    ProjectButton { objectName: "atlasReportOpen"; text: "Visual business report"; onClicked: { businessReportDialog.reportData = bridge.atlasBusinessDashboard(); businessReportDialog.open() } }
                    ProjectButton { objectName: "atlasRelationshipsDashboardOpen"; text: "Relationship dashboard"; onClicked: { businessReportDialog.reportData = bridge.atlasBusinessDashboard(); businessReportDialog.openRelationships() } }
                    ProjectButton { objectName: "atlasMarketingOpen"; text: "Marketing"; onClicked: { marketingWindow.reportData = bridge.atlasMarketingDashboard(); marketingWindow.open() } }
                    ProjectButton { objectName: "adsReportingOpen"; text: "Ad reports"; onClicked: adsReportingWindow.open() }
                }
                Text { visible: !!view.selectedProject && !!view.selectedProject.remote_control; Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"; text: view.selectedProject ? view.selectedProject.business_status || "" : "" }
                CheckBox {
                    visible: !!view.selectedProject && !!view.selectedProject.remote_control
                    text: "Automatic business reports and backlog alerts (every 15 minutes)"
                    checked: !!view.selectedProject && !!view.selectedProject.business_enabled
                    onClicked: bridge.setAtlasBusinessRule("enabled", checked)
                }
                CheckBox {
                    visible: !!view.selectedProject && !!view.selectedProject.remote_control
                    text: "Keep Atlas bot enabled 24 hours (manual Bot off pauses this rule)"
                    checked: !!view.selectedProject && !!view.selectedProject.bot24h
                    onClicked: bridge.setAtlasBusinessRule("bot24h", checked)
                }
                Text {
                    visible: !!view.selectedProject && view.selectedProject.connected && !view.selectedProject.supports_connection
                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"
                    text: view.selectedProject && view.selectedProject.connected ?
                        "Last successful check: " + (view.selectedProject.last_check || "Awaiting first check") +
                        "\nLast reply sent: " + (view.selectedProject.last_reply || "None recorded yet") +
                        "\nThis session: " + view.selectedProject.sent + " sent · " + view.selectedProject.failed + " failures" +
                        "\nTotal recorded: " + (view.selectedProject.total_sent || 0) + " sent · " + (view.selectedProject.total_failed || 0) + " failures" : ""
                }
                Text { visible: !!view.selectedProject && !!view.selectedProject.supports_connection; Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"; text: view.selectedProject ? view.selectedProject.detail || "" : "" }
                ProjectButton {
                    text: "Develop project"
                    enabled: !!view.selectedProject && view.selectedProject.can_develop
                    onClicked: { bridge.developProjectIntegration(view.selectedProject.id); view.developmentRequested() }
                }
                ProjectButton {
                    text: "Open Browser"
                    objectName: "openKamaSutraBrowser"
                    visible: !!view.selectedProject && view.selectedProject.name === "KamaSutra"
                    onClicked: kamaSutraBrowser.start()
                }
                Text { visible: !!view.selectedProject && view.selectedProject.connected; text: "Recent activity"; color: "#e5f1ec"; font.pixelSize: 16 }
                Repeater {
                    model: view.selectedProject ? view.selectedProject.activity.slice(0, 30) : []
                    delegate: Text {
                        required property var modelData
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b4c7bf"; font.pixelSize: 12
                        text: modelData.time + "  " + modelData.summary
                    }
                }
            }
        }
    }
}
