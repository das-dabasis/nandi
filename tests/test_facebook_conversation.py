from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest

from genie_assistant.integrations.community_ai.conversation_history import history_snapshot
from genie_assistant.integrations.community_ai.approval import ReplyApprovals
from genie_assistant.tests.test_facebook_approval import preview


def messages(count=20):
    at=datetime(2026,10,24,9,tzinfo=timezone.utc)
    return [{'id':str(i),'from':{'id':'10' if i%2 else '20','name':'Fictional Page' if i%2 else 'Example customer'},
             'created_time':(at+timedelta(minutes=i)).isoformat(),'message':'Message '+str(i)} for i in range(count-1,-1,-1)]


class ConversationHistoryTests(unittest.TestCase):
    def test_complete_loaded_history_is_chronological_not_only_model_context(self):
        result=history_snapshot(messages(),page_id='10',recipient_id='20')
        self.assertEqual(result['displayed_count'],20)
        self.assertEqual(result['messages'][0]['text'],'Message 0')
        self.assertEqual(result['messages'][-1]['text'],'Message 19')
        self.assertEqual(result['messages'][0]['role'],'customer')
        self.assertEqual(result['messages'][1]['role'],'page')
        self.assertFalse(result['limited'])

    def test_attachment_and_unknown_sender_do_not_fetch_or_render_remote_media(self):
        data=[{'from':{'id':'other'},'message':'<script>untrusted</script>','attachments':{'data':[{'url':'https://private.invalid'}]}}]
        result=history_snapshot(data,page_id='10',recipient_id='20')
        item=result['messages'][0]
        self.assertEqual(item['role'],'unknown');self.assertTrue(item['attachment'])
        self.assertEqual(item['time'],'Time unavailable');self.assertNotIn('https://',str(result))
        self.assertEqual(item['text'],'<script>untrusted</script>')

    def test_limit_is_explicit_and_latest_messages_are_kept(self):
        data=messages(6000);result=history_snapshot(data,page_id='10',recipient_id='20')
        self.assertTrue(result['limited']);self.assertEqual(result['available_count'],6000)
        self.assertEqual(result['displayed_count'],5000)
        self.assertEqual(result['messages'][-1]['text'],'Message 5999')

    def test_viewer_access_is_scoped_and_does_not_approve_or_change_editor(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        from PySide6.QtGui import QFontDatabase, QFont
        for font in ('segoeui.ttf', 'segoeuib.ttf'):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/' + font)
        from PySide6.QtWidgets import QApplication
        QApplication.instance().setFont(QFont('Segoe UI', 10))
        queue=ReplyApprovals(timeout=120);ready=threading.Event();queue.on_change=ready.set;result=[]
        history=history_snapshot(messages(),page_id='10',recipient_id='20')
        thread=threading.Thread(target=lambda:result.append(queue.request_result({**preview(),'stage':'greeting','conversation_history':history,'generation_payload':{'context':'Recent messages only'}})))
        thread.start();self.assertTrue(ready.wait(2))
        case.bridge._community_ai=SimpleNamespace(bridge=SimpleNamespace(approvals=queue),snapshot=lambda:dict(status='Stopped',running=False,enabled=False,sent=0,failed=0,activity=[]))
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible: true; width: 1000; height: 650; CommunityAiView { anchors.fill: parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/ConversationTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0];QTest.qWait(100)
            editor=_visual_item_named(window,'facebookInboxDraft');editor.setProperty('text','My unsent edit')
            _visual_item_named(window,'facebookJourneyButton').clicked.emit();QTest.qWait(80)
            from PySide6.QtCore import QObject
            journey=window.findChild(QObject,'facebookJourneyPopup')
            self.assertTrue(journey.property('visible'))
            self.assertEqual(journey.property('currentStage'),'greeting')
            self.assertTrue(journey.property('mapped'))
            self.assertTrue(_visual_item_named(window,'journeyNode_90').property('active'))
            self.assertFalse(_visual_item_named(window,'journeyNode_99').property('active'))
            _visual_item_named(window,'facebookCopyJourney').clicked.emit()
            from PySide6.QtGui import QGuiApplication
            self.assertIn('Current stage: greeting',QGuiApplication.clipboard().text())
            self.assertIn('Greeting → Present interest',QGuiApplication.clipboard().text())
            self.assertEqual(result,[])
            self.assertEqual(journey.property('zoom'),1)
            _visual_item_named(window,'journeyOverview').clicked.emit();QTest.qWait(30)
            self.assertLess(journey.property('zoom'),1)
            _visual_item_named(window,'journeyFocus').clicked.emit();QTest.qWait(30)
            self.assertEqual(journey.property('zoom'),1)
            import os
            if os.environ.get('GENIE_JOURNEY_SCREENSHOT'):
                window.grabWindow().save(os.environ['GENIE_JOURNEY_SCREENSHOT'])
            window.setWidth(360);window.setHeight(480);QTest.qWait(80)
            self.assertTrue(journey.property('compact'))
            toolbar=_visual_item_named(window,'journeyFocus')
            self.assertGreater(toolbar.width(),30)
            if os.environ.get('GENIE_JOURNEY_SCREENSHOT'):
                window.grabWindow().save(os.environ['GENIE_JOURNEY_SCREENSHOT'].replace('.png','-compact.png'))
            window.setWidth(1000);window.setHeight(650);QTest.qWait(30)
            journey.setProperty('draft', {'stage':'reminder','recipient':'Example customer'})
            self.assertFalse(journey.property('mapped'))
            journey.setProperty('draft', None)
            self.assertEqual(journey.property('currentStage'),'')
            self.assertFalse(journey.property('mapped'))
            journey.close();QTest.qWait(30)
            self.assertEqual(editor.property('text'),'My unsent edit');self.assertEqual(result,[])
            key=queue.pending()[0]['id']
            self.assertNotIn('_conversation_history',queue.pending()[0])
            self.assertFalse(case.bridge.facebookFullConversation('other-draft')['ready'])
            _visual_item_named(window,'facebookFullConversationButton').clicked.emit();QTest.qWait(80)
            # QObject lookup works independently of the Popup's visual overlay ownership.
            from PySide6.QtCore import QObject
            popup=window.findChild(QObject,'facebookFullConversationPopup')
            self.assertIsNotNone(popup);self.assertTrue(popup.property('visible'))
            self.assertEqual(popup.property('history')['displayed_count'],20)
            view=window.findChild(QObject,'facebookConversationMessages')
            self.assertEqual(view.property('count'),20)
            _visual_item_named(window,'facebookCopyConversation').clicked.emit()
            copied=QGuiApplication.clipboard().text()
            self.assertIn('Message 0',copied);self.assertIn('Message 19',copied)
            self.assertLess(copied.index('Message 0'),copied.index('Message 19'))
            self.assertIn('Times: Bangladesh',copied)
            self.assertFalse(case.bridge.copyFacebookViewText('   '))
            self.assertFalse(case.bridge.copyFacebookViewText('x'*2_000_001))
            self.assertEqual(result,[])
            popup.close();QTest.qWait(30)
            self.assertEqual(editor.property('text'),'My unsent edit');self.assertEqual(result,[])
            ticket,model_payload=queue.begin_generation(key)
            self.assertEqual(model_payload,{'context':'Recent messages only'})
            queue.finish_generation(key,ticket,{'source':'existing_rules'},'local')
            returned=case.bridge.facebookFullConversation(key);returned['messages'][0]['text']='Changed UI copy'
            self.assertEqual(case.bridge.facebookFullConversation(key)['messages'][0]['text'],'Message 0')
            queue.decide(key,False);thread.join(2)
            self.assertFalse(case.bridge.facebookFullConversation(key)['ready'])
        finally:
            queue.close();thread.join(3)
            if window is not None:window.close()
            case.tearDown()
