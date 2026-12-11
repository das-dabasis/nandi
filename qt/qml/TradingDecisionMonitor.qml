import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TradingScroll {
    id: page
    contentHeight: monitorBody.implicitHeight + 12
    background: Rectangle { color: "#101a1c" }
    property var controller
    property var runtime: (controller ? controller.state : {}).runtime || ({})
    property var history: (controller ? controller.extra : {}).decisions || ({})
    property var rows: source.currentIndex === 0 ? (runtime.decision_history || []).slice().reverse() : history.rows || []
    property bool browsingHistory: false
    property bool followingLatest: true
    property string selectedId: ""
    property int selectedIndex: {
        if (followingLatest) return rows.length ? 0 : -1
        for (var i = 0; i < rows.length; i++) if (rows[i].id === selectedId) return i
        return -1
    }
    property var selected: selectedIndex >= 0 ? rows[selectedIndex] : ({})
    property var reviews: []
    property string selectedReviewId: ""
    function refreshReviews() {
        reviews = controller && selected.id ? controller.reviewsForMoment(String(selected.id)) : []
        if (!reviews.some(function(r) { return r.review_id === selectedReviewId }))
            selectedReviewId = reviews.length ? reviews[0].review_id : ""
    }
    property var activeReview: reviews.find(function(r) { return r.review_id === selectedReviewId }) || ({})
    property var modelOutput: activeReview.output || ({})
    function verdictColor(verdict) {
        return verdict === "LONG" ? "#79e2ca" : verdict === "SHORT" ? "#ffad9a" : "#edcc85"
    }
    function reviewLabel() {
        if (!selected.id) return "Choose a moment"
        if (!activeReview.review_id) return "Not reviewed yet"
        if (activeReview.status === "completed") return value(modelOutput.advisory_direction)
        if (activeReview.status === "running") return "Review in progress"
        if (activeReview.status === "pending") return "Review queued"
        return activeReview.status === "unavailable" ? "Model unavailable" : activeReview.status === "cancelled" ? "Review cancelled" : "Review needs attention"
    }
    onSelectedIdChanged: Qt.callLater(refreshReviews)
    onSelectedIndexChanged: Qt.callLater(refreshReviews)
    Connections {
        target: page.controller
        function onReviewChanged() { page.refreshReviews() }
        function onReviewRequested(momentId,reviewId) {
            if (String(page.selected.id) === momentId) {
                page.selectedReviewId=reviewId
                page.refreshReviews()
            }
        }
    }
    function value(v) { return v === undefined || v === null || v === "" ? "Not recorded" : String(v) }
    function stamp(v) { return v === undefined || v === null ? "Not recorded" : new Date(v).toLocaleString() }
    function signed(v) { return v === undefined || v === null ? "Not recorded" : (Number(v) > 0 ? "+" : "") + String(v) }
    function percent(v) { return v === undefined || v === null ? "Not recorded" : (Number(v) * 100).toFixed(1) + "%" }
    function price(v) { return v === undefined || v === null ? "Not recorded" : "$" + Number(v).toLocaleString(Qt.locale(), "f", 2) }
    function eventText(events) {
        if (!events || !events.length) return "No event captured"
        return events.map(function(e, i) {
            return "[Event " + (i + 1) + "] " + value(e.event_type) +
                "\nScore: " + signed(e.event_score) + "  Confidence: " + percent(e.confidence) +
                "  Direction: " + value(e.direction) + "\nPrice: " + price(e.price) +
                "  Source: " + value(e.source) + "\nDetail: " + value(e.detail) +
                (e.event_occurrence_ms ? "\nOccurred: " + stamp(e.event_occurrence_ms) : "") +
                (e.event_received_ms ? "\nReceived: " + stamp(e.event_received_ms) : "") +
                "\nReasons: " + ((e.reasons || []).join("; ") || "Not recorded")
        }).join("\n\n")
    }
    function scenarioText(scenarios) {
        if (!scenarios || !scenarios.length) return "No supported scenarios"
        return scenarios.map(function(s, i) {
            var range = s.target_range ? s.target_range.low + "-" + s.target_range.high + " " + s.target_range.unit : "No supported target range"
            return (i + 1) + ". " + s.direction + " if " + s.condition +
                   "\nTarget: " + range + "\nInvalidation: " + page.value(s.invalidation) + "\n" + s.rationale
        }).join("\n\n")
    }
    function reviewDetails() {
        var r=activeReview
        if (!r.review_id) return "No model review exists for this decision yet. Click Review with model beside Saved reviews to request the first assessment."
        var o=r.output
        var lines=[]
        if (r.error) lines.push("REVIEW NEEDS ATTENTION", r.error)
        else if (o) lines.push("MODEL ASSESSMENT: " + o.advisory_direction,
            "Assessment: " + o.assessment, o.concise_summary,
            "\nSUPPORTING EVIDENCE", (o.supporting_evidence || []).join("\n") || "None stated",
            "\nCONFLICTING EVIDENCE", (o.conflicting_evidence || []).join("\n") || "None stated",
            "\nMISSING INPUTS", (o.missing_inputs || []).join("\n") || "None stated",
            "\nHorizon: " + o.horizon, "\nSCENARIOS", scenarioText(o.conditional_scenarios),
            "\nLimitations: " + o.limitations)
        else lines.push(r.status === "pending" ? "Your review is queued." : "The model is reviewing this snapshot.")
        lines.push("\nREVIEW DETAILS", "Status: " + r.status,
            "Snapshot: " + stamp(r.snapshot_ms), "Review: " + stamp(r.created_ms),
            "Age: " + Math.max(0,Math.floor((Date.now()-r.created_ms)/60000)) + " min" +
                (Date.now()-r.snapshot_ms>3600000 ? "  (historical snapshot)" : ""),
            "Requested mode: " + value(r.requested_mode), "Resolved mode: " + value(r.actual_mode),
            "Actual provider: " + value(r.actual_provider), "Requested provider: " + value(r.requested_provider),
            "Actual model: " + value(r.actual_model), "Requested model: " + value(r.requested_model),
            "Prompt: " + value(r.prompt_version),
            "Latency: " + (r.latency_ms===undefined || r.latency_ms===null ? "Not recorded" : r.latency_ms+" ms"),
            "Voice: " + value(r.voice_status))
        if (r.retry_of) lines.push("Retry of: " + r.retry_of)
        return lines.join("\n")
    }
    function selectIndex(i) {
        if (i < 0 || i >= rows.length) return
        followingLatest = i === 0
        selectedId = rows[i].id
        moments.positionViewAtIndex(i,ListView.Contain)
    }
    function loadHistory() {
        if (!controller || !controller.integrationConnected || controller.busy) return
        source.currentIndex = 1
        controller.inspect("decisions", {hours:Number(hours.currentText), date:historyDate.text.trim(), session:onlySession.checked ? (runtime.runtime_session || "") : ""})
    }
    ColumnLayout {
    id: monitorBody
    width: page.availableWidth - 12
    spacing: 14
    RowLayout {
        Layout.fillWidth: true
        Text { Layout.fillWidth: true; text: "Decision desk"; color: "#e5f1ec"; font.pixelSize: 25; font.bold: true }
        TradingButton { objectName: "qtDecisionBrowseHistory"; text: page.browsingHistory ? "Hide history" : "Browse history"; onClicked: page.browsingHistory = !page.browsingHistory }
    }
    Text { Layout.fillWidth: true; text: "Explore a captured moment, review its evidence, and hear the model's assessment."; color: "#9eb5ae"; font.pixelSize: 13; wrapMode: Text.Wrap }
    GridLayout {
        Layout.fillWidth: true; columns: page.width < 760 ? 1 : 2; columnSpacing: 12; rowSpacing: 12
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; implicitHeight: engineSummary.implicitHeight + 32
            radius: 11; color: "#172d29"; border.color: "#3b6558"
            ColumnLayout {
                id: engineSummary; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; spacing: 8
                Text { text: "CAPTURED ENGINE DECISION"; color: "#9eb5ae"; font.pixelSize: 12; font.bold: true }
                Text { objectName: "qtDecisionEngineSummary"; text: page.selected.id ? page.value(page.selected.decision) : "No moment selected"; color: page.verdictColor(page.selected.decision); font.pixelSize: 27; font.bold: true }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#e5f1ec"; font.pixelSize: 14; text: page.selected.id ? "Signal " + page.signed(page.selected.score) + "  /  Threshold " + page.value(page.selected.threshold) : "Choose a decision from the timeline." }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#9eb5ae"; font.pixelSize: 12; text: page.selected.id ? page.value(page.selected.symbol) + " · " + page.value(page.selected.timeframe) + " · " + page.stamp(page.selected.engine_time_ms || page.selected.time_ms) : "History and live sessions use the same captured evidence." }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; implicitHeight: modelSummary.implicitHeight + 32
            radius: 11; color: "#17282e"; border.color: "#3c5b67"
            ColumnLayout {
                id: modelSummary; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16; spacing: 8
                Text { text: "MODEL REVIEW · ADVISORY"; color: "#9eb5ae"; font.pixelSize: 12; font.bold: true }
                Text { objectName: "qtDecisionModelSummary"; Layout.fillWidth: true; wrapMode: Text.Wrap; text: page.reviewLabel(); color: page.verdictColor(page.modelOutput.advisory_direction); font.pixelSize: 24; font.bold: true }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; maximumLineCount: 3; elide: Text.ElideRight; color: "#e5f1ec"; font.pixelSize: 13; text: page.modelOutput.concise_summary || page.activeReview.error || "Request a review for this moment. The model's conclusion will appear here." }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#9eb5ae"; font.pixelSize: 12; text: page.activeReview.actual_provider ? "Reviewed by " + page.activeReview.actual_provider : "Online or offline · voice summary available" }
            }
        }
    }
    Text { text: "REVIEW THIS MOMENT"; color: "#79e2ca"; font.pixelSize: 12; font.bold: true }
    Flow {
        Layout.fillWidth: true; spacing: 8
        TradingSelect { id: reviewMode; objectName: "qtDecisionReviewMode"; width: 145; model: ["Follow Nandi", "Online", "Offline"]
            onCurrentIndexChanged: if (autoReview.checked && page.controller) page.controller.setAutomaticReviews(false, "follow") }
        TradingButton { objectName: "qtDecisionReview"; text: "Review with model"; enabled: !!page.selected.id && !!page.controller && page.controller.reviewAvailable
            background: Rectangle { implicitWidth: 175; implicitHeight: 42; radius: 8; color: parent.enabled ? (parent.down ? "#285c50" : "#347c68") : "#213c35"; border.color: "#79e2ca" }
            onClicked: page.controller.reviewMoment(page.selected, ["follow", "online", "offline"][reviewMode.currentIndex]) }
        TradingCheck { objectName: "qtDecisionReviewVoice"; text: "Voice feedback"; enabled: !!page.controller && page.controller.reviewAvailable
            checked: page.controller ? page.controller.reviewVoiceEnabled : false
            onClicked: page.controller.setReviewVoice(checked) }
        TradingCheck { id: autoReview; objectName: "qtDecisionAutoReview"; text: "Automatic review"; enabled: !!page.controller && page.controller.reviewAvailable; checked: page.controller ? page.controller.automaticReviews : false
            onClicked: {
                if (checked && reviewMode.currentIndex !== 2) onlineConfirm.open()
                else page.controller.setAutomaticReviews(checked, ["follow", "online", "offline"][reviewMode.currentIndex])
            }
        }
        TradingButton { objectName: "qtDecisionStopReviews"; text: "Stop reviews"; enabled: page.controller && page.controller.automaticReviews
            onClicked: page.controller.setAutomaticReviews(false, ["follow", "online", "offline"][reviewMode.currentIndex]) }
    }
    Text { Layout.fillWidth: true; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap
        text: (page.controller && page.controller.automaticReviews ? "Automatic model reviews are enabled for new eligible moments. " : "Model review is manual: select a moment and click Review with model, or enable Automatic review. ") +
              "Voice feedback speaks a short model assessment; the full response stays in MODEL OPINION." }
    Dialog { id: onlineConfirm; parent: page; title: "Automatic model review"; modal: true; anchors.centerIn: parent
        width: Math.min(430, page.width - 24); height: 190; standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: page.controller.setAutomaticReviews(true, ["follow", "online", "offline"][reviewMode.currentIndex])
        onRejected: {
            autoReview.checked = false
            page.controller.setAutomaticReviews(false, ["follow", "online", "offline"][reviewMode.currentIndex])
        }
        contentItem: Text { wrapMode: Text.Wrap; color: "#e5f1ec";
            text: "Automatic reviews may send captured decision evidence to the selected online provider. Follow Nandi uses Nandi's current mode. Each captured moment is sent once; disable this at any time." }
    }
    Text { Layout.fillWidth: true; color: "#89a39d"; font.pixelSize: 12; wrapMode: Text.Wrap
        text: page.selected.id ? "Snapshot preview: " + page.value(page.selected.symbol) + " " + page.value(page.selected.decision) +
              "  " + page.signed(page.selected.score) + "/" + page.value(page.selected.threshold) +
              "  " + page.stamp(page.selected.published_ms || page.selected.time_ms) +
              "; " + (page.selected.events || []).length + " captured events, " + (page.selected.reasons || []).length + " reasons. " +
              "Online sends captured evidence to the selected provider; offline stays on this machine." : "Select a captured moment to review." }
    ColumnLayout {
        Layout.fillWidth: true; visible: page.browsingHistory; spacing: 10
    Text { text: "BROWSE DECISIONS"; color: "#79e2ca"; font.pixelSize: 12; font.bold: true }
    Flow {
        Layout.fillWidth: true; spacing: 8
        TradingSelect { id: source; objectName: "qtDecisionSource"; model: ["Live session", "Recorded decisions"]; width: 180
            onCurrentIndexChanged: { page.followingLatest = true; page.selectedId = "" }
        }
        TradingSelect { id: hours; model: ["1", "6", "24"]; width: 66 }
        Text { text: "hours"; color: "#89a39d"; height: 32; verticalAlignment: Text.AlignVCenter }
        TradingField { id: historyDate; objectName: "qtDecisionHistoryDate"; width: 195; placeholderText: "Date YYYY-MM-DD (optional)" }
        TradingCheck { id: onlySession; text: "This session only"; enabled: !!page.runtime.runtime_session; checked: false }
        TradingButton { objectName: "qtDecisionLoadHistory"; text: "Load history"; enabled: page.controller && page.controller.integrationConnected && !page.controller.busy; onClicked: page.loadHistory() }
    }
    Text {
        Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#89a39d"; font.pixelSize: 12
        text: source.currentIndex === 0 ? "Current status: " + page.value((runtime.latest_decision || {}).decision) +
             " / " + page.signed((runtime.latest_decision || {}).score) + " (" + page.value((runtime.latest_decision || {}).threshold_status) +
             "). Captured history: " + page.rows.length + " moments."
                                        : page.history.message || "Load recorded runtime evaluations."
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        TradingButton { objectName: "qtDecisionPrevious"; text: "Previous"; enabled: page.selectedIndex >= 0 && page.selectedIndex < page.rows.length - 1; onClicked: page.selectIndex(page.selectedIndex + 1) }
        Text {
            Layout.fillWidth: true; visible: page.width >= 760
            horizontalAlignment: Text.AlignHCenter; color: "#e5f1ec"; elide: Text.ElideRight
            text: page.selectedIndex < 0 ? (page.rows.length ? "Selected moment no longer available" : "No decisions") :
                "Decision " + (page.rows.length - page.selectedIndex) + " of " + page.rows.length + "  [" + page.stamp(page.selected.engine_time_ms || page.selected.time_ms) + "]  " +
                (page.selectedIndex === 0 ? "LATEST" : "HISTORICAL")
        }
        TradingButton { objectName: "qtDecisionLatest"; text: "Latest"; enabled: page.rows.length > 0 && !page.followingLatest; onClicked: page.selectIndex(0) }
        TradingButton { objectName: "qtDecisionNext"; text: "Next"; enabled: page.selectedIndex > 0; onClicked: page.selectIndex(page.selectedIndex - 1) }
    }
    Text {
        Layout.fillWidth: true; visible: page.width < 760
        color: "#e5f1ec"; font.pixelSize: 12; wrapMode: Text.Wrap
        text: page.selectedIndex < 0 ? "No decisions" : "Decision " +
            (page.rows.length - page.selectedIndex) + " of " + page.rows.length +
            "  [" + page.stamp(page.selected.engine_time_ms || page.selected.time_ms) + "]  " +
            (page.selectedIndex === 0 ? "LATEST" : "HISTORICAL")
    }
        ListView {
            id: moments; objectName: "qtDecisionMoments"
            Layout.fillWidth: true; Layout.preferredHeight: 104; Layout.maximumHeight: 104
            orientation: ListView.Horizontal
            clip: true; spacing: 4; model: page.rows
            delegate: Rectangle {
                required property var modelData
                required property int index
                objectName: "qtDecisionMoment" + index
                width: 238; height: 86; radius: 9; border.color: page.selected.id === modelData.id ? "#79e2ca" : "#38584f"
                color: page.selected.id === modelData.id ? "#285c50" : "#172927"
                Text {
                    anchors.fill: parent; anchors.margins: 7; color: "#e5f1ec"; wrapMode: Text.Wrap; font.pixelSize: 12
                    text: page.stamp(modelData.engine_time_ms || modelData.time_ms) + "  " + modelData.decision +
                          "\n" + page.signed(modelData.score) + " / " + page.value(modelData.threshold) + "  " + page.value(modelData.timeframe)
                }
                MouseArea { anchors.fill: parent; onClicked: page.selectIndex(parent.index) }
            }
            ScrollBar.horizontal: NandiScrollBar { policy: ScrollBar.AlwaysOn }
            Text { anchors.fill: parent; visible: !page.rows.length; text: "No decisions in this view."; color: "#89a39d" }
        }
    }
    Text { text: "EXPLORE THE DETAILS"; color: "#79e2ca"; font.pixelSize: 12; font.bold: true }
    GridLayout {
        Layout.fillWidth: true; Layout.preferredHeight: page.width < 900 ? 860 : 480
        Layout.minimumHeight: page.width < 900 ? 860 : 480; columns: page.width < 900 ? 1 : 2
        columnSpacing: 12; rowSpacing: 8
        ScrollView {
            id: evidenceScroll
            padding: 16
            background: Rectangle { color: "#142624"; radius: 10; border.color: "#38584f" }
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: page.width < 760 ? 150 : 180
            contentWidth: availableWidth; contentHeight: evidenceText.implicitHeight + 12
            ScrollBar.vertical: NandiScrollBar { policy: ScrollBar.AlwaysOn }
            clip: true
            TextEdit {
                id: evidenceText
                objectName: "qtDecisionEvidence"; width: evidenceScroll.availableWidth
                wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; readOnly: true
                color: "#bdd3ca"; font.pixelSize: 13; selectByMouse: true
                text: page.selectedIndex < 0 ? "Select an available decision to inspect its evidence." :
                    "ENGINE EVIDENCE\n\n" + page.value(page.selected.phase) + "\nDecision time: " + page.stamp(page.selected.engine_time_ms) +
                    "\nRecorded: " + page.stamp(page.selected.time_ms) + "\nPublished: " + page.stamp(page.selected.published_ms) +
                    "\nSymbol / timeframe: " + page.value(page.selected.symbol) + " / " + page.value(page.selected.timeframe) +
                    "\n\nDECISION: " + page.value(page.selected.decision) +
                    "\nAuthoritative signal sum: " + page.signed(page.selected.score) +
                    "\nSignal threshold: " + page.value(page.selected.threshold) +
                    "\nThreshold status: " + page.value(page.selected.threshold_status) +
                    "\nEvent layer: " + page.value(page.selected.event_layer) +
                    "\nIndicator bias: " + page.value(page.selected.indicator_bias) +
                    "\nMicrostructure bias: " + page.value(page.selected.microstructure_bias) +
                    "\nCurrent price: " + page.price(page.selected.price) +
                    "\n\nREASONS / EVIDENCE\n" + ((page.selected.reasons || []).join("\n") || "Not recorded") +
                    "\n\nTIMEFRAME CONTRIBUTIONS\n" + ((page.selected.timeline_rows || []).join("\n") || "Not recorded") +
                    "\n\nEVENTS AT THIS MOMENT\n" + (page.selected.events ? page.eventText(page.selected.events) :
                    "Type: " + page.value(page.selected.event_type) +
                    "\nScore: " + page.signed(page.selected.event_score) +
                    "\nConfidence: " + page.percent(page.selected.event_confidence) +
                    "\nDirection: " + page.value(page.selected.direction) +
                    "\nPrice: " + page.price(page.selected.event_price) +
                    "\nSource: " + page.value(page.selected.event_source) +
                    "\nOccurred: " + page.stamp(page.selected.event_occurrence_ms) +
                    "\nReceived: " + page.stamp(page.selected.event_received_ms) +
                    "\nDetail: " + page.value(page.selected.detail) +
                    "\nReasons: " + ((page.selected.event_reasons || []).join("; ") || "Not recorded")) +
                    "\n\nENTRY / EXECUTION\n" + page.value(page.selected.entry_outcome) +
                    "\n\nSession: " + page.value(page.selected.session)
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: page.width < 760 ? 200 : 180; spacing: 6
            Flow { Layout.fillWidth: true; spacing: 5
                Text { text: "MODEL OPINION"; color: "#79e2ca"; font.pixelSize: 15; font.bold: true; height: 32; verticalAlignment: Text.AlignVCenter }
                TradingButton { objectName: "qtDecisionHearVerdict"; text: "Hear verdict"
                    enabled: !!page.controller && page.controller.reviewSpeechAvailable && !page.controller.reviewReading && page.activeReview.status === "completed" &&
                             ["LONG", "SHORT", "WAIT"].indexOf(page.modelOutput.advisory_direction) >= 0
                    onClicked: page.controller.readReview(String(page.selected.id), page.selectedReviewId, "verdict") }
                TradingButton { objectName: "qtDecisionHearExplanation"; text: "Hear explanation"
                    enabled: !!page.controller && page.controller.reviewSpeechAvailable && !page.controller.reviewReading && page.activeReview.status === "completed" &&
                             ["LONG", "SHORT", "WAIT"].indexOf(page.modelOutput.advisory_direction) >= 0 &&
                             typeof page.modelOutput.concise_summary === "string" && !!page.modelOutput.concise_summary.trim()
                    onClicked: page.controller.readReview(String(page.selected.id), page.selectedReviewId, "explanation") }
            }
            Text { Layout.fillWidth: true; color: "#9eb5ae"; font.pixelSize: 12; wrapMode: Text.Wrap
                text: !page.controller || !page.controller.reviewSpeechAvailable ? "Speech is unavailable in Nandi." :
                      page.controller.reviewReadingMessage || (page.activeReview.status !== "completed" ? "Select a completed saved review to hear it." :
                      !page.modelOutput.concise_summary ? "This saved review has no speakable explanation." :
                      "Manual reading works with Voice feedback off. Reading cannot be stopped once started.") }
            Text { text: "Saved reviews for this decision"; color: "#9eb5ae"; font.pixelSize: 12 }
            Flow { Layout.fillWidth: true; spacing: 5
                TradingSelect { id: reviewPick; objectName: "qtDecisionReviewHistory"; width: Math.min(190, page.width - 25)
                    model: page.reviews.map(function(r, i) { return "#" + (i + 1) + "  " + r.status })
                    enabled: page.reviews.length > 0
                    displayText: page.reviews.length ? currentText : "No saved reviews"
                    currentIndex: page.reviews.findIndex(function(r) { return r.review_id === page.selectedReviewId })
                    onActivated: function(index) { if (index >= 0 && index < page.reviews.length) page.selectedReviewId = page.reviews[index].review_id } }
                TradingButton { objectName: "qtDecisionFirstReview"; text: "Review with model"; visible: !page.reviews.length
                    enabled: !!page.selected.id && !!page.controller && page.controller.reviewAvailable
                    onClicked: page.controller.reviewMoment(page.selected,["follow","online","offline"][reviewMode.currentIndex]) }
                TradingButton { objectName: "qtDecisionCancelReview"; text: "Cancel"; visible: !!page.activeReview.review_id; enabled: page.activeReview.status === "pending" || page.activeReview.status === "running"
                    onClicked: page.controller.cancelReview(page.activeReview.review_id) }
                TradingButton { objectName: "qtDecisionRetryReview"; text: "Retry snapshot"; visible: !!page.activeReview.review_id; enabled: !!page.activeReview.review_id && page.activeReview.status !== "pending" && page.activeReview.status !== "running"
                    onClicked: page.controller.retryReview(String(page.selected.id),page.activeReview.review_id,["follow", "online", "offline"][reviewMode.currentIndex]) }
            }
            ScrollView { id: reviewScroll; objectName: "qtDecisionReviewScroll"; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                padding: 16
                background: Rectangle { color: "#142624"; radius: 10; border.color: "#38584f" }
                contentWidth: availableWidth; contentHeight: reviewText.implicitHeight + 12
                ScrollBar.vertical: NandiScrollBar { policy: ScrollBar.AlwaysOn }
                TextEdit { id: reviewText; objectName: "qtDecisionReviewResult"; width: reviewScroll.availableWidth; readOnly: true; selectByMouse: true
                    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; color: "#bdd3ca"; font.pixelSize: 13
                    text: page.reviewDetails()
                }
            }
        }
    }
}
}
