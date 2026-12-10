import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: panel
    objectName: "atlasMarketingWindow"
    title: "Nandi · Atlas Market marketing"
    width: Math.min(1100, Screen.width - 40); height: Math.min(900, Screen.height - 50)
    minimumWidth: 560; minimumHeight: 480; color: "#eef3f7"
    property var reportData: ({metrics: [], checks: [], copy: [], progress: []})
    function open() { show(); raise(); requestActivate() }
    Connections {
        target: bridge
        function onProjectIntegrationsChanged() { if (panel.visible) panel.reportData = bridge.atlasMarketingDashboard() }
    }
    component LabelText: Text {
        color: "#26384c"; font.family: "Segoe UI"; font.pixelSize: 14
        wrapMode: Text.Wrap; textFormat: Text.PlainText
    }
    component Card: Rectangle { radius: 12; color: "white"; border.color: "#dce5ed" }
    ScrollView {
        id: scroll
        anchors.fill: parent; anchors.margins: 24; clip: true; contentWidth: availableWidth
        Column {
            width: scroll.availableWidth; spacing: 18
            RowLayout {
                width: parent.width
                ColumnLayout {
                    Layout.fillWidth: true
                    LabelText { text: "ATLAS MARKET / GROWTH"; font.letterSpacing: 2; color: "#21796a"; font.pixelSize: 12 }
                    LabelText { text: "Marketing command center"; font.pixelSize: 28; font.bold: true; Layout.fillWidth: true }
                }
                Button { objectName: "atlasMarketingRefresh"; text: "Refresh metrics"; onClicked: bridge.refreshAtlasMarketing() }
            }
            Rectangle {
                width: parent.width; height: hero.implicitHeight + 40; color: "#133d38"; radius: 14
                Column {
                    id: hero; anchors.fill: parent; anchors.margins: 20; spacing: 10
                    LabelText { width: parent.width; text: panel.reportData.name || "Atlas Market campaign"; color: "#b6dfd4" }
                    LabelText { text: (panel.reportData.budget || "10.00 USDT") + " total pilot budget"; color: "white"; font.pixelSize: 30; font.bold: true; width: parent.width }
                    LabelText { width: parent.width; text: panel.reportData.audience || ""; color: "#b6dfd4" }
                    LabelText { width: parent.width; text: panel.reportData.budgetNote || ""; color: "#ffe1a7"; font.pixelSize: 13 }
                }
            }
            Grid {
                width: parent.width; columns: width > 800 ? 4 : 2; spacing: 12
                Repeater {
                    model: panel.reportData.metrics || []
                    delegate: Card {
                        required property var modelData
                        width: (scroll.availableWidth - (parent.columns - 1) * parent.spacing) / parent.columns
                        height: 132
                        Column {
                            anchors.fill: parent; anchors.margins: 16; spacing: 9
                            LabelText { text: modelData.label; color: "#64778b"; width: parent.width }
                            LabelText { text: modelData.value; font.pixelSize: 25; font.bold: true; width: parent.width }
                            LabelText { text: modelData.note; color: "#64778b"; font.pixelSize: 11; width: parent.width }
                        }
                    }
                }
            }
            LabelText { width: parent.width; text: "Link click rate: " + (panel.reportData.ctr || "—") + "    Cost / link click: " + (panel.reportData.cpc || "—") + "    Confirmed customers: " + (panel.reportData.customers || "Not measured"); font.bold: true }
            LabelText { width: parent.width; text: (panel.reportData.stale ? "STALE SNAPSHOT · " : "") + (panel.reportData.status || "") + "\nAs of: " + (panel.reportData.asOf || "Not synced") + " · Reporting since " + (panel.reportData.since || "—"); color: panel.reportData.stale ? "#9b5718" : "#526b81" }
            RowLayout {
                width: parent.width
                CheckBox { objectName: "atlasMarketingMonitor"; text: "Monitor every 15 minutes while Nandi is open"; checked: !!panel.reportData.monitor; onClicked: bridge.setAtlasMarketingMonitor(checked); Layout.fillWidth: true }
                Button { text: "Open Meta Ads Manager"; onClicked: bridge.openAtlasAdsManager() }
            }
            LabelText { text: "Your campaign journey"; font.pixelSize: 20; font.bold: true }
            Repeater {
                model: panel.reportData.progress || []
                delegate: LabelText { required property var modelData; width: scroll.availableWidth; text: (modelData.ready ? "•  " : "○  ") + modelData.label + "  ·  " + modelData.detail; color: modelData.ready ? "#21796a" : "#61768a" }
            }
            LabelText { text: "Ad copy · English + বাংলা"; font.pixelSize: 20; font.bold: true }
            Repeater {
                model: panel.reportData.copy || []
                delegate: Card {
                    required property var modelData
                    width: scroll.availableWidth; height: copyColumn.implicitHeight + 36
                    Column {
                        id: copyColumn; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 18; spacing: 10
                        LabelText { text: "DRAFT / " + modelData.language; color: "#21796a"; font.pixelSize: 12 }
                        LabelText { text: modelData.headline; font.bold: true; font.pixelSize: 21; width: parent.width }
                        LabelText { text: modelData.body; width: parent.width }
                        LabelText { text: modelData.cta + " →"; color: "#21796a"; font.bold: true }
                    }
                }
            }
            LabelText { text: "Tracked landing URL"; font.bold: true }
            TextArea { width: parent.width; text: panel.reportData.landing || ""; readOnly: true; wrapMode: TextEdit.Wrap; selectByMouse: true; textFormat: TextEdit.PlainText }
            LabelText { text: "Facebook Page"; font.bold: true }
            RowLayout {
                width: parent.width
                TextField { id: pageUrl; objectName: "atlasMarketingPage"; Layout.fillWidth: true; text: panel.reportData.pageUrl || ""; placeholderText: "https://www.facebook.com/your-page/"; selectByMouse: true }
                Button { text: "Save Page"; onClicked: pageStatus.text = bridge.saveAtlasMarketingPage(pageUrl.text) }
            }
            LabelText { id: pageStatus; width: parent.width; font.pixelSize: 12; color: "#64778b" }
            LabelText { text: "Launch checklist"; font.pixelSize: 20; font.bold: true }
            Repeater {
                model: panel.reportData.checks || []
                delegate: LabelText { required property var modelData; width: scroll.availableWidth; text: (modelData.ready ? "•  " : "○  ") + modelData.label; color: modelData.ready ? "#21796a" : "#9b5718" }
            }
            Card {
                width: parent.width; height: caveat.implicitHeight + 32
                LabelText { id: caveat; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; text: panel.reportData.limitations || ""; font.pixelSize: 12; color: "#61768a" }
            }
        }
    }
}
