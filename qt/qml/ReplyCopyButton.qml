import QtQuick
import QtQuick.Controls

Button {
    id: copyButton
    property string draftId: ""
    property string feedback: ""
    property string replyText: ""
    property bool useEditorText: false
    text: feedback || "Copy reply"
    padding: 9; leftPadding: 12; rightPadding: 12
    hoverEnabled: true
    Accessible.name: "Copy reply text for manual sending"
    ToolTip.visible: hovered
    ToolTip.text: "Copy text only. Paste and send it yourself in Facebook."
    ToolTip.delay: 350
    contentItem: Row {
        spacing: 7
        Image { source: Qt.resolvedUrl("icons/copy-reply.svg"); width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter; sourceSize.width: 36; sourceSize.height: 36 }
        Text { text: copyButton.text; color: "#176d5e"; font.family: "Segoe UI"; font.pixelSize: 12; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
    }
    background: Rectangle { color: copyButton.down ? "#cce8dc" : copyButton.hovered ? "#def0e7" : "#edf7f2"; border.color: "#bcded0"; radius: 7 }
    onClicked: {
        feedback = (useEditorText ? bridge.copyEditedFacebookReply(draftId, replyText) : bridge.copyFacebookReply(draftId)) ? "Copied!" : "Draft expired"
        resetFeedback.restart()
    }
    Timer { id: resetFeedback; interval: 2200; onTriggered: copyButton.feedback = "" }
}
