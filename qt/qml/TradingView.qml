import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: page
    objectName: "kuberasTradingWorkspace"
    property var controller
    property var snapshot: controller ? controller.state : ({})
    property var profile: controller ? controller.draft : ({})
    property var runtime: snapshot.runtime || ({})
    property var evaluation: snapshot.evaluation || ({})
    property color ink: "#e5f1ec"
    property color dim: "#89a39d"
    property bool shortWindow: height < 680
    color: "#101a1c"
    component Action: Button {
        id: action
        contentItem: Text { text: action.text; color: action.enabled ? "#e5f1ec" : "#6b817a"; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { implicitHeight: 38; implicitWidth: 130; radius: 7; color: action.down ? "#2a6659" : "#213c35"; border.color: "#3f6257" }
    }
    component Entry: TextField {
        color: page.ink; placeholderTextColor: page.dim; selectByMouse: true
        background: Rectangle { implicitHeight: 38; radius: 6; color: "#142321"; border.color: "#3c554c" }
    }
    component Caption: Text { color: page.dim; font.pixelSize: 12; wrapMode: Text.Wrap }
    component Choice: CheckBox {
        id: choice
        implicitHeight: 32
        indicator: Rectangle { x: 0; y: (choice.height-height)/2; width: 18; height: 18; radius: 4; color: choice.checked ? "#347c68" : "#142321"; border.color: choice.checked ? "#79e2ca" : "#526d63"
            Canvas { anchors.fill: parent; visible: choice.checked; onVisibleChanged: requestPaint(); onPaint: { var ctx=getContext("2d");ctx.clearRect(0,0,width,height);ctx.strokeStyle="#e5f1ec";ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(4,9);ctx.lineTo(7,12);ctx.lineTo(14,5);ctx.stroke() } }
        }
        contentItem: Text { text: choice.text; color: page.ink; font.pixelSize: 12; leftPadding: 25; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
    }
    component Selector: ComboBox {
        id: select
        implicitHeight: 38; implicitWidth: 190
        contentItem: Text { text: select.displayText; color: page.ink; font.pixelSize: 12; leftPadding: 10; rightPadding: 24; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
        indicator: Canvas { x: select.width-22; y: (select.height-height)/2; width: 12; height: 8; onPaint: { var ctx=getContext("2d");ctx.strokeStyle="#e5f1ec";ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(1,1);ctx.lineTo(6,6);ctx.lineTo(11,1);ctx.stroke() } }
        background: Rectangle { color: "#142321"; radius: 6; border.color: "#3c554c" }
        delegate: ItemDelegate { required property int index; width: select.width
            contentItem: Text { text: select.textRole ? select.model[index][select.textRole] : String(select.model[index]); color: page.ink; font.pixelSize: 12; elide: Text.ElideRight }
            background: Rectangle { color: parent.highlighted ? "#285c50" : "#142321" }
        }
        popup: Popup {
            y: select.height+3; width: select.width; padding: 4
            implicitHeight: Math.min(contentItem.implicitHeight+8,300)
            contentItem: ListView { clip: true; implicitHeight: contentHeight; model: select.popup.visible ? select.delegateModel : null; currentIndex: select.highlightedIndex; ScrollBar.vertical: NandiScrollBar {} }
            background: Rectangle { color: "#142321"; radius: 6; border.color: "#3c554c" }
        }
    }
    component WorkspaceTab: TabButton {
        id: workspaceTab
        contentItem: Text { text: workspaceTab.text; color: workspaceTab.checked ? "#79e2ca" : page.dim; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { color: workspaceTab.checked ? "#24433b" : "#172927"; border.color: workspaceTab.checked ? "#557f70" : "#304b43"; radius: 6 }
    }
    onVisibleChanged: if (visible && controller && controller.integrationConnected) controller.refresh()
    TradingLogWindow { controller: page.controller }

    Dialog {
        id: startDialog
        objectName: "startPaperDialog"
        title: "Start paper tracking"
        anchors.centerIn: parent; width: Math.min(520,page.width-30); height: 230; modal: true
        palette.text: page.ink; palette.window: "#142321"; palette.buttonText: page.ink
        background: Rectangle { color: "#142321"; radius: 8; border.color: "#3c554c" }
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Label { color: page.ink; wrapMode: Text.Wrap; text: "This starts the existing Kuberas Lotus runtime in observation mode using its saved profile and Binance setup. Automatic entries are virtual. Close other trading runtimes first. Saving a draft does not apply it to an already-running session." }
        onAccepted: page.controller.startPaper()
    }
    Dialog {
        id: closeDialog
        title: "Confirm virtual position close"
        anchors.centerIn: parent; width: Math.min(440,page.width-30); height: 210; modal: true
        palette.text: page.ink; palette.window: "#142321"; palette.buttonText: page.ink
        background: Rectangle { color: "#142321"; radius: 8; border.color: "#3c554c" }
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Label { color: page.ink; wrapMode: Text.Wrap; text: "Pause entries and confirm the current managed virtual position as closed at its latest tracked price? This records the existing manager's close boundary." }
        onAccepted: page.controller.runtimeControl("close_paper")
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: page.shortWindow ? 14 : 22; spacing: page.shortWindow ? 8 : 14
        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true; spacing: 3
                Text { text: "KUBERAS LOTUS"; color: page.ink; font.pixelSize: page.shortWindow ? 19 : 24; font.family: "Segoe UI"; font.weight: Font.DemiBold }
                Caption { visible: !page.shortWindow; text: "Trading workspace  /  "+(page.runtime.running ? (page.runtime.paper_only===false ? "Exchange · operator controlled" : "Paper tracking") : "Stored data and manual session controls") }
            }
            Item { Layout.fillWidth: true }
            Action { objectName: "tradingLiveLogButton"; text: "Live bot log"; onClicked: if(page.controller)page.controller.openLog() }
            Action { objectName: "tradingRuntimeShortcut"; text: "Runtime controls"; onClicked: tabs.currentIndex=8 }
            Action { objectName: "tradingConnectButton"; text: page.controller && page.controller.integrationConnected ? "Refresh data" : "Connect project"; enabled: page.controller && !page.controller.busy; onClicked: { if(page.controller.integrationConnected) page.controller.refresh(); else page.controller.connectProject() } }
            Action { text: page.controller && page.controller.integrationStopping ? "Stopping…" : "Disconnect"; enabled: page.controller && page.controller.integrationConnected && !page.controller.integrationStopping; onClicked: page.controller.disconnectProject() }
        }
        Caption { Layout.fillWidth: true; text: page.snapshot.database || "Uses the trading application's shared database setting"; elide: Text.ElideMiddle; maximumLineCount: 1 }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: notice.implicitHeight+22; radius: 8; color: "#1b302c"; border.color: "#304c43"
            Text { id: notice; anchors.fill: parent; anchors.margins: 11; anchors.rightMargin: page.controller && page.controller.busy ? 45 : 11; color: page.ink; wrapMode: Text.Wrap; font.pixelSize: 12; text: page.controller ? page.controller.message : "Trading connection unavailable" }
            BusyIndicator { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; width: 28; height: 28; running: !!page.controller && page.controller.busy; visible: running }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Repeater {
                model: [
                    { label: page.runtime.running && page.runtime.live_price ? "BTCUSDT · BOT PRICE" : "BTCUSDT · STORED CLOSE", value: (page.runtime.running && page.runtime.live_price ? page.runtime.live_price : page.snapshot.price) ? "$"+Number(page.runtime.running && page.runtime.live_price ? page.runtime.live_price : page.snapshot.price).toLocaleString(Qt.locale(),"f",2) : "—" },
                    { label: "STORED DECISION", value: page.evaluation.decision || (page.runtime.latest_decision || page.snapshot.latest_decision || {}).decision || "—" },
                    { label: "SIGNAL / SAVED THRESHOLD", value: (page.runtime.running && page.runtime.live_signal!==undefined ? page.runtime.live_signal : page.evaluation.score === undefined ? "—" : page.evaluation.score) + " / " + (page.evaluation.threshold || (page.snapshot.preferences || {}).signal_threshold || "—") },
                    { label: "BOT STATUS", value: page.runtime.running ? (page.runtime.market_paused ? "Running · paused" : page.runtime.runtime_mode==="OBSERVATION" ? "Running · observation" : page.runtime.entries_enabled ? "Running · execution" : "Running · entries paused") : page.runtime.launching ? "Starting…" : "Not running" }
                ]
                Rectangle {
                    required property var modelData
                    Layout.fillWidth: true; Layout.preferredHeight: page.shortWindow ? 62 : 96; radius: 9; color: "#172927"; border.color: "#304b43"
                    Column { anchors.fill: parent; anchors.margins: page.shortWindow ? 9 : 14; spacing: page.shortWindow ? 6 : 12
                        Caption { text: modelData.label; font.pixelSize: 10 }
                        Text { width: parent.width; text: modelData.value; color: "#79e2ca"; font.pixelSize: page.shortWindow ? 17 : 20; elide: Text.ElideRight }
                    }
                }
            }
        }
        TabBar {
            id: tabs; objectName: "tradingTabs"; Layout.fillWidth: true
            background: Rectangle { color: "transparent" }
            WorkspaceTab { text: "Overview" }
            WorkspaceTab { text: "Layers" }
            WorkspaceTab { text: "Decisions" }
            WorkspaceTab { text: "Settings" }
            WorkspaceTab { text: "Candles" }
            WorkspaceTab { text: "Events" }
            WorkspaceTab { text: "Database" }
            WorkspaceTab { text: "Account" }
            WorkspaceTab { text: "Runtime" }
        }
        StackLayout {
            currentIndex: tabs.currentIndex; Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
            TradingScroll {
                id: marketScroll
                contentHeight: marketBody.implicitHeight
                ColumnLayout {
                    id: marketBody; width: marketScroll.availableWidth-12; height: implicitHeight; spacing: 14
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 170; color: "#132322"; radius: 9
                        Text { text: "Latest closed candles"; x: 14; y: 12; color: page.dim; font.pixelSize: 12 }
                        Canvas {
                            id: prices; anchors.fill: parent; anchors.margins: 28; anchors.topMargin: 44
                            property var values: page.snapshot.candles || []
                            onValuesChanged: requestPaint()
                            onWidthChanged: requestPaint()
                            onPaint: {
                                var ctx=getContext("2d");ctx.clearRect(0,0,width,height)
                                if(values.length<2) return
                                var lo=Infinity,hi=-Infinity
                                for(var i=0;i<values.length;i++){lo=Math.min(lo,values[i].close);hi=Math.max(hi,values[i].close)}
                                ctx.strokeStyle="#79e2ca";ctx.lineWidth=2;ctx.beginPath()
                                for(var j=0;j<values.length;j++){var x=j*width/(values.length-1);var y=height-((values[j].close-lo)/(hi-lo || 1))*height;if(j===0)ctx.moveTo(x,y);else ctx.lineTo(x,y)}
                                ctx.stroke()
                            }
                        }
                    }
                    Caption { text: page.snapshot.candle_age_seconds === undefined ? "No candle clock" : "Candle age: "+Math.round(page.snapshot.candle_age_seconds/60)+" minutes · stale evidence cannot authorize a signal"; Layout.fillWidth: true }
                    Text { text: "Runtime controls"; color: page.ink; font.pixelSize: 17 }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        Action { objectName: "tradingEvaluateButton"; text: "Evaluate stored"; enabled: page.controller && page.controller.integrationConnected && !page.controller.busy; onClicked: page.controller.evaluate() }
                        Action { objectName: "tradingStartPaperButton"; text: "Start paper tracking"; enabled: page.controller && page.controller.integrationConnected && !page.controller.busy && !page.runtime.running; onClicked: startDialog.open() }
                        Action { text: "Pause entries"; enabled: !!page.runtime.running; onClicked: page.controller.runtimeControl("pause") }
                        Action { text: "Resume paper entries"; visible: page.runtime.paper_only!==false; enabled: !!page.runtime.running && !page.runtime.entries_enabled; onClicked: page.controller.runtimeControl("resume") }
                    Action { text: "Confirm paper close"; visible: page.runtime.paper_only!==false; enabled: !!page.runtime.running && !!(page.runtime.position || {}).direction; onClicked: closeDialog.open() }
                        Action { text: page.runtime.stopping ? "Stopping…" : "Stop Bot"; enabled: (!!page.runtime.running || !!page.runtime.launching) && !page.runtime.stopping; onClicked: page.controller.runtimeControl("shutdown") }
                    }
                    Caption { text: page.runtime.status || "Not started"; Layout.fillWidth: true }
                    Caption { text: "Direction: "+(page.runtime.direction || "saved trading settings")+" · Leverage: "+(page.runtime.leverage || "—")+" · Allocation: "+(page.runtime.risk_percent || "—")+"%"; Layout.fillWidth: true }
                    Text { visible: !!page.runtime.last_error; text: page.runtime.last_error || ""; color: "#eea795"; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: positionText.implicitHeight+26; radius: 8; color: "#172927"
                        Text {
                            id: positionText; anchors.fill: parent; anchors.margins: 13; color: page.ink; wrapMode: Text.Wrap; font.pixelSize: 13
                            text: "Position: "+((page.runtime.position || {}).state || "No connected position")+
                                "\nDirection: "+((page.runtime.position || {}).direction || "—")+
                                "  ·  Entry: "+((page.runtime.position || {}).entry_price || "—")+
                                "\nCurrent P&L: "+Number((page.runtime.position || {}).current_pnl || 0).toFixed(2)+
                                "  ·  ROI: "+(Number((page.runtime.position || {}).current_roi || 0)*100).toFixed(2)+"%"+
                                "\nProtection: "+((page.runtime.position || {}).current_action || "—")
                        }
                    }
                    Caption { text: "Manual exchange controls are in Session. Nandi chat and model responses have no trading command access."; Layout.fillWidth: true }
                    Rectangle { visible: page.runtime.paper_only===false; Layout.fillWidth: true; implicitHeight: exchangePosition.implicitHeight+26; radius: 8; color: "#172927"
                        Text { id: exchangePosition; anchors.fill: parent; anchors.margins: 13; color: page.ink; wrapMode: Text.Wrap; font.pixelSize: 13
                            text: "Exchange position: "+(page.runtime.exchange_position ? "BTCUSDT" : "Flat / no position reported")+"\nQuantity: "+((page.runtime.exchange_position || {}).positionAmt || "—")+" · Entry: "+((page.runtime.exchange_position || {}).entryPrice || "—")+"\nUnrealized P&L: "+((page.runtime.exchange_position || {}).unRealizedProfit || (page.runtime.exchange_position || {}).unrealizedProfit || "—") }
                    }
                }
            }
            ColumnLayout {
                spacing: 10
                Flow {
                    Layout.fillWidth: true; spacing: 10
                    Selector { objectName: "qtTradingScoringMode"; model: ["Existing strategy","Stored research layers"]; currentIndex: page.profile.scoring_mode === "stored_research" ? 1 : 0; onActivated: page.controller.setField("scoring_mode",currentIndex === 1 ? "stored_research" : "legacy") }
                    Entry { objectName: "qtTradingThreshold"; width: 110; text: String(page.profile.signal_threshold || ""); placeholderText: "Threshold"; onEditingFinished: page.controller.setField("signal_threshold",text) }
                    Action { text: "Reload saved"; enabled: page.controller && !page.controller.busy; onClicked: page.controller.reloadPreferences() }
                    Action { objectName: "qtTradingSaveButton"; text: page.controller && page.controller.dirty ? "Save draft" : "Save live profile"; enabled: page.controller && page.controller.valid && page.controller.integrationConnected && !page.controller.integrationStopping && !page.controller.busy && !!page.profile.scoring_mode; onClicked: page.controller.savePreferences() }
                }
                Flow {
                    Layout.fillWidth: true
                    Repeater {
                        model: page.snapshot.timeframes || []
                        Choice { required property int modelData; text: modelData===60 ? "1h" : modelData===240 ? "4h" : modelData===1440 ? "1d" : modelData===10080 ? "7d" : modelData+"m"; checked: (page.profile.enabled_timeframes || []).indexOf(modelData)>=0; onClicked: page.controller.enableTimeframe(modelData,checked) }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Selector { id: family; objectName: "qtTradingFamily"; Layout.fillWidth: true; model: page.controller ? page.controller.families : []; textRole: "name"; onActivated: page.controller.chooseFamily(model[currentIndex].id) }
                    Selector { id: timeframe; implicitWidth: 90; model: page.snapshot.timeframes || []; currentIndex: 2; onActivated: page.controller.chooseTimeframe(Number(currentText)) }
                    Action { text: "Enable layer"; onClicked: page.controller.selectAll(true) }
                    Action { text: "Disable layer"; onClicked: page.controller.selectAll(false) }
                }
                ListView {
                    objectName: "qtTradingFeatureList"; Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 3
                    model: page.controller ? page.controller.features : []
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width-20; height: 43; color: "#172927"; radius: 5
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 4
                            Choice { Layout.fillWidth: true; text: modelData.name; checked: modelData.enabled; onClicked: page.controller.selectFeature(modelData.id,checked,modelData.required) }
                            Caption { text: "−100 / 0 / +100"; Layout.preferredWidth: 125 }
                            Choice { Layout.preferredWidth: 90; text: "Required"; checked: modelData.required; onClicked: page.controller.selectFeature(modelData.id,modelData.enabled,checked) }
                        }
                    }
                    ScrollBar.vertical: NandiScrollBar {}
                }
                Flow {
                    Layout.fillWidth: true
                    Repeater {
                        model: [{id:"safe_entry_enabled",label:"SafeEntry"},{id:"bollinger_safety_enabled",label:"Bollinger Safety"},{id:"reversion_safety_enabled",label:"Reversion"},{id:"progressive_trailing_enabled",label:"Trailing"},{id:"profit_lock_enabled",label:"Profit lock"}]
                        Choice { required property var modelData; text: modelData.label; checked: !!page.profile[modelData.id]; onClicked: page.controller.setField(modelData.id,checked) }
                    }
                }
                Flow {
                    Layout.fillWidth: true; spacing: 10
                    Repeater {
                        model: [{id:"safe_distance_usdt",label:"Safe rebound (USDT)"},{id:"safe_confirm_ticks",label:"Confirmations"},{id:"research_max_age_candles",label:"Max age (periods)"},{id:"research_book_max_age_seconds",label:"Book age (seconds)"}]
                        Column { required property var modelData; width: 150; spacing: 4
                            Caption { text: modelData.label }
                            Entry { width: parent.width; text: page.profile[modelData.id] === undefined ? "" : String(page.profile[modelData.id]); onEditingFinished: page.controller.setField(modelData.id,text) }
                        }
                    }
                }
                Caption { Layout.fillWidth: true; text: "Changes are a draft until saved. Complete safety, protection, direction and sizing controls are in Entry & Protection." }
            }
            TradingDecisionMonitor { objectName: "qtTradingDecisions"; controller: page.controller }
            TradingSettings { objectName: "qtTradingSettings"; controller: page.controller }
            TradingHistory { objectName: "qtTradingCandles"; controller: page.controller }
            TradingHistory { objectName: "qtTradingEvents"; controller: page.controller; eventView: true }
            TradingDatabase { objectName: "qtTradingDatabase"; controller: page.controller }
            TradingAccount { objectName: "qtTradingAccount"; controller: page.controller }
            TradingRuntime { objectName: "qtTradingRuntime"; controller: page.controller }
        }
    }
}
