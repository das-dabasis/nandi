import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

TradingScroll {
    id: page; property var controller; clip: true
    property bool usable: controller && controller.integrationConnected && !controller.integrationStopping
    property var results: controller ? controller.extra : ({})
    property var selected: ({})
    property string pendingOperation: ""
    property var schema: results.schema || ({})
    contentHeight: databaseBody.implicitHeight
    component Caption: Text { color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
    function refreshRuns() { controller.inspect("database_jobs",{}) }
    function launch() {
        controller.inspect("launch_database",{operation: pendingOperation,database:pendingOperation==="download" ? source.text : target.text,days:days.text,
            source: local.checked && !offline.checked && pendingOperation==="grab" ? source.text : "",offline: offline.checked,observations: observations.checked,
            minutes: minutes.text,pages: pages.text,replace_target: replace.checked})
    }
    FileDialog { id: targetPicker; title: "Choose destination database"; fileMode: FileDialog.SaveFile; nameFilters:["SQLite database (*.db *.sqlite *.sqlite3)"]; onAccepted: target.text=page.controller.localPath(String(selectedFile)) }
    FileDialog { id: sourcePicker; title: "Choose source database"; nameFilters:["SQLite database (*.db *.sqlite *.sqlite3)"]; onAccepted: source.text=page.controller.localPath(String(selectedFile)) }
    ColumnLayout {
        id: databaseBody; width: page.availableWidth-12; height: implicitHeight; spacing: 14
        Text { text: "Database operations"; color: "#e5f1ec"; font.pixelSize: 22; font.weight: Font.DemiBold }
        Caption { text: "Create the schema, build history from one-minute candles, then keep missing evidence current. These actions use the same durable task service as the original application."; Layout.fillWidth: true }
        RowLayout { Layout.fillWidth: true
            TradingField { id: target; objectName: "qtTradingDatabaseTarget"; Layout.fillWidth: true; text: (page.controller ? page.controller.state : {}).database || ""; placeholderText: "Destination database" }
            TradingButton { text: "Browse target"; onClicked: targetPicker.open() }
        }
        RowLayout {
            TradingCheck { id: local; text: "Local one-minute source"; checked: true }
            TradingCheck { id: offline; text: "Prepare existing candles only" }
            TradingCheck { id: replace; text: "Replace destination after backup" }
        }
        RowLayout { Layout.fillWidth: true; visible: local.checked && !offline.checked
            TradingField { id: source; objectName: "qtTradingDatabaseSource"; Layout.fillWidth: true; text: (page.controller ? page.controller.state : {}).local_source_database || ""; placeholderText: "Local source database; missing minutes use Binance" }
            TradingButton { text: "Browse source"; onClicked: sourcePicker.open() }
        }
        Flow {
            Layout.fillWidth: true; spacing: 12
            Column { width: 160; spacing: 5; Caption { text: "Historical days" } TradingField { id: days; width: parent.width; text: "30" } }
            Column { width: 160; spacing: 5; Caption { text: "Trade capture minutes" } TradingField { id: minutes; width: parent.width; text: "2" } }
            Column { width: 160; spacing: 5; Caption { text: "Trade page limit" } TradingField { id: pages; width: parent.width; text: "10" } }
            TradingCheck { id: observations; text: "Capture genuine flow inputs"; checked: true }
        }
        Caption { text: "Trade capture settings limit new order-flow observations, not candle history. Historical book/trade evidence is unavailable where it was never recorded."; Layout.fillWidth: true }
        Flow {
            Layout.fillWidth: true; spacing: 8
            Repeater {
                model: [{id:"create",name:"Create database"},{id:"grab",name:"Grab historical data"},{id:"missing",name:"Update missing data"}]
                TradingButton { required property var modelData; objectName: "qtDatabase_"+modelData.id; text: modelData.name; enabled: page.usable && !page.controller.busy; onClicked: {page.pendingOperation=modelData.id;launchDialog.open()} }
            }
            TradingButton { text: "Check schema"; enabled: page.usable && !page.controller.busy; onClicked: page.controller.inspect("schema",{database:target.text}) }
            TradingButton { text: "Refresh runs"; enabled: page.controller && page.controller.integrationConnected && !page.controller.busy; onClicked: page.refreshRuns() }
            TradingButton { text: "Open database folder"; enabled: !!target.text; onClicked: page.controller.openDatabaseFolder(target.text) }
            TradingButton { text: "Download shared source"; enabled: page.usable && !page.controller.busy; onClicked: {page.pendingOperation="download";launchDialog.open()} }
        }
        Rectangle {
            Layout.fillWidth: true; color: "#172927"; radius: 9; implicitHeight: schemaBody.implicitHeight+24
            ColumnLayout { id: schemaBody; anchors.fill: parent; anchors.margins: 12; spacing: 8
                Text { text: "Schema coverage"; color: "#79e2ca"; font.pixelSize: 16 }
                Caption { Layout.fillWidth: true; text: page.schema.actual_tables===undefined ? "Check the selected file to verify tables and required columns." : page.schema.actual_tables+" tables · "+(page.schema.missing_tables || []).length+" missing tables · "+(page.schema.missing_columns || []).length+" missing column sets" }
                Repeater {
                    model: page.schema.groups || []
                    ColumnLayout {
                        required property var modelData; Layout.fillWidth: true
                        TradingCheck { id: expandGroup; text: modelData.name || modelData.family || "Tables" }
                        Repeater {
                            model: expandGroup.checked ? (modelData.tables || []) : []
                            Caption { required property var modelData; Layout.fillWidth: true; text: JSON.stringify(modelData) }
                        }
                    }
                }
                Caption { Layout.fillWidth: true; text: "Schema presence does not prove complete history or trading readiness." }
            }
        }
        Text { text: "Runs & logs"; color: "#e5f1ec"; font.pixelSize: 18 }
        Repeater {
            model: (page.results.database_jobs || {}).rows || (page.controller ? page.controller.state : {}).database_jobs || []
            Rectangle {
                required property var modelData; Layout.fillWidth: true; implicitHeight: 68; radius: 8; color: "#172927"
                RowLayout { anchors.fill: parent; anchors.margins: 10
                    ColumnLayout { Layout.fillWidth: true
                        Text { text: modelData.title || "Database task"; color: "#e5f1ec"; font.pixelSize: 14 }
                        Caption { text: modelData.status+" · "+(modelData.database || "") }
                    }
                    TradingButton { text: "Read log"; enabled: !page.controller.busy; onClicked: {page.selected=modelData;page.controller.inspect("database_log",{record:modelData.record_path,position:0})} }
                    TradingButton { text: "Stop task"; enabled: (modelData.status==="running" || modelData.status==="launching") && !page.controller.busy; onClicked: {page.selected=modelData;stopDialog.open()} }
                }
            }
        }
        TextArea { objectName: "qtDatabaseLog"; Layout.fillWidth: true; Layout.preferredHeight: 200; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; color: "#bdd3ca"; font.family: "Consolas"; font.pixelSize: 12; text: (page.results.database_log || {}).content || "Select a run to inspect its saved log."; background: Rectangle { color: "#132322"; radius: 8 } }
    }
    TradingDialog { id: launchDialog; title: "Start database operation?"; anchors.centerIn: parent; width: Math.min(520,page.width); height: 340; modal: true; standardButtons: Dialog.Ok|Dialog.Cancel
        contentItem: Label { wrapMode: Text.Wrap; text: "Operation: "+page.pendingOperation+"\nTarget: "+(page.pendingOperation==="download" ? source.text : target.text)+"\n\n"+(page.pendingOperation==="download" ? "Download the shared SQLite source; existing files are never replaced." : offline.checked ? "Prepare stored data without downloading new candles." : page.pendingOperation==="grab" && local.checked ? "Use local one-minute candles and Binance for gaps." : "Use Binance for new or missing candles.")+"\nTasks run independently and retain their own logs. Disconnect waits for owned work to stop." }
        onAccepted: page.launch()
    }
    TradingDialog { id: stopDialog; title: "Stop selected task?"; anchors.centerIn: parent; width: 440; height: 235; modal: true; standardButtons: Dialog.Ok|Dialog.Cancel
        contentItem: Label { text: "Stop this database task? Committed data and saved reports remain. Review them before restarting."; wrapMode: Text.Wrap }
        onAccepted: page.controller.inspect("stop_database",{record:page.selected.record_path})
    }
}
