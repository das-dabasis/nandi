import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TradingScroll {
    id: page; property var controller; clip: true
    property var account: (controller ? controller.extra : {}).account || ({})
    property bool usable: controller && controller.integrationConnected && !controller.integrationStopping && !controller.busy
    property string pending: ""
    contentHeight: accountBody.implicitHeight
    component Caption: Text { color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
    ColumnLayout {
        id: accountBody; width: page.availableWidth-12; height: implicitHeight; spacing: 14
        Text { text: "Account & license"; color: "#e5f1ec"; font.pixelSize: 22; font.weight: Font.DemiBold }
        Caption { Layout.fillWidth: true; text: "Uses the same local Binance and license files as the trading app. Saved credentials are never returned to Nandi chat, the workspace snapshot or its logs." }
        TradingButton { objectName: "qtTradingAccountStatus"; text: "Check local status"; enabled: page.usable; onClicked: page.controller.inspect("account",{}) }
        Caption { Layout.fillWidth: true; text: "Saved API keys: "+(page.account.saved_keys ? "present" : "not checked or missing")+" · Environment credentials: "+(page.account.environment_keys ? "present" : "not checked or missing") }
        TradingField { id: key; objectName: "qtTradingApiKey"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "New Binance API key" }
        TradingField { id: secret; objectName: "qtTradingApiSecret"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "New Binance API secret" }
        RowLayout {
            TradingButton { text: "Save API keys"; enabled: page.usable && !!key.text && !!secret.text; onClicked: {page.pending="save_keys";confirm.open()} }
            TradingButton { text: "Clear saved keys"; enabled: page.usable; onClicked: {page.pending="clear_keys";confirm.open()} }
        }
        TradingField { id: binanceId; Layout.fillWidth: true; placeholderText: "Binance ID"; text: page.account.binance_id || "" }
        RowLayout {
            TradingButton { text: "Save Binance ID"; enabled: page.usable && !!binanceId.text; onClicked: page.controller.inspect("save_account",{action:"save_id",binance_id:binanceId.text}) }
            TradingButton { text: "Clear Binance ID"; enabled: page.usable; onClicked: {page.pending="clear_id";confirm.open()} }
        }
        Rectangle {
            Layout.fillWidth: true; radius: 8; color: "#172927"; implicitHeight: licenseText.implicitHeight+28
            Text { id: licenseText; anchors.fill: parent; anchors.margins: 14; color: "#e5f1ec"; wrapMode: Text.Wrap
                text: "License: "+((page.account.license || {}).status || "Not checked")+"\nPlan: "+((page.account.license || {}).plan || "—")+" · Days left: "+((page.account.license || {}).days_left || 0)+"\n"+((page.account.license || {}).reason || "") }
        }
        TradingField { id: licenseKey; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "License activation key" }
        RowLayout {
            TradingButton { text: "Activate license"; enabled: page.usable && !!licenseKey.text; onClicked: {page.pending="activate_license";confirm.open()} }
            TradingButton { text: "Start existing trial"; enabled: page.usable; onClicked: {page.pending="start_trial";confirm.open()} }
            TradingButton { text: "Copy machine ID"; enabled: !!(page.account.license || {}).machine_id; onClicked: page.controller.copyText(page.account.license.machine_id) }
            TradingButton { text: "Check public IP"; enabled: page.usable; onClicked: page.controller.inspect("save_account",{action:"public_ip"}) }
            TradingButton { text: "Copy public IP"; enabled: !!page.account.public_ip; onClicked: page.controller.copyText(page.account.public_ip) }
        }
        Caption { Layout.fillWidth: true; text: "Changing local credentials requires a stopped managed runtime. Clearing saved keys does not remove credentials already inherited by other processes. No bot is started by these forms." }
    }
    TradingDialog { id: confirm; title: "Confirm account change"; anchors.centerIn: parent; width: Math.min(460,page.width); height: 245; modal: true; standardButtons: Dialog.Ok|Dialog.Cancel
        contentItem: Label { text: "Apply this change to the trading application's local account files? Existing sessions keep their captured credentials."; wrapMode: Text.Wrap }
        onAccepted: {
            var payload={action:page.pending}
            if(page.pending==="save_keys"){payload.key=key.text;payload.secret=secret.text}
            if(page.pending==="activate_license")payload.license=licenseKey.text
            page.controller.inspect("save_account",payload)
            key.clear();secret.clear();licenseKey.clear()
        }
    }
    onVisibleChanged: if(!visible){key.clear();secret.clear();licenseKey.clear()}
}
