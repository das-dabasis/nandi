"""Journey-owned model drafting with fictional memory and no Facebook/network calls."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as S
import unittest
from unittest.mock import Mock, patch

from genie_assistant.integrations.community_ai.journey_context import snapshot, read_journey_context
from genie_assistant.integrations.community_ai.journey_policy import context_for_model, constrained_reply
from genie_assistant.integrations.community_ai.model_bridge import ModelBridge
from genie_assistant.llm import LLMResponse


def packet():
    return {'require_journey':True,'conversation_id':'fictional','message_id':'one','draft':'Which skill would you like to learn?',
            'message':'I want to learn','context':'Fictional customer history',
            'journey':{'version':1,'stage_owner':'community_ai','stage':'learning','conversation_id':'fictional','message_id':'one',
                       'allowed_to_continue':True,'scenario':'skills','strategy':'stage_default','action':'DISCOVER_NEED','open_questions':['Which skill?']}}


class JourneyModelTests(unittest.TestCase):
    def bridge(self, mode='local'):
        models=Mock(mode=mode);providers=Mock(active_config=object());cloud=Mock()
        bridge=ModelBridge(models,providers,cloud)
        return bridge,models.llm_provider.return_value if mode=='local' else providers

    def test_local_and_online_receive_stage_and_never_personal_memory_or_actions(self):
        for mode in ['local','online']:
            with self.subTest(mode=mode):
                bridge,provider=self.bridge(mode)
                provider.generate.return_value=LLMResponse(json.dumps({'stage':'learning','reply':'What would you like to learn first?'}),'test','fictional-model',.8,{})
                result=bridge.generate(packet());self.assertEqual(result['source'],'model')
                request=provider.generate.call_args.args[0]
                self.assertIn('"stage": "learning"',request.user_text)
                self.assertIn('Community AI owns',request.user_text)
                self.assertEqual(request.local_draft,packet()['draft']);self.assertEqual(request.memory_hits,())
                bridge.cloud.generate.assert_not_called()
                if mode=='local':bridge.providers.generate.assert_not_called()

    def test_bad_context_trust_wait_or_missing_state_falls_back_without_model(self):
        for change in ['missing','wrong_message','wrong_conversation','wrong_owner','trust','wait']:
            with self.subTest(change=change):
                value=packet();bridge,provider=self.bridge()
                if change=='missing':value['journey']=None
                if change=='wrong_message':value['journey']['message_id']='other'
                if change=='wrong_conversation':value['journey']['conversation_id']='other'
                if change=='wrong_owner':value['journey']['stage_owner']='model'
                if change=='trust':value['journey']['allowed_to_continue']=False
                if change=='wait':value['journey']['action']='WAIT'
                self.assertEqual(bridge.generate(value)['reply'],value['draft'])
                provider.generate.assert_not_called()

    def test_model_cannot_return_stage_changes_new_amounts_or_links(self):
        for raw in ['Plain reply',json.dumps({'stage':'payment_discussion','reply':'Pay now'}),
                    json.dumps({'stage':'learning','reply':'Try this','advance':True}),
                    json.dumps({'stage':'learning','reply':'Pay 100 BDT first'}),
                    json.dumps({'stage':'learning','reply':'Visit https://unapproved.invalid'}),
                    json.dumps({'stage':'learning','reply':'A USD offer'})]:
            bridge,provider=self.bridge();provider.generate.return_value=LLMResponse(raw,'test','fake',.8,{})
            self.assertEqual(bridge.generate(packet())['source'],'existing_rules')

    def test_model_failure_and_no_local_provider_preserve_original_rules(self):
        bridge,provider=self.bridge();provider.generate.side_effect=RuntimeError('offline')
        self.assertEqual(bridge.generate(packet())['reply'],packet()['draft'])
        bridge.local_models.llm_provider.return_value=None
        self.assertEqual(bridge.generate(packet())['source'],'existing_rules')
        bridge.cloud.generate.assert_not_called()

    def test_shared_genie_model_route_receives_actual_rule_draft_at_greeting_and_other_stages(self):
        for stage in ['greeting','learning','mentoring','payment_discussion']:
            bridge,provider=self.bridge()
            value=packet();value['journey']['stage']=stage
            bridge.generate_model=Mock(return_value=LLMResponse(json.dumps({'stage':stage,'reply':'Happy to help. What would you like to discuss?'}),'test','genie-core',.8,{}))
            self.assertEqual(bridge.generate(value)['source'],'model')
            request=bridge.generate_model.call_args.args[0]
            self.assertIn(json.dumps(value['draft']),request.user_text)
            self.assertEqual(request.memory_hits,())
            provider.generate.assert_not_called();bridge.cloud.generate.assert_not_called()

    def test_existing_draft_resources_and_amounts_can_be_retained(self):
        self.assertEqual(constrained_reply('{"stage":"services_brief","reply":"The price is 10 BDT. See https://example.invalid."}',stage='services_brief',
            rule_draft='Price: 10 BDT. https://example.invalid.'),'The price is 10 BDT. See https://example.invalid.')

    def test_projection_uses_whitelist_and_does_not_mutate_engine_state(self):
        journey=S(conversation_id='fictional',understanding=S(latest_message_id='one'),current_stage=S(value='learning'),
            context=S(metadata={'active_scenario':'skills','private_notes':'never-export','last_next_best_action':{'action':'TEACH','reason':'Answer the question'},
                'conversation_progress':{'current_goal':'Learn a skill','open_questions':[{'status':'open','prompt':'Which skill?'}]}}),
            trust=S(allowed_to_continue=True),reply=S(selected_reply_strategy='stage_default',reply_history=['Prior rule draft']),
            user_profile=S(discovered_interests=['design']))
        original=repr(journey);result=snapshot(journey,conversation_id='fictional',message_id='one')
        self.assertEqual(result['stage'],'learning');self.assertEqual(result['open_questions'],['Which skill?'])
        self.assertNotIn('private_notes',str(result));self.assertEqual(repr(journey),original)
        self.assertIsNone(snapshot(journey,conversation_id='another',message_id='one'))


class ExistingJourneyEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project=Path(__file__).resolve().parents[3]/'Open_Source_Community_Ai_11'
        if not (cls.project/'reply_intelligence/engines/memory_engine.py').is_file():
            raise unittest.SkipTest('Existing Community AI project is not present')
        sys.path.insert(0,str(cls.project))

    @classmethod
    def tearDownClass(cls):
        if str(cls.project) in sys.path:sys.path.remove(str(cls.project))

    def test_real_suggestion_engine_memory_restart_and_read_only_adapter(self):
        from reply_facebook.reply_suggestion_service import ReplySuggestionService
        from reply_intelligence.engines.memory_engine import MemoryEngine
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'fictional_journey.json'
            with patch.object(MemoryEngine,'journey_path_for_conversation',return_value=path):
                service=ReplySuggestionService(scenarios=())
                draft=service.suggest('fictional','Hello',message_id='one',timestamp=datetime.now(timezone.utc).isoformat(),customer_name='Example',page_name='Fictional Page',page_id='10')
                before=path.read_bytes();expected=MemoryEngine(journey_path=path).load_journey('fictional')
                state=read_journey_context(S(conversation_id='fictional',latest_customer_message_id='one'))
                self.assertIsNotNone(state);self.assertEqual(state['stage'],expected.current_stage.value)
                self.assertTrue(draft);self.assertEqual(path.read_bytes(),before)
                # The existing engine, not Genie, handles the next customer message.
                ReplySuggestionService(scenarios=()).suggest('fictional','I want to learn',message_id='two',timestamp=datetime.now(timezone.utc).isoformat())
                self.assertIsNone(read_journey_context(S(conversation_id='fictional',latest_customer_message_id='one')))
                second=read_journey_context(S(conversation_id='fictional',latest_customer_message_id='two'))
                self.assertIsNotNone(second);self.assertEqual(second['message_id'],'two')
                self.assertGreaterEqual(MemoryEngine(journey_path=path).load_journey('fictional').progress.interaction_count,expected.progress.interaction_count)

    def test_missing_memory_does_not_create_a_new_journey(self):
        from reply_intelligence.engines.memory_engine import MemoryEngine
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'missing.json'
            with patch.object(MemoryEngine,'journey_path_for_conversation',return_value=path):
                self.assertIsNone(read_journey_context(S(conversation_id='fictional',latest_customer_message_id='one')))
            self.assertFalse(path.exists())

    def test_existing_generator_to_local_model_approval_and_mocked_sender(self):
        from reply_intelligence.engines.memory_engine import MemoryEngine
        from reply_facebook.auto_reply.reply_generator import build_reply_generator
        from reply_facebook.auto_reply.models import EligibleConversation
        from genie_assistant.integrations.community_ai.worker import BridgeReplyGenerator,ApprovedSender
        import threading
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);path=folder/'journey.json';at=datetime.now(timezone.utc)
            models=Mock(mode='local');bridge=ModelBridge(models,Mock(active_config=None),Mock());before=[]
            def refine(request):
                before.append(path.read_bytes())
                current=MemoryEngine(journey_path=path).load_journey('fictional')
                return LLMResponse(json.dumps({'stage':current.current_stage.value,'reply':request.local_draft+' Happy to help.'}),'test','fictional-model',.8,{})
            models.llm_provider.return_value.generate.side_effect=refine
            observed=[]
            def review():
                for item in bridge.approvals.pending():
                    observed.append(item.copy());bridge.approvals.decide(item['id'],True,reply=item['reply']+' Edited by reviewer.')
            bridge.approvals.on_change=review
            endpoint=bridge.start()
            try:
                conversation=EligibleConversation(conversation_id='fictional',customer_id='20',customer_name='Example',latest_customer_message='Hello',
                    latest_customer_message_time=at,latest_customer_message_id='one',latest_customer_message_created_time=at.isoformat(),page_id='10',page_name='Fictional Page')
                with patch.object(MemoryEngine,'journey_path_for_conversation',return_value=path),patch('genie_assistant.integrations.community_ai.worker.Path',side_effect=lambda name:folder/name),patch('genie_assistant.integrations.community_ai.worker.publish'):
                    generator=BridgeReplyGenerator(build_reply_generator(),endpoint,bridge.token)
                    reply=generator.generate(conversation)
                    self.assertTrue(reply.endswith('Happy to help. Edited by reviewer.'));self.assertEqual(observed[0]['stage'],MemoryEngine(journey_path=path).load_journey('fictional').current_stage.value)
                    original=Mock();original._client._config.page_id='10'
                    original._client.get_messages.return_value=[{'id':'one','from':{'id':'20'},'created_time':at.isoformat()}]
                    ApprovedSender(original,generator,threading.Event()).send('20',reply)
                    original.send.assert_called_once_with('20',reply)
                    self.assertEqual(path.read_bytes(),before[0])
            finally:bridge.close()
