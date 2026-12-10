import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: view
    clip: true
    property string selectedModel: ""
    property string notice: ""

    ColumnLayout {
        width: view.availableWidth
        spacing: 10

        Text { text: "PROVIDER  /  OLLAMA"; color: "#89a39d"; font.pixelSize: 11 }
        Text { Layout.fillWidth: true; text: "Models: " + bridge.localModelRoot + "/Models"; color: "#e5f1ec"; font.pixelSize: 13; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; text: "Ollama application: " + bridge.localModelRoot + "/Ollama; installer and temporary files: " + bridge.localModelRoot; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; text: "Local speech models: " + bridge.localModelRoot + "/Whisper"; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; text: "Model: " + (bridge.activeLocalModel || "None selected"); color: "#e5f1ec"; font.pixelSize: 13; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; text: "Status: " + bridge.localModelState.status + (bridge.localModelState.installed ? "" : " / Ollama not detected"); color: "#79e2ca"; font.pixelSize: 13; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; visible: !!bridge.localModelState.server_owner; text: "Server: " + bridge.localModelState.server_owner + " / Compute: " + bridge.localModelState.compute; color: "#89a39d"; font.pixelSize: 12 }
        Text { Layout.fillWidth: true; visible: !!bridge.localModelState.hardware; text: "Graphics: " + ((bridge.localModelState.hardware && bridge.localModelState.hardware.adapters || []).join(", ") || "Unknown") + (bridge.localModelState.hardware && bridge.localModelState.hardware.nvidia_usable ? " / NVIDIA available" : " / CPU preferred"); color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        RowLayout {
            Text { text: "Compute Mode"; color: "#e5f1ec"; font.pixelSize: 13 }
            ComboBox {
                id: computeMode
                model: ["Auto", "CPU", "GPU"]
                currentIndex: Math.max(0, model.indexOf(bridge.localComputeMode === "cpu" ? "CPU" : bridge.localComputeMode === "gpu" ? "GPU" : "Auto"))
                onActivated: view.notice = bridge.setLocalComputeMode(currentText.toLowerCase())
            }
        }
        Text { Layout.fillWidth: true; text: bridge.localModelState.error || (bridge.localModelState.storage_verified ? "Ollama storage verified on E:" : "Ollama storage not verified for downloads"); color: bridge.localModelState.error ? "#ef9b8c" : "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; visible: !!bridge.localModelState.configured_storage; text: "Current OLLAMA_MODELS: " + bridge.localModelState.configured_storage; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        RowLayout {
            Button { text: "Install Ollama"; onClicked: bridge.installOllama() }
            Button { text: "Refresh"; onClicked: bridge.refreshLocalModels() }
            Button { text: "Test Connection"; onClicked: bridge.testOllamaConnection() }
            Button { text: "Open Model Folder"; onClicked: bridge.openLocalModelFolder() }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: "#344a43" }
        Text { text: "INSTALLED MODELS"; color: "#89a39d"; font.pixelSize: 11 }
        Repeater {
            model: bridge.localModelState.models || []
            delegate: Rectangle {
                required property var modelData
                Layout.fillWidth: true; height: 48; radius: 6
                color: view.selectedModel === modelData.name ? "#24423b" : "#1d302c"
                border.color: view.selectedModel === modelData.name ? "#79e2ca" : "#344a43"
                Text { x: 10; y: 7; width: parent.width - 20; text: modelData.name; color: "#e5f1ec"; elide: Text.ElideRight; font.pixelSize: 13 }
                Text { x: 10; y: 27; text: (modelData.size / 1073741824).toFixed(2) + " GB"; color: "#89a39d"; font.pixelSize: 11 }
                MouseArea { anchors.fill: parent; onClicked: view.selectedModel = modelData.name }
            }
        }
        Text { text: "DOWNLOAD MODEL"; color: "#89a39d"; font.pixelSize: 11 }
        Text { Layout.fillWidth: true; text: "Download destination: " + bridge.localModelRoot + "/Models (requires at least 8 GB free)"; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
        ComboBox {
            id: modelName
            objectName: "localModelPicker"
            Layout.fillWidth: true
            editable: true
            model: ["gemma3:1b", "llama3.2:3b", "qwen2.5:3b", "phi3:mini"]
            currentIndex: 0
        }
        RowLayout {
            Button {
                objectName: "downloadLocalModelButton"
                text: "Download Model"
                enabled: !bridge.localModelState.downloading && modelName.editText.trim().length > 0
                onClicked: view.notice = bridge.downloadLocalModel(modelName.editText)
            }
            Button { text: "Cancel"; enabled: bridge.localModelState.downloading; onClicked: bridge.cancelLocalDownload() }
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: bridge.localModelState.downloading
            indeterminate: bridge.localModelState.percent < 0
            from: 0
            to: 100
            value: Math.max(0, bridge.localModelState.percent)
        }
        Text { Layout.fillWidth: true; text: bridge.localModelState.progress || view.notice; color: "#efc78c"; wrapMode: Text.Wrap; font.pixelSize: 12 }
        Rectangle { Layout.fillWidth: true; height: 1; color: "#344a43" }
        Text { text: "MODEL TEST"; color: "#89a39d"; font.pixelSize: 11 }
        TextArea { id: testPrompt; Layout.fillWidth: true; implicitHeight: 75; placeholderText: "Enter a test prompt"; wrapMode: TextEdit.Wrap }
        RowLayout {
            Button { text: "Test Model"; enabled: view.selectedModel.length > 0; onClicked: bridge.testLocalModel(view.selectedModel, testPrompt.text) }
            Button { text: "Set Active"; enabled: view.selectedModel.length > 0; onClicked: view.notice = bridge.setActiveLocalModel(view.selectedModel) }
            Button { text: "Delete Model"; enabled: view.selectedModel.length > 0; onClicked: deleteConfirmation.open() }
        }
        Dialog {
            id: deleteConfirmation
            title: "Delete " + view.selectedModel + "?"
            standardButtons: Dialog.Yes | Dialog.No
            onAccepted: { bridge.deleteLocalModel(view.selectedModel); view.selectedModel = "" }
        }
        Text { Layout.fillWidth: true; text: bridge.localModelState.test.ok ? "Loaded in " + bridge.localModelState.test.seconds + " s" : (bridge.localModelState.test.error || ""); color: bridge.localModelState.test.ok ? "#79e2ca" : "#ef9b8c"; wrapMode: Text.Wrap; font.pixelSize: 12 }
        Text { Layout.fillWidth: true; text: bridge.localModelState.test.response || ""; color: "#e5f1ec"; wrapMode: Text.Wrap; font.pixelSize: 13 }
    }
}
