"""Current original approval; hypothetical amendments are explicitly synthetic patches.
No installed SDK/Provider; policy guards exercised with filesystem and SDK doubles.
"""
import copy
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from datetime import datetime,timezone
from contextlib import redirect_stdout
from types import SimpleNamespace,ModuleType
import unittest
from unittest.mock import patch,Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import approval_contract as a
import peak_send_once as g
import native_governance_once as native
import sdk_once_policy as policy
import httpx


class PeakOnce(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.owner_raw=(ROOT/'tests/fixtures/current-owner.json').read_bytes()
        self.request=b'SYNTHETIC current t6 receiving/resource decision, no grant/trade/research'
        self.binding=dict(schema='main_governance_qualification_20261009_v2',
            authorization_scope='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',receiver_task_id=a.RECEIVER,
            currency='CNY',provider='deepseek',model='deepseek-flash',
            main_verdict='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME',
            automatic_retry=False,auto_recovery=0,concurrency=1,final_wire_sha256=None,
            request_sha256=hashlib.sha256(self.request).hexdigest())
        self.files=dict(authorization=self.owner_raw,
            cny_account=json.dumps(dict(is_available=True,balance_infos=[dict(currency='CNY',total_balance='3.00')])).encode(),
            runtime=b'SYNTHETIC_RUNTIME_NOT_QUALIFICATION',resource_binding=b'SYNTHETIC_RESOURCE_NOT_GRANT')
        for name,value in [('ROOT',self.root),('STATE',self.state)]:
            p=patch.object(g,name,value);p.start();self.addCleanup(p.stop)
        self.persist()

    def persist(self):
        for key,raw in self.files.items():
            path=self.root/key;path.write_bytes(raw);path.chmod(0o600)
            self.binding[key]=dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest())
        raw=json.dumps(self.binding,sort_keys=True).encode()
        for name,value in [('qualification-r4.json',raw),('HERMES_GOVERNANCE_REQUEST.md',self.request)]:
            p=self.state/name;p.write_bytes(value);p.chmod(0o600)
        return raw

    def guard(self,inspect=False):
        guard=g.BudgetGuard(self.state,self.request,self.persist(),inspect_only=inspect)
        guard.wall=lambda:datetime(2026,10,9,2,0,tzinfo=timezone.utc)
        guard.policy_check=lambda:None
        return guard

    def future(self,cap='2.17'):
        # ONLY test doubles: not a real approval, signature, account or send review.
        value=json.loads(self.owner_raw);value.update(total_fee_cap=cap,physical_api_requests_max=1,
            owner_response_verbatim='SYNTHETIC_NOT_OWNER_AUTHORIZATION',amends_source_sha256=a.CURRENT_OWNER_SHA256)
        raw=json.dumps(value,sort_keys=True).encode();self.files['authorization']=raw
        p=patch.object(a,'AMENDED_OWNER_SHA256',hashlib.sha256(raw).hexdigest());p.start();self.addCleanup(p.stop)
        raw_binding=self.persist()
        p=patch.object(a,'REVIEWED_SEND_QUALIFICATION_SHA256',hashlib.sha256(raw_binding).hexdigest());p.start();self.addCleanup(p.stop)
        return self.guard()

    def body(self,guard):return dict(model='deepseek-flash',max_tokens=8192,tools=[],
        messages=[dict(role='system',content='SYNTHETIC'),dict(role='user',content=guard.expected_user)])

    def wire(self,guard,value=None):
        raw=json.dumps(self.body(guard) if value is None else value,ensure_ascii=False).encode()
        request=httpx.Request('POST','https://api.deepseek.com/chat/completions',content=raw)
        request.extensions['timeout']=dict(connect=30,read=30,write=30,pool=30)
        return request

    def bind_wire(self,guard):
        request=self.wire(guard);self.binding['final_wire_sha256']=hashlib.sha256(request.read()).hexdigest()
        raw=self.persist()
        p=patch.object(a,'REVIEWED_SEND_QUALIFICATION_SHA256',hashlib.sha256(raw).hexdigest());p.start();self.addCleanup(p.stop)
        return self.guard(),request

    def test_current_original_cap_not_builder_number_or_expired_approval(self):
        self.assertEqual(hashlib.sha256(self.owner_raw).hexdigest(),a.CURRENT_OWNER_SHA256)
        self.binding['owner_cap_micro_cny']=2170000
        guard=self.guard()
        self.assertEqual(guard.approval['owner_cap_micro_cny'],1600000)
        self.assertEqual(guard.financial['reserved_micro_cny'],2162688)
        self.assertEqual(guard.financial['status'],'HELD_PEAK_RESERVATION_EXCEEDS_APPROVED_CAP')
        with self.assertRaises(RuntimeError):guard.start_execution()
        self.assertFalse((self.state/'execution-start.json').exists())

    def test_unpinned_amendment_cannot_authorize_any_amount(self):
        value=json.loads(self.owner_raw);value['total_fee_cap']='2.17'
        self.files['authorization']=json.dumps(value).encode()
        with self.assertRaisesRegex(ValueError,'unbound_owner_source'):self.guard()
        self.assertIsNone(a.AMENDED_OWNER_SHA256)
        self.assertIsNone(a.REVIEWED_SEND_QUALIFICATION_SHA256)

    def test_exact_peak_boundary_and_no_discount_tokenizer_cancel_assumption(self):
        for cap,expected in [('2.162687',False),('2.162688',True),('2.17',True)]:
            with self.subTest(cap=cap):
                guard=self.future(cap)
                self.assertEqual(guard.financial['provider_send_permitted'],expected)
                self.assertFalse(guard.financial['tokenizer_required'])
                self.assertFalse(guard.financial['discount_assumed'])
                self.assertFalse(guard.financial['server_cancellation_assumed'])

    def test_account_lower_bound_or_low_numeric_balance_cannot_cover_future(self):
        for account in [dict(currencies=['CNY'],existing_cny_balance_covers_1_60=True),
                        dict(is_available=True,balance_infos=[dict(currency='CNY',total_balance='2.16')])]:
            self.files['cny_account']=json.dumps(account).encode();guard=self.future()
            self.assertEqual(guard.financial['status'],'HELD_ACCOUNT_NOT_COVERING_APPROVED_CAP')

    def test_higher_cap_without_independent_review_stays_held(self):
        self.future()
        with patch.object(a,'REVIEWED_SEND_QUALIFICATION_SHA256',None):guard=self.guard()
        self.assertEqual(guard.financial['status'],'HELD_INDEPENDENT_SEND_QUALIFICATION_NOT_BOUND')

    def test_expiry_or_funding_scope_extension_rejected(self):
        for change in [dict(expires_at='2026-10-11T08:00:00+08:00'),dict(trading_authorized=True),
                       dict(automatic_retries=1),dict(funding='new_recharge'),dict(designated_receiver_task_id='other')]:
            value=json.loads(self.owner_raw)|change;raw=json.dumps(value).encode()
            with patch.object(a,'CURRENT_OWNER_SHA256',hashlib.sha256(raw).hexdigest()),self.assertRaises(ValueError):a.approval(raw,g.strict)
        guard=self.guard();guard.wall=lambda:a.EXPIRES
        with self.assertRaises(RuntimeError):guard.recheck()

    def test_restart_and_reserve_exception_cannot_refill(self):
        guard,request=self.bind_wire(self.future());guard.start_execution();guard.reserve(request)
        self.assertEqual(guard.sent,1)
        row=json.loads((self.state/'physical-send-reservation.json').read_text())
        self.assertEqual(row['reserved_micro_cny'],2162688);self.assertIsNone(row['actual_charge_micro_cny'])
        self.assertFalse(row['refund']);self.assertFalse(row['automatic_retry'])
        # Simulated SDK/transport exception AFTER reservation is not a refund.
        with self.assertRaisesRegex(RuntimeError,'second_send'):guard.reserve(request)
        fresh=self.guard()
        with self.assertRaises(RuntimeError):fresh.start_execution()
        with self.assertRaises(RuntimeError):fresh.reserve(request)
        self.assertEqual(row,json.loads((self.state/'physical-send-reservation.json').read_text()))

    def test_startup_failure_and_partial_fsync_do_not_get_second_session(self):
        guard=self.future();guard.start_execution()
        with self.assertRaisesRegex(RuntimeError,'business_session_consumed'):self.guard().start_execution()
        # Start preserved; failed artifact fsync creates a partial permanent fence.
        request=self.wire(guard)
        with (patch.object(g.os,'fsync',side_effect=OSError('SYNTHETIC')),
              self.assertRaises(OSError)):guard.reserve(request)
        self.assertTrue((self.state/'execution-wire.raw.json').exists())
        with self.assertRaises(RuntimeError):self.guard().reserve(request)

    def test_auxiliary_tools_fallback_output_and_changed_wire_rejected(self):
        guard,request=self.bind_wire(self.future());guard.start_execution()
        for change in [dict(model='other'),dict(tools=[{}]),dict(max_tokens=8193),dict(max_tokens=True),
                       dict(max_completion_tokens=8192),dict(n=2),dict(best_of=2),dict(reasoning_effort='max')]:
            with self.subTest(change=change),self.assertRaises(RuntimeError):guard.reserve(self.wire(guard,self.body(guard)|change))
        body=self.body(guard);body['messages'][1]['content']='SUMMARIZE '+guard.marker
        with self.assertRaisesRegex(RuntimeError,'exact_primary'):guard.reserve(self.wire(guard,body))
        body=self.body(guard);body['messages'][0]['content']='CHANGED SYSTEM'
        with self.assertRaisesRegex(RuntimeError,'final_wire_identity'):guard.reserve(self.wire(guard,body))
        self.assertEqual(guard.sent,0)

    def test_sdk_policy_drift_checked_before_reservation(self):
        guard,request=self.bind_wire(self.future());guard.start_execution()
        guard.policy_check=Mock(side_effect=ValueError('sdk_retry_drift'))
        with self.assertRaises(ValueError):guard.reserve(request)
        self.assertFalse((self.state/'physical-send-reservation.json').exists())

    def test_complete_inspection_original_and_repeat_exclusive(self):
        guard=self.guard(inspect=True)
        raw=b'{"SDK_UNSUPPORTED_BUT_CAPTURED":"SYNTHETIC"}'
        request=httpx.Request('POST','https://api.deepseek.com/chat/completions',content=raw)
        with self.assertRaises(g.old.BudgetInspectionComplete):guard.reserve(request)
        self.assertEqual((self.state/'final-wire.raw.json').read_bytes(),raw)
        self.assertEqual((self.state/'final-wire.raw.json').stat().st_mode&0o777,0o600)
        with self.assertRaises(FileExistsError):self.guard(inspect=True).reserve(request)
        self.assertEqual(guard.sent,0)

    def test_current_entry_actual_closure_held_no_sdk_and_no_secret_return(self):
        with (patch.object(native,'run_native',side_effect=AssertionError('must not start')) as sdk,
              redirect_stdout(io.StringIO()) as output):
            code=native.main(['--execute','--directory',str(self.state)])
        self.assertEqual(code,2);sdk.assert_not_called()
        text=output.getvalue();self.assertNotIn(self.request.decode(),text)
        self.assertIn('HELD_PEAK_RESERVATION_EXCEEDS_APPROVED_CAP',text)
        self.assertFalse((self.state/'execution-start.json').exists())

    def test_exit0_length_incomplete_does_not_become_complete_governance(self):
        complete=dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)')
        self.assertTrue(g.terminal_qualified(complete,dict(complete_provider_stop=True)))
        for changed in [dict(completed=False),dict(failed=True),dict(turn_exit_reason='max_iterations_reached(1/1)')]:
            self.assertFalse(g.terminal_qualified(complete|changed,dict(complete_provider_stop=True)))
        for raw in [b'',b'{"choices":[{"finish_reason":"length"}]}',b'data: {"choices":[{"finish_reason":"stop"}]}\n']:
            observation=g.provider_observation(raw)
            self.assertFalse(observation['complete_provider_stop']);self.assertIsNone(observation['actual_charge_micro_cny'])

    def test_partial_response_and_secondary_capture_exception_preserve_first(self):
        guard=self.guard();guard.monotonic_deadline=time.monotonic()+10
        first=KeyboardInterrupt('SYNTHETIC_PRIMARY')
        def stream():yield b'data: SYNTHETIC\n';raise first
        observed=g.ObservedStream(stream(),guard)
        with patch.object(g,'exclusive_bytes',side_effect=SystemExit(73)):
            try:list(observed)
            except KeyboardInterrupt as seen:self.assertIs(seen,first)
            else:self.fail('primary cancellation missing')
        self.assertEqual(guard.response_capture_error_type,'SystemExit')

    def test_installed_sdk_abi_inspect_double_private_logs_no_public_content(self):
        guard=self.guard(inspect=True);guard.install=Mock()
        calls=[]
        class FakeAgent:
            def __init__(self,**kw):
                calls.append(('init',kw));self.session_id='SYNTHETIC_SESSION'
                self.tools=[];self._api_max_retries=3;self._auto_recovery_cycles=5
                self._fallback_chain=[{}];self._fallback_model={};self._credential_pool=None
                self._client_kwargs={};self.client=SimpleNamespace(max_retries=0)
            def run_conversation(self,prompt,task_id):
                calls.append(('run',task_id,prompt))
                print('SYNTHETIC_PRIVATE_SDK_OUTPUT')
                guard.reserve(self_request(guard))
            def close(self):calls.append(('close',));print('SYNTHETIC_PRIVATE_CLOSE_OUTPUT')
        self_request=self.wire
        dotenv=ModuleType('dotenv');dotenv.load_dotenv=lambda *args,**kwargs:None
        config=ModuleType('hermes_cli.config');config.load_config_readonly=lambda:dict(model='deepseek-flash')
        run_agent=ModuleType('run_agent');run_agent.AIAgent=FakeAgent
        parent=ModuleType('hermes_cli');parent.__path__=[]
        with (patch.dict(sys.modules,{'dotenv':dotenv,'hermes_cli':parent,'hermes_cli.config':config,'run_agent':run_agent}),
              patch.object(policy,'sources',return_value=True),redirect_stdout(io.StringIO()) as public):
            result=native.run_native(g,guard,True)
        self.assertEqual(result['status'],'INSPECTED_FULL_FINAL_WIRE_NO_PROVIDER_SEND')
        self.assertEqual(result['provider_requests_reserved'],0)
        self.assertFalse(result['grant_effective'])
        self.assertEqual(public.getvalue(),'')
        self.assertNotIn('SYNTHETIC_PRIVATE',json.dumps(result))
        self.assertIn('SYNTHETIC_PRIVATE_SDK_OUTPUT',(self.state/'inspection-stdout.private').read_text())
        self.assertEqual(calls[1][1],a.RECEIVER)
        self.assertEqual(len([x for x in calls if x[0]=='init']),1)
        self.assertEqual(len([x for x in calls if x[0]=='run']),1)
        self.assertEqual(calls[-1],('close',))
        business=json.loads((self.state/'business-session-reservation.json').read_text())
        self.assertEqual(business['mode'],'INSPECT_ONLY')
        self.assertEqual(business['consumption_identity_sha256'],a.CURRENT_OWNER_SHA256)
        # A later real higher cap/amendment would not refill this SDK session.
        with self.assertRaisesRegex(RuntimeError,'business_session_consumed'):self.future().start_execution()
        with self.assertRaisesRegex(RuntimeError,'business_session_consumed'):
            self.guard(inspect=True).reserve_business_session(True)

    def test_same_execution_session_final_wire_profile_no_fixture_equality_claim(self):
        guard=self.future();guard.start_execution()
        request=self.wire(guard)
        guard.reserve(request)
        self.assertEqual((self.state/'execution-wire.raw.json').read_bytes(),request.read())
        self.assertEqual(guard.sent,1)
        self.assertFalse((self.state/'final-wire.raw.json').exists())
        with self.assertRaisesRegex(RuntimeError,'business_session_consumed'):
            self.guard().reserve_business_session(False)

    def test_native_exception_terminal_keeps_unknown_charge_and_no_second_spawn(self):
        guard,request=self.bind_wire(self.future());guard.start_execution();guard.reserve(request)
        guard.install=Mock();calls=[]
        class FakeAgent:
            def __init__(self,**kw):
                calls.append('init');self.session_id='SYNTHETIC_SESSION';self.tools=[]
                self._api_max_retries=3;self._auto_recovery_cycles=0
                self._fallback_chain=[];self._fallback_model=None;self._credential_pool=None
                self._client_kwargs={};self.client=SimpleNamespace(max_retries=0)
            def run_conversation(self,*args,**kwargs):
                calls.append('run');raise RuntimeError('SYNTHETIC_SECRET_ERROR_NOT_PUBLIC')
            def close(self):calls.append('close');raise SystemExit(73)
        dotenv=ModuleType('dotenv');dotenv.load_dotenv=lambda *a,**kw:None
        config=ModuleType('hermes_cli.config');config.load_config_readonly=lambda:dict(model='deepseek-flash')
        run_agent=ModuleType('run_agent');run_agent.AIAgent=FakeAgent
        parent=ModuleType('hermes_cli');parent.__path__=[]
        with (patch.dict(sys.modules,{'dotenv':dotenv,'hermes_cli':parent,'hermes_cli.config':config,'run_agent':run_agent}),
              patch.object(policy,'sources',return_value=True)):
            result=native.run_native(g,guard,False)
        self.assertEqual(result['exception_type'],'RuntimeError')
        self.assertEqual(result['close_exception_type'],'SystemExit')
        self.assertEqual(result['provider_requests_reserved'],1)
        self.assertIsNone(result['actual_charge_micro_cny'])
        self.assertFalse(result['automatic_retry']);self.assertEqual(calls,['init','run','close'])
        self.assertNotIn('SYNTHETIC_SECRET_ERROR',json.dumps(result))
        with self.assertRaises(RuntimeError):self.guard().start_execution()


if __name__=='__main__':unittest.main(verbosity=2)
