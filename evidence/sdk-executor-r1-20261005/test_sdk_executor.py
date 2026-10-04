"""Mock SDK/HTTP response and execute; actual capture reserve/finalize only."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import sdk_executor as S
from test_late_completion import T
from synthetic_funding_fixture import fund

class Tests(unittest.TestCase):
    def test_completed_is_not_provider_finish(self):
        r={'completed':True,'failed':False,'turn_exit_reason':'completed'}
        event,code=S.result_event(r,[],'SYNTHETIC');self.assertEqual(code,2);self.assertIsNone(event['finish_reason'])
        self.assertEqual(S.result_event(r,['stop'],'SYNTHETIC')[1],0)
    def test_real_length_shapes_remain_failed_even_if_sdk_completed(self):
        for completed,reason in [(False,'max_iterations_reached(1/1)'),(True,'completed')]:
            event,code=S.result_event({'completed':completed,'failed':False,'turn_exit_reason':reason},['length'],'SYNTHETIC');self.assertEqual(code,2);self.assertIsNone(event['actual_cost'])
        for r in [{},{'completed':1,'failed':False,'turn_exit_reason':'completed'},{'completed':True,'turn_exit_reason':'completed'}]:self.assertEqual(S.result_event(r,['stop'],'SYNTHETIC')[1],2)
    def test_provider_json_and_sse_observations(self):
        self.assertEqual(S.provider_finish(b'{"choices":[{"finish_reason":"stop"}]}'),'stop')
        self.assertEqual(S.provider_finish(b'data: {"choices":[{"finish_reason":null}]}\n\ndata: {"choices":[{"finish_reason":"length"}]}\n\ndata: [DONE]\n'),'length')
    def test_unknown_multiple_and_oversize_observation(self):
        for b in [b'{"completed":true}',b'{"choices":[{"finish_reason":"stop"},{"finish_reason":"stop"}]}',b'x'*1048577]:
            with self.assertRaises(ValueError):S.provider_finish(b)
    def test_http_observation_wraps_original_guard_and_preserves_stream(self):
        import httpx
        with tempfile.TemporaryDirectory() as tmp:
            response=httpx.Response(200,stream=httpx.ByteStream(b'data: {"choices":[{"finish_reason":"stop"}]}\n\ndata: [DONE]\n'))
            Client=type('Client',(),{'_send_single_request':lambda *a:response})
            observed=S.observe_provider(types.SimpleNamespace(Client=Client),Path(tmp));got=Client()._send_single_request(object());self.assertEqual(got.read(),response.content);self.assertEqual(observed,['stop']);self.assertTrue((Path(tmp)/'provider-observation.json').exists())
    def test_bounded_sdk_log_and_early_save_no_overwrite(self):
        stream=io.StringIO();log=S.BoundedLog(stream);log.write('ok')
        with self.assertRaises(ValueError):log.write('x'*262144)
        self.assertEqual(stream.getvalue(),'ok')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'result.json';S.save(p,{'actual_cost':None})
            with self.assertRaises(FileExistsError):S.save(p,{})
    def test_capture_uses_original_lock_reservation_finalizer_and_exact_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=T.Fixture(tmp);fund(f);S.ROOT=f.root;claim=f.admit();grant=f.grant;request=f.request
            cfg={'state_dir':'04_reports/native','capture':{'path':'unused','sha256':S.CAPTURE_SHA}}
            request['native_argv']=['SYNTHETIC','NOT_EXECUTED']
            def execute(args,attempt,manifest,data):
                value=json.loads(data);self.assertEqual(value['record']['work'],claim['work']);self.assertEqual(manifest['binding']['authorization_ref'],T.A.capture_authorization(claim))
                (attempt/'stdout.raw').write_bytes(T.C.encoded(dict(type='result',session_id='SYNTHETIC',completed=True,failed=False,finish_reason='stop',turn_exit_reason='completed')))
                (attempt/'stderr.raw').write_bytes(b'');T.C.write_json(attempt/'process.json',{'pid':999999,'SYNTHETIC':True})
                return {'origin':'observed_process','reason':'exited','native_exit_code':0,'raw_complete':True,'wrapper_signal':None,'error':None}
            with patch.object(S,'configuration',return_value=cfg),patch.object(S,'preflight'),patch.object(T.C,'execute',side_effect=execute),patch('subprocess.Popen',side_effect=AssertionError('NO_PROCESS')):
                ref=S.run_captured(T.C,request,grant,claim,b'ignored',lambda *a:None)
                p=f.root/ref['path'];self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),ref['sha256']);self.assertTrue(json.loads(p.read_text())['result_available'])
                with self.assertRaises(T.C.Refused):S.run_captured(T.C,request,grant,claim,b'',lambda *a:None)
    def test_configuration_requires_physical_source_before_sdk_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            S.ROOT=Path(tmp)
            with self.assertRaises(KeyError):S.preflight({}, {'sdk_executor':{}})
            with self.assertRaises(FileNotFoundError):S.pinned({'path':'missing.py','sha256':'a'*64})
            with self.assertRaises(ValueError):S.pinned({'path':'../outside','sha256':'a'*64})
if __name__=='__main__':unittest.main()

class StartupTests(unittest.TestCase):
    def startup(self,observations,tools=False):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);calls=[]
            class Agent:
                session_id='SYNTHETIC';_api_max_retries=3
                def __init__(self,**kwargs):
                    self.tools=['SYNTHETIC_TOOL'] if tools else [];calls.append(('init',kwargs))
                def run_conversation(self,prompt,task_id):
                    if not (path/'native-start.json').exists():raise AssertionError('NOT_EARLY_SAVED')
                    calls.append(('run',task_id));return {'completed':True,'failed':False,'turn_exit_reason':'completed'}
                def close(self):calls.append(('close',))
            caps={'model':'deepseek-flash','output_tokens':8192,'seconds':150}
            if tools:
                with self.assertRaisesRegex(ValueError,'sdk_tools_retry'):S.run_sdk(Agent,caps,'high',b'SYNTHETIC','MARKER','task',path,path,{'SYNTHETIC':True},{'SYNTHETIC':True},observations,types.SimpleNamespace(sent=0))
                self.assertEqual([x[0] for x in calls],['init','close']);return
            event,code=S.run_sdk(Agent,caps,'high',b'SYNTHETIC','MARKER','task',path,path,{'SYNTHETIC':True},{'SYNTHETIC':True},observations,types.SimpleNamespace(sent=1))
            self.assertEqual([x[0] for x in calls],['init','run','close']);kwargs=calls[0][1];self.assertEqual((kwargs['max_iterations'],kwargs['enabled_toolsets'],kwargs['max_tokens'],kwargs['run_budget_seconds']),(1,[],8192,150));self.assertIsNone(event['actual_cost']);self.assertTrue((path/'native-result.json').exists());return code
    def test_startup_early_save_and_independent_observation(self):
        self.assertEqual(self.startup([]),2);self.assertEqual(self.startup(['stop']),0)
    def test_tools_before_run_refused_closed(self):self.startup([],True)
