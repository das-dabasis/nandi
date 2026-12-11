import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: conversation
    objectName: "facebookFullConversationPopup"
    property var history: ({ready: false, messages: [], status: ""})
    property bool refreshing: false
    property string refreshStatus: ""
    width: parent ? parent.width - 16 : 600
    height: parent ? parent.height - 16 : 500
    x: 8; y: 8; padding: 16; modal: true; focus: true
    onClosed: { history = ({ready: false, messages: [], status: ""}); refreshing=false; refreshStatus="" }
    onOpened: { refreshStatus=""; refreshMessages() }
    function refreshMessages() {
        if (!history.conversation_id || refreshing) return
        refreshing=bridge.refreshFacebookConversation(history.conversation_id)
        refreshStatus=refreshing ? "Checking for newer messages…" : "A live refresh is not available for this snapshot."
    }
    Connections {
        target: bridge
        function onFacebookHistoryRefreshed(conversationId, result) {
            if (!conversation.visible || conversation.history.conversation_id!==conversationId) return
            conversation.refreshing=false
            if (result.ready) {
                var wasAtEnd=thread.atYEnd
                conversation.history=result
                conversation.refreshStatus="Messages refreshed from Facebook."
                if (wasAtEnd) Qt.callLater(function() { thread.positionViewAtEnd() })
            } else conversation.refreshStatus=result.status
        }
    }
    Timer { interval:30000; repeat:true; running:conversation.visible; onTriggered:conversation.refreshMessages() }
    function showHistory(key) {
        history = bridge.facebookFullConversation(key)
        open()
        Qt.callLater(function() { thread.positionViewAtEnd() })
    }
    function transcript() {
        if (!history.ready || !(history.messages || []).length) return ""
        var lines = ["Full conversation", "Customer: " + (history.recipient || ""), "Page: " + (history.page || ""), "Times: Bangladesh", history.live ? "Facebook API snapshot · "+(history.refreshedAt||"") : "Loaded snapshot only" ]
        if (history.limited) lines.push("Limited snapshot: " + history.displayed_count + " of " + history.available_count + " loaded messages.")
        history.messages.forEach(function(m) {
            lines.push("\n[" + m.time + "] " + m.role.toUpperCase() + " · " + m.sender + "\n" + m.text + (m.attachment ? "\n[Attachment, shared item or sticker — media not loaded]" : ""))
        })
        return lines.join("\n")
    }
    background: Rectangle { color: "#edf2f6"; border.color: "#93c7b8"; radius: 14 }
    ColumnLayout {
        anchors.fill: parent; spacing: 10
        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                Label { text: "Full conversation"; font.bold: true; font.pixelSize: conversation.width < 420 ? 17 : 21; color: "#24374b"; Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight }
                Label { text: (conversation.history.recipient || "") + (conversation.history.page ? " · " + conversation.history.page : ""); textFormat: Text.PlainText; elide: Text.ElideRight; Layout.fillWidth: true; color: "#527367" }
            }
            Button { objectName: "facebookConversationClose"; text: "Back to reply"; onClicked: conversation.close() }
        }
        RowLayout {
            Layout.fillWidth:true
            FacebookViewCopyButton { objectName: "facebookCopyConversation"; label: "Copy conversation"; copyText: conversation.transcript() }
            AtlasActionButton { objectName:"facebookRefreshConversation"; text:conversation.refreshing ? "Refreshing…" : "Refresh messages"; enabled:!!conversation.history.conversation_id && !conversation.refreshing; onClicked:conversation.refreshMessages() }
        }
        Label { visible:conversation.refreshStatus.length>0; text:conversation.refreshStatus; wrapMode:Text.Wrap; Layout.fillWidth:true; font.pixelSize:11; color: "#527367" }
        Label { text: conversation.history.status || ""; textFormat: Text.PlainText; wrapMode: Text.Wrap; Layout.fillWidth: true; color: "#6c8191"; font.pixelSize: 11 }
        Label {
            visible: !!conversation.history.limited
            text: "Viewer limit: showing " + (conversation.history.displayed_count || 0) + " of " + (conversation.history.available_count || 0) + " loaded messages. Some older or oversized messages are omitted."
            wrapMode: Text.Wrap; Layout.fillWidth: true; color: "#a16a25"; font.pixelSize: 12
        }
        ListView {
            id: thread; objectName: "facebookConversationMessages"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 12; model: conversation.history.messages || []
            ScrollBar.vertical: NandiScrollBar {}
            delegate: Item {
                required property var modelData
                width: thread.width; height: bubble.height
                Rectangle {
                    id: bubble
                    width: Math.min(thread.width - 12, 740)
                    height: messageColumn.implicitHeight + 24; radius: 10
                    anchors.right: modelData.role === "page" ? parent.right : undefined
                    anchors.left: modelData.role !== "page" ? parent.left : undefined
                    color: modelData.role === "page" ? "#dcefe6" : "white"
                    border.color: modelData.role === "page" ? "#badbca" : "#dce5ec"
                    Column {
                        id: messageColumn
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 12; spacing: 5
                        Text { width: parent.width; text: (modelData.role === "page" ? "PAGE · " : modelData.role === "customer" ? "CUSTOMER · " : "") + modelData.sender; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: "#197e6c"; font.bold: true; font.pixelSize: 12 }
                        Text { text: modelData.time; color: "#778b9a"; font.pixelSize: 10 }
                        TextArea { width: parent.width; text: modelData.text; readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap; padding: 0; color: "#24374b"; font.family: "Segoe UI"; font.pixelSize: 14; background: null }
                        Text { visible: !!modelData.attachment; width: parent.width; text: "[Attachment, shared item or sticker — media not loaded]"; wrapMode: Text.Wrap; color: "#778b9a"; font.pixelSize: 11 }
                    }
                }
            }
            Label { visible: !(conversation.history.messages || []).length; anchors.centerIn: parent; text: "No conversation messages are available."; color: "#778b9a" }
        }
        Label { text: "Refreshes on open and every 30 seconds while visible. Only Facebook API-accessible messages are shown. Reading history never approves or sends a reply."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: "#778b9a"; font.pixelSize: 10 }
    }
}
