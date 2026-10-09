"""Source-extracted Hermes behavior + real HTTPX; no SDK session or sockets."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import sdk_once_policy as policy


class TimeoutTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{},clear=True);self.env.start()
        self.addCleanup(self.env.stop)
        self.config={}
        config_module=types.ModuleType('hermes_cli.config')
        config_module.load_config_readonly=lambda:self.config
        self.modules=patch.dict(sys.modules,{'hermes_cli.config':config_module})
        self.modules.start();self.addCleanup(self.modules.stop)
        self.helper={}
        exec(compile((ROOT/'fixtures/hermes_timeouts.py').read_text(),'source-timeouts','exec'),self.helper)
        self.stream={'get_provider_request_timeout':self.helper['get_provider_request_timeout'],
            'env_float':lambda k,d:float(os.environ.get(k,d)),
            'is_local_endpoint':lambda _:False,
            'logger':types.SimpleNamespace(debug=lambda *a:None)}
        exec(compile((ROOT/'fixtures/stream_timeouts.py').read_text(),'source-stream-timeouts','exec'),self.stream)
        self.call=types.SimpleNamespace(agent=types.SimpleNamespace(provider='deepseek',model='deepseek-flash',base_url='https://api.deepseek.com'),_stream_stale_timeout=600)

    def binding(self):return policy.RequestTimeoutBinding(lambda:self.config)
    def agent(self,timeout=None):
        return types.SimpleNamespace(client=types.SimpleNamespace(timeout=timeout or httpx.Timeout(1800)),_client_kwargs={})
    def stream_timeout(self):
        write,read,connect=self.stream['_stream_timeouts'](self.call)
        return httpx.Timeout(write=write,read=read,connect=connect,pool=connect)
    def configure(self,provider=None,model=None):
        self.config={'providers':{'deepseek':{'request_timeout_seconds':provider,'models':{'deepseek-flash':{'timeout_seconds':model}}}}}

    def test_original_failure_reproduced_despite_client_420(self):
        agent=self.agent(httpx.Timeout(420))
        self.assertEqual(agent.client.timeout.read,420)
        self.assertEqual(self.stream_timeout().as_dict(),{'connect':30.,'read':600,'write':1800.,'pool':30.})

    def test_missing_config_stream_is_bound_without_stale_expansion(self):
        binding=self.binding();agent=self.agent();binding.narrow_client(agent)
        self.assertEqual(self.stream_timeout().as_dict(),{'connect':30.,'read':420.,'write':420.,'pool':30.})
        self.assertEqual(binding.validate(agent)['effective_config_bound_seconds'],420)

    def test_provider_and_model_precedence_preserve_lower_limits(self):
        for provider,model,expected in [(120,None,120),(240,90,90),(None,'75',75)]:
            with self.subTest(provider=provider,model=model):
                self.configure(provider,model);binding=self.binding()
                before=copy.deepcopy(self.config);agent=self.agent();binding.narrow_client(agent)
                self.assertEqual(self.stream_timeout().write,expected)
                self.assertEqual(self.stream_timeout().read,expected)
                self.assertEqual(agent.client.timeout.read,expected)
                self.assertEqual(self.config,before)

    def test_invalid_or_masked_config_fails_before_environment_mutation(self):
        for value in [421,0,-1,True,float('nan'),float('inf'),'invalid',[],{}]:
            with self.subTest(value=str(value)):
                os.environ.clear();self.configure(value,60)
                with self.assertRaises(ValueError):self.binding()
                self.assertNotIn('HERMES_API_TIMEOUT',os.environ)

    def test_malformed_selected_config_fails(self):
        for value in [None,[],{'providers':None},{'providers':{'deepseek':None}}, {'providers':{'deepseek':{'models':[]}}}]:
            self.config=value
            with self.assertRaises(ValueError):self.binding()

    def test_config_drift_after_binding_fails(self):
        binding=self.binding();agent=self.agent();binding.narrow_client(agent)
        self.configure(400,None)
        with self.assertRaisesRegex(ValueError,'config_drift'):binding.validate(agent)

    def test_environment_drift_fails_for_each_supported_key(self):
        for key in policy.TIMEOUT_ENV:
            binding=self.binding();agent=self.agent();binding.narrow_client(agent)
            os.environ[key]='600'
            with self.assertRaisesRegex(ValueError,'environment_drift'):binding.validate(agent)

    def test_nonstream_and_rebuilt_client_actual_httpx_extensions(self):
        binding=self.binding();agent=self.agent(httpx.Timeout(connect=20,read=None,write=1800,pool=10))
        binding.narrow_client(agent)
        for timeout in [agent.client.timeout,agent._client_kwargs['timeout'],self.stream_timeout()]:
            # build_request alone never sends or constructs a business session.
            with httpx.Client(timeout=timeout,transport=httpx.MockTransport(lambda r:httpx.Response(200))) as client:
                request=client.build_request('POST','https://api.deepseek.com/chat/completions',json={'synthetic':True})
                self.assertEqual(set(request.extensions['timeout']),set(policy.TIMEOUT_KEYS))
                self.assertTrue(all(0<v<=420 for v in request.extensions['timeout'].values()))
        self.assertEqual(agent.client.timeout.connect,20)
        self.assertEqual(agent.client.timeout.pool,10)

    def test_client_or_rebuild_drift_fails(self):
        for target in ['client','rebuild']:
            binding=self.binding();agent=self.agent();binding.narrow_client(agent)
            if target=='client':agent.client.timeout=httpx.Timeout(600)
            else:agent._client_kwargs['timeout']=httpx.Timeout(None)
            with self.assertRaises(ValueError):binding.validate(agent)

    def test_same_process_reconstruction_keeps_supported_timeout(self):
        binding=self.binding()
        for _ in range(2):
            agent=self.agent();binding.narrow_client(agent)
            self.assertEqual(self.stream_timeout().read,420)
            binding.validate(agent)
        # These are plain test doubles, not authorization for a second SDK session.

    def test_final_wire_timeout_predicate_remains_fail_closed(self):
        tree=ast.parse((ROOT/'runtime/peak_send_once.py').read_text())
        checks=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='check' and len(n.args)>1 and isinstance(n.args[1],ast.Constant) and n.args[1].value=='timeout']
        self.assertEqual(len(checks),1)
        import math
        predicate=compile(ast.Expression(checks[0].args[0]),'unchanged-final-wire','eval')
        for timeout,expected in [({'connect':30,'read':420,'write':420,'pool':30},True),({'connect':30,'read':600,'write':1800,'pool':30},False),({'connect':30,'read':None,'write':420,'pool':30},False)]:
            self.assertEqual(eval(predicate,{'timeout':timeout,'math':math,'MAX_SECONDS':420}),expected)

    def test_full_adjacent_closure_pins_and_current_version(self):
        tree=ast.parse((ROOT/'runtime/native_governance_once.py').read_text())
        pins=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets)))
        for name,digest in pins.items():self.assertEqual(hashlib.sha256((ROOT/'runtime'/name).read_bytes()).hexdigest(),digest)
        self.assertEqual(policy.PINS['agent/chat_completion_helpers.py'],'5231a0e674806db6ad7be60e2d40a19a4157f7d2baa238aaa9af66f61e0eea4c')
        self.assertEqual(policy.PINS['hermes_cli/timeouts.py'],hashlib.sha256((ROOT/'fixtures/hermes_timeouts.py').read_bytes()).hexdigest())
        approval=(ROOT/'runtime/approval_contract.py').read_text()
        self.assertIn('AMENDED_OWNER_SHA256=None',approval.replace(' ',''))
        self.assertIn('REVIEWED_SEND_QUALIFICATION_SHA256=None',approval.replace(' ',''))


if __name__=='__main__':unittest.main(verbosity=2)
