"""Only official optional-usage response shapes; synthetic, no SDK/egress."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
import controlled_once as C
import sdk_call as S

R1=Path(os.environ.get('QF_ONCE_R1','/workspace/source24-controlled-call-r1-20261007'))
R2=Path(os.environ.get('QF_ONCE_R2','/workspace/source24-controlled-call-r2-20261007'))
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
assert C.sha((R1/'test_controlled_once.py').read_bytes())=='49bd690ff09daad7eb5ab7b97f887116ad60ee7b30e69a415fb39400db63d67c'
F=load('unchanged_r1_helpers_only_r3',R1/'test_controlled_once.py')
OLD_S=load('frozen_r2_observer_baseline',R2/'sdk_call.py')

def prohibit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system'):
        raise RuntimeError('R3_SYNTHETIC_EGRESS_FORBIDDEN:'+event)
sys.addaudithook(prohibit)

def decision():
    return dict(target_sha256=C.TARGET_SHA,classification='REQUIRES_NEW_ACCEPTANCE',
        reasons=['Changed source requires new independent acceptance.'],missing_real_inputs=['Actual resource ledger'],
        resource_applicability=dict(status='UNKNOWN',reasons=['No real remaining-resource record supplied.']))
def response():
    return dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(decision())))],
        usage=dict(completion_tokens=37))
def reservation():
    raw=F.wire_request().read()
    return dict(claim=C.RUN,request_body_sha256=C.sha(raw),request_output_contract=C.request_output_contract(raw),
        binding=dict(role_receipt_sha256=C.sha(b'SYNTHETIC_ROLE_NOT_AUTHORIZATION')))
def invoke(observed,res=None):
    r=reservation() if res is None else res
    observed=dict(observed,request_body_sha256=r['request_body_sha256'])
    return S.final_event(dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)'),
        [observed],types.SimpleNamespace(reservation=r),'SYNTHETIC_SESSION')

class OptionalUsage(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_r2_optional_details_false_negative_reproduced_r3_compatible(self):
        raw=C.encoded(response()).encode();old=OLD_S.provider_observation(raw);r=reservation()
        self.assertEqual(old['charged_output_tokens'],37);self.assertIsNone(old['reasoning_tokens'])
        self.assertFalse(old['complete_charged_output_observed'])
        old['request_body_sha256']=r['request_body_sha256']
        self.assertEqual(OLD_S.final_event(dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)'),
            [old],types.SimpleNamespace(reservation=r),'SYNTHETIC_SESSION')[1],2)
        observation=S.provider_observation(raw);e,code=invoke(observation)
        self.assertEqual(code,0);self.assertEqual(e['charged_output_tokens'],37)
        self.assertIsNone(e['reasoning_tokens']);self.assertEqual(e['reasoning_tokens_status'],'UNKNOWN')
        self.assertTrue(e['complete_charged_output_observed']);self.assertFalse(e['acceptance']);self.assertIsNone(e['actual_cost'])
        self.assertEqual(observation['response_body_sha256'],C.sha(raw))
    def test_absent_details_or_absent_field_or_observed_zero(self):
        for details in ('ABSENT',{},dict(reasoning_tokens=0)):
            for content in ('ABSENT',None,''):
                with self.subTest(details=details,content=content):
                    v=response()
                    if details!='ABSENT':v['usage']['completion_tokens_details']=details
                    if content!='ABSENT':v['choices'][0]['message']['reasoning_content']=content
                    e,code=invoke(S.provider_observation(C.encoded(v).encode()));self.assertEqual(code,0)
                    if details in ('ABSENT',{}):
                        self.assertIsNone(e['reasoning_tokens']);self.assertEqual(e['reasoning_tokens_status'],'UNKNOWN')
                    else:self.assertEqual(e['reasoning_tokens'],0);self.assertEqual(e['reasoning_tokens_status'],'OBSERVED')
    def test_missing_total_or_invalid_or_over_cap_refused(self):
        for total in ('ABSENT',None,True,False,'37',37.0,-1,8193):
            with self.subTest(total=total):
                v=response()
                if total=='ABSENT':v['usage'].pop('completion_tokens')
                else:v['usage']['completion_tokens']=total
                o=S.provider_observation(C.encoded(v).encode());e,code=invoke(o)
                self.assertEqual(code,2);self.assertFalse(e['charged_output_complete']);self.assertIsNone(e['actual_cost'])
        r=reservation();r['request_output_contract']['max_tokens']=36
        self.assertEqual(invoke(S.provider_observation(C.encoded(response()).encode()),r)[1],2)
    def test_present_nonzero_or_malformed_breakdown_not_absent(self):
        for details in (None,False,[],1,'details',dict(reasoning_tokens=None),dict(reasoning_tokens=False),
            dict(reasoning_tokens=0.0),dict(reasoning_tokens='0'),dict(reasoning_tokens={}),dict(reasoning_tokens=1),dict(reasoning_tokens=-1)):
            with self.subTest(details=details):
                v=response();v['usage']['completion_tokens_details']=details
                o=S.provider_observation(C.encoded(v).encode());e,code=invoke(o)
                self.assertEqual(code,2);self.assertIsNotNone(e['charged_output_error'])
                if type(details) is dict:self.assertEqual(o['reasoning_tokens'],details['reasoning_tokens'])
    def test_contradictory_or_wrong_type_reasoning_content_refused(self):
        for content in ('reasoning',' ',False,[],{}):
            with self.subTest(content=content):
                v=response();v['choices'][0]['message']['reasoning_content']=content
                e,code=invoke(S.provider_observation(C.encoded(v).encode()));self.assertEqual(code,2)
                self.assertIn('reasoning_content',e['charged_output_error'])
    def test_optional_detail_needs_bound_nonthinking_request(self):
        o=S.provider_observation(C.encoded(response()).encode())
        for contract in (None,{},dict(thinking_type='enabled',reasoning_effort=None,max_tokens=8192),
                         dict(thinking_type='disabled',reasoning_effort='high',max_tokens=8192)):
            r=reservation();r['request_output_contract']=contract
            self.assertEqual(invoke(o,r)[1],2)
        r=reservation();wrong=dict(o,request_body_sha256='0'*64)
        result=dict(completed=True,failed=False,turn_exit_reason='text_response(finish_reason=stop)')
        self.assertEqual(S.final_event(result,[wrong],types.SimpleNamespace(reservation=r),'SYNTHETIC_SESSION')[1],2)
    def test_sdk_collect_share_optional_and_negative_verdict_preserve_spent(self):
        cases=[('absent',response(),True),('reasoning',response(),False),('total_missing',response(),False),
               ('malformed',response(),False),('content',response(),False)]
        cases[1][1]['usage']['completion_tokens_details']=dict(reasoning_tokens=2)
        cases[2][1]['usage'].pop('completion_tokens')
        cases[3][1]['usage']['completion_tokens_details']=False
        cases[4][1]['choices'][0]['message']['reasoning_content']='contradictory reasoning'
        for name,value,expected in cases:
            with self.subTest(name=name):
                d=self.root/name;d.mkdir();db=d/'fixture.db';F.create(db)
                with C.exact_dispatch_lock(db) as fd:
                    once=F.open_once(db,fd);self.addCleanup(once.conn.close)
                    original=F.load('exact952_usage_r3',F.GUARD)
                    guard=C.guard_class(original,once,b'synthetic exact prompt')(d)
                    guard.reserve(F.wire_request())
                    o=S.provider_observation(C.encoded(value).encode());e,code=invoke(o,guard.reservation)
                    self.assertEqual(code,0 if expected else 2)
                    capture=F.load('original_capture_optional_r3',F.CAPTURE)
                    args=capture.arguments(['run','--state-dir',str(d/'capture'),'--task-id',C.TASK,
                        '--source-id',C.TARGET_SHA,'--run-id',C.RUN,'--attempt-id',C.OWNER,'--authorization-ref',C.OWNER,
                        '--timeout','150','--','SYNTHETIC_NOT_EXECUTED'])
                    with capture.locked_run(args) as (binding,key,run):
                        attempt,manifest=capture.reserve(args,binding,key,run)
                        stdout=(C.encoded(e)+'\n').encode();(attempt/'stdout.raw').write_bytes(stdout);(attempt/'stderr.raw').write_bytes(b'')
                        # Even external exit0 cannot bypass the common predicate.
                        capture.write_json(attempt/'execution.json',dict(origin='run',native_exit_code=0,reason='exited',raw_complete=True,wrapper_signal=None,error=None))
                        args.mode='collect';first=once.collect_verified(capture,args,attempt)
                        self.assertEqual(first['phase'],'CAPTURED_AWAITING_ORIGINAL_CONSUMER' if expected else 'FAILED_OR_UNKNOWN_NO_RETRY')
                        self.assertEqual(once.collect_verified(capture,args,attempt),first)
                        self.assertEqual((attempt/'stdout.raw').read_bytes(),stdout)
                        self.assertEqual(once.task()['status'],'blocked');self.assertEqual(len(once.events()),3)
                        with self.assertRaisesRegex(ValueError,'owner_used'):once.reserve_request(F.wire_request().read())

if __name__=='__main__':unittest.main(verbosity=2)
