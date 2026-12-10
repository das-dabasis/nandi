import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TradingScroll {
    id: page; property var controller; clip: true
    property var profile: controller ? controller.draft : ({})
    property var trade: controller ? controller.tradeDraft : ({})
    property bool usable: controller && controller.integrationConnected && !controller.integrationStopping
    contentHeight: settingsBody.implicitHeight
    component Caption: Text { color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
    ColumnLayout {
        id: settingsBody; width: page.availableWidth-12; height: implicitHeight; spacing: 16
        Text { text: "Entry & protection"; color: "#e5f1ec"; font.pixelSize: 22; font.weight: Font.DemiBold }
        Caption { Layout.fillWidth: true; text: "Complete settings from the shared live profile. ROI and distance fractions retain the exact units used by the trading engine. Changes affect a new session after you save." }
        Flow {
            Layout.fillWidth: true; spacing: 8
            TradingButton { text: "Save live profile"; enabled: page.usable && page.controller.valid && !page.controller.busy; onClicked: page.controller.savePreferences() }
            TradingButton { text: "Reload saved"; enabled: page.usable && !page.controller.busy; onClicked: discardDialog.open() }
            TradingButton { text: "Copy from backtest"; enabled: page.usable && !page.controller.busy; onClicked: copyDialog.open() }
            TradingButton { text: "Keep backtest profile"; enabled: page.usable && !page.controller.busy; onClicked: page.controller.inspect("export_profile",{}) }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: tradeBody.implicitHeight+28; radius: 10; color: "#172927"; border.color: "#304b43"
            ColumnLayout {
                id: tradeBody; anchors.fill: parent; anchors.margins: 14; spacing: 10
                Text { text: "Direction, capital & leverage"; color: "#79e2ca"; font.pixelSize: 16 }
                Caption { text: "Stored separately in the existing trade settings. Saving preserves sound, theme and other existing keys."; Layout.fillWidth: true }
                Flow {
                    Layout.fillWidth: true; spacing: 12
                    Repeater {
                        model: [{id:"entry_mode",label:"Bot direction",values:["BOTH","LONG","SHORT"]},{id:"manual_side",label:"Manual direction",values:["LONG","SHORT"]}]
                        Column {
                            required property var modelData; width: modelData.id==="entry_mode" ? 270 : 190; spacing: 5
                            Caption { text: modelData.label }
                            Row {
                                Repeater { model: modelData.values
                                    TradingCheck { required property string modelData; text: modelData; checked: page.trade[parent.parent.modelData.id]===modelData; enabled: page.usable; onClicked: page.controller.setTradeField(parent.parent.modelData.id,modelData) }
                                }
                            }
                        }
                    }
                    Repeater {
                        model: [{id:"bot_risk",label:"Bot allocation (%)"},{id:"leverage",label:"Bot leverage (×)"},{id:"manual_risk",label:"Manual allocation (%)"},{id:"manual_leverage",label:"Manual leverage (×)"}]
                        Column { required property var modelData; width: 180; spacing: 5
                            Caption { text: modelData.label }
                            TradingField { width: parent.width; enabled: page.usable; text: page.trade[modelData.id]===undefined ? "" : String(page.trade[modelData.id]); onEditingFinished: page.controller.setTradeField(modelData.id,text) }
                        }
                    }
                }
                TradingButton { objectName: "qtTradingSaveSizing"; text: "Save trade settings"; enabled: page.usable && page.controller.valid && !page.controller.busy; onClicked: page.controller.saveTradeSettings() }
            }
        }
        Repeater {
            model: page.controller ? page.controller.settingsGroups : []
            Rectangle {
                required property var modelData
                Layout.fillWidth: true; implicitHeight: groupBody.implicitHeight+28; radius: 10; color: "#172927"; border.color: "#304b43"
                ColumnLayout {
                    id: groupBody; anchors.fill: parent; anchors.margins: 14; spacing: 12
                    Text { text: modelData.title; color: "#79e2ca"; font.pixelSize: 16 }
                    Flow {
                        Layout.fillWidth: true; spacing: 12
                        Repeater {
                            model: modelData.fields
                            Column {
                                required property var modelData; width: 240; spacing: 6
                                objectName: "tradingSetting_"+modelData.id
                                Caption { width: parent.width; text: modelData.label }
                                TradingCheck { visible: modelData.kind==="bool"; text: "Enabled"; checked: !!page.profile[modelData.id]; enabled: page.usable; onClicked: page.controller.setField(modelData.id,checked) }
                                TradingField { visible: modelData.kind!=="bool"; width: parent.width; enabled: page.usable; text: page.profile[modelData.id]===undefined || page.profile[modelData.id]===null ? "" : String(page.profile[modelData.id]); onEditingFinished: page.controller.setField(modelData.id,text) }
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: legacyBody.implicitHeight+28; radius: 10; color: "#172927"; border.color: "#304b43"
            ColumnLayout {
                id: legacyBody; anchors.fill: parent; anchors.margins: 14; spacing: 10
                Text { text: "Existing strategy selections"; color: "#79e2ca"; font.pixelSize: 16 }
                Caption { Layout.fillWidth: true; text: "These indicator and detector toggles are used by Existing strategy. Stored research uses the individual feature/timeframe selections in Research Layers." }
                Repeater {
                    model: ["indicators","events"]
                    ColumnLayout {
                        required property string modelData; property string kind: modelData; Layout.fillWidth: true
                        Caption { text: kind==="indicators" ? "Indicators" : "Event detectors" }
                        Flow { Layout.fillWidth: true
                            Repeater {
                                model: (page.controller ? page.controller.state : {})["legacy_"+kind] || []
                                TradingCheck { required property string modelData; text: modelData; width: 240; enabled: page.usable; checked: (page.profile["enabled_"+kind] || []).indexOf(modelData)>=0; onClicked: page.controller.selectLegacy(kind,modelData,checked) }
                            }
                        }
                    }
                }
            }
        }
        Caption { text: "Live sessions keep a captured profile. Reloading a saved draft does not modify an open position."; Layout.fillWidth: true }
    }
    TradingDialog { id: discardDialog; title: "Reload saved settings?"; anchors.centerIn: parent; width: 430; height: 230; modal: true; standardButtons: Dialog.Ok|Dialog.Cancel
        contentItem: Label { text: "Unsaved preference and sizing edits will be discarded."; wrapMode: Text.Wrap }
        onAccepted: page.controller.reloadPreferences()
    }
    TradingDialog { id: copyDialog; title: "Copy backtest as a draft?"; anchors.centerIn: parent; width: 430; height: 245; modal: true; standardButtons: Dialog.Ok|Dialog.Cancel
        contentItem: Label { text: "Replace the preference draft with the kept backtest profile? Live trading settings remain unchanged until you save."; wrapMode: Text.Wrap }
        onAccepted: page.controller.inspect("copy_backtest",{})
    }
}
