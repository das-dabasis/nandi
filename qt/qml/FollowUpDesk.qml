import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: desk
    objectName: "atlasRelationshipDesk"
    width: parent ? parent.width-16 : 1000; height: parent ? parent.height-16 : 680
    x: 8; y: 8; padding: 18; modal: true; focus: true
    property var report: ({ready:false,rows:[],counts:{},stages:[]})
    property string queue: "reply"
    property var selected: null
    property bool overviewMode: true
    signal inboxOpened()
    property string channel: "All channels"
    function openQueue(value) { queue=value; filter.currentIndex=['reply','return','review','waiting','suppressed','all'].indexOf(value); overviewMode=false }
    function showDesk() { overviewMode=true; report=bridge.atlasRelationshipDashboard(); open(); bridge.refreshAtlasRelationships(capacity.value) }
    function filtered() {
        var term=search.text.toLowerCase()
        return (report.rows||[]).filter(function(r) {return (desk.queue==="all" || r.queue===desk.queue) && (desk.channel==="All channels" || r.channel===desk.channel) && (r.recipient+" "+r.stage+" "+r.incoming).toLowerCase().indexOf(term)>=0}).slice(0,desk.queue==="reply" ? capacity.value : 1000)
    }
    function choose(row) { selected=Object.assign({},row,{contactId:row.id,id:""}) }
    Connections { target: bridge; function onProjectIntegrationsChanged() { desk.report=bridge.atlasRelationshipDashboard() } }
    Timer { interval:60000; repeat:true; running:desk.visible; onTriggered:bridge.refreshAtlasRelationships(capacity.value) }
    FacebookConversation { id: conversation; parent: desk.contentItem }
    FacebookJourney { id: journey; parent: desk.contentItem; draft: desk.selected }
    FollowUpPerson { id: person; parent: desk.contentItem; contact: desk.selected
        onInboxOpened: { desk.close();desk.inboxOpened() }
        onConversationRequested: { conversation.history=bridge.facebookFollowUpConversation(desk.selected.contactId);conversation.open() }
        onJourneyRequested: journey.showJourney()
    }
    background: Rectangle { color: "#f4f7f8"; radius: 18; border.color:"#b4cec6" }
    component Copy: Text { textFormat:Text.PlainText; wrapMode:Text.Wrap; color:"#24374b"; font.family:"Segoe UI"; font.pixelSize:13 }
    ColumnLayout {
        anchors.fill:parent; spacing:10
        RowLayout {
            Layout.fillWidth:true
            ColumnLayout { Layout.fillWidth:true; Layout.minimumWidth:0; spacing:3
                Copy { text:"ATLAS · RELATIONSHIP INTELLIGENCE"; color:"#197e6c"; font.pixelSize:10; font.letterSpacing:1.5 }
                Copy { Layout.fillWidth:true; text:"Your business, in conversation."; font.pixelSize:desk.width<600 ? 19 : 26; font.bold:true }
            }
            Button { text:"Back"; onClicked:desk.close() }
        }
        Copy { text:(report.status||"")+(report.asOf ? " · Updated "+report.asOf : ""); color:report.stale ? "#a16a25" : "#617586"; Layout.fillWidth:true; font.pixelSize:11 }
        RowLayout {
            Layout.fillWidth:true
            Button { objectName:"followUpOverviewTab"; text:"Overview"; highlighted:desk.overviewMode; onClicked:desk.overviewMode=true }
            Button { objectName:"followUpWorkspaceTab"; text:"People / follow-ups"; highlighted:!desk.overviewMode; onClicked:desk.overviewMode=false }
            Item { Layout.fillWidth:true }
            Button { text:desk.report.busy ? "Refreshing…" : "Refresh"; enabled:!desk.report.busy; onClicked:bridge.refreshAtlasRelationships(capacity.value) }
        }
        FollowUpOverview {
            objectName:"followUpOverview"; Layout.fillWidth:true; Layout.fillHeight:true
            visible:desk.overviewMode; report:desk.report
            onQueueRequested: function(value) { desk.openQueue(value) }
        }
        ColumnLayout {
        Layout.fillWidth:true; Layout.fillHeight:true; visible:!desk.overviewMode
        RowLayout {
            Layout.fillWidth:true
            ComboBox { id:filter; objectName:"followUpQueueFilter"; Layout.fillWidth:true; Layout.minimumWidth:0; model:["Awaiting answer","Older contacts","Needs review","Already answered","Suppressed","All contacts"]; onActivated:desk.queue=["reply","return","review","waiting","suppressed","all"][currentIndex] }
            SpinBox { id:capacity; objectName:"followUpCapacity"; from:1; to:50; value:10; Accessible.name:"Contacts to review per session" }
        }
        ComboBox { objectName:"followUpChannelFilter"; Layout.fillWidth:true; model:["All channels","Messenger","WhatsApp"]; onActivated:desk.channel=currentText }
        RowLayout {
            Layout.fillWidth:true
            TextField { id:search; objectName:"followUpSearch"; Layout.fillWidth:true; Layout.minimumWidth:0; placeholderText:"Search contacts, stages or messages" }
            Button { text:"Clear"; visible:search.text.length>0; onClicked:{search.clear();search.forceActiveFocus()} }
        }
        ListView {
            id:contacts; objectName:"followUpContacts"; Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumHeight:70
            clip:true; spacing:8; model:desk.filtered(); ScrollBar.vertical:NandiScrollBar {}
            delegate: Rectangle {
                required property var modelData
                width:contacts.width; height:contactInfo.implicitHeight+24; radius:10
                color:desk.selected && desk.selected.contactId===modelData.id ? "#e4f1eb" : "white"; border.color:"#d5e3de"
                Column {
                    id:contactInfo; anchors.left:parent.left; anchors.right:parent.right; anchors.top:parent.top; anchors.margins:12; spacing:5
                    Copy { width:parent.width; text:modelData.recipient+" · "+modelData.channel+" · "+modelData.stage.replace(/_/g," "); font.bold:true; font.pixelSize:15 }
                    Copy { width:parent.width; text:modelData.incoming||"No saved message text"; maximumLineCount:2; elide:Text.ElideRight }
                    Copy { width:parent.width; text:modelData.reason; color:"#617586"; font.pixelSize:11 }
                    Row {
                        spacing:8
                        Button { objectName:"followUpOpenPerson"; text:"Open person"; onClicked:{desk.choose(modelData);person.openPerson()} }
                        Button { text:"Journey"; onClicked:{desk.choose(modelData);journey.showJourney()} }
                        Copy { text:modelData.hoursLeft!==null ? modelData.hoursLeft.toFixed(1)+"h in saved window" : ""; color:"#197e6c"; font.pixelSize:10; anchors.verticalCenter:parent.verticalCenter; visible:desk.width>650 }
                    }
                }
            }
            Copy { anchors.centerIn:parent; width:parent.width-20; horizontalAlignment:Text.AlignHCenter; text:desk.report.busy ? "Analyzing saved conversations…" : "No contacts in this queue. Try another queue or refresh."; color:"#617586"; visible:contacts.count===0 }
        }
        }
        Copy { Layout.fillWidth:true; text:"Local records only · "+(report.total||0)+" contacts · "+(report.skipped||0)+" skipped/limited. Review limit: "+capacity.value+". No messages sent. Live availability and permission must be verified before contact."; font.pixelSize:10; color:"#617586" }
    }
}
