from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from genie_assistant.integrations.atlas_market.follow_up import build_dashboard, read_contacts, whatsapp_contacts


def fixture(name='Example person', stage='capability_presentation', answered=False, blocked=False):
    now=datetime.now(timezone.utc)
    def message(role,body,minutes):
        return {'id':str(minutes),'created_time':(now-timedelta(minutes=minutes)).isoformat(),
            'sender_id':'page' if role=='page' else 'customer','sender_name':role,'role':role,'message':body}
    history=[message('page','How can we help?',30),message('customer','How does the app work?',20)]
    if answered:history.append(message('page','Here is the explanation.',10))
    return {'conversation':{'conversation_id':name,'user_name':name,'page_name':'Example Page'},
        'understanding':{},'journey':{'current_stage':stage},'trust':{'allowed_to_continue':not blocked},
        'reply':{'last_reply':['Unsent draft']},'context':{'metadata':{'messenger_history':history,
            'last_next_best_action':{'action':'EXPLAIN'},'conversation_progress':{'open_questions':[]}}}}


class FollowUpDeskTests(unittest.TestCase):
    def test_relationships_open_from_atlas_business_report_not_facebook_inbox(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from PySide6.QtCore import QObject
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        case.bridge._follow_up_report={'ready':True,'rows':[],'counts':{},'stages':[]}
        case.bridge._follow_up_busy=True  # Fixture: never start data refresh from this UI test.
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/AtlasBusinessReport.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0]
            window.show();QTest.qWait(70)
            _visual_item_named(window,'atlasRelationshipsOpen').clicked.emit();QTest.qWait(50)
            self.assertTrue(window.findChild(QObject,'atlasRelationshipDesk').property('visible'))
            self.assertTrue(window.findChild(QObject,'atlasRelationshipDesk').property('overviewMode'))
            source=(Path(__file__).resolve().parents[1]/'qt/qml/CommunityAiView.qml').read_text()
            self.assertNotIn('facebookFollowUpsButton',source)
            self.assertNotIn('FollowUpDesk',source)
        finally:
            if window:window.close()
            case.tearDown()

    def test_saved_draft_is_not_a_page_reply_and_files_are_not_changed(self):
        with tempfile.TemporaryDirectory() as directory:
            project=Path(directory);root=project/'reply_intelligence/journeys';root.mkdir(parents=True)
            path=root/'example_journey.json';path.write_text(json.dumps(fixture()),encoding='utf-8')
            before=path.read_bytes()
            contacts,histories,skipped=read_contacts(project)
            self.assertTrue(contacts[0]['unanswered']);self.assertEqual(contacts[0]['ruleDraft'],'Unsent draft')
            self.assertEqual(histories['Example person']['displayed_count'],2)
            self.assertEqual(skipped,0);self.assertEqual(path.read_bytes(),before)

    def test_atlas_analysis_merges_channel_views_without_merging_identities(self):
        with tempfile.TemporaryDirectory() as directory:
            project=Path(directory);root=project/'reply_intelligence/journeys';root.mkdir(parents=True)
            for name,changes in [('unanswered',{}),('answered',{'answered':True}),('blocked',{'blocked':True})]:
                (root/(name+'_journey.json')).write_text(json.dumps(fixture(name,**changes)),encoding='utf-8')
            (root/'bad_journey.json').write_text('{broken',encoding='utf-8')
            atlas=Path(__file__).resolve().parents[3]/'AtlasCRM'
            report,histories=build_dashboard(project,atlas,whatsapp={'items':[
                {'customerId':'unanswered','displayName':'Example WhatsApp','messageAt':datetime.now(timezone.utc).isoformat(),'maskedPhone':'••••1234'}]})
            self.assertEqual(report['total'],4);self.assertEqual(report['skipped'],1)
            self.assertEqual(report['channels'],{'Messenger':3,'WhatsApp':1})
            self.assertEqual(report['counts'],{'reply':1,'return':0,'review':1,'waiting':1,'suppressed':1})
            self.assertIn('wa:unanswered',[r['id'] for r in report['rows']])
            self.assertNotIn('wa:unanswered',histories)
            self.assertEqual(len(report['coverage']),4)

    def test_whatsapp_event_acknowledgement_never_implies_an_answer_or_sale(self):
        contacts=whatsapp_contacts({'items':[{'customerId':'one','acknowledged':True,'messageAt':'2026-10-24T10:00:00Z'},
            {'customerId':'one','messageAt':'2026-10-23T10:00:00Z'}]})
        self.assertEqual(len(contacts),1);self.assertIsNone(contacts[0]['unanswered'])
        self.assertEqual(contacts[0]['stage'],'unknown')

    def test_overview_queue_and_person_drilldown_are_read_only(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from PySide6.QtCore import QObject
        from PySide6.QtGui import QFontDatabase,QFont,QGuiApplication
        from PySide6.QtWidgets import QApplication
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        for name in ('segoeui.ttf','segoeuib.ttf'):QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+name)
        QApplication.instance().setFont(QFont('Segoe UI',10))
        row={'id':'example','recipient':'Example person','channel':'Messenger','page':'Example Page','stage':'capability_presentation',
            'incoming':'How does the app work?','queue':'reply','reason':'An unanswered product question.',
            'journey_action':'EXPLAIN','hoursLeft':15,'lastPageReply':'How can we help?','interests':[],
            'openQuestions':[],'ruleDraft':'Unsent rule draft'}
        report={'ready':True,'rows':[row],'counts':{'reply':1},'stages':[{'stage':'capability_presentation','count':1}],
            'total':1,'recentContacts':1,'coverage':[{'name':'Messenger','count':1,'status':'Saved snapshot'}]}
        case.bridge._follow_up_report=report
        case.bridge._follow_up_histories={'example':{'ready':True,'messages':[],'recipient':'Example person','page':'Example Page'}}
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible:true;width:1100;height:850;FollowUpDesk { id:desk;Component.onCompleted: { report=bridge.facebookFollowUpDashboard();open() } } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/DeskTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0];QTest.qWait(120)
            desk=window.findChild(QObject,'atlasRelationshipDesk');self.assertTrue(desk.property('overviewMode'))
            import os
            if os.environ.get('GENIE_FOLLOWUP_SCREENSHOT'):window.grabWindow().save(os.environ['GENIE_FOLLOWUP_SCREENSHOT'])
            _visual_item_named(window,'followUpWorkspaceTab').clicked.emit();QTest.qWait(80)
            self.assertFalse(desk.property('overviewMode'))
            self.assertEqual(_visual_item_named(window,'followUpContacts').property('count'),1)
            search=_visual_item_named(window,'followUpSearch');search.setProperty('text','does not exist');QTest.qWait(20)
            self.assertEqual(_visual_item_named(window,'followUpContacts').property('count'),0)
            search.setProperty('text','');QTest.qWait(20)
            _visual_item_named(window,'followUpOpenPerson').clicked.emit();QTest.qWait(80)
            self.assertTrue(window.findChild(QObject,'followUpPerson').property('visible'))
            if os.environ.get('GENIE_FOLLOWUP_SCREENSHOT'):
                window.grabWindow().save(os.environ['GENIE_FOLLOWUP_SCREENSHOT'].replace('.png','-person.png'))
                window.setWidth(440);window.setHeight(700);QTest.qWait(80)
                window.grabWindow().save(os.environ['GENIE_FOLLOWUP_SCREENSHOT'].replace('.png','-person-compact.png'))
                window.setWidth(1100);window.setHeight(850);QTest.qWait(30)
            editor=_visual_item_named(window,'followUpWorkingDraft');editor.setProperty('text','Example follow-up draft')
            _visual_item_named(window,'followUpCopyDraft').clicked.emit()
            self.assertEqual(QGuiApplication.clipboard().text(),'Example follow-up draft')
            self.assertEqual(case.bridge.facebookReplyApprovals,[])
            window.findChild(QObject,'followUpPerson').close()
            _visual_item_named(window,'followUpOpenPerson').clicked.emit();QTest.qWait(30)
            self.assertEqual(editor.property('text'),'Example follow-up draft')
            self.assertFalse(case.bridge.openFacebookContactInbox('missing'))
            _visual_item_named(window,'followUpOpenFacebookInbox').clicked.emit();QTest.qWait(30)
            self.assertEqual(case.bridge.facebookInboxSelection['contactId'],'example')
            self.assertFalse(window.findChild(QObject,'atlasRelationshipDesk').property('visible'))
            desk.open()
            _visual_item_named(window,'followUpOverviewTab').clicked.emit();window.setWidth(420);window.setHeight(680);QTest.qWait(80)
            if os.environ.get('GENIE_FOLLOWUP_SCREENSHOT'):window.grabWindow().save(os.environ['GENIE_FOLLOWUP_SCREENSHOT'].replace('.png','-compact.png'))
            overview=_visual_item_named(window,'followUpOverview');self.assertGreater(overview.width(),300)
        finally:
            if window:window.close()
            case.tearDown()

    def test_inbox_opens_selected_person_without_borrowing_another_approval(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from genie_assistant.integrations.community_ai.approval import ReplyApprovals
        from genie_assistant.tests.test_facebook_approval import preview
        from PySide6.QtCore import QObject
        import threading
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        queue=ReplyApprovals(timeout=60);ready=threading.Event();queue.on_change=ready.set;results=[]
        thread=threading.Thread(target=lambda:results.append(queue.request_result(preview())))
        thread.start();self.assertTrue(ready.wait(2))
        case.bridge._community_ai=SimpleNamespace(bridge=SimpleNamespace(approvals=queue),snapshot=lambda:dict(status='Stopped',running=False,enabled=False,sent=0,failed=0,activity=[]))
        row={'id':'other-person','channel':'Messenger','recipient':'Other person','page':'Example Page','stage':'learning','incoming':'Tell me about the course','journey_action':'EXPLAIN'}
        case.bridge._follow_up_report={'rows':[row]}
        case.bridge._follow_up_histories={'other-person':{'ready':True,'recipient':'Other person','messages':[]}}
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible:true;width:1000;height:700;CommunityAiView { anchors.fill:parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/InboxHandoffTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0];QTest.qWait(70)
            editor=_visual_item_named(window,'facebookInboxDraft');editor.setProperty('text','My preserved edit')
            self.assertTrue(case.bridge.openFacebookContactInbox('other-person'));QTest.qWait(70)
            inbox=_visual_item_named(window,'communityAiPanel')
            self.assertEqual(inbox.property('draft')['recipient'],'Other person')
            self.assertFalse(_visual_item_named(window,'facebookInboxApprove').property('enabled'))
            self.assertFalse(_visual_item_named(window,'facebookGenerateOnline').property('enabled'))
            history=window.findChild(QObject,'facebookFullConversationPopup')
            self.assertTrue(history.property('visible'));self.assertEqual(history.property('history')['recipient'],'Other person')
            history.close();QTest.qWait(30)
            self.assertTrue(inbox.property('savedOnly'))
            self.assertFalse(_visual_item_named(window,'facebookPinnedReplyActions').property('visible'))
            case.bridge.clearFacebookInboxSelection();QTest.qWait(50)
            self.assertEqual(editor.property('text'),'My preserved edit')
            self.assertFalse(inbox.property('savedOnly'))
            self.assertTrue(_visual_item_named(window,'facebookPinnedReplyActions').property('visible'))
            self.assertEqual(results,[])
        finally:
            queue.close();thread.join(2)
            if window:window.close()
            case.tearDown()
