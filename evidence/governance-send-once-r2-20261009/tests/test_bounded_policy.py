"""Independent invariants, synthetic token configs; no model/SDK networking."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import byte_bpe_bound as b
import sdk_once_policy as s
import offpeak_send_once as g


def tokenizer():
    return dict(normalizer=None,post_processor=None,padding=None,truncation=None,
        pre_tokenizer=dict(type='ByteLevel',add_prefix_space=False,use_regex=True),
        added_tokens=[dict(content='<SPECIAL>')],model=dict(type='BPE',
            vocab={v:i for i,v in enumerate(sorted(b.byte_alphabet()))},merges=[],
            continuing_subword_prefix=None,end_of_word_suffix=None,dropout=None))


class ByteProof(unittest.TestCase):
    def test_multibyte_and_special_tokens_bound_is_bytes_not_chars_div4(self):
        for text in ('中文🙂é','<SPECIAL>','\x00\u2028','é' * 4000):
            bound=b.prove_rendered_bound(tokenizer(),text)
            self.assertEqual(bound['input_token_upper_bound'],len(text.encode()))
            self.assertFalse(bound['provider_send_permitted'])

    def test_unsafe_pipeline_expansion_rejected(self):
        variants=[('normalizer',{'type':'NFKC'}),('post_processor',{'type':'TemplateProcessing'}),
            ('padding',{'length':1000000}),('pre_tokenizer',{'type':'Metaspace'}),
            ('pre_tokenizer',dict(type='ByteLevel',add_prefix_space=True,use_regex=True))]
        for name,value in variants:
            config=tokenizer();config[name]=value
            with self.subTest(name=name),self.assertRaises(ValueError):b.prove_rendered_bound(config,'X')

    def test_missing_byte_and_empty_addedtoken(self):
        config=tokenizer();del config['model']['vocab'][next(iter(b.byte_alphabet()))]
        with self.assertRaisesRegex(ValueError,'incomplete_byte'):b.prove_rendered_bound(config,'X')
        config=tokenizer();config['added_tokens']=[dict(content='')]
        with self.assertRaisesRegex(ValueError,'empty_added'):b.prove_rendered_bound(config,'X')

    def test_peak_exact_boundary_and_bool(self):
        self.assertEqual(b.peak_fee(767232)['maximum_micro_cny'],1600000)
        self.assertTrue(b.peak_fee(767232)['within_cap'])
        self.assertFalse(b.peak_fee(767233)['within_cap'])
        self.assertEqual(b.peak_fee(32768)['maximum_micro_cny'],131072)
        with self.assertRaises(ValueError):b.peak_fee(True)

    def test_render_bound_does_not_authenticate_official_model(self):
        bound=b.prove_rendered_bound(tokenizer(),'SYNTHETIC only')
        self.assertFalse(bound['model_configuration_authenticated'])
        self.assertFalse(bound['api_template_applicability_verified'])
        self.assertFalse(b.peak_fee(bound['input_token_upper_bound'])['provider_send_permitted'])

    def body(self):
        return dict(model='deepseek-flash',max_tokens=8192,tools=[],
            messages=[dict(role='system',content='治理边界'),dict(role='user',content='SYNTHETIC no grant')])

    def test_complete_wire_not_escaped_wire_bytes(self):
        body=self.body(); a=json.dumps(body,ensure_ascii=True).encode();c=json.dumps(body,ensure_ascii=False).encode()
        first=b.compact_wire(a,g.strict);second=b.compact_wire(c,g.strict)
        self.assertEqual(first['message_utf8_bytes'],second['message_utf8_bytes'])
        self.assertNotEqual(first['wire_utf8_bytes'],second['wire_utf8_bytes'])
        self.assertTrue(first['rendering_required'])

    def test_hidden_fields_images_history_tools_output_and_size_rejected(self):
        body=self.body()
        variants=[dict(tools=[dict(type='function')]),dict(max_tokens=8193),dict(max_tokens=True),
            dict(max_completion_tokens=8192),dict(extra_body={}),dict(reasoning_effort='max'),
            dict(messages=body['messages']+[dict(role='assistant',content='old')]),
            dict(messages=[dict(role='system',content='a'),dict(role='user',content='a'*16385)])]
        for change in variants:
            with self.subTest(change=tuple(change)),self.assertRaises(ValueError):
                b.compact_wire(json.dumps(body|change).encode(),g.strict)
        body['messages'][0]['name']='hidden'
        with self.assertRaises(ValueError):b.compact_wire(json.dumps(body).encode(),g.strict)


class NativeRetry(unittest.TestCase):
    def agent(self):
        return types.SimpleNamespace(_api_max_retries=3,_auto_recovery_cycles=5,
            _fallback_chain=[{'model':'other'}],_fallback_model={'model':'other'},
            _credential_pool=None,_client_kwargs={},client=types.SimpleNamespace(max_retries=0),tools=[])

    def test_native_total_attempts_one_not_zero(self):
        agent=self.agent();row=s.apply(agent)
        self.assertEqual(agent._api_max_retries,1);self.assertEqual(row['hermes_retries'],0)
        agent._api_max_retries=0
        with self.assertRaisesRegex(ValueError,'one_attempt'):s.validate(agent)

    def test_sdk_retry_rotation_tools_fail_before_changes(self):
        for attr,value in (('_credential_pool',object()),('tools',[{}]),('client',types.SimpleNamespace(max_retries=2))):
            agent=self.agent();setattr(agent,attr,value)
            with self.assertRaises(ValueError):s.apply(agent)
            self.assertEqual(agent._api_max_retries,3)

    def test_recovery_and_sdk_drift(self):
        agent=self.agent();s.apply(agent);agent._auto_recovery_cycles=1
        with self.assertRaisesRegex(ValueError,'auto_recovery'):s.validate(agent)
        agent=self.agent();s.apply(agent);agent.client.max_retries=1
        with self.assertRaisesRegex(ValueError,'sdk_retry_drift'):s.validate(agent)

    def test_real_pinned_loop_failure_one_call(self):
        path=ROOT/'tests/originals/agent/conversation_loop.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),s.PINS['agent/conversation_loop.py'])
        node=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='_run_api_retry_loop')
        calls=[]
        def phase(fn,agent,state,**kwargs):
            if fn=='perform':calls.append('ONE');raise RuntimeError('SYNTHETIC error')
            if fn=='error':state.retry_count+=1
            return types.SimpleNamespace(action='fallthrough',result=None)
        ns=dict(_LoopState=object,Optional=__import__('typing').Optional,Dict=__import__('typing').Dict,Any=__import__('typing').Any,
            _run_phase=phase,nous_rate_limit_guard='guard',build_api_request='build',perform_api_call='perform',
            check_api_response='check',handle_api_error='error',handle_api_interrupt='interrupt')
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),ns)
        state=types.SimpleNamespace(retry_count=0,max_retries=1)
        ns['_run_api_retry_loop'](self.agent(),state)
        self.assertEqual(calls,['ONE']);self.assertEqual(state.retry_count,1)

    def test_real_pinned_request_client_constructor_forces_sdk_retry_zero(self):
        path=ROOT/'tests/originals/agent/client_lifecycle.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),s.PINS['agent/client_lifecycle.py'])
        cls=next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='ClientLifecycleMixin')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_create_request_openai_client')
        ns=dict(Optional=__import__('typing').Optional,Any=__import__('typing').Any,
            base_url_host_matches=lambda *a:False,_OPENAI_SLOT='cache')
        exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),ns)
        import threading
        seen=[]
        agent=types.SimpleNamespace(provider='deepseek',_client_kwargs={'max_retries':2},
            _ensure_primary_openai_client=lambda **kw:object(),_openai_client_lock=lambda:threading.RLock(),
            _checkout_request_slot=lambda *a:(None,None),_store_request_slot=lambda *a:None,
            _create_openai_client=lambda kw,**rest:seen.append(kw) or object())
        ns['_create_request_openai_client'](agent,reason='SYNTHETIC_TEST')
        self.assertEqual(seen[0]['max_retries'],0)
        self.assertEqual(agent._client_kwargs['max_retries'],2)


if __name__=='__main__':unittest.main()
