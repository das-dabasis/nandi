"""Explicit edit/send and mode-specific regeneration; no live providers or sends."""
import json
from types import SimpleNamespace as S
import threading
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.community_ai.approval import ReplyApprovals
from genie_assistant.integrations.community_ai.model_bridge import ModelBridge
from genie_assistant.tests.test_facebook_journey import packet
from genie_assistant.tests.test_facebook_approval import preview
from genie_assistant.llm import LLMResponse,LLMRequest


class ReplyOptionsTests(unittest.TestCase):
    def begin(self, queue):
        ready=threading.Event();queue.on_change=ready.set;result=[]
        thread=threading.Thread(target=lambda:result.append(queue.request_result({**preview(),'generation_payload':packet()})))
        thread.start();self.assertTrue(ready.wait(2))
        self.addCleanup(lambda:thread.join(3));self.addCleanup(queue.close)
        return queue.pending()[0]['id'],result,thread

    def test_edit_approval_returns_exact_edited_reply_once(self):
        queue=ReplyApprovals();key,result,thread=self.begin(queue)
        self.assertFalse(queue.decide(key,True,reply=' '))
        self.assertFalse(queue.decide(key,True,reply='x'*2001))
        self.assertTrue(queue.decide(key,True,reply='My edited reply'))
        self.assertFalse(queue.decide(key,True,reply='Different reply'))
        thread.join(2);self.assertEqual(result,[{'approved':True,'reply':'My edited reply'}])

    def test_online_and_local_regenerate_without_approval_or_global_mode_change(self):
        for mode in ['online','local']:
            with self.subTest(mode=mode):
                models=Mock(mode='online');bridge=ModelBridge(models,Mock(active_config=None),Mock())
                key,result,thread=self.begin(bridge.approvals)
                bridge.generate_model=Mock(return_value=LLMResponse(json.dumps({'stage':'learning','reply':'What would you like to learn first?'}),'test','fake-model',.8,{}))
                bridge.regenerate(key,mode,'My proposed wording')
                item=bridge.approvals.pending()[0]
                self.assertEqual(result,[]);self.assertFalse(item['regenerating'])
                self.assertEqual(item['revision'],1);self.assertEqual(item['reply'],'What would you like to learn first?')
                self.assertNotIn('_generation_payload',item)
                self.assertEqual(bridge.generate_model.call_args.kwargs,{'model_mode':mode})
                self.assertIn('My proposed wording',bridge.generate_model.call_args.args[0].user_text)
                self.assertEqual(models.mode,'online')
                bridge.approvals.decide(key,False);thread.join(2)
                self.assertEqual(result,[{'approved':False}])

    def test_busy_requests_block_send_and_rejected_generation_cannot_overwrite(self):
        queue=ReplyApprovals();key,result,thread=self.begin(queue)
        ticket,payload=queue.begin_generation(key)
        self.assertIsNone(queue.begin_generation(key))
        self.assertFalse(queue.decide(key,True,reply='Must not send while generating'))
        queue.decide(key,False);thread.join(2)
        self.assertFalse(queue.finish_generation(key,ticket,{'source':'model','reply':'Late result'},'local'))
        self.assertEqual(result,[{'approved':False}])

    def test_failed_generation_keeps_current_draft_and_reports_failure(self):
        queue=ReplyApprovals();key,result,thread=self.begin(queue)
        ticket,payload=queue.begin_generation(key)
        queue.finish_generation(key,ticket,{'source':'existing_rules','reply':'Fallback'},'online')
        item=queue.pending()[0]
        self.assertEqual(item['reply'],'Exact draft');self.assertEqual(item['revision'],0)
        self.assertIn('unavailable',item['generation_status']);self.assertFalse(item['regenerating'])
        queue.decide(key,False);thread.join(2)

    def test_explicit_routes_never_switch_global_mode_or_use_local_online_fallback(self):
        from genie_assistant.conversation.response_router import ResponseRouter
        manager=Mock(mode='online');local=Mock();online=Mock(active_config=S(kind='openai'))
        actions=Mock();legacy=Mock();cloud=Mock();fallback=Mock()
        manager.llm_provider.return_value=local
        router=ResponseRouter(generator=Mock(),local_provider=legacy,cloud_provider=cloud,action_router=actions,
                              fallback_provider=fallback,selected_provider=online,local_model_manager=manager)
        request=LLMRequest('Draft reply','Auto','',())
        router.generate_analysis(request,model_mode='local')
        local.generate.assert_called_once_with(request);online.generate.assert_not_called()
        manager.mode='local'
        router.generate_analysis(request,model_mode='online');online.generate.assert_called_once_with(request)
        online.active_config=None;legacy.generate.return_value=None;cloud.generate.return_value=None
        self.assertIsNone(router.generate_analysis(request,model_mode='online'))
        fallback.generate.assert_not_called();self.assertEqual(manager.mode,'local');actions.run.assert_not_called()
        online.active_config=S(kind='ollama');self.assertIsNone(router.generate_analysis(request,model_mode='online'))

    def test_editable_qml_routes_copy_online_local_and_exact_send(self):
        from pathlib import Path
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from PySide6.QtGui import QGuiApplication
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        model_bridge=ModelBridge(Mock(),Mock(),Mock());key,result,thread=self.begin(model_bridge.approvals)
        case.bridge._community_ai=S(bridge=model_bridge,snapshot=lambda:dict(status='Stopped',running=False,enabled=False,sent=0,failed=0,activity=[]))
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible: true; width: 1000; height: 650; CommunityAiView { anchors.fill: parent } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/ReplyOptionsTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0];QTest.qWait(100)
            editor=_visual_item_named(window,'facebookInboxDraft');self.assertFalse(editor.property('readOnly'))
            editor.setProperty('text','Edited manually')
            _visual_item_named(window,'facebookInboxCopy').clicked.emit()
            self.assertEqual(QGuiApplication.clipboard().text(),'Edited manually');self.assertEqual(result,[])
            invoked=threading.Event();model_bridge.regenerate=Mock(side_effect=lambda *args:invoked.set())
            for button,mode in [('facebookGenerateOnline','online'),('facebookGenerateLocal','local')]:
                invoked.clear();_visual_item_named(window,button).clicked.emit();self.assertTrue(invoked.wait(2))
                model_bridge.regenerate.assert_called_with(key,mode,'Edited manually')
            self.assertEqual(result,[])
            ticket,payload=model_bridge.approvals.begin_generation(key);case.bridge.communityAiChanged.emit();QTest.qWait(50)
            self.assertEqual(editor.property('text'),'Edited manually')
            self.assertFalse(_visual_item_named(window,'facebookInboxApprove').property('enabled'))
            model_bridge.approvals.finish_generation(key,ticket,{'source':'model','reply':'Model answer'},'online')
            case.bridge.communityAiChanged.emit();QTest.qWait(50)
            self.assertEqual(editor.property('text'),'Model answer')
            editor.setProperty('text','Final reviewed text')
            _visual_item_named(window,'facebookInboxApprove').clicked.emit();thread.join(2)
            self.assertEqual(result,[{'approved':True,'reply':'Final reviewed text'}])
        finally:
            model_bridge.approvals.close();thread.join(3)
            if window is not None:window.close()
            case.tearDown()
