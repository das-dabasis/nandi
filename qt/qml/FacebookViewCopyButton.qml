import QtQuick
import QtQuick.Controls

Button {
    id: control
    property string copyText: ""
    property string label: "Copy text"
    property string feedback: ""
    text: feedback || label
    enabled: copyText.trim().length > 0
    Accessible.name: label
    padding: 8; leftPadding: 12; rightPadding: 12
    contentItem: Row {
        spacing: 7
        Image { source: Qt.resolvedUrl("icons/copy-reply.svg"); width: 17; height: 17; anchors.verticalCenter: parent.verticalCenter }
        Text { text: control.text; color: control.enabled ? "#176d5e" : "#859a92"; font.family: "Segoe UI"; font.pixelSize: 12; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
    }
    background: Rectangle { color: control.down ? "#cce8dc" : control.hovered ? "#def0e7" : "#edf7f2"; border.color: "#bcded0"; border.width: control.activeFocus ? 2 : 1; radius: 7 }
    onCopyTextChanged: feedback = ""
    onClicked: { feedback = bridge.copyFacebookViewText(copyText) ? "Copied!" : "Could not copy"; reset.restart() }
    Timer { id: reset; interval: 2200; onTriggered: control.feedback = "" }
}
