"""Only affected terminal/startup cases. Synthetic SDK, no Provider or real SDK."""
import hashlib
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
import state_fixture as f

a,g,entry=f.a,f.g,f.entry
import sdk_once_policy as sdk


class Tests(f.Fixture):
    def capture(self,raw,status=200,complete=True):
        f.put(self.d,'provider-response.private',raw,True)
        observation=g.provider_observation(raw,http_complete=complete,http_status=status)
        f.put(self.d,'provider-observation.json',observation)
        return observation
    def response(self,reason='length',stream=False):
        value=json.dumps({'choices':[{'finish_reason':reason}]}).encode()
        return b'data: '+value+b'\n\ndata: [DONE]\n\n' if stream else value
    def native(self,reason='stop',*,failure=None,close_failure=False,constructor_failure=False):
        guard=self.guard();guard.start_execution();guard.install=lambda:None
        tests=self;instances=[]
        class Agent:
            def __init__(self,**kwargs):
                if constructor_failure:raise ValueError('SYNTHETIC_CONSTRUCTOR_FAIL')
                self.session_id='SYNTHETIC_ONLY';instances.append(self)
            def run_conversation(self,request,task_id):
                guard.reserve(tests.wire_request(guard))
                if reason=='http_error':tests.capture(b'{"error":{"type":"synthetic_validation"}}',400)
                elif reason=='unknown':tests.capture(tests.response('stop'),complete=False)
                else:tests.capture(tests.response(reason))
                if failure:raise failure
                return {'completed':reason=='stop','failed':False,
                    'turn_exit_reason':'text_response(finish_reason=stop)' if reason=='stop' else 'max_iterations_reached(1/1)',
                    'final_response':'{"decision":"SYNTHETIC_NOT_AUTHORITY"}'}
            def close(self):
                if close_failure:raise RuntimeError('SYNTHETIC_CLOSE_FAIL')
        class Timeout:
            def __init__(self,reader):pass
            def narrow_client(self,agent):pass
            def validate(self,agent):return {'synthetic':True}
        dotenv=types.ModuleType('dotenv');dotenv.load_dotenv=lambda *x,**k:None
        pkg=types.ModuleType('hermes_cli');pkg.__path__=[]
        config=types.ModuleType('hermes_cli.config');config.load_config_readonly=lambda:{'model':'deepseek-flash'}
        run=types.ModuleType('run_agent');run.AIAgent=Agent
        with patch.object(g,'ROOT',self.d),patch.object(sdk,'sources',lambda p:True),patch.object(sdk,'apply',lambda p:True),\
             patch.object(sdk,'validate',lambda p:True),patch.object(sdk,'RequestTimeoutBinding',Timeout),\
             patch.dict(sys.modules,{'dotenv':dotenv,'hermes_cli':pkg,'hermes_cli.config':config,'run_agent':run}),\
             patch.dict(os.environ,{'DEEPSEEK_API_KEY':'SYNTHETIC_NOT_A_CREDENTIAL'},clear=True):
            result=entry.run_native(g,guard)
        return result,guard,instances
    def test_complete_json_length_closes_runtime_not_charge_or_stage(self):
        self.reserve();self.l.physical('governance','2'*64)
        o=self.capture(self.response('length'))
        self.assertTrue(o['provider_request_terminal']);self.assertFalse(o['complete_provider_stop'])
        self.l.terminal('governance','HELD',local_sdk_closed=True,provider_terminal_observed=o['provider_request_terminal'])
        status=self.l.status();self.assertEqual(status['busy_stages'],[]);self.assertEqual(status['unknown_provider_stages'],[])
        self.assertEqual(status['reserved_or_committed_risk_micro_cny'],a.PER_SEND);self.assertIsNone(status['actual_charge_micro_cny'])
        with self.assertRaisesRegex(ValueError,'consumed'):self.reserve()
        self.reserve('cost-after-research')
    def test_complete_sse_length_done_is_terminal_not_success(self):
        o=self.capture(self.response('length',True))
        self.assertTrue(o['provider_request_terminal']);self.assertFalse(o['complete_provider_stop'])
        self.assertFalse(g.terminal_qualified({'completed':True,'failed':False,'turn_exit_reason':'stop'},o))
    def test_content_filter_is_terminal_not_success(self):
        o=self.capture(self.response('content_filter'))
        self.assertEqual(o['provider_terminal_kind'],'CONTENT_FILTER');self.assertFalse(o['complete_provider_stop'])
    def test_explicit_http_rejection_terminal_and_gateway_timeout_unknown(self):
        for status in (400,401,402,403,404,422,429):
            o=g.provider_observation(b'{"error":{"type":"synthetic"}}',http_complete=True,http_status=status)
            self.assertTrue(o['provider_request_terminal']);self.assertFalse(o['complete_provider_stop'])
        for status in (408,500,502,504):
            self.assertFalse(g.provider_observation(b'error',http_complete=True,http_status=status)['provider_request_terminal'])
    def test_raw_stop_without_eof_or_sse_done_never_terminal(self):
        self.assertFalse(g.provider_observation(self.response('stop'),http_complete=False,http_status=200)['provider_request_terminal'])
        raw=b'data: '+self.response('stop')+b'\n\n'
        self.assertFalse(g.provider_observation(raw,http_complete=True,http_status=200)['provider_request_terminal'])
    def test_sdk_completed_alone_or_unsupported_reason_not_success(self):
        o=self.capture(self.response('unexpected_stop_suffix'))
        self.assertFalse(o['provider_request_terminal'])
        self.assertFalse(g.terminal_qualified({'completed':True,'failed':False,'turn_exit_reason':'stop'},o))
    def test_stop_still_requires_sdk_complete(self):
        o=self.capture(self.response('stop'))
        self.assertTrue(o['complete_provider_stop'])
        self.assertFalse(g.terminal_qualified({'completed':False,'failed':False,'turn_exit_reason':'max_iterations_reached(1/1)'},o))
    def test_unknown_close_quarantines_preserves_risk_and_stage(self):
        self.reserve();self.l.physical('governance','2'*64)
        self.l.terminal('governance','UNKNOWN',local_sdk_closed=True)
        status=self.l.status();self.assertEqual(status['busy_stages'],[]);self.assertEqual(status['unknown_provider_stages'],['governance'])
        self.assertEqual(status['consumed_stages'],['governance']);self.assertEqual(status['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
        with self.assertRaisesRegex(ValueError,'unknown_provider_flight'):self.reserve('cost-after-research')
    def test_quarantined_unknown_allows_only_independent_nonprovider_stage(self):
        self.reserve();self.l.physical('governance','2'*64);self.l.terminal('governance','UNKNOWN',local_sdk_closed=True)
        self.l.reserve_session('cost-after-research','3'*64,'synthetic-independent-local',provider_required=False)
        with self.assertRaisesRegex(ValueError,'nonprovider'):self.l.physical('cost-after-research','4'*64)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],2*a.PER_SEND)
        self.l.terminal('cost-after-research','HELD',local_sdk_closed=True)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
    def test_unknown_local_close_not_confirmed_remains_busy(self):
        self.reserve();self.l.physical('governance','2'*64)
        with self.assertRaisesRegex(ValueError,'local_close_unknown'):self.l.terminal('governance','UNKNOWN',local_sdk_closed=False)
        self.assertEqual(self.l.status()['busy_stages'],['governance'])
    def test_complete_cannot_be_created_without_terminal_evidence(self):
        self.reserve();self.l.physical('governance','2'*64)
        with self.assertRaisesRegex(ValueError,'complete_without'):self.l.terminal('governance','COMPLETE',local_sdk_closed=True)
    def test_close_quarantine_replay_still_cannot_send(self):
        self.reserve();self.l.physical('governance','2'*64);self.l.terminal('governance','UNKNOWN',local_sdk_closed=True)
        with self.assertRaises(ValueError):self.reserve()
        with self.assertRaisesRegex(ValueError,'session_not_reserved'):self.l.physical('governance','2'*64)
    def test_partial_journal_never_quarantined_as_safe(self):
        self.reserve()
        with self.l.path.open('ab') as out:out.write(b'{')
        with self.assertRaisesRegex(ValueError,'partial_journal'):self.l.terminal('governance','HELD',local_sdk_closed=True)
    def test_guard_install_failure_now_collected_without_constructor(self):
        guard=self.guard();guard.start_execution();seen=[]
        def fail():raise KeyboardInterrupt('SYNTHETIC_INSTALL_FAIL')
        guard.install=fail
        with patch.object(sdk,'sources',lambda p:seen.append('sources')):
            result=entry.run_native(g,guard)
        self.assertEqual(result['exception_type'],'KeyboardInterrupt');self.assertFalse(result['sdk_constructor_started'])
        self.assertTrue(result['local_sdk_closed']);self.assertEqual(result['provider_requests_reserved'],0)
        self.assertEqual(self.l.status()['busy_stages'],[]);self.assertEqual(self.l.status()['consumed_stages'],['governance'])
        self.assertEqual(seen,[]);self.assertTrue((self.d/'execution-terminal-cap100.json').exists())
        with self.assertRaises(RuntimeError):self.guard().start_execution()
    def test_source_pin_failure_now_collected_without_constructor(self):
        guard=self.guard();guard.start_execution();guard.install=lambda:None
        with patch.object(sdk,'sources',side_effect=ValueError('SYNTHETIC_SOURCE_PIN_FAIL')):
            result=entry.run_native(g,guard)
        self.assertEqual(result['exception_type'],'ValueError');self.assertFalse(result['sdk_constructor_started'])
        self.assertEqual(self.l.status()['busy_stages'],[]);self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
    def test_native_length_records_held_but_closes_runtime(self):
        result,guard,instances=self.native('length')
        self.assertEqual(result['status'],'HELD_INCOMPLETE_OR_UNOBSERVED_PROVIDER_RESULT')
        self.assertTrue(result['provider_request_terminal']);self.assertEqual(self.l.status()['busy_stages'],[])
        self.assertEqual(len(instances),1);self.assertFalse(result['grant_effective'])
    def test_native_explicit_error_closes_runtime_and_preserves_primary(self):
        result,guard,instances=self.native('http_error',failure=ValueError('SYNTHETIC_REJECTION'))
        self.assertEqual(result['exception_type'],'ValueError');self.assertTrue(result['provider_request_terminal'])
        self.assertEqual(self.l.status()['busy_stages'],[]);self.assertFalse(result['grant_effective'])
    def test_native_timeout_quarantines_unknown_does_not_fake_stop(self):
        result,guard,instances=self.native('unknown',failure=TimeoutError('SYNTHETIC_TIMEOUT'))
        self.assertEqual(result['exception_type'],'TimeoutError');self.assertFalse(result['provider_request_terminal'])
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance']);self.assertEqual(self.l.status()['busy_stages'],[])
    def test_native_constructor_partial_failure_not_assumed_closed(self):
        result,guard,instances=self.native(constructor_failure=True)
        self.assertFalse(result['local_sdk_closed']);self.assertTrue(result['sdk_constructor_started'])
        self.assertEqual(self.l.status()['busy_stages'],['governance']);self.assertEqual(instances,[])
    def test_native_close_failure_not_assumed_closed_even_stop(self):
        result,guard,instances=self.native(close_failure=True)
        self.assertEqual(result['close_exception_type'],'RuntimeError');self.assertFalse(result['local_sdk_closed'])
        self.assertEqual(self.l.status()['busy_stages'],['governance']);self.assertNotEqual(result['status'],'GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE')
    def test_native_stop_complete_and_cost_unknown_unchanged(self):
        result,guard,instances=self.native('stop')
        self.assertEqual(result['status'],'GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE')
        self.assertEqual(self.l.status()['busy_stages'],[]);self.assertIsNone(result['actual_charge_micro_cny'])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
    def test_provider_capture_original_drift_rejected(self):
        self.capture(self.response('length'))
        f.put(self.d,'provider-response.private',self.response('stop'),True)
        with self.assertRaisesRegex(RuntimeError,'original_drift'):g.read_provider_observation(self.d)
    def test_cli_start_record_failure_closes_only_before_native_entry(self):
        self.guard();original=g.exclusive;called=[]
        def failure(directory,name,value):
            if name=='execution-start.json':raise ValueError('SYNTHETIC_START_SAVE_FAIL')
            return original(directory,name,value)
        with patch.object(g,'exclusive',failure),patch.object(entry,'run_native',lambda *x:called.append('native')):
            self.assertEqual(entry.main(['--execute','--directory',str(self.d)]),2)
        self.assertEqual(called,[]);self.assertEqual(self.l.status()['busy_stages'],[])
        self.assertTrue((self.d/'native-unknown-cap100.json').exists());self.assertEqual(self.l.status()['consumed_stages'],['governance'])
    def test_http_stream_exception_keeps_partial_original_and_primary(self):
        guard=self.guard();guard.monotonic_deadline=__import__('time').monotonic()+420
        primary=KeyboardInterrupt('SYNTHETIC_STREAM_CANCEL')
        def chunks():
            yield self.response('stop')
            raise primary
        stream=g.ObservedStream(chunks(),guard,200)
        with self.assertRaises(KeyboardInterrupt) as caught:list(stream)
        self.assertIs(caught.exception,primary);self.assertTrue((self.d/'provider-response.private').exists())
        self.assertFalse(g.read_provider_observation(self.d)['provider_request_terminal'])
    def test_sse_done_consumer_break_before_http_eof_is_still_terminal(self):
        guard=self.guard();guard.monotonic_deadline=__import__('time').monotonic()+420
        stream=g.ObservedStream(iter([self.response('length',True)]),guard,200)
        iterator=iter(stream);next(iterator);iterator.close()
        o=g.read_provider_observation(self.d)
        self.assertFalse(o['http_response_complete']);self.assertTrue(o['protocol_response_complete'])
        self.assertTrue(o['provider_request_terminal']);self.assertFalse(o['complete_provider_stop'])
    def test_sse_unterminated_done_or_wrong_status_not_terminal(self):
        raw=self.response('stop',True).rstrip(b'\n')
        self.assertFalse(g.provider_observation(raw,http_complete=False,http_status=200)['provider_request_terminal'])
        self.assertFalse(g.provider_observation(self.response('stop',True),http_complete=True,http_status=500)['provider_request_terminal'])
        combined=b'data: '+self.response('stop')+b'\ndata: [DONE]\n\n'
        self.assertFalse(g.provider_observation(combined,http_complete=True,http_status=200)['provider_request_terminal'])


if __name__=='__main__':unittest.main(verbosity=2)
