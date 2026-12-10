import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: person
    objectName: "followUpPerson"
    property var contact: null
    property bool compact: width < 760
    property var workingDrafts: ({})
    property string draftKey: ""
    property string loadStatus: ""
    signal conversationRequested()
    signal journeyRequested()
    signal inboxOpened()
    width: parent ? parent.width-12 : 800; height: parent ? parent.height-12 : 600
    x: 6; y: 6; padding: compact ? 14 : 22; modal: true; focus: true
    function saveDraft() { if (draftKey) workingDrafts[draftKey]=draft.text }
    function openPerson() {
        saveDraft(); draftKey=contact ? contact.contactId : ""
        draft.text=workingDrafts[draftKey] || ""; loadStatus=""; open()
    }
    onClosed: saveDraft()
    function label(value) { return String(value || "unknown").replace(/_/g," ") }
    function initials() {
        var words=String(contact ? contact.recipient : "?").trim().split(/\s+/)
        return words.map(function(word) { return word.charAt(0) }).slice(0,2).join("").toUpperCase()
    }
    function nextStep() {
        if (!contact) return "Choose a contact"
        if (contact.queue==="suppressed") return "Keep this contact paused"
        if (contact.channel==="WhatsApp") return "Review this enquiry in Atlas CRM"
        if (contact.queue==="reply") return "Answer their open question"
        if (contact.queue==="return") return "Review how to reconnect"
        if (contact.queue==="waiting") return "Check before following up again"
        return "Complete the conversation context"
    }
    background: Rectangle { color:"#f4f7f8"; radius:18; border.color:"#b4cec6" }
    component Copy: Text { textFormat:Text.PlainText; wrapMode:Text.Wrap; font.family:"Segoe UI"; font.pixelSize:13; color:"#24374b" }
    component Card: Rectangle { color:"white"; radius:12; border.color:"#d7e3e1" }
    ColumnLayout {
        anchors.fill:parent; spacing:14
        RowLayout {
            Layout.fillWidth:true; spacing:12
            Rectangle { width:46; height:46; radius:15; color:"#dceee5"; visible:!person.compact
                Copy { anchors.centerIn:parent; text:person.initials(); font.pixelSize:18; font.bold:true; color:"#197e6c" }
            }
            ColumnLayout {
                Layout.fillWidth:true; Layout.minimumWidth:0; spacing:3
                Copy { text:"ATLAS / PERSON WORKSPACE"; color:"#617586"; font.pixelSize:10; font.letterSpacing:1.4 }
                Copy { text:person.contact ? person.contact.recipient : "No contact selected"; font.pixelSize:person.compact ? 22 : 27; font.bold:true; Layout.fillWidth:true; maximumLineCount:2; elide:Text.ElideRight }
                Copy { text:person.contact ? person.contact.channel+" · "+person.contact.page : ""; color:"#617586"; font.pixelSize:11; Layout.fillWidth:true }
            }
            AtlasActionButton { text:"Back to people"; onClicked:person.close(); Layout.maximumWidth:person.compact ? 115 : 160 }
        }
        Card {
            Layout.fillWidth:true; implicitHeight:nextColumn.implicitHeight+26; color:"#e4f1e9"; border.color:"#c5dfd0"
            Column {
                id:nextColumn; anchors.fill:parent; anchors.margins:13; spacing:8
                RowLayout { width:parent.width
                    Copy { text:"NEXT USEFUL STEP"; color:"#197e6c"; font.pixelSize:10; font.letterSpacing:1; Layout.fillWidth:true }
                    Copy { text:person.contact ? "Stage · "+person.label(person.contact.stage) : ""; color:"#386b59"; font.pixelSize:11; Layout.maximumWidth:parent.width*0.6 }
                }
                Copy { width:parent.width; text:person.nextStep(); font.bold:true; font.pixelSize:18; color:"#174f40" }
                Flow {
                    width:parent.width; spacing:7
                    AtlasActionButton {
                        objectName:"followUpOpenFacebookInbox"; text:"Open in Facebook inbox"; primary:true
                        visible:person.contact && person.contact.channel==='Messenger'
                        onClicked:{ if (bridge.openFacebookContactInbox(person.contact.contactId)) { person.close();person.inboxOpened() } }
                    }
                    AtlasActionButton { text:person.contact && person.contact.channel==='WhatsApp' ? "Open in Atlas CRM" : "Full conversation"; onClicked: { if (person.contact && person.contact.channel==='WhatsApp') bridge.openAtlasLeads(); else person.conversationRequested() } }
                    AtlasActionButton { text:"Journey map"; onClicked:person.journeyRequested() }
                }
            }
        }
        ScrollView {
            id:scroll; Layout.fillWidth:true; Layout.fillHeight:true; clip:true; contentWidth:availableWidth
            GridLayout {
                width:scroll.availableWidth; columns:person.compact ? 1 : 2; columnSpacing:14; rowSpacing:14
                ColumnLayout {
                    Layout.fillWidth:true; Layout.minimumWidth:0; Layout.alignment:Qt.AlignTop; spacing:12
                    Card {
                        Layout.fillWidth:true; implicitHeight:question.implicitHeight+28
                        Column { id:question; anchors.fill:parent; anchors.margins:14; spacing:10
                            Copy { text:"THEIR LATEST MESSAGE"; color:"#197e6c"; font.pixelSize:10; font.letterSpacing:1 }
                            Copy { width:parent.width; text:person.contact ? person.contact.incoming||"Message text is not connected." : ""; font.pixelSize:16 }
                            Rectangle { width:parent.width; height:1; color:"#e0e9e5" }
                            Copy { text:"OUR LAST RECORDED ANSWER"; color:"#617586"; font.pixelSize:10; font.letterSpacing:1 }
                            Copy { width:parent.width; text:person.contact ? person.contact.lastPageReply||"No answer is available in this snapshot." : ""; color:"#516876" }
                        }
                    }
                    Card {
                        Layout.fillWidth:true; implicitHeight:context.implicitHeight+28
                        Column { id:context; anchors.fill:parent; anchors.margins:14; spacing:9
                            Copy { text:"Why this contact is here"; font.pixelSize:16; font.bold:true }
                            Copy { width:parent.width; text:person.contact ? person.contact.reason : ""; color:"#516876" }
                            Copy { text:"Recorded interests"; font.bold:true; font.pixelSize:12 }
                            Copy { width:parent.width; text:person.contact ? (person.contact.interests||[]).join(', ')||"Not recorded yet" : ""; color:"#617586" }
                            Copy { text:"Open questions"; font.bold:true; font.pixelSize:12 }
                            Copy { width:parent.width; text:person.contact ? (person.contact.openQuestions||[]).join('\n')||"No structured question recorded. Use their latest message as context." : ""; color:"#617586" }
                        }
                    }
                }
                Card {
                    Layout.fillWidth:true; Layout.minimumWidth:0; Layout.alignment:Qt.AlignTop; implicitHeight:composer.implicitHeight+28
                    Column {
                        id:composer; anchors.fill:parent; anchors.margins:14; spacing:10
                        RowLayout { width:parent.width
                            Copy { text:"Follow-up draft"; font.bold:true; font.pixelSize:18; Layout.fillWidth:true }
                            Rectangle { width:51; height:23; radius:11; color:"#edf2f3"; Copy { anchors.centerIn:parent; text:"Unsent"; font.pixelSize:10; color:"#617586" } }
                        }
                        Copy { width:parent.width; text:"Continue their question. Review the wording here, then use the inbox for an approved reply."; color:"#617586"; font.pixelSize:12 }
                        TextArea {
                            id:draft; objectName:"followUpWorkingDraft"; width:parent.width; height:220
                            placeholderText:"Write a thoughtful follow-up…"; selectByMouse:true; textFormat:TextEdit.PlainText; wrapMode:TextEdit.Wrap
                            font.family:"Segoe UI"; font.pixelSize:14; color:"#24374b"; padding:12
                            background:Rectangle { radius:9; color:"#f7faf8"; border.color:draft.activeFocus ? "#197e6c" : "#d5e3dc"; border.width:draft.activeFocus ? 2 : 1 }
                        }
                        Flow { width:parent.width; spacing:7
                            FacebookViewCopyButton { objectName:"followUpCopyDraft"; label:"Copy follow-up"; copyText:draft.text }
                            AtlasActionButton { text:"Use saved draft"; enabled:person.contact && !!person.contact.ruleDraft && person.contact.queue!=='suppressed'; onClicked: { if (draft.text.trim()) person.loadStatus="Your edit is preserved. Clear the field first to load the saved draft."; else { draft.text=person.contact.ruleDraft;person.loadStatus="Saved draft loaded. Review it against the conversation." } } }
                        }
                        Copy { width:parent.width; text:person.loadStatus||"Drafts stay on this screen and are never sent from Atlas."; color:person.loadStatus ? "#84662d" : "#617586"; font.pixelSize:11 }
                    }
                }
            }
        }
        Copy { Layout.fillWidth:true; text:"Saved context · live availability is checked separately in the reply workflow."; color:"#617586"; font.pixelSize:10 }
    }
}
