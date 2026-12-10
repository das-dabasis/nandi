import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: inbox
    objectName: "communityAiPanel"
    color: "#edf2f6"; radius: 16
    signal developmentRequested()
    property var service: bridge.communityAi
    property var approvals: bridge.facebookReplyApprovals
    property bool narrow: width < 720
    component Copy: Text {
        color: "#24374b"; font.family: "Segoe UI"; font.pixelSize: 14
        wrapMode: Text.Wrap; textFormat: Text.PlainText
    }
    component Action: Button {
        id: action
        property bool primary: false
        padding: inbox.height < 430 ? 8 : 12; leftPadding: 18; rightPadding: 18
        contentItem: Text {
            text: action.text; color: !action.enabled ? "#8a9ba8" : action.primary ? "white" : "#294359"
            font.family: "Segoe UI"; font.pixelSize: 13; font.bold: true
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 8; implicitHeight: inbox.height < 430 ? 34 : 42
            color: !action.enabled ? "#e3e9ed" : action.primary ? (action.down ? "#145d51" : "#197e6c") : action.down ? "#e6edf2" : "white"
            border.color: action.primary ? "transparent" : "#d5e0e8"
        }
    }
    component Card: Rectangle { color: "white"; border.color: "#dce5ec"; radius: 12 }

    property var selection: bridge.facebookInboxSelection
    property var draft: {
        if (selection && selection.contactId) {
            var matching=approvals.filter(function(a) { return a.conversation_id===selection.contactId })
            return matching.length ? matching[0] : selection
        }
        return approvals.length ? approvals[0] : null
    }
    property bool reviewable: !!draft && !!draft.id
    property bool savedOnly: !!draft && !reviewable
    property var editorCache: ({})
    Connections {
        target: bridge
        function onFacebookInboxRequested() {
            if (inbox.selection && inbox.selection.contactId) Qt.callLater(function() {
                fullConversation.history=bridge.facebookFollowUpConversation(inbox.selection.contactId)
                fullConversation.open()
            })
        }
    }
    property string editorDraftId: ""
    property int editorRevision: -1
    property string sendStatus: ""
    function syncEditor() {
        var nextId = inbox.draft ? (inbox.draft.id || "contact:"+inbox.draft.contactId) : ""
        var nextRevision = inbox.draft ? (inbox.draft.revision || 0) : -1
        if (editorDraftId !== nextId || editorRevision !== nextRevision) {
            if (editorDraftId && editorDraftId !== nextId) editorCache[editorDraftId]=replyEditor.text
            replyEditor.text = editorDraftId !== nextId && editorCache[nextId] !== undefined ? editorCache[nextId] : inbox.draft ? inbox.draft.reply : ""
            editorDraftId = nextId; editorRevision = nextRevision; sendStatus = ""
        }
    }
    onDraftChanged: Qt.callLater(syncEditor)
    Component.onCompleted: syncEditor()
    FacebookConversation { id: fullConversation; parent: inbox }
    FacebookJourney { id: customerJourney; parent: inbox; draft: inbox.draft }
    component ContextDetails: ScrollView {
        id: contextScroll
        clip: true; contentWidth: availableWidth
        Column {
            width: contextScroll.availableWidth; spacing: 14
            Copy { text: "CUSTOMER CONTEXT"; font.pixelSize: 10; font.letterSpacing: 1; color: "#197e6c" }
            Copy { width: parent.width; text: inbox.draft ? "Customer: " + inbox.draft.recipient + "\nPage: " + inbox.draft.page + (inbox.savedOnly ? "" : "\nRecipient ID: " + inbox.draft.recipient_id) : "No draft selected"; font.pixelSize: 12 }
            Copy { width: parent.width; text: inbox.draft && inbox.draft.stage ? "Stage: " + inbox.draft.stage.replace(/_/g," ") + "\nNext action: " + (inbox.draft.journey_action || "Community AI rules") + (inbox.draft.scenario ? "\nScenario: " + inbox.draft.scenario : "") : "Journey context unavailable"; color: "#197e6c"; font.pixelSize: 12 }
            Copy { text: "CUSTOMER MESSAGE"; font.pixelSize: 10; color: "#74899a" }
            Copy { width: parent.width; text: inbox.draft ? inbox.draft.incoming : "Customer messages appear when a reply is ready." }
            Rectangle { width: parent.width; height: 1; color: "#e0e8ee" }
            Copy { text: "Recent activity"; font.bold: true; font.pixelSize: 16 }
            Copy { width: parent.width; visible: !(inbox.service.activity || []).length; text: "No activity recorded yet."; color: "#74899a"; font.pixelSize: 12 }
            Repeater {
                model: (inbox.service.activity || []).slice(0,10)
                delegate: Copy { required property var modelData; width: parent.width; text: modelData.time + "  " + modelData.summary; font.pixelSize: 11; color: "#6b8194" }
            }
            CheckBox {
                text: "Start monitoring when Nandi opens"; checked: !!inbox.service.enabled
                onClicked: bridge.setCommunityAiAutoStart(checked)
                contentItem: Copy { text: parent.text; leftPadding: 30; font.pixelSize: 11 }
            }
            Action { text: "Development settings"; onClicked: { details.close(); bridge.developCommunityAi(); inbox.developmentRequested() } }
        }
    }
    Popup {
        id: details; objectName: "facebookContextPopup"
        parent: inbox; x: 8; y: 8; width: inbox.width-16; height: inbox.height-16
        modal: true; focus: true; padding: 16
        background: Rectangle { color: "#f4f7fa"; border.color: "#b8cfc5"; radius: 12 }
        ColumnLayout {
            anchors.fill: parent
            RowLayout { Layout.fillWidth: true
                Copy { text: "Customer & activity"; font.pixelSize: 18; font.bold: true; Layout.fillWidth: true }
                Action { text: "Back to reply"; onClicked: details.close() }
            }
            ContextDetails { Layout.fillWidth: true; Layout.fillHeight: true }
        }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: inbox.narrow ? 10 : 16; spacing: 8
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            FacebookInboxIcon { Layout.preferredWidth: 30; Layout.preferredHeight: 30 }
            Copy { text: "Facebook inbox"; font.bold: true; font.pixelSize: inbox.narrow ? 17 : 22; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
            Action { objectName: "facebookInboxStart"; text: "Start"; primary: true; enabled: !inbox.service.running; onClicked: bridge.startCommunityAi() }
            Action { objectName: "facebookInboxStop"; text: "Stop"; enabled: !!inbox.service.running; onClicked: bridge.stopCommunityAi() }
        }
        RowLayout {
            Layout.fillWidth: true
            Button { objectName: "facebookInboxReturnToQueue"; visible: !!inbox.selection.contactId; text: "Reply queue"; onClicked: bridge.clearFacebookInboxSelection() }
            Copy { objectName: "communityAiStatus"; text: inbox.service.status || "Not connected"; color: "#197e6c"; font.pixelSize: 11; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
            Copy { visible: !inbox.narrow; text: "Waiting " + inbox.approvals.length + "  ·  Sent " + (inbox.service.sent||0) + "  ·  Failed " + (inbox.service.failed||0); font.pixelSize: 11; color: "#74899a" }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: savedNotice.implicitHeight + 20
            visible: inbox.savedOnly; color: "#e0efe8"; border.color: "#bedbce"; radius: 9
            Copy {
                id: savedNotice; anchors.fill: parent; anchors.margins: 10
                text: "Opened from Atlas · Saved conversation\nExplore this person's history and journey. A fresh draft must be prepared and reviewed before sending."
                font.pixelSize: 11; color: "#356855"
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 12
            Card {
                objectName: "facebookReplyWorkspace"
                Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.fillHeight: true; border.color: inbox.draft ? "#93c7b8" : "#dce5ec"
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: inbox.narrow ? 12 : 18; spacing: inbox.height < 430 ? 5 : 8
                    RowLayout {
                        Layout.fillWidth: true
                        ColumnLayout { Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 3
                            Copy { text: inbox.draft ? inbox.draft.recipient : "No reply waiting"; font.bold: true; font.pixelSize: inbox.narrow ? 17 : 22; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
                            Copy { text: inbox.draft ? (inbox.reviewable ? "Sending as " : "Saved conversation · ") + inbox.draft.page : "Start monitoring to prepare eligible replies."; font.pixelSize: 11; color: "#6b8194"; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
                        }
                        ReplyCopyButton { objectName: "facebookInboxCopy"; draftId: inbox.draft ? inbox.draft.id : ""; useEditorText: true; replyText: replyEditor.text; enabled: inbox.reviewable && !inbox.draft.regenerating }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Copy { visible: !inbox.narrow; text: inbox.draft && inbox.draft.stage ? "Stage: " + inbox.draft.stage.replace(/_/g," ") : "Individual approval required"; font.pixelSize: 11; color: "#197e6c"; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
                        Button { objectName: "facebookJourneyButton"; Layout.minimumWidth: 0; Layout.fillWidth: inbox.narrow; Layout.preferredWidth: 115; text: "Customer journey"; font.pixelSize: 11; flat: true; padding: 4; implicitHeight: inbox.height < 430 ? 24 : 36; enabled: !!inbox.draft; onClicked: customerJourney.showJourney() }
                        Button { objectName: "facebookInboxContext"; Layout.minimumWidth: 0; Layout.fillWidth: inbox.narrow; Layout.preferredWidth: 110; text: "Customer details"; font.pixelSize: 11; flat: true; padding: 4; implicitHeight: inbox.height < 430 ? 24 : 36; onClicked: details.open() }
                        Button { objectName: "facebookFullConversationButton"; Layout.minimumWidth: 0; Layout.fillWidth: inbox.narrow; Layout.preferredWidth: 125; text: "Full conversation"; font.pixelSize: 11; flat: true; padding: 4; implicitHeight: inbox.height < 430 ? 24 : 36; enabled: !!inbox.draft; onClicked: {
                            if (inbox.reviewable) fullConversation.showHistory(inbox.draft.id)
                            else { fullConversation.history=bridge.facebookFollowUpConversation(inbox.selection.contactId);fullConversation.open() }
                        } }
                    }
                    Copy { visible: inbox.height >= 430; text: inbox.draft ? (!inbox.reviewable ? "SAVED CONVERSATION · NO ACTIVE DRAFT" : inbox.draft.draft_source === "model" ? "EDIT REPLY · MODEL DRAFT" : "EDIT REPLY · COMMUNITY AI DRAFT") : "REPLY PREVIEW"; font.pixelSize: 10; color: "#74899a" }
                    ScrollView {
                        id: draftScroll; objectName: "facebookReplyTextScroll"
                        Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.minimumHeight: 0; Layout.fillHeight: true
                        clip: true; contentWidth: availableWidth
                        TextArea {
                            id: replyEditor
                            objectName: "facebookInboxDraft"
                            width: draftScroll.availableWidth
                            placeholderText: "Your draft will appear here. Edit it before sending, or ask a model for a new answer."
                            readOnly: !inbox.reviewable || !!inbox.draft.regenerating; selectByMouse: true; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
                            padding: inbox.height < 430 ? 10 : 14; color: inbox.draft ? "#24493f" : "#829487"; font.family: "Segoe UI"; font.pixelSize: 15
                            background: Rectangle { color: "#eaf5f0"; border.color: "#c5e1d5"; radius: 10 }
                        }
                    }
                    Copy { objectName: "facebookInboxEmpty"; visible: !inbox.draft; text: "No message is sent without your approval."; font.pixelSize: 11; color: "#74899a"; Layout.fillWidth: true }
                    Copy { visible: !!inbox.draft; text: inbox.sendStatus || (inbox.draft ? inbox.draft.generation_status : "") || (replyEditor.text.length + "/2000 characters · Generation never sends to Facebook"); font.pixelSize: 10; color: replyEditor.text.length > 2000 ? "#ac4545" : "#74899a"; Layout.fillWidth: true; Layout.minimumWidth: 0; maximumLineCount: 1; elide: Text.ElideRight }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        visible: !inbox.savedOnly
                        Action { objectName: "facebookGenerateOnline"; Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Online model"; enabled: inbox.reviewable && !inbox.draft.regenerating && replyEditor.text.length <= 2000; onClicked: bridge.regenerateFacebookReply(inbox.draft.id,"online",replyEditor.text) }
                        Action { objectName: "facebookGenerateLocal"; Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Local model"; enabled: inbox.reviewable && !inbox.draft.regenerating && replyEditor.text.length <= 2000; onClicked: bridge.regenerateFacebookReply(inbox.draft.id,"local",replyEditor.text) }
                    }
                    RowLayout {
                        objectName: "facebookPinnedReplyActions"
                        visible: !inbox.savedOnly
                        Layout.fillWidth: true; spacing: 8
                        Action { objectName: "facebookInboxApprove"; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 150; text: "Send edited reply"; primary: true; enabled: inbox.reviewable && !inbox.draft.regenerating && replyEditor.text.trim().length > 0 && replyEditor.text.trim().length <= 2000; onClicked: { if (!bridge.sendEditedFacebookReply(inbox.draft.id,replyEditor.text)) inbox.sendStatus = "Draft expired or unavailable. Nothing was sent." } }
                        Action { objectName: "facebookInboxReject"; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 110; text: "Reject draft"; enabled: inbox.reviewable; onClicked: bridge.decideFacebookReply(inbox.draft.id,false) }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
            Card {
                visible: inbox.width >= 800
                Layout.preferredWidth: 265; Layout.fillHeight: true
                ContextDetails { anchors.fill: parent; anchors.margins: 16 }
            }
        }
    }
}
