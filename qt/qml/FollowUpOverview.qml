import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: overview
    property var report: ({rows:[],counts:{},stages:[]})
    signal queueRequested(string queue)
    signal personRequested(var row)
    clip: true; contentWidth: availableWidth
    component Copy: Text { textFormat:Text.PlainText; wrapMode:Text.Wrap; color:"#24374b"; font.family:"Segoe UI"; font.pixelSize:13 }
    component Card: Rectangle { radius:12; color:"white"; border.color:"#d7e3e1" }
    Column {
        width:overview.availableWidth; spacing:16
        Rectangle {
            width:parent.width; height:hero.implicitHeight+36; radius:14; color:"#173f38"
            Column {
                id:hero; anchors.fill:parent; anchors.margins:18; spacing:8
                Copy { text:"YOUR CONVERSATION LANDSCAPE"; color:"#a4d4c2"; font.letterSpacing:1.5; font.pixelSize:10 }
                Copy { width:parent.width; text:overview.report.ready ? (overview.report.counts.reply||0)+((overview.report.counts.reply||0)===1 ? " conversation is waiting for an answer." : " conversations are waiting for an answer.") : "Bring your relationships into focus."; color:"white"; font.bold:true; font.pixelSize:24 }
                Copy { width:parent.width; text:overview.report.ready ? (overview.report.recentContacts||0)+((overview.report.recentContacts||0)===1 ? " contact last messaged" : " contacts last messaged")+" in the past 72 hours. Start with unanswered product questions, then revisit older conversations through an appropriate channel." : "Refresh to see saved conversations, attention queues and recorded journey stages together."; color:"#c3dbd2"; font.pixelSize:13 }
                Button { text:"Open attention queue"; onClicked:overview.queueRequested('reply') }
            }
        }
        Flow {
            id:metrics; width:parent.width; spacing:10
            Repeater {
                model:[{title:"Contact records",value:overview.report.total||0,note:"Across connected snapshots"},
                    {title:"Recent activity",value:overview.report.recentContacts||0,note:"Last message within 72h"},
                    {title:"Awaiting answer",value:overview.report.counts.reply||0,note:"Recorded reply window"},
                    {title:"Return conversations",value:overview.report.counts.return||0,note:"Older; review contact route"}]
                delegate:Card {
                    required property var modelData
                    width:(metrics.width-(metrics.width>750?30:10))/(metrics.width>750?4:2); height:113
                    Column { anchors.fill:parent; anchors.margins:14; spacing:7
                        Copy { text:modelData.title; color:"#617586"; font.pixelSize:11 }
                        Copy { text:String(modelData.value); color:"#197e6c"; font.pixelSize:29; font.bold:true }
                        Copy { width:parent.width; text:modelData.note; color:"#617586"; font.pixelSize:10 }
                    }
                }
            }
        }
        Card {
            width:parent.width; height:stagesColumn.implicitHeight+30
            Column {
                id:stagesColumn; anchors.fill:parent; anchors.margins:15; spacing:12
                Copy { text:"Where relationships stand"; font.bold:true; font.pixelSize:18 }
                Copy { width:parent.width; text:"Recorded stages, not a sales funnel or proof that a customer purchased."; color:"#617586"; font.pixelSize:11 }
                Repeater {
                    model:overview.report.stages||[]
                    delegate:Column {
                        required property var modelData
                        width:stagesColumn.width; spacing:5
                        RowLayout { width:parent.width
                            Copy { text:modelData.stage.replace(/_/g,' '); Layout.fillWidth:true; font.pixelSize:12 }
                            Copy { text:String(modelData.count); color:"#197e6c"; font.bold:true }
                        }
                        Rectangle { width:parent.width; height:7; radius:3; color:"#edf2f3"
                            Rectangle { width:parent.width*modelData.count/Math.max(1,overview.report.total||0); height:7; radius:3; color:"#66aa91" }
                        }
                    }
                }
                Copy { visible:!(overview.report.stages||[]).length; text:"Stage records will appear after refresh."; color:"#617586" }
            }
        }
        Copy { text:"A clear next move"; font.bold:true; font.pixelSize:19 }
        Flow {
            id:actions; width:parent.width; spacing:10
            Repeater {
                model:[{queue:'reply',title:'Answer first',count:overview.report.counts.reply||0,note:'Continue a question they already asked.'},
                    {queue:'return',title:'Reconnect thoughtfully',count:overview.report.counts.return||0,note:'Older conversations need a permitted route.'},
                    {queue:'review',title:'Fill the gaps',count:overview.report.counts.review||0,note:'Check incomplete chat or channel evidence.'}]
                delegate:Card {
                    required property var modelData
                    width:actions.width>750 ? (actions.width-20)/3 : actions.width; height:150
                    Column { anchors.fill:parent; anchors.margins:15; spacing:7
                        Copy { text:modelData.title+" · "+modelData.count; font.bold:true; font.pixelSize:16 }
                        Copy { width:parent.width; text:modelData.note; color:"#617586"; font.pixelSize:12 }
                        Button { text:"Explore"; onClicked:overview.queueRequested(modelData.queue) }
                    }
                }
            }
        }
        Copy { text:"Connections & coverage"; font.bold:true; font.pixelSize:19 }
        Repeater {
            model:overview.report.coverage||[]
            delegate:Card {
                required property var modelData
                width:stagesColumn.width+30; height:coverageText.implicitHeight+24
                Column { id:coverageText; anchors.fill:parent; anchors.margins:12; spacing:4
                    Copy { text:modelData.name+(modelData.count!==null?" · "+modelData.count:""); font.bold:true }
                    Copy { width:parent.width; text:modelData.status; color:"#617586"; font.pixelSize:11 }
                }
            }
        }
        Copy { width:parent.width; text:"No identity matching across channels, automated outreach, purchase qualification or revenue estimates are inferred here. Incomplete records stay visible as gaps."; color:"#617586"; font.pixelSize:11 }
    }
}
