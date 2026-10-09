"""Offline source-function counterexamples. No SDK construction or Provider."""
import ast
import copy
import hashlib
import json
import math
from pathlib import Path
import socket
import subprocess
import sys
import textwrap
import types
import unittest
from unittest.mock import patch

B=Path(__file__).resolve().parent
R=B.parent/'cloud-cost-review-r7/runtime'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
FAKE_DSML='I will verify. <\uff5c\uff5cDSML\uff5c\uff5c calls><\uff5c\uff5cDSML\uff5c\uff5c invoke name="execute_code"><parameter name="code">SYNTHETIC_NOT_EXECUTABLE</parameter></invoke></calls>'


def functions(path,names,namespace):
    tree=ast.parse(path.read_bytes())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert len(nodes)==len(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),namespace)


def installed(name,function,namespace):
    value=json.loads((B/'REMOTE_CONTRACT.json').read_bytes())
    entry=next(x for x in value['sources'] if x['file']==name)
    item=next(x for x in entry['functions'] if x['function']==function)
    exec('from __future__ import annotations\n'+textwrap.dedent(item['source']),namespace)
    return namespace[function]


class Cases(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(socket,'socket',side_effect=AssertionError('network forbidden')).start()
        patch.object(subprocess,'Popen',side_effect=AssertionError('process forbidden')).start()
        self.g={'json':json,'hashlib':hashlib,'math':math}
        functions(R/'shared_peak_send.py',{'wire','check','strict','terminal_qualified'},self.g)
        self.wire={'model':'deepseek-flash','max_tokens':16384,'thinking':{'type':'disabled'},
                   'messages':[{'role':'system','content':'General tools persona; execute_code remembered.'},
                               {'role':'user','content':'Return one JSON object; do not invoke tools.'}]}

    def checkwire(self,value):
        return self.g['wire'](json.dumps(value).encode(),self.wire['messages'][1]['content'],16384,1048576,'THINKING_DISABLED_V1')

    def test_01_actual_wire_has_no_output_format_or_tool_api(self):
        actual=json.loads((B/'REMOTE_READONLY_R2.json').read_bytes())
        self.assertEqual(actual['wire_keys'],['max_tokens','messages','model','thinking'])
        self.assertEqual(actual['tool_count'],0)
        self.assertFalse(actual['wire_key_presence']['response_format'])
        final=json.loads((B/'REMOTE_CONTRACT.json').read_bytes())['native_final']
        self.assertTrue(final['content_equals_provider'])
        self.assertEqual(final['provider_message_keys'],['content','role'])
        self.assertEqual(final['provider_structured_tool_calls_count'],0)
        self.assertIn('execute_code',final['invoke_names_only'])

    def test_02_current_wire_guard_accepts_missing_json_and_unbound_system(self):
        self.assertEqual(self.checkwire(self.wire),self.wire)
        changed=copy.deepcopy(self.wire)
        changed['messages'][0]['content']='Contradictory synthetic tool instruction.'
        self.assertEqual(self.checkwire(changed),changed)

    def test_03_json_object_is_already_allowed_json_schema_is_not(self):
        value=copy.deepcopy(self.wire);value['response_format']={'type':'json_object'}
        self.assertEqual(self.checkwire(value)['response_format'],{'type':'json_object'})
        value['response_format']={'type':'json_schema'}
        with self.assertRaisesRegex(RuntimeError,'response_format'):self.checkwire(value)

    def test_04_capture_complete_can_be_nonjson_but_original_decision_rejects(self):
        sdk={'completed':True,'failed':False,'turn_exit_reason':'stop','final_response':FAKE_DSML}
        observation={'complete_provider_stop':True,'final_content_sha256':sha(FAKE_DSML.encode())}
        self.assertTrue(self.g['terminal_qualified'](sdk,observation))
        authority=types.ModuleType('task_authority')
        functions(R/'task_authority.py',{'need','strict'},authority.__dict__)
        authority.json=json
        with patch.dict(sys.modules,{'task_authority':authority}):
            scope={};functions(R/'cost_review_scope.py',{'validate_decision'},scope)
            with self.assertRaises(ValueError):scope['validate_decision'](FAKE_DSML.encode(),{},b'{}')

    def test_05_installed_normalizer_preserves_fake_tool_text_as_content(self):
        env={'_normalize_finish_reason':lambda x:x,'_attr_or_model_extra':lambda obj,key:getattr(obj,key,None),
             'NormalizedResponse':lambda **kw:types.SimpleNamespace(**kw)}
        normalize=installed('agent/transports/chat_completions.py','normalize_response',env)
        response=types.SimpleNamespace(choices=[types.SimpleNamespace(finish_reason='stop',
            message=types.SimpleNamespace(content=FAKE_DSML))])
        actual=normalize(types.SimpleNamespace(),response)
        self.assertEqual(actual.content,FAKE_DSML);self.assertIsNone(actual.tool_calls)

    def test_06_installed_profile_merge_preserves_json_request_override(self):
        env={'_swap_developer_role':lambda x,*a:x,'_base_kwargs':lambda model,msg,tools,params,**kw:{'model':model,'messages':msg},
            '_reasoning_config_for_model':lambda model,config:config,
            '_apply_max_tokens':lambda kw,*a,**k:kw.update(max_tokens=16384),
            '_finish_kwargs':lambda kw,*a,**k:kw}
        build=installed('agent/transports/chat_completions.py','_build_kwargs_from_profile',env)
        profile=types.SimpleNamespace(prepare_messages=lambda x:x,get_max_tokens=lambda m:16384,
            build_api_kwargs_extras=lambda **kw:({'thinking':{'type':'disabled'}},{}),build_extra_body=lambda **kw:{})
        params={'reasoning_config':{'enabled':False,'effort':'none'},
                'request_overrides':{'response_format':{'type':'json_object'},'tool_choice':'none'}}
        value=build(types.SimpleNamespace(),profile,'deepseek-flash',self.wire['messages'],[],params)
        self.assertEqual(value['response_format'],{'type':'json_object'})
        self.assertEqual(value['tool_choice'],'none');self.assertNotIn('tools',value)
        self.assertEqual(value['extra_body']['thinking'],{'type':'disabled'})

    def test_07_tool_enforcement_not_forced_when_no_tools(self):
        env={'_tool_guidance_block':lambda agent:None}
        guidance=installed('agent/system_prompt.py','_guidance_parts',env)
        self.assertEqual(guidance(types.SimpleNamespace(valid_tool_names=set())),[None])

    def test_08_builtin_memory_not_gated_by_empty_tools(self):
        env={};memory=installed('agent/system_prompt.py','_memory_parts',env)
        agent=types.SimpleNamespace(valid_tool_names=set(),_memory_enabled=True,_user_profile_enabled=False,
            _memory_store=types.SimpleNamespace(format_for_system_prompt=lambda kind:'fixture execute_code history'),
            _memory_manager=None)
        self.assertEqual(memory(agent),['fixture execute_code history'])


if __name__=='__main__':
    with (B/'PURE_TESTS.log').open('x') as stream:
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    value={'passed':result.testsRun-len(result.failures)-len(result.errors),'failures':len(result.failures),
        'errors':len(result.errors),'SDK_constructs':0,'Provider_calls':0,'network_calls':0,
        'scope':'Original pure functions plus explicit transport/profile doubles; not full SDK/provider qualification'}
    with (B/'PURE_COUNTEREXAMPLES.json').open('x') as stream:json.dump(value,stream,indent=2);stream.write('\n')
    print(json.dumps(value));raise SystemExit(0 if result.wasSuccessful() else 2)
