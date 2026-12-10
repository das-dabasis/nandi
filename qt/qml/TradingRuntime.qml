import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TradingScroll {
    id: page; property var controller; clip: true
    property var runtime: (controller ? controller.state : {}).runtime || ({})
    property bool active: !!runtime.running
    property bool exchange: active && runtime.paper_only===false
    property bool usable: controller && controller.integrationConnected && !controller.busy && !controller.integrationStopping
    property bool recoveryPending: !!(controller ? controller.state : {}).recovery_available || !!(controller ? controller.state : {}).recovery_error
    property string pending: ""
    contentHeight: runtimeBody.implicitHeight
    component Caption: Text { color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap }
    function submit() {
        if(pending==="start_exchange")controller.startExchange()
        else if(pending==="start_bot")controller.startBot()
        else if(pending==="resume_position")controller.resumePosition()
        else if(pending==="archive_recovery")controller.inspect("archive_recovery",{revision:((controller.extra || {}).review_recovery || {}).revision,confirmed_closed:true,scope:controller.state.recovery_scope || "original"})
        else if(pending==="register_position")controller.runtimeAction(pending,{direction:shortSide.checked ? "SHORT" : "LONG",
            entry_price:Number(price.text),quantity:Number(quantity.text),initial_balance:Number(balance.text),
            allocation_value:Number(allocation.text),leverage:Number(leverage.text),fee_rate_per_side:Number(fee.text),reason:reason.text})
        else if(pending==="manual_entry")controller.runtimeAction(pending,{direction:shortSide.checked ? "SHORT" : "LONG",risk:Number(allocation.text),leverage:Number(leverage.text)})
        else controller.runtimeControl(pending)
    }
    ColumnLayout {
        id: runtimeBody; width: page.availableWidth-12; height: implicitHeight; spacing: 14
        Text { text: "Session & manual controls"; color: "#e5f1ec"; font.pixelSize: 22; font.weight: Font.DemiBold }
        Text { Layout.fillWidth: true; text: page.active ? (page.exchange ? "EXECUTION · Existing configured exchange mode" : "OBSERVATION · Automatic exchange orders disabled") : "Start Bot uses the existing configured runtime mode."; color: page.exchange ? "#efc078" : "#79e2ca"; wrapMode: Text.Wrap; font.pixelSize: 14 }
        Caption { Layout.fillWidth: true; text: page.runtime.status || "No runtime is connected. A project data connection alone does not start trading." }
        Text { objectName: "qtRuntimeStartupError"; Layout.fillWidth: true; visible: !page.active && !!page.runtime.last_error; text: page.runtime.last_error || ""; color: "#eea795"; wrapMode: Text.Wrap }
        Text { Layout.fillWidth: true; visible: !!page.runtime.market_paused; text: "Bot running · Trading paused: "+(page.runtime.pause_reason || "Account or safety check"); color: "#efc078"; wrapMode: Text.Wrap; font.pixelSize: 13 }
        Caption { Layout.fillWidth: true; visible: !!page.runtime.recovery_notice; text: page.runtime.recovery_notice || "" }
        Text { Layout.fillWidth: true; visible: !!page.runtime.ready_for_development; text: "BOT STOPPED · You can now make development changes, then start it again."; color: "#79e2ca"; wrapMode: Text.Wrap; font.pixelSize: 14 }
        Rectangle {
            Layout.fillWidth: true; visible: !!(page.controller ? page.controller.state : {}).recovery_available
            implicitHeight: recoveryBody.implicitHeight+26; radius: 8; color: "#342b20"; border.color: "#79613c"
            ColumnLayout {
                id: recoveryBody; anchors.fill: parent; anchors.margins: 13; spacing: 9
                Text {
                    id: savedPositionText; Layout.fillWidth: true; color: "#efc078"; wrapMode: Text.Wrap; font.pixelSize: 13
                    property var saved: (page.controller ? page.controller.state : {}).recovery_summary || ({})
                    text: "Saved position recovery · "+(saved.symbol || "")+" "+(saved.direction || "")+"\n"+(saved.state || "Requires review")+"\nStart Bot is disabled until this saved position is resolved. Check saved position first. If still open, resume tracking with entries paused, then use Manual close. If already closed and the exchange is flat, use Confirm already closed."
                }
                Flow { Layout.fillWidth: true; spacing: 8
                    TradingButton { objectName: "qtRecoveryResume"; text: "Resume saved position"; enabled: page.usable && !page.active && !page.runtime.launching; onClicked: {page.pending="resume_position";confirm.open()} }
                    TradingButton { objectName: "qtRecoveryManualClose"; text: "Manual close"; enabled: page.usable && page.active && (page.exchange || !!(page.runtime.position || {}).direction); onClicked: {page.pending=page.exchange ? "close_exchange" : "close_paper";confirm.open()} }
                    TradingButton { objectName: "qtRecoveryReview"; text: "Check saved position"; enabled: page.usable && !page.active; onClicked: page.controller.inspect("review_recovery",{scope:page.controller.state.recovery_scope || "original"}) }
                    TradingButton { objectName: "qtRecoveryArchive"; text: "Confirm already closed"; enabled: page.usable && !page.active && !!((page.controller.extra || {}).review_recovery || {}).can_archive; onClicked: {page.pending="archive_recovery";confirm.open()} }
                }
                Caption { Layout.fillWidth: true; text: ((page.controller ? page.controller.extra : {}).review_recovery || {}).message || "This checks Binance positions only. It does not place or close an exchange order." }
                Text { objectName: "qtRecoveryActionError"; Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#eea795"; text: ((page.controller ? page.controller.extra : {}).recovery_action || {}).error || ""; visible: text.length>0 }
                Caption { objectName: "qtRecoveryCloseHelp"; Layout.fillWidth: true; text: !page.active ? "Manual close requires Resume saved position first. For an already closed position, Confirm already closed clears the saved record after another account check." : page.exchange ? "Manual close sends a close request to the exchange after confirmation." : "Manual close closes the managed virtual position only; it does not close an exchange position." }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 8
            TradingButton { text: "Start Bot"; objectName: "qtTradingStartExchange"; enabled: page.usable && !page.active && !page.runtime.launching && !page.recoveryPending; onClicked: page.controller.startBot() }
            TradingButton { text: "Pause entries"; enabled: page.active && page.usable; onClicked: page.controller.runtimeControl("pause") }
            TradingButton { text: "Enable entries"; enabled: page.active && page.usable && !page.runtime.entries_enabled; onClicked: {page.pending="resume";confirm.open()} }
            TradingButton { text: "Start trailing"; enabled: page.exchange && page.usable; onClicked: {page.pending="start_trailing";confirm.open()} }
            TradingButton { text: "Close exchange position"; enabled: page.exchange && page.usable; onClicked: {page.pending="close_exchange";confirm.open()} }
            TradingButton { objectName: "qtStopBot"; text: page.runtime.stopping ? "Stopping…" : "Stop Bot"; enabled: (page.active || !!page.runtime.launching) && !!page.controller && page.controller.integrationConnected && !page.runtime.stopping; onClicked: page.controller.runtimeControl("shutdown") }
            TradingButton { text: "Apply saved profile"; enabled: page.active && page.usable; onClicked: {page.pending="apply_profile";confirm.open()} }
            TradingButton { text: "Read bot log"; enabled: page.usable && !!page.controller.state.runtime_record; onClicked: page.controller.inspect("database_log",{record:page.controller.state.runtime_record,position:0}) }
        }
        Caption { Layout.fillWidth: true; text: "Start Bot starts the existing bot loop using saved preferences and its configured observation/execution mode. It does not switch observation into exchange execution. Account checks can pause processing while the bot stays running. Stop Bot disables entries and waits for existing protection and work to finish before development. Closing Nandi does not stop the independent bot." }
        TradingCheck { text: "Sound alerts (this session)"; checked: !!page.runtime.sound_enabled; enabled: page.active && page.usable; onClicked: page.controller.runtimeAction("sound",{enabled:checked}) }
        Text { text: "Manual position"; color: "#79e2ca"; font.pixelSize: 18 }
        RowLayout {
            TradingCheck { id: longSide; text: "Long"; checked: true; onClicked: {if(checked)shortSide.checked=false;else checked=true} }
            TradingCheck { id: shortSide; text: "Short"; onClicked: {if(checked)longSide.checked=false;else checked=true} }
        }
        Flow {
            Layout.fillWidth: true; spacing: 12
            Column { width: 180; spacing: 5; Caption { text: "Entry price (USDT)" } TradingField { id: price; objectName: "qtManualEntryPrice"; width: parent.width; placeholderText: "Actual registered price" } }
            Column { width: 180; spacing: 5; Caption { text: "Quantity (BTC)" } TradingField { id: quantity; width: parent.width; placeholderText: "Actual quantity" } }
            Column { width: 180; spacing: 5; Caption { text: "Initial balance (USDT)" } TradingField { id: balance; width: parent.width; text: "10000" } }
            Column { width: 180; spacing: 5; Caption { text: "Allocation (%)" } TradingField { id: allocation; width: parent.width; text: String((page.controller ? page.controller.tradeDraft : {}).manual_risk || 1) } }
            Column { width: 180; spacing: 5; Caption { text: "Leverage (×)" } TradingField { id: leverage; width: parent.width; text: String((page.controller ? page.controller.tradeDraft : {}).manual_leverage || 4) } }
            Column { width: 180; spacing: 5; Caption { text: "Fee per side (fraction)" } TradingField { id: fee; width: parent.width; text: "0.0005" } }
        }
        TradingField { id: reason; Layout.fillWidth: true; placeholderText: "Reason for manual registration" }
        Flow {
            Layout.fillWidth: true; spacing: 8
            TradingButton { text: "Register alert-only position"; enabled: page.active && page.usable && !page.exchange; onClicked: {page.pending="register_position";confirm.open()} }
            TradingButton { text: "Manual exchange entry"; enabled: page.exchange && page.usable && page.runtime.entries_enabled; onClicked: {page.pending="manual_entry";confirm.open()} }
            TradingButton { text: "Manage existing exchange position"; enabled: page.exchange && page.usable; onClicked: {page.pending="attach_exchange";confirm.open()} }
            TradingButton { text: "Manual close (virtual position)"; enabled: page.active && page.usable && !page.exchange && !!(page.runtime.position || {}).direction; onClicked: {page.pending="close_paper";confirm.open()} }
        }
        Caption { Layout.fillWidth: true; text: "Alert-only registration does not place an exchange order. Its SafeEntry and protection settings come from the captured profile. Manual exchange entry uses the existing validated manual-entry workflow with a fresh exchange price." }
        TradingCheck { objectName: "qtRuntimeProfitToggle"; text: "Enable profit lock for the current manual position"; enabled: page.active && page.usable && !!(page.runtime.position || {}).direction; checked: !!(page.runtime.position || {}).profit_lock_enabled; onClicked: page.controller.runtimeAction("set_profit_lock",{enabled:checked}) }
        Text { Layout.fillWidth: true; color: "#eea795"; text: page.runtime.last_error || ""; wrapMode: Text.Wrap }
        Caption { Layout.fillWidth: true; text: page.runtime.manual_action_result ? JSON.stringify(page.runtime.manual_action_result) : "" }
        Caption { Layout.fillWidth: true; text: "Position and protection details"; font.pixelSize: 15 }
        Repeater { model: Object.keys(page.runtime.position || {})
            Caption { required property string modelData; Layout.fillWidth: true; text: modelData.replace(/_/g," ")+": "+String(page.runtime.position[modelData]) }
        }
        TextArea { Layout.fillWidth: true; Layout.preferredHeight: 180; visible: !!((page.controller ? page.controller.extra : {}).database_log || {}).content; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; color: "#bdd3ca"; font.family: "Consolas"; font.pixelSize: 12; text: ((page.controller ? page.controller.extra : {}).database_log || {}).content || ""; background: Rectangle { color: "#132322"; radius: 8 } }
    }
    TradingDialog {
        id: confirm; objectName: "qtTradingActionDialog"; parent: Overlay.overlay; title: "Confirm manual trading action"; anchors.centerIn: parent; width: Math.min(540,parent ? parent.width-24 : page.width); height: 310; modal: true
        contentItem: ColumnLayout {
            Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: page.pending==="archive_recovery" ? "Confirm that this prior managed position was already closed. The exchange position will be checked again. If flat, the complete recovery snapshot is backed up and its unresolved marker is archived. No order, exit price or P&L is created." : page.pending==="start_bot" ? "Start the bot continuously using the saved direction, allocation, leverage and live profile? New exchange entries will be enabled. This can place real orders." : page.pending==="start_exchange" ? "Connect the existing exchange runtime with entries initially paused?" : page.pending==="apply_profile" ? "Apply the saved live profile to this runtime? This can change protection on an open position. Unsaved edits are not applied." : "Action: "+page.pending.replace(/_/g," ")+"\n"+(page.exchange ? "This operates on the real exchange account and may place or close orders." : "This changes the managed virtual-position session.") }
        }
        onAccepted: page.submit()
        footer: DialogButtonBox {
            TradingButton { objectName: "qtTradingApproveButton"; text: "Confirm"; DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole }
            TradingButton { text: "Cancel"; DialogButtonBox.buttonRole: DialogButtonBox.RejectRole }
            onAccepted: confirm.accept()
            onRejected: confirm.reject()
        }
    }
}
