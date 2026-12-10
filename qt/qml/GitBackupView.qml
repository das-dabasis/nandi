import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: panel
    clip: true
    contentWidth: availableWidth
    property var snapshot: bridge.gitBackupSnapshot
    function refresh() {
        if (projects.currentIndex >= 0 && projects.currentIndex < bridge.developmentProjects.length)
            bridge.refreshGitBackup(bridge.developmentProjects[projects.currentIndex].id)
    }
    onVisibleChanged: if (visible) refresh()
    ColumnLayout {
        width: panel.availableWidth
        spacing: 12
        Label { text: "GitHub code backup"; color: "#e0eee8"; font.pixelSize: 20 }
        Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: "Enable once for the selected repository, current branch and remote. Nandi commits eligible source files and pushes at midnight (Bangladesh time), while running."
            color: "#a9beb5"
        }
        ComboBox {
            id: projects; objectName: "gitBackupProjectPicker"
            Layout.fillWidth: true; model: bridge.developmentProjects; textRole: "name"
            enabled: !bridge.gitBackupBusy
            onActivated: panel.refresh()
        }
        Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"; text: "Repository: " + (panel.snapshot.root || "Select a project") }
        Label { color: "#e0eee8"; text: "Current branch: " + (panel.snapshot.branch || "Unavailable") }
        Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"; text: "Status: " + (bridge.gitBackupBusy ? "Working…" : panel.snapshot.status || "Not configured") }
        ComboBox {
            id: remotes; objectName: "gitBackupRemotePicker"
            Layout.fillWidth: true; model: panel.snapshot.remotes || []
            enabled: !bridge.gitBackupBusy
        }
        Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"
            text: "Push destination: " + ((panel.snapshot.destinations || {})[remotes.currentText] || "Unavailable")
        }
        Button {
            objectName: "enableGitBackupButton"; text: "Enable nightly for this branch"
            enabled: !bridge.gitBackupBusy && remotes.currentText.length > 0
            onClicked: bridge.authorizeGitBackup(remotes.currentText)
        }
        RowLayout {
            Button {
                objectName: "commitAndPushNowButton"; text: "Commit and push now"
                enabled: !bridge.gitBackupBusy && !!panel.snapshot.authorized
                onClicked: bridge.commitAndPushNow()
            }
            Button { text: "Refresh"; enabled: !bridge.gitBackupBusy; onClicked: panel.refresh() }
        }
        Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"
            text: "Memory data stays in the E-drive backup. Runtime data, environments, archives and known credential files are excluded. Staged changes and active development defer this job. Branches are never created or switched here."
        }
        Repeater {
            model: panel.snapshot.policies || []
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                Label { color: "#e0eee8"; text: modelData.branch + " → " + modelData.remote + (modelData.enabled ? " · enabled" : " · disabled") }
                Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"; text: "Destination: " + modelData.remote_url }
                Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"; text: "Last local checkpoint: " + (modelData.last_local || "None") + "\nLast verified remote backup: " + (modelData.last_remote || "None") }
                Button { text: "Disable nightly"; enabled: !bridge.gitBackupBusy && !!modelData.enabled; onClicked: bridge.disableGitBackup(modelData.id) }
            }
        }
        Label { text: "Recent operations"; color: "#e0eee8"; font.pixelSize: 15 }
        Repeater {
            model: panel.snapshot.history || []
            delegate: Label {
                required property var modelData
                Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#a9beb5"
                text: modelData.started_at + " · " + modelData.phase + "\n" + modelData.message
            }
        }
    }
}
