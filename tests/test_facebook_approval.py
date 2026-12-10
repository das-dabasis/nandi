from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.community_ai.approval import ReplyApprovals
from genie_assistant.integrations.community_ai.worker import ApprovedSender


def preview():
    return dict(page='Fictional Page',page_id='10',recipient='Fictional customer',recipient_id='20',
                conversation_id='thread',message_id='one',incoming='Hi',reply='Exact draft')


class ApprovalTests(unittest.TestCase):
    def begin(self, queue):
        ready=threading.Event();queue.on_change=ready.set
        result=[]
        thread=threading.Thread(target=lambda: result.append(queue.request(preview())))
        thread.start();self.assertTrue(ready.wait(2))
        self.addCleanup(lambda: thread.join(3));self.addCleanup(queue.close)
        return result,thread

    def test_no_send_without_explicit_decision_and_approval_is_single_use(self):
        queue=ReplyApprovals(timeout=2);result,thread=self.begin(queue)
        self.assertEqual(result,[])
        item=queue.pending()[0]
        self.assertEqual(item['reply'],'Exact draft')
        self.assertEqual(item['recipient_id'],'20')
        self.assertTrue(queue.decide(item['id'],True))
        self.assertFalse(queue.decide(item['id'],True))
        thread.join(2);self.assertEqual(result,[True]);self.assertEqual(queue.pending(),[])

    def test_reject_timeout_shutdown_and_bad_ids_never_approve(self):
        for mode in ['reject','timeout','close']:
            with self.subTest(mode=mode):
                queue=ReplyApprovals(timeout=.1);result,thread=self.begin(queue)
                self.assertFalse(queue.decide('wrong',True))
                if mode=='reject':queue.decide(queue.pending()[0]['id'],False)
                if mode=='close':queue.close()
                thread.join(2);self.assertEqual(result,[False])
                self.assertEqual(queue.pending(),[])

    def test_invalid_preview_never_enters_queue_and_restart_does_not_restore_approval(self):
        queue=ReplyApprovals()
        self.assertFalse(queue.request({**preview(),'recipient_id':''}))
        queue.close();self.assertFalse(queue.request(preview()))
        queue.reopen();self.assertEqual(queue.pending(),[])

    def sender(self, **overrides):
        message={'id':'one','created_time':datetime.now(timezone.utc).isoformat(),'from':{'id':'20'}}
        original=Mock();original._client._config.page_id='10';original._client.get_messages.return_value=[message]
        generator=SimpleNamespace(approved={**preview(),'deadline':time.monotonic()+15,**overrides})
        stop=threading.Event();return ApprovedSender(original,generator,stop),original,generator,message,stop

    def test_exact_approved_send_calls_original_once_and_never_retries(self):
        sender,original,generator,message,stop=self.sender()
        sender.send('20','Exact draft');original.send.assert_called_once_with('20','Exact draft')
        with self.assertRaises(ValueError):sender.send('20','Exact draft')
        self.assertIsNone(generator.approved)

    def test_changed_recipient_draft_page_new_message_window_or_shutdown_blocks(self):
        for mode in ['recipient','draft','page','new_message','old','expired','stop','missing']:
            with self.subTest(mode=mode):
                sender,original,generator,message,stop=self.sender()
                if mode=='page':original._client._config.page_id='other'
                if mode=='new_message':message['id']='new'
                if mode=='old':message['created_time']=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
                if mode=='expired':generator.approved['deadline']=0
                if mode=='stop':stop.set()
                if mode=='missing':generator.approved=None
                with self.assertRaises(ValueError):sender.send('99' if mode=='recipient' else '20','Different' if mode=='draft' else 'Exact draft')
                original.send.assert_not_called();self.assertIsNone(generator.approved)

    def test_uncertain_send_outcome_consumes_approval(self):
        sender,original,generator,message,stop=self.sender()
        original.send.side_effect=TimeoutError('uncertain')
        with self.assertRaises(TimeoutError):sender.send('20','Exact draft')
        with self.assertRaises(ValueError):sender.send('20','Exact draft')
        original.send.assert_called_once()

    def test_changed_journey_after_preview_cannot_send(self):
        from unittest.mock import patch
        sender,original,generator,message,stop=self.sender(stage='learning',scenario='skills',journey_action='TEACH')
        with patch('genie_assistant.integrations.community_ai.worker.read_journey_context',return_value={'stage':'payment_discussion','scenario':'skills','action':'TEACH'}):
            with self.assertRaisesRegex(ValueError,'Journey changed'):
                sender.send('20','Exact draft')
        original.send.assert_not_called()

    def test_http_approval_route_is_authenticated_and_waits_for_review(self):
        import json
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        from genie_assistant.integrations.community_ai.model_bridge import ModelBridge
        bridge=ModelBridge(Mock(),Mock(),Mock())
        endpoint=bridge.start().replace('/reply','/approval');self.addCleanup(bridge.close)
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(endpoint,data=json.dumps(preview()).encode()),timeout=2)
        self.assertEqual(denied.exception.code,403)
        ready=threading.Event();bridge.approvals.on_change=ready.set;result=[]
        def request():
            with urlopen(Request(endpoint,data=json.dumps(preview()).encode(),headers={'Authorization':'Bearer '+bridge.token}),timeout=3) as response:
                result.append(json.load(response))
        thread=threading.Thread(target=request);thread.start();self.assertTrue(ready.wait(2))
        self.assertEqual(result,[]);bridge.approvals.decide(bridge.approvals.pending()[0]['id'],False)
        thread.join(3);self.assertEqual(result,[{'approved':False}])

    def test_qml_preview_is_visible_and_buttons_route_exact_decision(self):
        from pathlib import Path
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,QObject
        case=QtInterfaceTests();case.setUpClass();case.setUp()
        queue=ReplyApprovals(timeout=120)
        case.bridge._community_ai=SimpleNamespace(bridge=SimpleNamespace(approvals=queue))
        window=None
        try:
            result,thread=self.begin(queue)
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible: true; width: 1000; height: 900; ProjectIntegrationsView { anchors.fill: parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/ApprovalTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1)
            window=engine.rootObjects()[0];QTest.qWait(80)
            # Repeater delegates have visual ownership; inspect the item tree.
            pending=[window.contentItem()];found={}
            while pending:
                item=pending.pop();found[item.objectName()]=item;pending.extend(item.childItems())
            self.assertEqual(found['facebookReplyPreview'].property('text'),'Exact draft')
            self.assertTrue(found['facebookReplyPreview'].property('readOnly'))
            key=case.bridge.facebookReplyApprovals[0]['id']
            from PySide6.QtGui import QGuiApplication
            found['facebookReplyCopy'].clicked.emit()
            self.assertEqual(QGuiApplication.clipboard().text(),'Exact draft')
            self.assertEqual(found['facebookReplyCopy'].property('text'),'Copied!')
            self.assertEqual(result,[])
            self.assertEqual(case.bridge.facebookReplyApprovals[0]['id'],key)
            self.assertFalse(case.bridge.copyFacebookReply('missing-draft'))
            self.assertEqual(QGuiApplication.clipboard().text(),'Exact draft')
            case.bridge.decideFacebookReply(key,False);thread.join(2)
            self.assertFalse(case.bridge.copyFacebookReply(key))
            self.assertEqual(result,[False]);window.close()
        finally:
            if window is not None:
                window.close()
            queue.close();case.tearDown()

    def test_inbox_is_reachable_from_full_toolbar_and_compact_tools(self):
        from pathlib import Path
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,QObject,_visual_item_named
        from PySide6.QtCore import QPointF,Qt
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/Main.qml')))
            self.assertEqual(len(engine.rootObjects()),1)
            window=engine.rootObjects()[0];window.resize(1100,800);window.show();QTest.qWait(60)
            button=window.findChild(QObject,'facebookInboxButton')
            self.assertTrue(button.property('visible'))
            button.clicked.emit();self.assertEqual(window.property('pane'),'community_ai')
            self.assertGreaterEqual(window.findChild(QObject,'genieDrawer').property('width'),window.width()-2)
            window.setProperty('compact',True);QTest.qWait(100)
            window.findChild(QObject,'allToolsButton').clicked.emit();QTest.qWait(40)
            self.assertEqual(window.property('pane'),'navigation')
            self.assertTrue(window.findChild(QObject,'toolsNavigationScroll').property('visible'))
            entry=_visual_item_named(window,'navigation_community_ai')
            self.assertIsNotNone(entry)
            point=entry.mapToScene(QPointF(entry.width()/2,entry.height()/2))
            self.assertLess(point.y(),window.height()-20)
            QTest.mouseClick(window,Qt.MouseButton.LeftButton,pos=point.toPoint())
            self.assertEqual(window.property('pane'),'community_ai')
        finally:
            if window is not None:window.close()
            case.tearDown()

    def test_inbox_reply_and_actions_stay_visible_without_scrolling(self):
        from pathlib import Path
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,QObject,_visual_item_named
        from PySide6.QtCore import QPointF
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        class Drafts:
            def pending(self):
                return [{**preview(),'id':'visual-only','reply':'Long reply text. '*140,'incoming':'Long customer message. '*200}]
            def close(self):pass
        case.bridge._community_ai=SimpleNamespace(bridge=SimpleNamespace(approvals=Drafts()),snapshot=lambda:dict(status='Stopped',running=False,enabled=False,sent=0,failed=0,activity=[]))
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible: true; width: 1000; height: 650; CommunityAiView { anchors.fill: parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/PinnedInboxTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0]
            for width,height in [(1000,650),(580,550),(343,380)]:
                window.resize(width,height);QTest.qWait(200);case.application.processEvents()
                for name in ['facebookInboxCopy','facebookInboxApprove','facebookInboxReject','facebookInboxDraft','facebookGenerateOnline','facebookGenerateLocal','facebookFullConversationButton']:
                    item=_visual_item_named(window,name);self.assertIsNotNone(item,name)
                    self.assertTrue(item.isVisible(),name)
                    at=item.mapToScene(QPointF(0,0))
                    self.assertGreaterEqual(at.y(),0,name)
                    if name!='facebookInboxDraft':
                        self.assertLessEqual(at.y()+item.height(),height,name)
                        self.assertLessEqual(at.x()+item.width(),width,f'{name}: window={window.width()} item={item.width()} parent={item.parentItem().width()}')
                scroll=_visual_item_named(window,'facebookReplyTextScroll')
                self.assertGreater(scroll.height(),60)
                self.assertGreaterEqual(scroll.width(),200)
        finally:
            if window is not None:window.close()
            case.tearDown()
