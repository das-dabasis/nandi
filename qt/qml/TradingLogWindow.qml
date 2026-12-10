import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Window {
    id: logWindow
    objectName: "tradingLiveLogWindow"
    property var controller
    width: 640; height: 340; minimumWidth: 440; minimumHeight: 240
    visible: false; color: "#101a1c"; title: "Kuberas Lotus · Live bot log"
    onVisibleChanged: if(controller)controller.setLogVisible(visible)
    Connections {
        target: logWindow.controller
        function onOpenLogRequested() { logWindow.show(); logWindow.raise(); logWindow.requestActivate() }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 12; spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Text { text: "BOT LOG"; color: "#79e2ca"; font.pixelSize: 14; font.weight: Font.DemiBold; Layout.fillWidth: true }
            TradingCheck { objectName: "tradingLogFollow"; text: "Follow live"; checked: logWindow.controller ? logWindow.controller.logFollowing : true; onClicked: logWindow.controller.setLogFollowing(checked) }
            TradingButton { text: "Refresh"; implicitWidth: 82; onClicked: logWindow.controller.refreshLog() }
            TradingButton { text: "Copy"; implicitWidth: 70; onClicked: logWindow.controller.copyLog() }
        }
        Text {
            Layout.fillWidth: true; color: "#89a39d"; font.pixelSize: 11; wrapMode: Text.Wrap
            text: logWindow.controller ? logWindow.controller.logStatus+(logWindow.controller.logFollowing ? "" : " · Updates paused") : "No log connection"
        }
        Text {
            Layout.fillWidth: true; color: "#eea795"; font.pixelSize: 11; wrapMode: Text.Wrap
            text: logWindow.controller ? (logWindow.controller.state.runtime || {}).last_error || "" : ""; visible: !!text
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; radius: 7; color: "#0a1314"; border.color: "#304b43"
            TradingScroll {
                id: output; anchors.fill: parent; anchors.margins: 6
                contentHeight: consoleText.implicitHeight
                TextArea {
                    id: consoleText; objectName: "tradingLiveLogText"
                    width: output.availableWidth-12; height: implicitHeight; padding: 6
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                    font.family: "Consolas"; font.pixelSize: 12; font.italic: false; font.weight: Font.Normal; color: "#bdd3ca"; background: null
                    text: logWindow.controller && logWindow.controller.logText ? logWindow.controller.logText : "Waiting for bot output…"
                    onTextChanged: if(logWindow.controller && logWindow.controller.logFollowing)Qt.callLater(function(){
                        output.contentItem.contentY=Math.max(0,output.contentHeight-output.availableHeight)
                    })
                }
            }
        }
        Text { Layout.fillWidth: true; text: "Closing this log window does not stop the bot."; color: "#6f8980"; font.pixelSize: 10 }
    }
}
