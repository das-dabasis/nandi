import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: panel
    objectName: "leadAlertsWindow"
    title: "Nandi · WhatsApp enquiries"
    width: Math.min(760, Screen.width - 40); height: Math.min(820, Screen.height - 60)
    minimumWidth: 500; minimumHeight: 440; color: "#eef3f0"
    property var report: ({items: [], unread: 0, sound: true, connected: false})
    function reload() { if (typeof bridge.leadAlertsDashboard === "function") report = bridge.leadAlertsDashboard() }
    function open() { reload(); show(); raise(); requestActivate() }
    Connections {
        target: bridge
        function onProjectIntegrationsChanged() { if (panel.visible) panel.reload() }
    }
    Timer { interval: 10000; running: panel.visible; repeat: true; onTriggered: panel.reload() }
    component Txt: Text { font.family: "Segoe UI"; font.pixelSize: 14; color: "#274a3c"; wrapMode: Text.Wrap; textFormat: Text.PlainText }
    ScrollView {
        id: scroll
        anchors.fill: parent; anchors.margins: 22; clip: true; contentWidth: availableWidth
        Column {
            width: scroll.availableWidth; spacing: 15
            Txt { text: "WhatsApp enquiries"; font.pixelSize: 27; font.bold: true; width: parent.width }
            Txt { width: parent.width; text: panel.report.status || ""; color: panel.report.connected ? "#28784d" : "#956028" }
            Flow {
                width: parent.width; spacing: 10
                Button { text: "Refresh"; onClicked: bridge.refreshLeadAlerts() }
                Button { text: "Open Atlas CRM ↗"; onClicked: bridge.openAtlasLeads() }
                CheckBox { text: "Sound for new enquiries"; checked: !!panel.report.sound; onToggled: bridge.setLeadAlertSound(checked) }
            }
            Rectangle {
                width: parent.width; height: manual.implicitHeight + 32; radius: 12; color: "white"
                Column {
                    id: manual
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; spacing: 10
                    Txt { text: "Add an enquiry manually"; font.pixelSize: 20; font.bold: true; width: parent.width }
                    Txt { width: parent.width; text: "Use this for messages already in your WhatsApp Business app. This saves a CRM lead; it does not send a reply or verify the ad source."; color: "#6a7f71" }
                    TextField { id: name; width: parent.width; placeholderText: "Name (optional)"; maximumLength: 100; Accessible.name: "Enquiry name" }
                    TextField { id: phone; objectName: "manualLeadPhone"; width: parent.width; placeholderText: "WhatsApp number, with country code"; maximumLength: 24; Accessible.name: "Enquiry phone number" }
                    TextField { id: interest; width: parent.width; placeholderText: "Product they are interested in (optional)"; maximumLength: 160; Accessible.name: "Product interest" }
                    TextField { id: followUp; width: parent.width; placeholderText: "Next follow-up: YYYY-MM-DD (optional, 10 AM Bangladesh time)"; maximumLength: 10; Accessible.name: "Follow-up date" }
                    TextArea { id: note; width: parent.width; placeholderText: "What they want / your follow-up note"; wrapMode: TextEdit.Wrap; Accessible.name: "Enquiry note" }
                    Button { objectName: "saveManualLead"; text: panel.report.manualBusy ? "Saving…" : "Save enquiry in Atlas"; enabled: phone.text.trim().length >= 8 && !panel.report.manualBusy; onClicked: bridge.captureWhatsAppLead(name.text, phone.text, note.text, interest.text, followUp.text) }
                    Txt { width: parent.width; text: panel.report.manualStatus || ""; color: "#956028" }
                    Txt { width: parent.width; text: "If the bridge is offline, you can add the contact directly in Atlas CRM using Import numbers. Do not paste customer phone numbers into assistant chat."; font.pixelSize: 12; color: "#6a7f71" }
                }
            }
            Txt { text: (panel.report.unread || 0) + " enquiries to review"; font.pixelSize: 20; font.bold: true }
            Txt { visible: !(panel.report.items || []).length; width: parent.width; text: "No captured enquiries yet. Automatic capture needs WhatsApp API/webhook setup; it cannot read your phone app by itself."; color: "#6a7f71" }
            Repeater {
                model: panel.report.items || []
                delegate: Rectangle {
                    required property var modelData
                    width: scroll.availableWidth; height: lead.implicitHeight + 28; radius: 10; color: modelData.acknowledged ? "#e3eae5" : "white"
                    Column {
                        id: lead
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14; spacing: 8
                        Txt { width: parent.width; text: modelData.displayName + " · " + modelData.maskedPhone; font.bold: true }
                        Txt { width: parent.width; text: modelData.source === "ad_referral" ? "Meta supplied ad-referral evidence" : modelData.source === "post_referral" ? "Meta supplied post-referral evidence" : modelData.source === "manual" ? "Manually recorded · ad origin not verified" : "WhatsApp message · ad origin not provided"; color: "#6a7f71"; font.pixelSize: 12 }
                        Txt { width: parent.width; text: new Date(modelData.messageAt).toLocaleString() + (modelData.newLead ? " · New CRM lead" : " · Existing CRM contact"); font.pixelSize: 12 }
                        Button { text: modelData.acknowledged ? "Reviewed" : "Mark reviewed"; enabled: !modelData.acknowledged; onClicked: bridge.acknowledgeLeadAlert(modelData.id) }
                    }
                }
            }
            Txt { width: parent.width; text: panel.report.note || ""; font.pixelSize: 12; color: "#6a7f71" }
        }
    }
}
