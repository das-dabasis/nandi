import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "journey/Diagram.js" as Diagram

Popup {
    id: journey
    objectName: "facebookJourneyPopup"
    property var draft: null
    property string currentStage: draft && draft.stage ? draft.stage : ""
    property real zoom: 1
    property var activeNode: Diagram.nodes.filter(function(n) { return n.stages.indexOf(currentStage) >= 0 })[0] || null
    property bool compact: width < 600
    property string assignmentStatus: ""
    property var stageOptions: ["greeting", "reminder", "interest_detection", "present_interest", "problem_identification", "capability_presentation", "mentoring", "learning", "networking", "find_match", "career_counselling", "previous_beneficiary", "ask_capability", "services_brief", "guarantee", "boost_ups", "payment_discussion", "closing"]
    function selectStage(stage) { stageSelector.currentIndex = stageOptions.indexOf(stage) }
    property bool mapped: Diagram.nodes.some(function(n) { return n.stages.indexOf(currentStage) >= 0 })
    width: parent ? parent.width - 16 : 800
    height: parent ? parent.height - 16 : 550
    x: 8; y: 8; padding: compact ? 12 : 22; modal: true; focus: true
    function centerCurrent() {
        if (!activeNode) return
        map.contentX = Math.max(0, Math.min(map.contentWidth-map.width, (activeNode.x+130)*zoom-map.width/2))
        map.contentY = Math.max(0, Math.min(map.contentHeight-map.height, (activeNode.y+82)*zoom-Math.max(38,(map.height-52)/2)))
    }
    function focusCurrent() { zoom = 1; Qt.callLater(centerCurrent) }
    function overview() { zoom = Math.max(0.18, Math.min(1, map.width/2050, map.height/1080)); map.contentX=0; map.contentY=0 }
    function changeZoom(delta) { zoom=Math.max(0.18,Math.min(1.6,zoom+delta)); Qt.callLater(centerCurrent) }
    function showJourney() { zoom=1; assignmentStatus=""; selectStage(currentStage); open(); Qt.callLater(centerCurrent) }
    function journeyText() {
        if (!draft) return ""
        var lines = ["Customer journey", "Customer: " + (draft.recipient || ""), "Page: " + (draft.page || ""), "Current stage: " + (currentStage || "Unavailable"), "Scenario: " + (draft.scenario || "Not recorded"), "Next action: " + (draft.journey_action || "Not recorded"), "Latest customer message: " + (draft.incoming || ""), "", "Original diagram branches:"]
        var names = {}; Diagram.nodes.forEach(function(n) { names[n.id] = n.label })
        Diagram.edges.forEach(function(e) { lines.push(names[e.source] + " → " + names[e.target]) })
        lines.push("", mapped ? "The current stage maps to the highlighted diagram area." : "No diagram position is assumed for this stage.", "Recorded stage only; not proof of familiarity, completed steps or payment.")
        return lines.join("\n")
    }
    Accessible.name: "Customer journey"
    component QuietButton: Button {
        id: control
        property bool emphasized: false
        implicitHeight: 34; leftPadding: 12; rightPadding: 12
        font.family: "Segoe UI"; font.pixelSize: 12
        contentItem: Text { text: control.text; color: !control.enabled ? "#9aadb5" : control.emphasized ? "white" : "#24374b"; font: control.font; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { radius: 8; color: control.emphasized ? (control.down ? "#115c4f" : "#197e6c") : control.hovered ? "#edf4f1" : "white"; border.width: control.activeFocus ? 2 : 1; border.color: control.activeFocus ? "#197e6c" : "#d6e2df" }
    }
    background: Rectangle { color: "#f4f7f8"; border.color: "#b4cec6"; radius: 18 }
    ColumnLayout {
        anchors.fill: parent; spacing: 10
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Rectangle { width: 42; height: 42; radius: 13; color: "#e0eee8"; visible: !journey.compact
                Rectangle { x: 12; y: 14; width: 18; height: 2; color: "#197e6c" }
                Rectangle { x: 28; y: 14; width: 2; height: 16; color: "#197e6c" }
                Rectangle { x: 9; y: 11; width: 7; height: 7; radius: 2; color: "#197e6c" }
                Rectangle { x: 25; y: 25; width: 7; height: 7; radius: 2; color: "#197e6c" }
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 3
                Label { text: "CUSTOMER JOURNEY"; color: "#617586"; font.family: "Segoe UI"; font.pixelSize: 10; font.letterSpacing: 1.7 }
                Label { text: journey.draft ? journey.draft.recipient : "No customer selected"; textFormat: Text.PlainText; font.family: "Segoe UI"; font.pixelSize: journey.compact ? 19 : 24; font.bold: true; color: "#24374b"; Layout.fillWidth: true; elide: Text.ElideRight }
            }
            QuietButton { text: "Back to reply"; onClicked: journey.close() }
        }
        FacebookViewCopyButton { objectName: "facebookCopyJourney"; label: "Copy journey"; copyText: journey.journeyText() }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            ComboBox {
                id: stageSelector; objectName: "facebookJourneyStageSelector"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                model: journey.stageOptions; Accessible.name: "Assign customer journey stage"
                displayText: currentIndex >= 0 ? journey.stageOptions[currentIndex].replace(/_/g," ") : "Choose stage"
                delegate: ItemDelegate { width: stageSelector.width; text: modelData.replace(/_/g," "); highlighted: stageSelector.highlightedIndex === index }
            }
            QuietButton {
                objectName: "facebookJourneyAssignStage"; text: "Assign stage"; emphasized: true
                enabled: !!journey.draft && !!journey.draft.id && !journey.draft.regenerating && stageSelector.currentIndex >= 0 && journey.stageOptions[stageSelector.currentIndex] !== journey.currentStage
                onClicked: {
                    if (bridge.assignFacebookJourneyStage(journey.draft.id,journey.stageOptions[stageSelector.currentIndex])) journey.close()
                    else journey.assignmentStatus="This draft changed or expired. Open a fresh draft."
                }
            }
        }
        Label { text: journey.assignmentStatus || (journey.height < 520 ? "Automatic progression · Optional stage correction" : "Stages progress automatically. Optional correction replaces this draft; later messages follow the rules."); wrapMode: Text.Wrap; Layout.fillWidth: true; font.pixelSize: 11; color: journey.assignmentStatus ? "#a16a25" : "#617586" }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: stageInfo.implicitHeight + 24
            radius: 12; color: "#e6f2ec"; border.color: "#c7dfd2"
            ColumnLayout {
                id: stageInfo; anchors.fill: parent; anchors.margins: 12; spacing: 4
                Label { objectName: "facebookJourneyCurrentStage"; text: journey.currentStage ? "●  Currently · " + journey.currentStage.replace(/_/g," ") : "Journey context unavailable"; font.family: "Segoe UI"; font.pixelSize: 15; font.bold: true; color: "#146451"; Layout.fillWidth: true; wrapMode: Text.Wrap }
                Label { visible: journey.height > 520 || !journey.mapped; text: !journey.currentStage ? "Community AI has not recorded a stage for this reply." : journey.mapped ? "Their recorded position in your community journey." : "This stage has no matching diagram node. No position is assumed."; font.family: "Segoe UI"; wrapMode: Text.Wrap; Layout.fillWidth: true; color: "#4f7466"; font.pixelSize: 12 }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 90
            radius: 12; color: "#edf2f3"; border.color: "#dbe5e5"; clip: true
        Flickable {
            id: map; objectName: "facebookJourneyMap"
            onWidthChanged: if (journey.visible) Qt.callLater(journey.centerCurrent)
            onHeightChanged: if (journey.visible) Qt.callLater(journey.centerCurrent)
            anchors.fill: parent; anchors.margins: 1; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: NandiScrollBar { policy: ScrollBar.AsNeeded }
            ScrollBar.horizontal: NandiScrollBar { policy: ScrollBar.AsNeeded }

            contentWidth: 2050 * journey.zoom; contentHeight: 1080 * journey.zoom
            Item {
                width: 2050 * journey.zoom; height: 1080 * journey.zoom
                Item {
                    width: 2050; height: 1080; scale: journey.zoom; transformOrigin: Item.TopLeft
                    Repeater {
                        model: Diagram.edges
                        delegate: Item {
                            id: edge
                            required property var modelData
                            property var sourceNode: Diagram.nodes.filter(function(n) { return n.id === modelData.source })[0]
                            property var targetNode: Diagram.nodes.filter(function(n) { return n.id === modelData.target })[0]
                            property real dx: targetNode.x - sourceNode.x
                            property real dy: targetNode.y - sourceNode.y
                            property real distance: Math.sqrt(dx*dx+dy*dy)
                            property real endInset: Math.min(Math.abs(dx)>0 ? 91*distance/Math.abs(dx) : 10000, Math.abs(dy)>0 ? 39*distance/Math.abs(dy) : 10000)
                            x: sourceNode.x + 130; y: sourceNode.y + 82
                            width: Math.sqrt(dx * dx + dy * dy); height: 2
                            rotation: Math.atan2(dy, dx) * 180 / Math.PI
                            transformOrigin: Item.Left
                            Rectangle { width: edge.distance-edge.endInset; height: 1.5; color: "#a8c1c6" }
                            Rectangle { x: edge.distance-edge.endInset-9; y: -2; width: 10; height: 2; rotation: 30; color: "#a8c1c6" }
                            Rectangle { x: edge.distance-edge.endInset-9; y: 2; width: 10; height: 2; rotation: -30; color: "#a8c1c6" }
                        }
                    }
                    Repeater {
                        model: Diagram.nodes
                        delegate: Item {
                            id: node
                            required property var modelData
                            property bool active: modelData.stages.indexOf(journey.currentStage) >= 0
                            objectName: "journeyNode_" + modelData.id
                            x: modelData.x+40; y: modelData.y+44; width: 180; height: 76
                            Accessible.role: Accessible.StaticText
                            Accessible.name: modelData.label + (active ? ", current stage" : "")
                            MouseArea {
                                anchors.fill: parent; z: 2
                                enabled: modelData.stages.length > 0
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: journey.selectStage(modelData.stages[0])
                            }
                            Rectangle { visible: node.active; anchors.fill: parent; anchors.margins: -7; radius: 18; color: "#c8e4d6"; border.color: "#afd5c2" }
                            Rectangle { x: 0; y: 3; width: parent.width; height: parent.height; radius: 12; color: "#dce5e5" }
                            Rectangle {
                                anchors.fill: parent; radius: 12; color: node.active ? "#197e6c" : "white"; border.color: node.active ? "#156b5b" : "#d3e0e3"
                                Column {
                                    anchors.centerIn: parent; width: parent.width-24; spacing: 5
                                    Text { visible: node.active; width: parent.width; text: "●  CURRENT POSITION"; font.family: "Segoe UI"; font.pixelSize: 9; font.letterSpacing: 1; color: "#c5efdf"; horizontalAlignment: Text.AlignHCenter }
                                    Text { width: parent.width; text: modelData.label; textFormat: Text.PlainText; color: node.active ? "white" : "#24374b"; font.family: "Segoe UI"; font.pixelSize: 15; font.weight: node.active ? Font.DemiBold : Font.Medium; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
                                }
                            }
                        }
                    }
                }
            }
        }
            Rectangle {
                anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 10
                width: tools.implicitWidth+10; height: 42; radius: 10; color: "#fafdfc"; border.color: "#d3e2db"
                Row {
                    id: tools; anchors.centerIn: parent; spacing: 3
                    QuietButton { objectName: "journeyZoomOut"; text: "−"; width: 30; Accessible.name: "Zoom out"; enabled: journey.zoom > 0.18; onClicked: journey.changeZoom(-0.15) }
                    Label { width: 38; height: 34; text: Math.round(journey.zoom*100)+"%"; color: "#617586"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    QuietButton { objectName: "journeyZoomIn"; text: "+"; width: 30; Accessible.name: "Zoom in"; enabled: journey.zoom < 1.6; onClicked: journey.changeZoom(0.15) }
                    QuietButton { objectName: "journeyOverview"; text: "Overview"; onClicked: journey.overview() }
                    QuietButton { objectName: "journeyFocus"; text: "Current"; emphasized: true; enabled: journey.mapped; onClicked: journey.focusCurrent() }
                }
            }
        }
        Label { text: "Recorded by Community AI · Scroll or drag to explore"; visible: journey.height>520; color: "#617586"; font.pixelSize: 11 }
        Label { text: "Stages do not confirm familiarity, completed steps or payment."; wrapMode: Text.Wrap; Layout.fillWidth: true; font.family: "Segoe UI"; font.pixelSize: 10; color: "#617586" }
    }
}
