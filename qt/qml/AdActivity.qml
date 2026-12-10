import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

Column {
    id: panel
    objectName: "adActivityReport"
    spacing: 18
    property var report: ({accounts: [], counts: {}, totalAds: 0, ready: false})
    property bool showOlder: false
    property string suggestionKey: ""
    signal viewAd(string account, string identity)
    signal analyseAd(string account, string identity)
    signal copyAd(string account, string identity)
    property string copyFeedback: ""
    onSuggestionKeyChanged: copyFeedback = ""
    function dateLabel(value) { return value ? new Date(value).toLocaleString(Qt.locale(), "d MMM · h:mm AP") : "Not provided" }
    function tone(kind) {
        return kind === "active" ? "#226448" : kind === "attention" ? "#a33e2e" : kind === "review" || kind === "preparing" ? "#96621f" : "#64746f"
    }
    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: "#263d35"
        wrapMode: Text.Wrap; textFormat: Text.PlainText; lineHeight: 1.15
    }
    RowLayout {
        width: parent.width
        Column {
            Layout.fillWidth: true; spacing: 6
            Txt { text: "Your ads across both accounts"; font.pixelSize: 23; font.bold: true; width: parent.width }
            Txt { text: "Includes ads created in Meta or by your specialist."; color: "#657b6e"; width: parent.width }
        }
        BusyIndicator { running: !!panel.report.busy; visible: running; implicitWidth: 30; implicitHeight: 30 }
    }
    Flow {
        width: parent.width; spacing: 10
        Repeater {
            model: [{label: "Reported ads", value: panel.report.totalAds || 0},
                {label: "Active", value: (panel.report.counts || {}).active || 0},
                {label: "Preparing / review", value: ((panel.report.counts || {}).preparing || 0) + ((panel.report.counts || {}).review || 0)},
                {label: "Needs attention", value: ((panel.report.counts || {}).attention || 0) + ((panel.report.counts || {}).unknown || 0)}]
            delegate: Rectangle {
                required property var modelData
                width: panel.width > 740 ? (panel.width - 30) / 4 : (panel.width - 10) / 2
                height: 76; radius: 12; color: "#e6efe9"
                Column {
                    anchors.fill: parent; anchors.margins: 14; spacing: 6
                    Txt { text: panel.report.ready ? modelData.value : "—"; font.pixelSize: 25; font.bold: true }
                    Txt { text: modelData.label; color: "#5c7567"; font.pixelSize: 12; width: parent.width }
                }
            }
        }
    }
    Txt {
        width: parent.width
        text: panel.report.ready ? (panel.report.complete ? "" : "PARTIAL REPORT · ") + (panel.report.stale ? "Saved or stale data. " : "") + "Status is reported by Windsor; active does not guarantee delivery right now." : "Refresh to load both accounts. No measurements have been loaded yet."
        color: "#826132"; font.pixelSize: 12
    }
    Repeater {
        model: panel.report.accounts || []
        delegate: Column {
            id: accountPanel
            required property var modelData
            property var visibleAds: (modelData.ads || []).filter(function(ad) { return panel.showOlder || ["paused", "ended"].indexOf(ad.kind) < 0 })
            width: panel.width; spacing: 12
            Rectangle {
                width: parent.width; height: heading.implicitHeight + 28; color: "#1d4b3c"; radius: 12
                Column {
                    id: heading
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14; spacing: 6
                    RowLayout {
                        width: parent.width
                        Txt { text: accountPanel.modelData.name; font.pixelSize: 21; font.bold: true; color: "white"; Layout.fillWidth: true }
                        Txt { text: (accountPanel.modelData.ads || []).length + " reported ads"; color: "#d0e4d8"; font.pixelSize: 12 }
                    }
                    Txt { width: parent.width; color: "#d0e4d8"; font.pixelSize: 12; text: "Spend: " + accountPanel.modelData.spend + " · " + (accountPanel.modelData.period || "No saved period") + " · Retrieved " + panel.dateLabel(accountPanel.modelData.asOf) + (accountPanel.modelData.stale ? " · STALE" : "") }
                }
            }
            Txt { width: parent.width; visible: !!accountPanel.modelData.error; text: accountPanel.modelData.error || ""; color: "#9a4e30" }
            Txt {
                width: parent.width; visible: !accountPanel.visibleAds.length
                text: !accountPanel.modelData.ready ? "No saved report for this account. Check access and refresh." : (accountPanel.modelData.ads || []).length ? "Only paused or older ads are available. Show them below." : "No ad rows returned for this period. This does not prove there are no drafts or new ads in Meta."
                color: "#657b6e"
            }
            Repeater {
                model: accountPanel.visibleAds
                delegate: Rectangle {
                    id: adCard
                    required property var modelData
                    property bool expanded: false
                    property bool suggestionsOpen: panel.suggestionKey === modelData.account + ":" + modelData.id
                    width: accountPanel.width; height: body.implicitHeight + 28; radius: 14; color: "white"; border.color: "#dce7df"
                    Column {
                        id: body
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14; spacing: 10
                        Flow {
                            width: parent.width; spacing: 10
                            Txt { text: adCard.modelData.name; width: Math.min(implicitWidth, body.width); font.pixelSize: 17; font.bold: true }
                            Rectangle {
                                width: statusLabel.implicitWidth + 22; height: 28; radius: 14; color: "#edf2ee"
                                Txt { id: statusLabel; anchors.centerIn: parent; text: adCard.modelData.status; color: panel.tone(adCard.modelData.kind); font.bold: true; font.pixelSize: 12 }
                            }
                            Basic.Button { text: adCard.expanded ? "Less" : "Details"; implicitHeight: 28; onClicked: adCard.expanded = !adCard.expanded }
                            Basic.Button {
                                objectName: "adSuggestionsButton"; text: adCard.suggestionsOpen ? "Hide suggestions" : "Suggestions"; implicitHeight: 28
                                onClicked: panel.suggestionKey = adCard.suggestionsOpen ? "" : adCard.modelData.account + ":" + adCard.modelData.id
                            }
                        }
                        Grid {
                            width: parent.width; columns: width > 670 ? 4 : 2; spacing: 12
                            Repeater {
                                model: [{label: "BUDGET", value: adCard.modelData.budget}, {label: "SPENT", value: adCard.modelData.spend},
                                    {label: "IMPRESSIONS", value: adCard.modelData.impressions}, {label: "LINK CLICKS", value: adCard.modelData.clicks}]
                                delegate: Column {
                                    required property var modelData
                                    width: (body.width - (parent.columns - 1) * parent.spacing) / parent.columns; spacing: 6
                                    Txt { text: modelData.label; font.pixelSize: 11; color: "#728579"; font.letterSpacing: 1 }
                                    Txt { width: parent.width; text: modelData.value; font.pixelSize: 17; font.bold: true }
                                }
                            }
                        }
                        Txt { width: parent.width; text: adCard.modelData.budgetScope; color: "#708277"; font.pixelSize: 12 }
                        Column {
                            width: parent.width; spacing: 10; visible: adCard.expanded
                        Txt { width: parent.width; text: adCard.modelData.campaign; color: "#708277"; font.pixelSize: 12 }
                        Txt { width: parent.width; text: "Destination: " + (adCard.modelData.destination || "Unavailable") + " · Goal: " + (adCard.modelData.optimization || "Unavailable") + " · Learning: " + (adCard.modelData.learning || "Unavailable"); color: "#708277"; font.pixelSize: 12 }
                        Txt { width: parent.width; text: "Existing audience"; font.bold: true }
                        Repeater {
                            model: adCard.modelData.audience ? adCard.modelData.audience.lines : []
                            delegate: Txt { required property string modelData; width: body.width; text: modelData; color: "#657b6e"; font.pixelSize: 12 }
                        }
                        Txt { width: parent.width; text: adCard.modelData.audience ? adCard.modelData.audience.note : "Audience settings unavailable."; color: "#708277"; font.pixelSize: 12 }
                        Txt { width: parent.width; text: "Start: " + panel.dateLabel(adCard.modelData.start) + "   ·   End: " + panel.dateLabel(adCard.modelData.end); color: "#708277"; font.pixelSize: 12 }
                        RowLayout {
                            width: parent.width
                            Txt { Layout.fillWidth: true; text: "Click rate: " + adCard.modelData.ctr + " · Cost / click: " + adCard.modelData.cpc; color: "#657b6e"; font.pixelSize: 12 }
                            Basic.Button {
                                id: link
                                text: "View in Meta ↗"; implicitHeight: 38; implicitWidth: 122
                                contentItem: Txt { text: link.text; color: "#245e4c"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.pixelSize: 12 }
                                background: Rectangle { radius: 8; color: link.hovered ? "#dfece3" : "#eff5f0"; border.color: link.activeFocus ? "#245e4c" : "#dce7df" }
                                onClicked: panel.viewAd(adCard.modelData.account, adCard.modelData.id)
                            }
                        }
                        }
                        Rectangle {
                            width: parent.width; height: suggestionBody.implicitHeight + 28; radius: 10; color: "#eef5ef"
                            visible: adCard.suggestionsOpen
                            Column {
                                id: suggestionBody
                                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14; spacing: 12
                                Txt { text: "Your improvement report"; font.pixelSize: 21; font.bold: true; width: parent.width }
                                Txt { width: parent.width; visible: !adCard.modelData.suggestions || !adCard.modelData.suggestions.body; text: "Uses Nandi’s master Online/Offline mode. Generate a report when you need one; online requests may use paid tokens."; color: "#657b6e" }
                                Flow {
                                    width: parent.width; spacing: 10
                                Basic.Button {
                                    objectName: "generateAdSuggestions"
                                    text: adCard.modelData.suggestions && adCard.modelData.suggestions.busy ? "Nandi is analysing…" : adCard.modelData.suggestions && adCard.modelData.suggestions.body ? "Generate again" : "Generate suggestions"
                                    enabled: !panel.report.analysisBusy
                                    onClicked: panel.analyseAd(adCard.modelData.account, adCard.modelData.id)
                                }
                                Basic.Button {
                                    objectName: "copyAdSuggestions"; text: "Copy report"
                                    visible: !!adCard.modelData.suggestions && !!adCard.modelData.suggestions.body
                                    onClicked: panel.copyAd(adCard.modelData.account, adCard.modelData.id)
                                }
                                }
                                Txt { visible: panel.copyFeedback.length > 0; text: panel.copyFeedback; color: "#245e4c"; font.pixelSize: 12 }
                                Txt { width: parent.width; visible: !!adCard.modelData.suggestions && !!adCard.modelData.suggestions.error; text: adCard.modelData.suggestions ? adCard.modelData.suggestions.error : ""; color: "#9a4e30" }
                                Txt { width: parent.width; visible: !!adCard.modelData.suggestions && adCard.modelData.suggestions.outdated; text: "The ad evidence changed after this report. Generate again before relying on it."; color: "#96621f" }
                                Txt { width: parent.width; visible: !!adCard.modelData.suggestions && !!adCard.modelData.suggestions.body; text: adCard.modelData.suggestions ? "Model: " + adCard.modelData.suggestions.model + " · Generated " + panel.dateLabel(adCard.modelData.suggestions.at) : ""; font.pixelSize: 12; color: "#657b6e" }
                                Repeater {
                                    model: adCard.modelData.suggestions ? adCard.modelData.suggestions.sections || [] : []
                                    delegate: Rectangle {
                                        required property var modelData
                                        width: suggestionBody.width; height: sectionText.implicitHeight + 30
                                        radius: 10; color: "white"; border.color: "#dce7df"
                                        Column {
                                            id: sectionText
                                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 15; spacing: 10
                                            Txt { width: parent.width; text: modelData.title; font.pixelSize: 17; font.bold: true; color: "#245e4c" }
                                            TextEdit {
                                                width: parent.width; height: contentHeight
                                                text: modelData.text; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                                                textFormat: TextEdit.PlainText; color: "#263d35"; font.family: "Segoe UI"; font.pixelSize: 15
                                            }
                                        }
                                    }
                                }
                                Txt { width: parent.width; text: adCard.modelData.suggestions ? adCard.modelData.suggestions.note : ""; font.pixelSize: 12; color: "#657b6e" }
                                Basic.Button { text: "Open this ad in Meta ↗"; onClicked: panel.viewAd(adCard.modelData.account, adCard.modelData.id) }
                            }
                        }
                    }
                }
            }
        }
    }
    Txt { width: parent.width; text: "Measurements cover the selected " + (panel.report.days || 7) + "-day period, including today. Each account keeps its own snapshot."; font.pixelSize: 12; color: "#728579" }
    Basic.CheckBox { text: "Show paused and older ads"; checked: panel.showOlder; onToggled: panel.showOlder = checked }
    Txt { width: parent.width; text: panel.report.note || ""; font.pixelSize: 12; color: "#728579" }
}
