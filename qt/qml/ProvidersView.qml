import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: view
    clip: true
    property string selectedId: ""
    property string formError: ""
    property bool adding: false

    function selectProvider(provider) {
        adding = false
        selectedId = provider.id
        nameField.text = provider.name
        kindField.currentIndex = kindField.find(provider.kind)
        styleField.currentIndex = styleField.find(provider.api_style)
        modelField.editText = provider.model
        urlField.text = provider.base_url
        enabledField.checked = provider.enabled
        credentialField.text = ""
        formError = ""
    }

    function clearForm() {
        adding = true
        selectedId = ""
        nameField.text = ""
        kindField.currentIndex = 0
        styleField.currentIndex = 0
        modelField.editText = ""
        urlField.text = ""
        enabledField.checked = true
        credentialField.text = ""
        formError = ""
    }

    ColumnLayout {
        width: view.availableWidth
        spacing: 9

        Text { text: "ACTIVE"; color: "#89a39d"; font.pixelSize: 10 }
        Text { Layout.fillWidth: true; text: bridge.activeAIProvider; color: "#79e2ca"; font.pixelSize: 13; wrapMode: Text.Wrap }
        Button {
            text: "Use legacy automatic"
            onClicked: view.formError = bridge.setActiveAIProvider("")
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: "#344a43" }
        Text { text: "CONFIGURED PROVIDERS"; color: "#89a39d"; font.pixelSize: 10 }
        Repeater {
            model: bridge.aiProviders
            delegate: Rectangle {
                required property var modelData
                Layout.fillWidth: true
                height: 62
                radius: 6
                color: view.selectedId === modelData.id ? "#24423b" : "#1d302c"
                border.color: modelData.active ? "#79e2ca" : "#344a43"
                Text { x: 10; y: 8; width: parent.width - 20; text: modelData.name + " / " + modelData.model; color: "#e5f1ec"; elide: Text.ElideRight; font.pixelSize: 13 }
                Text { x: 10; y: 34; width: parent.width - 20; text: (modelData.enabled ? modelData.kind : "Disabled") + "  |  " + modelData.status; color: "#89a39d"; elide: Text.ElideRight; font.pixelSize: 11 }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: view.selectProvider(modelData) }
            }
        }
        Button { text: "Add provider"; onClicked: view.clearForm() }
        Rectangle { Layout.fillWidth: true; height: 1; color: "#344a43" }
        Text { text: view.adding ? "NEW PROVIDER" : "PROVIDER DETAILS"; color: "#89a39d"; font.pixelSize: 10 }
        TextField { id: nameField; Layout.fillWidth: true; placeholderText: "Provider name" }
        ComboBox {
            id: kindField
            Layout.fillWidth: true
            model: ["openai", "anthropic", "compatible", "local", "ollama"]
            enabled: view.adding
            onActivated: {
                modelField.editText = currentText === "anthropic" ? "claude-sonnet-4-5" : currentText === "ollama" ? "gemma3:1b" : ""
                urlField.text = currentText === "local" ? "http://127.0.0.1:11434/v1" : ""
            }
        }
        ComboBox {
            id: modelField
            Layout.fillWidth: true
            editable: true
            model: kindField.currentText === "anthropic" ? ["claude-sonnet-4-5", "claude-opus-4-1"] :
                   kindField.currentText === "openai" ? ["gpt-4o-mini", "gpt-4o"] :
                   kindField.currentText === "ollama" ? ["gemma3:1b"] : []
            onActivated: editText = currentText
        }
        ComboBox {
            id: styleField
            Layout.fillWidth: true
            model: ["chat", "responses"]
            visible: kindField.currentText === "openai" || kindField.currentText === "compatible" || kindField.currentText === "local"
        }
        TextField { id: urlField; Layout.fillWidth: true; placeholderText: "Base URL (optional for OpenAI / Claude)" }
        TextField {
            id: credentialField
            Layout.fillWidth: true
            placeholderText: view.selectedId && bridge.aiProviders.some(function(p) { return p.id === view.selectedId && p.has_credential }) ? "Credential stored" : "API key (optional for local / Ollama)"
            echoMode: TextInput.Password
        }
        CheckBox { id: enabledField; text: "Enabled"; checked: true; visible: !view.adding && view.selectedId !== "" }
        Text { Layout.fillWidth: true; text: view.formError; color: "#ef9b8c"; wrapMode: Text.Wrap; visible: text.length > 0; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true
            Button {
                text: "Save"
                onClicked: {
                    var style = styleField.visible ? styleField.currentText : "chat"
                    var error = view.adding ? bridge.addAIProvider(nameField.text, kindField.currentText, modelField.editText, urlField.text, credentialField.text, style) :
                                              bridge.editAIProvider(view.selectedId, nameField.text, modelField.editText, urlField.text, enabledField.checked, credentialField.text, style)
                    view.formError = error
                    if (!error) { credentialField.text = ""; view.selectedId = ""; view.adding = false }
                }
            }
            Button {
                text: "Set Active"
                enabled: view.selectedId !== "" && enabledField.checked
                onClicked: view.formError = bridge.setActiveAIProvider(view.selectedId)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Button {
                text: "Test connection"
                enabled: view.selectedId !== ""
                onClicked: bridge.testAIProvider(view.selectedId)
            }
            Button {
                text: "Remove"
                enabled: view.selectedId !== ""
                onClicked: {
                    view.formError = bridge.removeAIProvider(view.selectedId)
                    if (!view.formError) view.clearForm()
                }
            }
        }
    }
}
