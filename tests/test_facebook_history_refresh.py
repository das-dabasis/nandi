from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.community_ai.read_history import fetch_snapshot


class HistoryRefreshTests(unittest.TestCase):
    def test_refresh_includes_later_manual_page_reply_without_sending(self):
        client=Mock()
        client.get_messages.return_value=[
            {'id':'a','created_time':'2026-10-24T10:32:00+0000','from':{'id':'20','name':'Example customer'},'message':'How do I pay?'},
            {'id':'b','created_time':'2026-10-24T11:00:00+0000','from':{'id':'10','name':'Page'},'message':'My manually sent answer'},
        ]
        result=fetch_snapshot(client,'t_123','10')
        self.assertTrue(result['live']);self.assertEqual(result['displayed_count'],2)
        self.assertEqual(result['messages'][-1]['text'],'My manually sent answer')
        self.assertEqual(result['messages'][-1]['role'],'page')
        client.send_text_message.assert_not_called()

    def test_invalid_identity_is_rejected_before_graph_read(self):
        client=Mock()
        for identity in ('../secrets','me/messages','', 'https://example.invalid'):
            with self.assertRaises(ValueError):fetch_snapshot(client,identity,'10')
        client.get_messages.assert_not_called()

    def test_viewer_refresh_updates_known_thread_and_keeps_snapshot_on_failure(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests,QQmlApplicationEngine,QUrl,QTest,_visual_item_named
        from PySide6.QtCore import QObject
        case=QtInterfaceTests();case.setUpClass();case.setUp();window=None
        old={'ready':True,'conversation_id':'t_123','recipient':'Example person','page':'Page','messages':[
            {'role':'customer','sender':'Example person','time':'Today','text':'How do I pay?','attachment':False}],
            'displayed_count':1,'available_count':1,'limited':False}
        fresh={**old,'live':True,'messages':old['messages']+[
            {'role':'page','sender':'Page','time':'Today','text':'My later manual reply','attachment':False}],
            'displayed_count':2,'available_count':2}
        loader=Mock(return_value=fresh)
        from genie_assistant.integrations.community_ai.approval import ReplyApprovals
        case.bridge._community_ai=SimpleNamespace(fetch_conversation_history=loader,bridge=SimpleNamespace(approvals=ReplyApprovals()))
        case.bridge._follow_up_histories={'t_123':old}
        self.assertFalse(case.bridge.refreshFacebookConversation('t_999'))
        try:
            engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('bridge',case.bridge)
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nApplicationWindow { visible:true;width:1000;height:700;FacebookConversation { id:viewer;parent:Overlay.overlay;Component.onCompleted: { history=bridge.facebookFollowUpConversation("t_123");open() } } }',QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'qt/qml/RefreshTest.qml')))
            self.assertEqual(len(engine.rootObjects()),1);window=engine.rootObjects()[0]
            popup=window.findChild(QObject,'facebookFullConversationPopup')
            for _ in range(20):
                QTest.qWait(30)
                if popup.property('history').get('displayed_count')==2:break
            self.assertEqual(popup.property('history')['displayed_count'],2)
            self.assertEqual(popup.property('history')['messages'][-1]['text'],'My later manual reply')
            self.assertEqual(case.bridge.facebookReplyApprovals,[])
            loader.side_effect=ValueError('Private error must not leak')
            _visual_item_named(window,'facebookRefreshConversation').clicked.emit()
            for _ in range(20):
                QTest.qWait(30)
                if not popup.property('refreshing'):break
            self.assertEqual(popup.property('history')['displayed_count'],2)
            self.assertIn('previous snapshot',popup.property('refreshStatus'))
            self.assertNotIn('Private error',popup.property('refreshStatus'))
        finally:
            if window:window.close()
            case.tearDown()
