from pathlib import Path
from types import ModuleType, SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

from genie_assistant.integrations.community_ai.approval import ReplyApprovals
from genie_assistant.integrations.community_ai.worker import BridgeReplyGenerator
from genie_assistant.tests.test_facebook_approval import preview


class ManualStageApprovalTests(unittest.TestCase):
    def test_stage_change_consumes_old_draft_without_send_approval(self):
        queue=ReplyApprovals(timeout=30); ready=threading.Event(); queue.on_change=ready.set; results=[]
        thread=threading.Thread(target=lambda:results.append(queue.request_result({**preview(),'stage':'greeting'})))
        thread.start();self.assertTrue(ready.wait(2))
        try:
            key=queue.pending()[0]['id']
            self.assertFalse(queue.assign_stage(key,'invalid'))
            self.assertFalse(queue.assign_stage(key,'greeting'))
            self.assertFalse(queue.assign_stage('wrong-key','learning'))
            self.assertTrue(queue.assign_stage(key,'learning'))
            self.assertFalse(queue.decide(key,True))
            thread.join(2)
            self.assertEqual(results,[{'approved':False,'stage_change':'learning'}])
            self.assertEqual(queue.pending(),[])
            self.assertFalse(queue.assign_stage(key,'mentoring'))
        finally:queue.close();thread.join(2)

    def test_worker_assigns_in_existing_environment_and_generates_again(self):
        module=ModuleType('reply_intelligence.services.manual_stage');module.assign_stage=Mock()
        generator=BridgeReplyGenerator(Mock(),'http://127.0.0.1/reply','private')
        generator._generate_once=Mock(side_effect=[{'stage_change':'learning'},'Fresh review draft'])
        conversation=SimpleNamespace(conversation_id='example',latest_customer_message_id='message')
        with patch.dict('sys.modules',{'reply_intelligence.services.manual_stage':module}), patch('genie_assistant.integrations.community_ai.worker.publish'):
            self.assertEqual(generator.generate(conversation),'Fresh review draft')
        module.assign_stage.assert_called_once_with('example','message','learning')
        self.assertEqual(generator._generate_once.call_count,2)
        self.assertIsNone(generator.approved)

    def test_diagram_selector_requests_correction_without_approving(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from PySide6.QtCore import QObject
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        queue=ReplyApprovals(timeout=30);ready=threading.Event();queue.on_change=ready.set;results=[]
        thread=threading.Thread(target=lambda:results.append(queue.request_result({**preview(),'stage':'greeting'})))
        thread.start();self.assertTrue(ready.wait(2))
        case.bridge._community_ai=SimpleNamespace(bridge=SimpleNamespace(approvals=queue),snapshot=lambda:dict(status='Stopped',running=False,enabled=False,sent=0,failed=0,activity=[]))
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible: true; width: 1000; height: 700; CommunityAiView { anchors.fill: parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/ManualStageTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0];QTest.qWait(60)
            _visual_item_named(window,'facebookJourneyButton').clicked.emit();QTest.qWait(30)
            button=_visual_item_named(window,'facebookJourneyAssignStage')
            self.assertFalse(button.property('enabled'))
            _visual_item_named(window,'facebookJourneyStageSelector').setProperty('currentIndex',5)
            self.assertTrue(button.property('enabled'))
            button.clicked.emit();thread.join(2)
            self.assertEqual(results,[{'approved':False,'stage_change':'capability_presentation'}])
            self.assertFalse(window.findChild(QObject,'facebookJourneyPopup').property('visible'))
        finally:
            queue.close();thread.join(2)
            if window:window.close()
            case.tearDown()
