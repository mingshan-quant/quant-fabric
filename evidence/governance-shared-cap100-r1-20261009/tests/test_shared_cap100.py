"""Synthetic private state and fake HTTP requests only; no SDK/business sessions."""
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

RUNTIME=Path(__file__).resolve().parents[1]/'runtime'
sys.path.insert(0,str(RUNTIME))
import task_authority as a
from task_ledger import Ledger
import shared_peak_send as g
import native_governance_shared as entry


def put(directory,name,v,raw=False):
    b=v if raw else (json.dumps(v,allow_nan=False)+'\n').encode()
    p=directory/name;p.write_bytes(b);p.chmod(0o600)
    return {'file':name,'sha256':hashlib.sha256(b).hexdigest()}


def attempt_reserve(path,r,stage,q):
    try:Ledger(Path(path),r).reserve_session(stage,'1'*64,'synthetic-process');q.put('RESERVED')
    except ValueError:q.put('HELD')


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.d=Path(self.temp.name);self.d.chmod(0o700)
        self.owner=b'SYNTHETIC_SOURCE_NOT_OWNER_ACCEPTANCE\n'
        self.patches=[patch.object(a,'OWNER_SHA',hashlib.sha256(self.owner).hexdigest()),patch.object(a,'OWNER_BYTES',len(self.owner)),
                      patch.object(a,'STATE',self.d),patch.object(g,'STATE',self.d)]
        for p in self.patches:p.start()
        now=datetime.now(timezone.utc)
        owner=put(self.d,'owner.fixture',self.owner,True)
        account=put(self.d,'account.fixture',{'is_available':True,'balance_infos':[{'currency':'CNY','total_balance':'85.88'}]})
        proof=put(self.d,'qualification.fixture',{'synthetic':True,'acceptance':False})
        self.v={'schema':'qf_complete_task_budget_registration_v1','complete_task_id':a.COMPLETE_TASK,'receiver_task_id':a.RECEIVER,
            'owner':owner,'account':account,'account_observed_utc':(now-timedelta(seconds=30)).isoformat(),
            'resource_ceiling_micro_cny':100000000,'deadline_utc':(now+timedelta(hours=1)).isoformat(),
            'recorded_utc':now.isoformat(),'opening_risks':[], 'historical_unknown_refs':[proof],
            'all_task_cost_channels_bound':True,'coverage_evidence':proof,
            'governance_source_qualification':proof,'resource_binding':proof}
        self.save();self.r=a.registration(self.d);self.l=Ledger(self.d,self.r);self.l.initialize()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def save(self):put(self.d,'task-budget-registration.json',self.v)
    def reserve(self,stage='governance'):return self.l.reserve_session(stage,'1'*64,'synthetic-test')
    def guard(self):
        request=b'SYNTHETIC tool-free receiving decision only';put(self.d,'HERMES_GOVERNANCE_REQUEST.md',request,True)
        b={'schema':'main_governance_qualification_shared_cap100_v1',
           'authorization_scope':'CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY','receiver_task_id':a.RECEIVER,
           'currency':'CNY','provider':'deepseek','model':'deepseek-flash',
           'main_verdict':'VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE','automatic_retry':False,
           'auto_recovery':0,'concurrency':1,'request_sha256':hashlib.sha256(request).hexdigest(),
           'registration_sha256':self.r['raw_sha256'],'runtime':self.v['governance_source_qualification'],
           'resource_binding':self.v['resource_binding'],'final_wire_sha256':None}
        raw=(json.dumps(b)+'\n').encode();put(self.d,'qualification-cap100.json',raw,True)
        guard=g.BudgetGuard(self.d,request,raw);guard.policy_check=lambda:True
        return guard
    def wire_request(self,guard,**changes):
        import httpx
        body={'model':'deepseek-flash','messages':[{'role':'system','content':'synthetic system'},
            {'role':'user','content':guard.expected_user}],'max_tokens':8192,'tools':[],'stream':False}
        body.update(changes)
        return httpx.Request('POST','https://api.deepseek.com/chat/completions',content=json.dumps(body).encode(),
            extensions={'timeout':{'connect':30,'read':420,'write':420,'pool':30}})
    def test_balance_below_100_is_valid_and_registration_can_follow_snapshot(self):
        self.assertEqual(self.l.status()['remaining_micro_cny'],85880000)
    def test_1_60_not_a_hidden_gate(self):
        self.reserve();self.assertEqual(self.l.status()['remaining_micro_cny'],85880000-a.PER_SEND)
    def test_journal_replay_no_second_session(self):
        self.reserve();other=Ledger(self.d,self.r)
        with self.assertRaisesRegex(ValueError,'global_concurrency'):other.reserve_session('governance','1'*64,'restart')
    def test_terminal_retains_risk_and_stage_never_refills(self):
        self.reserve();self.l.terminal('governance','HELD',local_sdk_closed=True)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
        with self.assertRaisesRegex(ValueError,'stage_consumed'):self.reserve()
    def test_provider_unknown_cannot_release_concurrency(self):
        self.reserve();self.l.physical('governance','2'*64)
        for status in ('UNKNOWN','HELD','COMPLETE'):
            with self.assertRaisesRegex(ValueError,'inflight'):self.l.terminal('governance',status,local_sdk_closed=True)
        self.assertEqual(self.l.status()['busy_stages'],['governance'])
    def test_observed_provider_terminal_keeps_charge_unknown_and_risk(self):
        self.reserve();self.l.physical('governance','2'*64)
        self.l.terminal('governance','COMPLETE',local_sdk_closed=True,provider_terminal_observed=True)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
        self.assertIsNone(self.l.status()['actual_charge_micro_cny'])
    def test_three_forward_stages_one_cap(self):
        for stage in a.STAGES:
            self.reserve(stage);self.l.terminal(stage,'HELD',local_sdk_closed=True)
        self.assertEqual(self.l.status()['remaining_micro_cny'],85880000-3*a.PER_SEND)
    def test_external_channels_cumulative_and_dedup(self):
        self.l.external('prior-agent',80000000,'3'*64)
        with self.assertRaisesRegex(ValueError,'external_replay'):self.l.external('prior-agent',1,'3'*64)
        self.reserve();self.l.terminal('governance','HELD',local_sdk_closed=True)
        with self.assertRaisesRegex(ValueError,'cumulative'):self.l.external('other-agent',4000000,'4'*64)
    def test_unknown_history_never_zeroed_and_opening_risk_counts(self):
        v=dict(self.r,opening_risk_micro_cny=3000000)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);p.chmod(0o700);l=Ledger(p,v);l.initialize()
            self.assertEqual(l.status()['reserved_or_committed_risk_micro_cny'],3000000)
            self.assertIsNone(l.status()['actual_charge_micro_cny'])
    def test_cap_cannot_reset_by_registration_edit(self):
        r=dict(self.r,raw_sha256='9'*64)
        with self.assertRaisesRegex(ValueError,'no_reset'):Ledger(self.d,r).status()
    def test_balance_refresh_never_increases_cap(self):
        self.l.refresh_balance(10000000,'4'*64);self.l.refresh_balance(20000000,'5'*64)
        self.assertEqual(self.l.status()['ceiling_micro_cny'],10000000)
    def test_refresh_below_unsettled_risk_rejected(self):
        self.reserve()
        with self.assertRaisesRegex(ValueError,'retained_risk'):self.l.refresh_balance(1,'4'*64)
    def test_partial_journal_remains_unknown(self):
        with self.l.path.open('ab') as f:f.write(b'{')
        with self.assertRaisesRegex(ValueError,'partial_journal_unknown'):self.l.status()
    def test_two_processes_one_global_claim(self):
        q=multiprocessing.Queue();ps=[multiprocessing.Process(target=attempt_reserve,args=(str(self.d),self.r,s,q)) for s in a.STAGES[:2]]
        for p in ps:p.start()
        for p in ps:p.join(5);self.assertEqual(p.exitcode,0)
        self.assertEqual(sorted([q.get(timeout=2),q.get(timeout=2)]),['HELD','RESERVED'])
    def test_expiry_not_old_1_60_expiry_and_deadline_fails_closed(self):
        self.l.registration=dict(self.r,deadline_utc=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat())
        with self.assertRaisesRegex(ValueError,'deadline'):self.reserve()
    def test_missing_coverage_or_wrong_owner_fail_closed(self):
        self.v['all_task_cost_channels_bound']=False;self.save()
        with self.assertRaisesRegex(ValueError,'coverage'):a.registration(self.d)
        self.v['all_task_cost_channels_bound']=True;self.v['owner']['sha256']='a'*64;self.save()
        with self.assertRaises(ValueError):a.registration(self.d)
    def test_duplicate_nonfinite_and_bool_cap_rejected(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}'):
            with self.assertRaises(ValueError):a.strict(raw)
        self.v['resource_ceiling_micro_cny']=True;self.save()
        with self.assertRaises(ValueError):a.registration(self.d)
    def test_symlink_or_hardlink_source_rejected(self):
        p=self.d/'bad.fixture';p.symlink_to(self.d/'owner.fixture')
        with self.assertRaises(ValueError):a.read(p)
        p.unlink();os.link(self.d/'owner.fixture',p)
        with self.assertRaises(ValueError):a.read(p)
    def test_stale_balance_requires_fresh_actual_record(self):
        self.v['account_observed_utc']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat();self.save()
        with self.assertRaisesRegex(ValueError,'freshness'):a.registration(self.d)
        r=a.registration(self.d,require_fresh=False)
        with self.assertRaisesRegex(ValueError,'stale'):a.fresh_balance(self.d,r)
        put(self.d,'balance-refresh.json',{'schema':'qf_cny_balance_refresh_v1','complete_task_id':a.COMPLETE_TASK,
            'account':self.v['account'],'observed_utc':datetime.now(timezone.utc).isoformat()})
        self.assertEqual(a.fresh_balance(self.d,r)[0],85880000)
    def test_guard_final_wire_reserves_once_and_restart_refuses(self):
        guard=self.guard();guard.start_execution();guard.reserve(self.wire_request(guard))
        self.assertEqual(guard.sent,1)
        with self.assertRaisesRegex(RuntimeError,'second_send'):guard.reserve(self.wire_request(guard))
        with self.assertRaises(RuntimeError):self.guard().start_execution()
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),1)
    def test_wrong_route_tools_output_auxiliary_timeout_reject_no_physical(self):
        guard=self.guard();guard.start_execution()
        cases=[self.wire_request(guard,tools=[{'type':'function'}]),self.wire_request(guard,max_tokens=8193),
               self.wire_request(guard,messages=[{'role':'system','content':'x'},{'role':'user','content':'aux'}])]
        wrong=self.wire_request(guard);wrong.url=__import__('httpx').URL('https://example.invalid/chat/completions');cases.append(wrong)
        slow=self.wire_request(guard);slow.extensions['timeout']['read']=421;cases.append(slow)
        for request in cases:
            with self.assertRaises(RuntimeError):guard.reserve(request)
        self.assertEqual(guard.sent,0);self.assertFalse(any(r['kind']=='PHYSICAL' for r in self.l.rows()))
    def test_crash_after_journal_physical_never_retry_or_refund(self):
        guard=self.guard();guard.start_execution()
        original=g.exclusive
        def fail(directory,name,value):
            if name=='physical-send-reservation.json':raise KeyboardInterrupt('SYNTHETIC')
            return original(directory,name,value)
        with patch.object(g,'exclusive',fail):
            with self.assertRaises(KeyboardInterrupt):guard.reserve(self.wire_request(guard))
        self.assertEqual(guard.sent,0)
        self.assertTrue(any(r['kind']=='PHYSICAL' for r in self.l.rows()))
        with self.assertRaises(RuntimeError):self.guard().start_execution()
    def test_no_business_inspection_cli(self):
        with self.assertRaises(SystemExit):entry.main(['--inspect-request','--directory',str(self.d)])
    def test_provider_length_or_sdk_incomplete_never_complete(self):
        raw=b'{"choices":[{"finish_reason":"length"}]}'
        observation=g.provider_observation(raw)
        self.assertFalse(g.terminal_qualified({'completed':True,'failed':False,'turn_exit_reason':'stop'},observation))
        self.assertFalse(g.terminal_qualified({'completed':False,'failed':False,'turn_exit_reason':'max_iterations_reached(1/1)'},{'complete_provider_stop':True}))
    def test_real_cli_preflight_and_status_do_not_construct_sdk_session(self):
        self.guard()
        for mode in ('--register-budget','--preflight','--status','--refresh-balance'):
            self.assertEqual(entry.main([mode,'--directory',str(self.d)]),0)
        self.assertFalse((self.d/'sdk-start-r4.json').exists())
        self.assertEqual(self.l.status()['consumed_stages'],[])
        self.assertNotIn('run_agent',sys.modules)
    def test_request_or_qualification_drift_before_send_is_rejected(self):
        guard=self.guard();guard.start_execution()
        put(self.d,'HERMES_GOVERNANCE_REQUEST.md',b'changed',True)
        with self.assertRaisesRegex(RuntimeError,'request_drift'):guard.reserve(self.wire_request(guard))
        self.assertFalse(any(r['kind']=='PHYSICAL' for r in self.l.rows()))
    def test_refreshed_balance_blocks_new_cost_stage(self):
        self.reserve();self.l.terminal('governance','HELD',local_sdk_closed=True)
        self.l.refresh_balance(a.PER_SEND,'4'*64)
        with self.assertRaisesRegex(ValueError,'cumulative'):self.reserve('cost-after-research')
    def test_own_future_decision_or_signature_is_not_a_registration_field(self):
        self.assertEqual(set(self.v),{'schema','complete_task_id','receiver_task_id','owner','account',
            'account_observed_utc','resource_ceiling_micro_cny','deadline_utc','recorded_utc','opening_risks',
            'historical_unknown_refs','all_task_cost_channels_bound','coverage_evidence',
            'governance_source_qualification','resource_binding'})
        self.assertNotIn('future_signature',self.v)


if __name__=='__main__':unittest.main(verbosity=2)
