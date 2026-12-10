import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: reportWindow
    objectName: "atlasBusinessReportWindow"
    title: "Atlas Market — Business overview"
    color: "#eff3f7"
    width: Math.min(1120, Screen.width - 40)
    height: Math.min(880, Screen.height - 50)
    minimumWidth: 560
    minimumHeight: 480
    visible: false
    property var reportData: ({ready: false, metrics: [], money: [], queues: [], products: [], limitations: []})
    function open() { show(); raise(); requestActivate() }
    function openRelationships() { open(); Qt.callLater(function() { relationships.showDesk() }) }
    FollowUpDesk { id: relationships; parent: reportWindow.contentItem; onInboxOpened: reportWindow.hide() }
    Connections {
        target: bridge
        function onProjectIntegrationsChanged() {
            if (reportWindow.visible) reportWindow.reportData = bridge.atlasBusinessDashboard()
        }
    }
    component ReportText: Text {
        color: "#24344b"; wrapMode: Text.Wrap; textFormat: Text.PlainText
        font.family: "Segoe UI"; font.pixelSize: 13
    }
    component Panel: Rectangle {
        color: "white"; radius: 10; border.color: "#dce4ed"
    }
    ScrollView {
        id: scroller
        anchors.fill: parent; anchors.margins: 24
        clip: true; contentWidth: availableWidth
        Column {
            width: scroller.availableWidth; spacing: 18
            RowLayout {
                width: parent.width
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 6
                    ReportText { text: "atlas market."; color: "#155a4f"; font.pixelSize: 25; font.bold: true }
                    ReportText { Layout.fillWidth: true; text: "Business overview"; font.pixelSize: 28; font.bold: true }
                    ReportText { Layout.fillWidth: true; text: reportWindow.reportData.ready ? reportWindow.reportData.period + " · " + reportWindow.reportData.asOf : "No report loaded"; color: "#6d7e94"; font.pixelSize: 11 }
                }
                Button { objectName: "atlasVisualRefresh"; text: "Refresh"; onClicked: bridge.refreshAtlasBusinessReport() }
                Button { objectName: "atlasVisualExport"; text: "Share / Print"; enabled: !!reportWindow.reportData.ready; onClicked: bridge.exportAtlasBusinessDashboard() }
            }
            Button { objectName: "atlasRelationshipsOpen"; text: "Relationships & follow-ups"; onClicked: relationships.showDesk() }
            ReportText { width: parent.width; text: reportWindow.reportData.refreshStatus || ""; color: "#6d7e94"; font.pixelSize: 11 }
            Panel {
                width: parent.width; height: warning.implicitHeight + 24
                visible: !!reportWindow.reportData.ready && (!reportWindow.reportData.complete || reportWindow.reportData.stale)
                color: "#fff4d9"; border.color: "#e9c77a"
                ReportText { id: warning; anchors.fill: parent; anchors.margins: 12; color: "#855c1a";
                    text: (!reportWindow.reportData.complete ? "Incomplete coverage: totals may be understated. " : "") + (reportWindow.reportData.stale ? "Saved data is older than 30 minutes. Refresh before making a decision." : "") }
            }
            Rectangle {
                width: parent.width; radius: 12; color: "#173f39"
                height: summaryText.implicitHeight + 70
                Column {
                    anchors.fill: parent; anchors.margins: 18; spacing: 9
                    ReportText { text: "WHAT THE NUMBERS SAY"; color: "#a6c6b7"; font.pixelSize: 10; font.bold: true }
                    ReportText { id: summaryText; width: parent.width; text: reportWindow.reportData.summary || "Refresh the report to retrieve Atlas data."; color: "white"; font.pixelSize: 15 }
                }
            }
            Flow {
                id: metricFlow
                width: parent.width; spacing: 12
                property int columns: width >= 860 ? 4 : 2
                Repeater {
                    model: reportWindow.reportData.metrics || []
                    delegate: Panel {
                        required property var modelData
                        width: (metricFlow.width - (metricFlow.columns - 1) * 12) / metricFlow.columns
                        height: 130
                        Rectangle { anchors.top: parent.top; width: parent.width; height: 3; color: modelData.color }
                        Column {
                            anchors.fill: parent; anchors.margins: 16; spacing: 9
                            ReportText { width: parent.width; text: modelData.label; font.pixelSize: 12; color: "#6b7b90" }
                            ReportText { text: modelData.value; color: modelData.color; font.pixelSize: 33; font.bold: true }
                            ReportText { width: parent.width; text: modelData.note; color: "#7e8da0"; font.pixelSize: 10 }
                        }
                    }
                }
            }
            Panel {
                width: parent.width; height: moneyColumn.implicitHeight + 36
                visible: !!reportWindow.reportData.ready
                Column {
                    id: moneyColumn
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 18; spacing: 12
                    ReportText { text: "Orders versus verified receipts"; font.pixelSize: 17; font.bold: true }
                    ReportText { width: parent.width; text: "Order value includes unpaid orders. Each currency is shown separately."; color: "#748398"; font.pixelSize: 11 }
                    Repeater {
                        model: reportWindow.reportData.money || []
                        delegate: Column {
                            required property var modelData
                            width: moneyColumn.width; spacing: 7
                            ReportText { text: modelData.currency; font.bold: true }
                            RowLayout { width: parent.width; ReportText { Layout.fillWidth: true; text: "New-order value"; font.pixelSize: 11 } ReportText { text: modelData.orderLabel; font.bold: true } }
                            Rectangle { width: parent.width; height: 9; radius: 5; color: "#edf1f7"; Rectangle { width: parent.width * modelData.orderFraction; height: 9; radius: 5; color: "#4975d1" } }
                            RowLayout { width: parent.width; ReportText { Layout.fillWidth: true; text: "Verified receipts"; font.pixelSize: 11 } ReportText { text: modelData.receiptLabel; font.bold: true } }
                            Rectangle { width: parent.width; height: 9; radius: 5; color: "#edf1f7"; Rectangle { width: parent.width * modelData.receiptFraction; height: 9; radius: 5; color: "#208c78" } }
                        }
                    }
                    ReportText { visible: !reportWindow.reportData.money || !reportWindow.reportData.money.length; text: "No monetary amounts recorded."; color: "#748398" }
                }
            }
            Panel {
                width: parent.width; height: queueColumn.implicitHeight + 36
                visible: !!reportWindow.reportData.ready
                Column {
                    id: queueColumn
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 18; spacing: 12
                    ReportText { text: "Current operating workload"; font.pixelSize: 17; font.bold: true }
                    ReportText { text: "Active queues across all dates. Bar lengths compare queue sizes."; color: "#748398"; font.pixelSize: 11 }
                    Repeater {
                        model: reportWindow.reportData.queues || []
                        delegate: Column {
                            required property var modelData
                            width: queueColumn.width; spacing: 7
                            RowLayout { width: parent.width; ReportText { Layout.fillWidth: true; text: modelData.label } ReportText { text: modelData.value; font.bold: true } }
                            Rectangle { width: parent.width; height: 11; radius: 5; color: "#edf1f7"; Rectangle { width: parent.width * modelData.fraction; height: 11; radius: 5; color: modelData.color } }
                            ReportText { text: modelData.label === "Awaiting payment" ? "Not yet submitted for review" : modelData.overdue + " older than 24 hours"; color: modelData.overdue ? "#b77924" : "#7e8da0"; font.pixelSize: 10 }
                        }
                    }
                    ReportText { width: parent.width; text: reportWindow.reportData.priority || ""; color: "#9a6d21"; font.pixelSize: 12 }
                }
            }
            Panel {
                width: parent.width; height: productColumn.implicitHeight + 36
                visible: !!reportWindow.reportData.ready
                Column {
                    id: productColumn
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 18; spacing: 12
                    ReportText { text: "Most ordered products"; font.pixelSize: 17; font.bold: true }
                    ReportText { text: "New orders in the reporting period. This is not a profit ranking."; color: "#748398"; font.pixelSize: 11 }
                    Repeater {
                        model: reportWindow.reportData.products || []
                        delegate: Column {
                            required property var modelData
                            width: productColumn.width; spacing: 7
                            RowLayout { width: parent.width; ReportText { Layout.fillWidth: true; text: modelData.name; font.pixelSize: 12 } ReportText { text: modelData.orders; font.bold: true } }
                            Rectangle { width: parent.width; height: 9; radius: 5; color: "#edf1f7"; Rectangle { width: parent.width * modelData.fraction; height: 9; radius: 5; color: "#7969bf" } }
                        }
                    }
                    ReportText { visible: !reportWindow.reportData.products || !reportWindow.reportData.products.length; text: "No new product orders recorded."; color: "#748398" }
                }
            }
            Column {
                width: parent.width; spacing: 6; visible: !!reportWindow.reportData.ready
                ReportText { text: "How to read this report"; font.bold: true }
                Repeater { model: reportWindow.reportData.limitations || []; delegate: ReportText { required property string modelData; width: parent.width; text: "• " + modelData; color: "#768599"; font.pixelSize: 11 } }
                ReportText { width: parent.width; text: reportWindow.reportData.coverageLabel || ""; color: "#768599"; font.pixelSize: 10 }
            }
        }
    }
}
