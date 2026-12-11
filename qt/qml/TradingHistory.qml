import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page; property var controller; property bool eventView: false
    property var extra: controller ? controller.extra : ({})
    property var result: eventView ? extra.events || ({}) : extra.candles || ({})
    property bool liveEvents: eventView && !!(controller ? controller.state.runtime : {}).running
    property var rows: liveEvents ? ((controller ? controller.state.runtime : {}).events || []) : result.rows || []
    spacing: 12
    RowLayout {
        Layout.fillWidth: true
        Text { text: page.liveEvents ? "Live bot events" : page.eventView ? "Recorded event monitor" : "Candle history"; color: "#e5f1ec"; font.pixelSize: 22; Layout.fillWidth: true }
        TradingSelect { id: frame; visible: !page.eventView; model: page.controller ? page.controller.state.timeframes || [] : []; currentIndex: 0 }
        TradingButton { text: "Load records"; enabled: page.controller && page.controller.integrationConnected && !page.controller.busy; onClicked: page.controller.inspect(page.eventView ? "events" : "candles",{timeframe: Number(frame.currentText || 1)}) }
    }
    Text { text: page.liveEvents ? "Events emitted by the running bot; observation mode does not enable exchange orders." : page.result.message || "Load recorded data from the configured database."; color: "#89a39d"; wrapMode: Text.Wrap; Layout.fillWidth: true }
    Rectangle {
        visible: !page.eventView; Layout.fillWidth: true; Layout.preferredHeight: 180; radius: 9; color: "#132322"
        Canvas {
            id: chart; anchors.fill: parent; anchors.margins: 15
            property var bars: page.rows
            onBarsChanged: requestPaint(); onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
            onPaint: {
                var ctx=getContext("2d");ctx.clearRect(0,0,width,height)
                if(!bars.length)return
                var lo=Infinity,hi=-Infinity
                for(var i=0;i<bars.length;i++){lo=Math.min(lo,bars[i].low);hi=Math.max(hi,bars[i].high)}
                var span=hi-lo || 1,step=width/bars.length,bw=Math.max(1,step*0.65)
                for(var j=0;j<bars.length;j++){
                    var b=bars[j],x=(j+0.5)*step,yh=height*(1-(b.high-lo)/span),yl=height*(1-(b.low-lo)/span)
                    var yo=height*(1-(b.open-lo)/span),yc=height*(1-(b.close-lo)/span)
                    ctx.strokeStyle=b.close>=b.open ? "#79e2ca" : "#eea795";ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=1
                    ctx.beginPath();ctx.moveTo(x,yh);ctx.lineTo(x,yl);ctx.stroke();ctx.fillRect(x-bw/2,Math.min(yo,yc),bw,Math.max(1,Math.abs(yc-yo)))
                }
            }
        }
    }
    ListView {
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 5; model: page.rows
        delegate: Rectangle {
            required property var modelData; width: ListView.view.width-14; implicitHeight: details.implicitHeight+22; color: "#172927"; radius: 7
            Text { id: details; anchors.fill: parent; anchors.margins: 11; color: "#bdd3ca"; wrapMode: Text.Wrap; font.pixelSize: 12
                text: page.eventView ? (modelData.detector || "Event")+" · "+(modelData.timeframe || "")+" · "+(modelData.direction || "Neutral")+"\nScore: "+(modelData.score===undefined ? modelData.event_score : modelData.score)+" · Confidence: "+modelData.confidence+"\nAvailable: "+new Date(modelData.available_from_ms).toLocaleString()+"\n"+(modelData.payload_json || "") : new Date(modelData.time).toLocaleString()+"  ·  O "+modelData.open+"  H "+modelData.high+"  L "+modelData.low+"  C "+modelData.close+"  V "+modelData.volume }
        }
        ScrollBar.vertical: NandiScrollBar {}
    }
}
