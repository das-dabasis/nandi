import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: panel
    objectName: "campaignControlWindow"
    title: "Nandi · WhatsApp ad"
    width: Math.min(880, Screen.width - 40); height: Math.min(850, Screen.height - 60)
    minimumWidth: 540; minimumHeight: 480; color: "#f3f6f5"
    property var modelData: ({runs: [], receipts: [], busy: false})
    property string feedback: ""
    property string selectedId: ""
    property bool historyOpen: false
    property bool detailsOpen: false
    property bool editSettings: false
    property var selectedRun: {
        var runs = modelData.runs || []
        for (var i = 0; i < runs.length; ++i) if (runs[i].id === selectedId) return runs[i]
        return runs.length ? runs[0] : null
    }
    function reload() {
        if (typeof bridge.campaignControlDashboard === "function") {
            var updated = bridge.campaignControlDashboard()
            if (JSON.stringify(updated) !== JSON.stringify(modelData)) modelData = updated
        }
    }
    function open() { reload(); show(); raise(); requestActivate() }
    function label(state) {
        var labels = {draft: "Plan saved", preparing: "Preparing your ad", ready: "Ready to review",
            activating: "Submitting to Meta", submitted: "Sent to Meta", blocked: "Needs attention",
            uncertain: "Check in Meta", paused: "Paused", reconciled: "Closed", pausing: "Pausing"}
        return labels[state] || state
    }
    function dateLabel(value) { return new Date(value).toLocaleString(Qt.locale(), "ddd, d MMM · h:mm AP") }
    Connections {
        target: bridge
        function onProjectIntegrationsChanged() { if (panel.visible) panel.reload() }
    }
    Timer { interval: 1500; running: panel.visible; repeat: true; onTriggered: panel.reload() }

    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: "#223d37"
        wrapMode: Text.Wrap; textFormat: Text.PlainText; lineHeight: 1.18
    }
    component Action: Basic.Button {
        id: control
        property bool primary: false
        implicitHeight: 44; implicitWidth: Math.max(110, contentItem.implicitWidth + 32)
        padding: 14; topPadding: 10; bottomPadding: 10
        font.family: "Segoe UI"; font.pixelSize: 14; font.weight: Font.DemiBold
        contentItem: Text {
            text: control.text; font: control.font; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            color: !control.enabled ? "#87928d" : control.primary ? "white" : "#235b4b"
        }
        background: Rectangle {
            radius: 9; color: !control.enabled ? "#e7ece9" : control.primary ? (control.down ? "#124938" : control.hovered ? "#1d6952" : "#245e4c") : control.hovered ? "#e9f2ed" : "#f5f8f6"
            border.width: control.activeFocus ? 2 : 1
            border.color: control.activeFocus ? "#519c83" : control.primary ? "transparent" : "#d9e4de"
        }
    }
    component NumberInput: Basic.SpinBox {
        id: control
        implicitWidth: 156; implicitHeight: 48
        font.family: "Segoe UI"; font.pixelSize: 21; font.weight: Font.DemiBold
        contentItem: Text {
            text: control.value; font: control.font; color: "#223d37"
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { radius: 9; color: "#f9fbfa"; border.color: control.activeFocus ? "#519c83" : "#d9e4de" }
        down.indicator: Rectangle {
            x: 1; y: 1; width: 43; height: control.height - 2; radius: 8
            color: control.down.pressed ? "#dbe9e1" : "#edf3ef"
            Text { anchors.centerIn: parent; text: "−"; color: control.value > control.from ? "#245e4c" : "#a4b3ab"; font.pixelSize: 25 }
        }
        up.indicator: Rectangle {
            x: control.width - width - 1; y: 1; width: 43; height: control.height - 2; radius: 8
            color: control.up.pressed ? "#dbe9e1" : "#edf3ef"
            Text { anchors.centerIn: parent; text: "+"; color: control.value < control.to ? "#245e4c" : "#a4b3ab"; font.pixelSize: 25 }
        }
    }
    component Consent: Basic.CheckBox {
        id: control
        width: parent.width; spacing: 12; padding: 0; topPadding: 8; bottomPadding: 8
        indicator: Rectangle {
            x: 0; y: 10; width: 22; height: 22; radius: 5
            color: control.checked ? "#245e4c" : "white"; border.color: control.activeFocus ? "#245e4c" : "#a9bfb3"
            Text { anchors.centerIn: parent; text: "✓"; visible: control.checked; color: "white"; font.pixelSize: 16 }
        }
        contentItem: Txt { leftPadding: 34; text: control.text }
    }
    component StepTitle: Row {
        property string number: "1"
        property string heading: ""
        spacing: 10
        Rectangle {
            width: 28; height: 28; radius: 14; color: "#e4efe8"
            Txt { anchors.centerIn: parent; text: parent.parent.number; font.bold: true; color: "#245e4c" }
        }
        Txt { text: parent.heading; font.pixelSize: 20; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
    }
    component Card: Rectangle { color: "white"; radius: 16; border.color: "#e0e9e3" }

    ScrollView {
        id: scroll
        anchors.fill: parent; anchors.margins: panel.width < 650 ? 18 : 28
        contentWidth: availableWidth; clip: true
        Column {
            width: scroll.availableWidth; spacing: 18
            Column {
                width: parent.width; spacing: 8
                Txt { visible: !panel.selectedRun; text: "WHATSAPP AD"; color: "#628575"; font.pixelSize: 12; font.letterSpacing: 2; font.bold: true }
                Txt { text: panel.selectedRun ? "Your WhatsApp ad" : "Run your post again"; font.pixelSize: 30; font.weight: Font.DemiBold; width: parent.width }
                Txt { visible: !panel.selectedRun; width: parent.width; text: "Choose your budget, review the ad, then approve it when you’re ready."; color: "#60756a" }
                Txt { width: parent.width; text: "Chat GTP  ·  Chat-Ad account  ·  SMM Client"; color: "#60756a"; font.pixelSize: 12 }
            }
            Card {
                visible: !panel.selectedRun || panel.editSettings
                width: parent.width; height: settings.implicitHeight + 40
                Column {
                    id: settings
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 20; spacing: 16
                    StepTitle { heading: "Set your budget" }
                    Flow {
                        width: parent.width; spacing: 28
                        Column {
                            spacing: 8
                            Txt { text: "Ad budget · USD"; font.bold: true }
                            NumberInput { id: budget; objectName: "campaignBudget"; from: days.value; to: 9; value: 1; Accessible.name: "Total ad budget in US dollars" }
                            Txt { text: "Total for the whole run"; font.pixelSize: 12; color: "#6b7e73" }
                        }
                        Column {
                            spacing: 8
                            Txt { text: "Duration"; font.bold: true }
                            NumberInput { id: days; objectName: "campaignDays"; from: 1; to: 3; value: 1; Accessible.name: "Number of days" }
                            Txt { text: days.value === 1 ? "1 day" : days.value + " days"; font.pixelSize: 12; color: "#6b7e73" }
                        }
                    }
                    Rectangle {
                        width: parent.width; height: total.implicitHeight + 28; radius: 10; color: "#f0f6f2"
                        RowLayout {
                            id: total
                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                            Column {
                                Layout.fillWidth: true; spacing: 5
                                Txt { text: "Estimated total"; font.bold: true }
                                Txt { text: "Includes $" + (budget.value * .15).toFixed(2) + " estimated VAT"; font.pixelSize: 12; color: "#60756a" }
                            }
                            Txt { text: "$" + (budget.value * 1.15).toFixed(2); font.pixelSize: 25; font.bold: true }
                        }
                    }
                    Txt { width: parent.width; text: "This creates a new ad run. Any other active ads continue separately."; color: "#60756a"; font.pixelSize: 12 }
                    Action {
                        text: "Save my plan"; objectName: "campaignPlan"; primary: true; enabled: !panel.modelData.busy
                        onClicked: {
                            var previous = (panel.modelData.runs || []).length ? panel.modelData.runs[0].id : ""
                            panel.feedback = bridge.planCampaignRun(budget.value * 100, days.value)
                            panel.selectedId = ""; panel.reload()
                            if (panel.selectedRun && panel.selectedRun.id !== previous) { panel.editSettings = false; panel.feedback = "" }
                        }
                    }
                    Txt { width: parent.width; visible: panel.feedback.length > 0; text: panel.feedback; color: "#8c5b21" }
                }
            }
            Repeater {
                model: panel.selectedRun ? [panel.selectedRun] : []
                delegate: Card {
                    id: card
                    required property var modelData
                    property bool attention: ["blocked", "uncertain"].indexOf(modelData.state) >= 0
                    width: scroll.availableWidth; height: review.implicitHeight + 40
                    Column {
                        id: review
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 20; spacing: 16
                        StepTitle { number: "2"; heading: "Review your ad" }
                        Rectangle {
                            width: badge.implicitWidth + 24; height: 30; radius: 15; color: card.attention ? "#fff0d9" : "#e8f2ec"
                            Txt { id: badge; anchors.centerIn: parent; text: panel.label(card.modelData.state); color: card.attention ? "#89571c" : "#245e4c"; font.pixelSize: 12; font.bold: true }
                        }
                        GridLayout {
                            width: parent.width; columns: 2; rowSpacing: 10; columnSpacing: 15
                            Txt { text: "Ad budget"; color: "#60756a" }
                            Txt { text: card.modelData.media; Layout.alignment: Qt.AlignRight; font.bold: true }
                            Txt { text: "Estimated VAT"; color: "#60756a" }
                            Txt { text: card.modelData.estimatedTax; Layout.alignment: Qt.AlignRight }
                            Txt { text: "Estimated total"; font.bold: true }
                            Txt { text: card.modelData.estimatedTotal; Layout.alignment: Qt.AlignRight; font.bold: true }
                            Txt { text: "Starts"; color: "#60756a" }
                            Txt { text: panel.dateLabel(card.modelData.start); Layout.fillWidth: true; horizontalAlignment: Text.AlignRight }
                            Txt { text: "Ends"; color: "#60756a" }
                            Txt { text: panel.dateLabel(card.modelData.end); Layout.fillWidth: true; horizontalAlignment: Text.AlignRight }
                        }
                        Txt { width: parent.width; text: "Same post and WhatsApp destination, using the original audience. Check these in Meta before publishing."; color: "#60756a" }
                        Txt {
                            width: parent.width
                            visible: card.attention || (card.modelData.expired && ["draft", "ready"].indexOf(card.modelData.state) >= 0)
                            text: card.attention ? card.modelData.message : "This review has expired. Keep the copy paused and save a new plan."
                            color: "#89571c"
                        }
                        Txt { width: parent.width; visible: card.modelData.state === "draft"; text: "Next, Nandi prepares a paused copy. It cannot spend while paused."; color: "#60756a" }
                        Flow {
                            width: parent.width; spacing: 10
                            Action { text: "Prepare my ad"; primary: true; visible: card.modelData.state === "draft"; enabled: !panel.modelData.busy && !card.modelData.expired; onClicked: bridge.campaignRunAction(card.modelData.id, "prepare", false) }
                            Action { text: "Review in Meta ↗"; onClicked: bridge.openCampaignRun(card.modelData.id) }
                            Action { text: "Pause ad"; visible: !!card.modelData.campaign_id && ["ready", "submitted", "uncertain", "blocked"].indexOf(card.modelData.state) >= 0; enabled: !panel.modelData.busy; onClicked: bridge.campaignRunAction(card.modelData.id, "pause", false) }
                        }
                        Column {
                            width: parent.width; spacing: 12; visible: card.modelData.state === "ready"
                            Rectangle { width: parent.width; height: 1; color: "#e0e9e3" }
                            StepTitle { number: "3"; heading: "Approve and publish" }
                            Consent {
                                id: approval; objectName: "campaignApproval"
                                text: "I reviewed the ad in Meta and approve this budget, dates, applicable taxes and Meta’s ad terms."
                            }
                            Action { text: "Publish ad"; objectName: "campaignPublish"; primary: true; enabled: approval.checked && !panel.modelData.busy && !card.modelData.expired; onClicked: { approval.checked = false; bridge.campaignRunAction(card.modelData.id, "publish", true) } }
                        }
                        Txt { width: parent.width; visible: card.modelData.state === "submitted"; text: "Submitted to Meta. Approval and delivery are still up to Meta. Open Ad reports to follow results."; color: "#245e4c" }
                        Column {
                            width: parent.width; spacing: 10
                            visible: ["uncertain", "preparing", "activating", "pausing"].indexOf(card.modelData.state) >= 0 && !panel.modelData.busy
                            Txt { width: parent.width; text: "Check Meta before continuing"; font.bold: true; color: "#89571c" }
                            Txt { width: parent.width; text: "The outcome could not be confirmed. An ad may be live. Check all copies in Meta and pause them before closing this attempt."; color: "#89571c" }
                            Consent { id: reconciled; text: "I checked Meta and confirmed all related copies are paused, including copies missing from this screen." }
                            Action { text: "Close checked attempt"; enabled: reconciled.checked; onClicked: { reconciled.checked = false; bridge.campaignRunAction(card.modelData.id, "reconcile", true) } }
                        }
                    }
                }
            }
            Txt { width: parent.width; visible: !panel.selectedRun; text: "Your saved plan will appear here. Nothing is published until you review and approve it."; color: "#60756a" }
            Action { text: "Plan another run"; visible: !!panel.selectedRun && !panel.editSettings; enabled: !panel.modelData.busy; onClicked: panel.editSettings = true }
            Txt { width: parent.width; visible: panel.modelData.busy; text: "Nandi is working on your ad…"; color: "#245e4c" }
            Txt { width: parent.width; visible: !panel.modelData.busy && !!panel.modelData.status && panel.modelData.status !== (panel.selectedRun ? panel.selectedRun.message : ""); text: panel.modelData.status || ""; color: "#60756a"; font.pixelSize: 12 }
            Action { text: (panel.historyOpen ? "Hide" : "Show") + " previous runs"; visible: (panel.modelData.runs || []).length > 1; onClicked: panel.historyOpen = !panel.historyOpen }
            Column {
                width: parent.width; spacing: 8; visible: panel.historyOpen
                Repeater {
                    model: panel.modelData.runs || []
                    delegate: Action {
                        required property var modelData
                        width: scroll.availableWidth
                        text: panel.label(modelData.state) + " · " + modelData.media + " · " + panel.dateLabel(modelData.start)
                        onClicked: { panel.selectedId = modelData.id; panel.historyOpen = false }
                    }
                }
            }
            Action { text: panel.detailsOpen ? "Hide details" : "How it works & activity"; onClicked: panel.detailsOpen = !panel.detailsOpen }
            Column {
                width: parent.width; spacing: 12; visible: panel.detailsOpen
                Txt { width: parent.width; text: "The start is scheduled 15 minutes after saving. Your review expires in 10 minutes. Meta decides actual taxes, budget minimums and approval. Windsor write access is required to prepare a copy.\n\nThe audience approximates Bangladesh university/coding adults. Meta may broaden delivery. New runs use the source ad’s current settings.\n\nPending activity means the result is unconfirmed. Nandi never retries it automatically."; color: "#60756a"; font.pixelSize: 12 }
                Txt { width: parent.width; visible: !!panel.selectedRun; text: panel.selectedRun ? "Meta campaign: Nandi WhatsApp test " + panel.selectedRun.id.slice(0, 12) : ""; font.pixelSize: 12 }
                Repeater {
                    model: (panel.modelData.receipts || []).filter(function(receipt) { return !panel.selectedRun || receipt.run === panel.selectedRun.id })
                    delegate: Txt {
                        required property var modelData
                        width: scroll.availableWidth; font.pixelSize: 12; color: "#60756a"
                        text: modelData.action + " · " + modelData.state + (modelData.entity ? " · " + modelData.entity : "")
                    }
                }
            }
        }
    }
}
