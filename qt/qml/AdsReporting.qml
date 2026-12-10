import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: panel
    objectName: "adsReportingWindow"
    title: "Nandi · Advertising reports"
    width: Math.min(1080, Screen.width - 40)
    height: Math.min(840, Screen.height - 60)
    minimumWidth: 560; minimumHeight: 480
    color: "#eef3f7"
    property int days: 7
    property var reportData: ({metrics: [], campaigns: []})
    property var partnerData: ({rows: []})
    property var activityData: ({accounts: [], counts: {}, totalAds: 0, ready: false})
    property string feedback: ""
    property bool connectionOpen: false
    CampaignControl { id: campaignControl }
    LeadAlerts { id: leadAlerts }
    function reload() {
        reportData = bridge.adsReportingDashboard(days)
        if (typeof bridge.partnerPerformanceDashboard === "function") partnerData = bridge.partnerPerformanceDashboard(days)
        if (typeof bridge.adActivityDashboard === "function") activityData = bridge.adActivityDashboard(days)
    }
    function open() { reload(); show(); raise(); requestActivate() }
    Connections {
        target: bridge
        function onProjectIntegrationsChanged() { if (panel.visible) panel.reload() }
    }
    Timer { interval: 60000; repeat: true; running: panel.visible; onTriggered: panel.reload() }
    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: "#26384c"
        wrapMode: Text.Wrap; textFormat: Text.PlainText
    }
    ScrollView {
        id: scroll
        objectName: "adsReportingScroll"
        anchors.fill: parent; anchors.margins: 24; clip: true; contentWidth: availableWidth
        Column {
            width: scroll.availableWidth; spacing: 18
            Rectangle {
                visible: typeof bridge.adActivityDashboard !== "function"
                width: parent.width; height: hero.implicitHeight + 40; radius: 14; color: "#143e39"
                Column {
                    id: hero
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 20; spacing: 9
                    Txt { text: "NANDI / ADVERTISING"; color: "#9ddacb"; font.letterSpacing: 2; font.pixelSize: 12; width: parent.width }
                    Txt { text: "Your advertising"; color: "white"; font.pixelSize: 30; font.bold: true; width: parent.width }
                    Txt { text: "Performance reports for business decisions"; color: "#c5e3dc"; width: parent.width }
                    Txt { text: "Requested period: last " + panel.days + " days, including today"; color: "white"; width: parent.width }
                }
            }
            Flow {
                width: parent.width; spacing: 10
                ComboBox {
                    objectName: "adsReportingPeriod"
                    model: ["Last 7 days", "Last 30 days", "Last 90 days"]
                    onActivated: { panel.days = [7, 30, 90][currentIndex]; panel.reload() }
                }
                Button { objectName: "adsReportingRefresh"; text: "Refresh report"; onClicked: bridge.refreshAdsReporting(panel.days) }
                Button { text: "WhatsApp enquiries"; visible: typeof bridge.leadAlertsDashboard === "function"; onClicked: leadAlerts.open() }
                Button { text: "Run ad again"; visible: typeof bridge.campaignControlDashboard === "function"; onClicked: campaignControl.open() }
                Button { objectName: "adsReportingExport"; text: "Export / Print"; enabled: !!panel.reportData.ready || !!panel.activityData.ready; onClicked: panel.feedback = bridge.exportAdsReporting(panel.days) }
            }
            AdActivity {
                id: activityReport
                width: parent.width; report: panel.activityData
                visible: typeof bridge.adActivityDashboard === "function"
                onViewAd: function(account, identity) { bridge.openActivityAd(account, identity) }
                onAnalyseAd: function(account, identity) { bridge.generateAdSuggestions(account, identity, panel.days) }
                onCopyAd: function(account, identity) { activityReport.copyFeedback = bridge.copyAdSuggestions(account, identity, panel.days) }
            }
            Txt { text: "Chat-Ad account · Campaign results"; font.pixelSize: 22; font.bold: true; width: parent.width }
            Txt { width: parent.width; text: (panel.reportData.stale ? "STALE SNAPSHOT · " : "") + (panel.reportData.status || "") + "\nRetrieved: " + (panel.reportData.asOf || "Not synced"); color: panel.reportData.stale ? "#995719" : "#526b81" }
            Grid {
                width: parent.width; columns: width > 760 ? 4 : 2; spacing: 12
                Repeater {
                    model: panel.reportData.metrics || []
                    delegate: Rectangle {
                        required property var modelData
                        width: (scroll.availableWidth - (parent.columns - 1) * parent.spacing) / parent.columns
                        height: 116; radius: 12; color: "white"; border.color: "#dce5ed"
                        Column {
                            anchors.fill: parent; anchors.margins: 16; spacing: 12
                            Txt { text: modelData.label; color: "#65768b"; width: parent.width }
                            Txt { text: modelData.value; font.bold: true; font.pixelSize: 25; width: parent.width }
                        }
                    }
                }
            }
            Txt { width: parent.width; font.bold: true; text: "Link click rate: " + (panel.reportData.ctr || "—") + "    Cost / link click: " + (panel.reportData.cpc || "—") }
            Rectangle {
                width: parent.width; height: insight.implicitHeight + 30; color: "#dceee8"; radius: 10
                Txt { id: insight; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 15; text: panel.reportData.insight || "Choose a period to view reporting." }
            }
            Txt { text: "Campaign comparison"; font.pixelSize: 22; font.bold: true }
            Txt { visible: !(panel.reportData.campaigns || []).length; text: "No campaign rows returned for this period."; width: parent.width }
            Repeater {
                model: panel.reportData.campaigns || []
                delegate: Rectangle {
                    required property var modelData
                    width: scroll.availableWidth; height: campaignColumn.implicitHeight + 32; color: "white"; radius: 10
                    Column {
                        id: campaignColumn
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; spacing: 10
                        Txt { text: modelData.name; font.bold: true; width: parent.width }
                        Txt { text: modelData.spend + " · " + modelData.impressions + " impressions · " + modelData.linkClicks + " link clicks"; width: parent.width }
                        Rectangle {
                            width: parent.width; height: 6; color: "#e4eee9"; radius: 3
                            Rectangle { width: parent.width * modelData.fraction; height: parent.height; color: "#287963"; radius: 3 }
                        }
                    }
                }
            }
            Txt { text: "Collaborator performance & next tests"; font.pixelSize: 22; font.bold: true }
            Txt { width: parent.width; text: (panel.partnerData.stale ? "STALE · " : "") + (panel.partnerData.status || "Refresh to load collaborator reports.") + "\nRetrieved: " + (panel.partnerData.asOf || "Not synced"); color: "#526b81" }
            Txt { width: parent.width; visible: !(panel.partnerData.rows || []).length; text: "No collaborator campaign rows available. Create a partner and one tracking campaign per creative in Atlas Partner tracking, then refresh." }
            Repeater {
                model: panel.partnerData.rows || []
                delegate: Rectangle {
                    required property var modelData
                    width: scroll.availableWidth; height: partnerColumn.implicitHeight + 32; color: "white"; radius: 10
                    Column {
                        id: partnerColumn
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; spacing: 10
                        Txt { width: parent.width; text: modelData.partnerName + " · " + modelData.label; font.bold: true; font.pixelSize: 18 }
                        Txt { width: parent.width; text: "Creative: " + (modelData.creative || "Not recorded") + "\nHypothesis: " + (modelData.hypothesis || "Not recorded") }
                        Txt { width: parent.width; text: modelData.visits + " tracked visits · " + modelData.cohortOrders + " attributed orders · " + modelData.cohortSales + " verified & delivered sales\nVisit conversion: " + modelData.conversion + " · Media spend: " + modelData.spend + " · Cost / completed sale: " + modelData.costPerSale }
                        Txt { width: parent.width; text: "Next test: " + modelData.suggestion; color: "#286b58" }
                        Txt { width: parent.width; text: "Attributed revenue: " + modelData.revenueText + "\nRevenue / media spend: " + modelData.mediaReturn + " · Excludes product costs, tax and collaborator fees" }
                        TextField { width: parent.width; readOnly: true; selectByMouse: true; text: modelData.link }
                    }
                }
            }
            Txt { width: parent.width; text: panel.partnerData.limitations || ""; font.pixelSize: 12; color: "#64768b" }
            Button { text: panel.connectionOpen ? "Hide connection settings" : panel.reportData.hasCredential ? "Reporting settings" : "Connect Windsor for live reports"; onClicked: panel.connectionOpen = !panel.connectionOpen }
            Column {
                width: parent.width; spacing: 12; visible: panel.connectionOpen || !panel.reportData.hasCredential
                Txt { text: "Reporting connection"; font.pixelSize: 20; font.bold: true }
                Txt { width: parent.width; text: panel.reportData.hasCredential ? "Your private key is saved. Nandi checks reports every 15 minutes while open." : "Enter your Windsor API key privately to refresh reports in Nandi." }
                RowLayout {
                    width: parent.width
                    TextField { id: key; objectName: "adsReportingKey"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Windsor API key"; selectByMouse: true }
                    Button { text: "Save key"; enabled: key.text.length > 0; onClicked: { panel.feedback = bridge.saveAdsReportingKey(key.text); key.clear(); panel.reload() } }
                }
                Txt { width: parent.width; text: panel.reportData.limitations || ""; color: "#64768b"; font.pixelSize: 12 }
            }
            Txt { width: parent.width; text: panel.feedback; visible: text.length > 0 }
        }
    }
}
