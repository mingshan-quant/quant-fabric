"""Synthetic no-network repair tests, plus exact source-derived selector doubles."""
import ast
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import types
import unittest
from unittest.mock import patch
import state_fixture as f
import repair_contract as repair
import sdk_once_policy as sdk
a,g,entry=f.a,f.g,f.entry


class Tests(f.Fixture):
    def original_failure(self):
        original=self.guard()
        original.start_execution(); original.reserve(self.wire_request(original))
        rows=self.l.rows();session=next(r for r in rows if r['kind']=='SESSION')
        physical=next(r for r in rows if r['kind']=='PHYSICAL')
        native={'completed':False,'failed':True,'error':'peak_once:response_bound','api_calls':1}
        nref=f.put(self.d,'execution-native-result.private.json',native)
        identity={'request_sha256':session['request_sha256'],'session_id':'SYNTHETIC_FIRST'}
        f.put(self.d,'execution-native-identity.json',identity)
        exit_record={'schema':'qf_native_once_launch_exit_v1','returncode':2,'pid':123,
            'finished_utc':datetime.now(timezone.utc).isoformat(),'provider_cancellation_proven':False}
        f.put(self.d,'native-launch-exit.json',exit_record)
        records={}
        originals=[]
        for name in ('execution-start.json','execution-native-identity.json','physical-send-reservation.json','native-launch-exit.json'):
            raw=(self.d/name).read_bytes();records[name]=a.strict(raw)
            originals.append({'path':str(self.d/name),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        receipt={'schema':'qf_native_governance_attempt1_nonsecret_receipt_v1','originals':originals,
            'records':records,'sdk':{'native_result_sha256':nref['sha256']}}
        receipt_ref=f.put(self.d,'attempt1-evidence.json',receipt)
        for name,value in [('SESSION_SHA',session['sha256']),('PHYSICAL_SHA',physical['sha256']),('RECEIPT_SHA',receipt_ref['sha256'])]:
            p=patch.object(repair,name,value);p.start();self.patches.append(p)
        new_request=b'SYNTHETIC compact resource-decision JSON with unchanged authority'
        new_ref=f.put(self.d,'HERMES_GOVERNANCE_REPAIR_REQUEST.md',new_request,True)
        q={'schema':'qf_governance_repair02_qualification_v1','complete_task_id':a.COMPLETE_TASK,
            'receiver_task_id':a.RECEIVER,'owner_source_sha256':a.OWNER_SHA,'registration_sha256':self.r['raw_sha256'],
            'request_sha256':new_ref['sha256'],'attempt_key':repair.ATTEMPT,
            'prior_session_sha256':session['sha256'],'prior_physical_sha256':physical['sha256'],
            'request_mode':'NONSTREAM','max_new_physical_requests':1,'native_sessions':1,
            'max_potential_provider_requests':2,'output_cap':repair.OUTPUT_CAP,'reserved_upper_micro_cny':repair.UPPER_MICRO_CNY,'local_concurrency':1,'automatic_retry':False,
            'manual_repair':True,'previous_remote_state':'UNKNOWN','source_qualification':self.v['governance_source_qualification']}
        self.q=q;f.put(self.d,'qualification-repair-02.json',q)
        binding=a.strict((self.d/'qualification-cap100.json').read_bytes());binding['request_sha256']=new_ref['sha256']
        raw=(json.dumps(binding)+'\n').encode()
        f.put(self.d,'qualification-cap100-repair-02.json',raw,True)
        return original
    def repair_guard(self):
        return g.BudgetGuard(self.d,(self.d/'HERMES_GOVERNANCE_REPAIR_REQUEST.md').read_bytes(),
            (self.d/'qualification-cap100-repair-02.json').read_bytes(),repair=True)
    def start(self):
        self.original_failure(); guard=self.repair_guard();guard.policy_check=lambda:True
        guard.start_execution();return guard
    def test_same_journal_append_preserves_original_and_twice_risk(self):
        self.original_failure();before=self.l.path.read_bytes();proof=repair.load(self.d,self.r)
        self.l.reserve_repair(proof);s=self.l.status()
        self.assertTrue(self.l.path.read_bytes().startswith(before));self.assertEqual(s['busy_stages'],[repair.ATTEMPT])
        self.assertEqual(s['unknown_provider_stages'],['governance'])
        self.assertEqual(s['consumed_stages'],['governance',repair.ATTEMPT]);self.assertEqual(s['reserved_or_committed_risk_micro_cny'],a.PER_SEND+repair.UPPER_MICRO_CNY)
    def test_preflight_does_not_reserve_or_create_session(self):
        self.original_failure();before=self.l.status();guard=self.repair_guard();guard.recheck();guard.ensure_business_unused()
        self.assertEqual(self.l.status(),before);self.assertFalse(guard.directory.exists())
    def test_default_execute_still_refuses_old_consumed_stage(self):
        self.original_failure()
        with self.assertRaises(RuntimeError):self.guard().start_execution()
    def test_repair_restart_or_second_session_cannot_refill(self):
        guard=self.start()
        with self.assertRaises(RuntimeError):self.repair_guard().start_execution()
        self.assertEqual(len([r for r in self.l.rows() if r['kind']=='SESSION']),2)
    def test_second_physical_send_or_auxiliary_refused(self):
        guard=self.start();guard.reserve(self.wire_request(guard))
        with self.assertRaises(RuntimeError):guard.reserve(self.wire_request(guard))
        self.assertEqual(len([r for r in self.l.rows() if r['kind']=='PHYSICAL']),2)
    def test_stream_wire_refused_before_second_physical(self):
        guard=self.start()
        with self.assertRaisesRegex(RuntimeError,'nonstream_wire'):guard.reserve(self.wire_request(guard,stream=True))
        self.assertEqual(len([r for r in self.l.rows() if r['kind']=='PHYSICAL']),1)
    def test_outbound_route_tools_output_timeout_still_guarded(self):
        guard=self.start()
        for kwargs in ({'tools':[{'function':{}}]},{'max_tokens':16385},{'stream_options':{'include_usage':True}}):
            with self.assertRaises(RuntimeError):guard.reserve(self.wire_request(guard,**kwargs))
        req=self.wire_request(guard);req.extensions['timeout']['read']=421
        with self.assertRaisesRegex(RuntimeError,'timeout'):guard.reserve(req)
        import httpx
        with self.assertRaisesRegex(RuntimeError,'final_route'):
            guard.reserve(httpx.Request('POST','https://unapproved.invalid/chat/completions',content=b'{}'))
    def test_new_stop_does_not_clear_previous_unknown_or_refund(self):
        guard=self.start();guard.reserve(self.wire_request(guard))
        self.l.terminal(repair.ATTEMPT,'COMPLETE',local_sdk_closed=True,provider_terminal_observed=True)
        s=self.l.status();self.assertEqual(s['busy_stages'],[]);self.assertEqual(s['unknown_provider_stages'],['governance'])
        self.assertEqual(s['reserved_or_committed_risk_micro_cny'],a.PER_SEND+repair.UPPER_MICRO_CNY);self.assertIsNone(s['actual_charge_micro_cny'])
    def test_second_unknown_remains_bounded_and_no_third_attempt(self):
        guard=self.start();guard.reserve(self.wire_request(guard))
        self.l.terminal(repair.ATTEMPT,'UNKNOWN',local_sdk_closed=True)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance',repair.ATTEMPT])
        with self.assertRaises(ValueError):self.l.reserve_repair(repair.load(self.d,self.r))
        with self.assertRaises(ValueError):self.reserve('cost-after-research')
    def test_no_send_startup_failure_closes_only_repair_not_prior_unknown(self):
        guard=self.start()
        def failed():raise KeyboardInterrupt('SYNTHETIC_INSTALL')
        guard.install=failed
        result=entry.run_native(g,guard)
        self.assertEqual(result['provider_requests_reserved'],0);self.assertTrue(result['local_sdk_closed'])
        self.assertEqual(result['exception_type'],'KeyboardInterrupt')
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance']);self.assertEqual(self.l.status()['busy_stages'],[])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND+repair.UPPER_MICRO_CNY)
    def test_changed_prior_original_refuses_before_reservation(self):
        self.original_failure();f.put(self.d,'native-launch-exit.json',{'returncode':0})
        with self.assertRaisesRegex(ValueError,'original_drift'):self.repair_guard()
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
    def test_missing_or_unqualified_future_repair_record_fails_closed(self):
        self.original_failure();(self.d/'qualification-repair-02.json').unlink()
        with self.assertRaises(FileNotFoundError):self.repair_guard()
    def test_wrong_concurrency_retry_request_or_source_proof_refused(self):
        self.original_failure()
        for key,value in [('max_potential_provider_requests',3),('automatic_retry',True),('local_concurrency',2),('request_sha256','f'*64)]:
            q=dict(self.q);q[key]=value;f.put(self.d,'qualification-repair-02.json',q)
            with self.assertRaises(ValueError):self.repair_guard()
        q=dict(self.q);q['source_qualification']={'file':'qualification.fixture','sha256':'f'*64}
        f.put(self.d,'qualification-repair-02.json',q)
        with self.assertRaises(ValueError):self.repair_guard()
    def test_bound_balance_deadline_or_extra_pending_stage_refused(self):
        self.original_failure();proof=repair.load(self.d,self.r)
        self.l.refresh_balance(a.PER_SEND,'a'*64)
        with self.assertRaisesRegex(ValueError,'cumulative_cap'):self.l.reserve_repair(proof)
    def test_source_mode_exact_no_prefix_or_ui_guess(self):
        obj=types.SimpleNamespace(_disable_streaming=False)
        sdk.apply_nonstream(obj);self.assertIs(obj._disable_streaming,True)
        obj._disable_streaming='true'
        with self.assertRaises(ValueError):sdk.validate_nonstream(obj)
        with self.assertRaises(ValueError):sdk.apply_nonstream(types.SimpleNamespace())
    def test_final_policy_drift_refuses_before_physical(self):
        guard=self.start();agent=types.SimpleNamespace(_disable_streaming=False)
        guard.policy_check=lambda:sdk.validate_nonstream(agent)
        with self.assertRaises(ValueError):guard.reserve(self.wire_request(guard))
        self.assertEqual(len([r for r in self.l.rows() if r['kind']=='PHYSICAL']),1)
    def test_actual_fixed_selector_and_dispatcher_choose_nonstream(self):
        root=Path(__file__).parent;ns={}
        selector=(root/'_should_stream.fixture.txt').read_text()
        exec('from __future__ import annotations\n'+selector,ns)
        agent=types.SimpleNamespace(_disable_streaming=True,api_mode='chat_completions',provider='deepseek')
        self.assertIs(ns['_should_stream'](agent),False)
        # Exact fixed dispatcher, SDK stand-in only, one actual returned object.
        ns={'bypass_chat_sdk_request_transform':lambda args,client:args}
        exec((root/'_dispatch_nonstreaming_api_request.fixture.txt').read_text(),ns)
        sent=[];returned=object()
        client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(
            create=lambda **kwargs:(sent.append(kwargs) or returned))))
        result=ns['_dispatch_nonstreaming_api_request'](agent,{'model':'deepseek-flash','stream':False},make_client=lambda reason:client)
        self.assertIs(result,returned);self.assertEqual(sent,[{'model':'deepseek-flash','stream':False}])
    def test_compact_json_stop_length_and_incomplete_distinct(self):
        for reason in ('stop','length','content_filter'):
            raw=json.dumps({'choices':[{'finish_reason':reason}],'usage':{'total_tokens':8192}}).encode()
            o=g.provider_observation(raw,http_complete=True,http_status=200)
            self.assertTrue(o['provider_request_terminal']);self.assertEqual(o['complete_provider_stop'],reason=='stop')
            self.assertFalse(g.provider_observation(raw,http_complete=False,http_status=200)['provider_request_terminal'])
    def test_repair_capture_is_private_bounded_and_original_rederived(self):
        guard=self.start();guard.reserve(self.wire_request(guard))
        raw=b'{"choices":[{"finish_reason":"stop"}],"usage":{"total_tokens":8192}}'
        self.assertEqual(b''.join(g.ObservedStream(iter([raw]),guard,200)),raw)
        self.assertTrue(g.read_provider_observation(guard.directory)['complete_provider_stop'])
        self.assertFalse((self.d/'provider-response.private').exists())
    def test_expired_registration_never_starts_repair(self):
        self.original_failure();proof=repair.load(self.d,self.r)
        self.l.registration=dict(self.r,deadline_utc='2026-01-01T00:00:00+00:00')
        with self.assertRaisesRegex(ValueError,'deadline'):self.l.reserve_repair(proof)
    def test_output_upper_recomputed_and_old_reservation_unchanged(self):
        self.assertEqual(a.PER_SEND,2162688);self.assertEqual(repair.UPPER_MICRO_CNY,2228224)
        guard=self.start();guard.reserve(self.wire_request(guard,max_tokens=16384))
        self.assertEqual(a.strict((guard.directory/'physical-send-reservation.json').read_bytes())['reserved_micro_cny'],2228224)
        self.assertEqual(a.strict((self.d/'physical-send-reservation.json').read_bytes())['reserved_micro_cny'],2162688)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],4390912)
    def test_repair_proof_drift_after_reservation_fails_before_send(self):
        guard=self.start();q=dict(self.q);q['automatic_retry']=True;f.put(self.d,'qualification-repair-02.json',q)
        with self.assertRaises(ValueError):guard.reserve(self.wire_request(guard))
        self.assertEqual(len([r for r in self.l.rows() if r['kind']=='PHYSICAL']),1)
    def test_directory_create_failure_consumes_attempt_without_sdk(self):
        self.original_failure();guard=self.repair_guard()
        with patch.object(Path,'mkdir',side_effect=OSError('SYNTHETIC_CREATE')):
            with self.assertRaises(OSError):guard.start_execution()
        self.assertIn(repair.ATTEMPT,self.l.status()['consumed_stages'])
        with self.assertRaises(RuntimeError):self.repair_guard().start_execution()
    def test_native_abi_single_fake_session_nonstream_return_and_all_artifacts(self):
        guard=self.start();guard.install=lambda:None;test=self;seen=[]
        class Agent:
            def __init__(self,**kwargs):
                seen.append(kwargs);self._disable_streaming=False;self.session_id='SYNTHETIC_REPAIR_ONLY'
                self._api_max_retries=3;self._auto_recovery_cycles=5;self._fallback_chain=[];self._fallback_model=None
                self._credential_pool=None;self.tools=[];self._client_kwargs={'max_retries':0,'timeout':1800.0}
                self.client=types.SimpleNamespace(max_retries=0,timeout=1800.0)
            def run_conversation(self,request,task_id):
                test.assertIs(self._disable_streaming,True)
                guard.reserve(test.wire_request(guard,max_tokens=seen[0]['max_tokens']))
                raw=b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}],"usage":{"completion_tokens":20}}'
                list(g.ObservedStream(iter([raw]),guard,200))
                return {'completed':True,'failed':False,'turn_exit_reason':'text_response(finish_reason=stop)',
                    'final_response':'{"decision":"SYNTHETIC_NOT_ACCEPTANCE"}'}
            def close(self):pass
        dotenv=types.ModuleType('dotenv');dotenv.load_dotenv=lambda *x,**k:None
        pkg=types.ModuleType('hermes_cli');pkg.__path__=[]
        config=types.ModuleType('hermes_cli.config');config.load_config_readonly=lambda:{'model':'deepseek-flash'}
        run=types.ModuleType('run_agent');run.AIAgent=Agent
        import os
        with patch.object(g,'ROOT',self.d),patch.object(sdk,'sources',lambda p:True),\
            patch.dict(sys.modules,{'dotenv':dotenv,'hermes_cli':pkg,'hermes_cli.config':config,'run_agent':run}),\
            patch.dict(os.environ,{'DEEPSEEK_API_KEY':'SYNTHETIC_NOT_A_CREDENTIAL'},clear=True):
            result=entry.run_native(g,guard)
        self.assertEqual(len(seen),1);self.assertEqual(seen[0]['max_tokens'],16384)
        self.assertEqual(result['status'],'GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE')
        self.assertEqual(result['provider_requests_reserved'],1);self.assertFalse(result['grant_effective'])
        for name in ('execution-native-identity.json','execution-native-result.private.json','provider-response.private',
                     'provider-observation.json','execution-terminal-cap100.json','execution-wire.raw.json'):
            self.assertTrue((guard.directory/name).is_file(),name)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],4390912)


if __name__=='__main__':unittest.main()
