"""Selected offline tests. No hooks, SDK, native process, provider or real grant."""
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import cost_preparation as C
import quote_guard_bridge as B

WRAPPER = Path(os.environ.get('QF_COST_TEST_WRAPPER', '/workspace/engineering-adapter-r1/originals/outbound_budget.py'))
ADAPTER = Path(os.environ.get('QF_COST_TEST_ADAPTER', '/workspace/sdk-finance-held-r2/engineering_adapter.py'))
KERNEL = Path(os.environ.get('QF_COST_TEST_KERNEL', '/workspace/engineering-adapter-r1/originals/v8_canonical_kernel.py'))
ADAPTER_SHA = '2be73f70322e2747ffe439e37b271ffd8037b1c8b366e66949bd13e677142281'
KERNEL_SHA = '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
NOW = datetime(2026, 10, 5, 15, 35, 0, tzinfo=timezone.utc)

def load(path, digest, name):
    if C.sha(path.read_bytes()) != digest: raise ValueError('TEST_DEPENDENCY_SOURCE_DRIFT')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

def fixture(synthetic=True):
    material = 'SYNTHETIC ONLY: 治理请求示例，不是授权。'.encode()
    intent = dict(schema='quant-fabric/governance-cost-intent/1',
        purpose='INITIAL_GOVERNANCE_PREPARATION_ONLY', consumer='cloud-hub-01 / Hermes',
        task_id='SYNTHETIC_COST_TEST' if synthetic else 'ACTUAL_PREPARATION_NOT_DISPATCH',
        source_id='SYNTHETIC_SOURCE', source_description='explicit parser/arithmetic fixture only',
        economic_execution=False, automatic_retry=False, provider='deepseek', model='deepseek-flash',
        currency='CNY', reasoning_effort='high', request_endpoint='https://api.deepseek.com/chat/completions',
        material_identity=dict(size_bytes=len(material), sha256=C.sha(material)),
        not_before=NOW.isoformat(), expires_at=(NOW+timedelta(seconds=150)).isoformat(),
        margin_basis_points=1000, rounding_quantum_cny='0.01', synthetic_test_only=synthetic,
        limits=dict(maximum_actual_requests=1, parallel=1, maximum_tool_calls=0,
                    retry_sends=0, recovery_sends=0, fallback_sends=0, auxiliary_sends=0,
                    wall_seconds=150, output_parameter_cap=8192, material_bytes_cap=27000,
                    final_body_bytes_cap=131072))
    body = C.encoded(dict(model='deepseek-flash', reasoning_effort='high', max_tokens=8192,
        messages=[dict(role='user',content=material.decode()+'\nGOVERNANCE_REQUEST_SHA256:'+C.sha(material))]))
    tariff = C.encoded(dict(schema='quant-fabric/observed-provider-tariff/1',
        source_url=C.TARIFF_URL, source_kind='OFFICIAL_PAGE_DERIVED_EXTRACT',
        model=C.MODEL, served_version=C.VERSION, currency='CNY', unit_tokens=1000000,
        observed_at='2026-10-05T15:20:42+00:00', uncached_peak_input='2', peak_output='8',
        provider_rate_lock=None, financial_authorization=False))
    return material, body, intent, tariff

class Preparation(unittest.TestCase):
    def packet(self, synthetic=True):
        m,b,i,t = fixture(synthetic)
        return (m,b,i,t,C.prepare(m,b,i,t,NOW,billing_profile='SYNTHETIC_BYTE_TOKEN_MODEL_ONLY' if synthetic else None))
    def test_real_preparation_keeps_amount_and_cost_unknown(self):
        m,b,i,t,p=self.packet(False)
        C.verify_packet(p,b,i,t,NOW,m)
        self.assertEqual(p['status'],'HELD_NO_RELIABLE_BILLABLE_BOUND')
        for k in ('billable_input_tokens_upper','billable_output_tokens_upper','reliable_total_cny_ceiling','actual_cost'):
            self.assertIsNone(p[k])
        self.assertEqual(p['actual_cost_status'],'UNKNOWN')
        self.assertFalse(p['provider_permission']); self.assertFalse(p['claim_created'])
        self.assertEqual(len(p['missing']),5)
    def test_synthetic_arithmetic_is_not_reliable_provider_ceiling(self):
        m,b,i,t,p=self.packet()
        raw=(Decimal(len(b))*2+Decimal(8192)*8)/1000000
        self.assertEqual(Decimal(p['synthetic_arithmetic']['unrounded_cny']),raw)
        self.assertEqual(p['synthetic_arithmetic']['rounded_cny'],'0.08')
        self.assertIsNone(p['reliable_total_cny_ceiling']); self.assertFalse(p['live_billing_verified'])
    def test_unqualified_profile_or_real_task_cannot_use_synthetic(self):
        m,b,i,t=fixture(False)
        for profile in ('CALLER_VERIFIED','SYNTHETIC_BYTE_TOKEN_MODEL_ONLY', {'input_tokens':100,'verified':True}):
            with self.subTest(profile=profile),self.assertRaisesRegex(ValueError,'billing_profile_unqualified'):
                C.prepare(m,b,i,t,NOW,billing_profile=profile)
    def test_recomputed_packet_checksum_does_not_authorize_changes(self):
        m,b,i,t,p=self.packet()
        for k,v in [('provider_permission',True),('task_id','OTHER'),('limits',{}),('expires_at',(NOW+timedelta(days=1)).isoformat()),
                    ('actual_cost','0'),('reliable_total_cny_ceiling','2.07'),('billable_input_tokens_upper',1)]:
            q=copy.deepcopy(p);q[k]=v;q['packet_sha256']=C.sha(C.encoded({a:z for a,z in q.items() if a!='packet_sha256'}))
            with self.subTest(field=k),self.assertRaisesRegex(ValueError,'prepared_packet_or_source_drift'):
                C.verify_packet(q,b,i,t,NOW,m)
    def test_source_or_final_serialized_bytes_drift(self):
        m,b,i,t,p=self.packet()
        for changed_m,changed_b in [(m+b'x',b),(m,b+b' '),(m,b.replace('治理'.encode(),'伪造'.encode()))]:
            with self.subTest(),self.assertRaises(ValueError):C.verify_packet(p,changed_b,i,t,NOW,changed_m)
    def test_expired_not_before_and_overlong_window(self):
        m,b,i,t=fixture()
        for when in (NOW-timedelta(microseconds=1),NOW+timedelta(seconds=150)):
            with self.assertRaisesRegex(ValueError,'finite_request_window'):C.prepare(m,b,i,t,when)
        i['expires_at']=(NOW+timedelta(seconds=151)).isoformat()
        with self.assertRaisesRegex(ValueError,'finite_request_window'):C.prepare(m,b,i,t,NOW)
    def test_timezone_and_bool_limit_are_rejected(self):
        m,b,i,t=fixture();i['not_before']='2026-10-05T15:35:00'
        with self.assertRaisesRegex(ValueError,'time_zone'):C.prepare(m,b,i,t,NOW)
        for key in ('maximum_actual_requests','parallel','maximum_tool_calls','output_parameter_cap'):
            m,b,i,t=fixture();i['limits'][key]=True
            with self.subTest(key=key),self.assertRaises(ValueError):C.prepare(m,b,i,t,NOW)
    def test_retries_recovery_fallback_auxiliary_are_not_extra_budget(self):
        for key in ('retry_sends','recovery_sends','fallback_sends','auxiliary_sends'):
            m,b,i,t=fixture();i['limits'][key]=1
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'no_additional_sends'):C.prepare(m,b,i,t,NOW)
    def test_duplicate_nan_and_invalid_utf8(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'\xff'):
            with self.subTest(raw=raw),self.assertRaises((ValueError,UnicodeError)):C.object_from(raw)
    def test_output_aliases_and_parameter_drift(self):
        m,b,i,t=fixture();base=C.object_from(b)
        for change in ({'max_tokens':True},{'max_tokens':8193},{'max_completion_tokens':8192},{'max_output_tokens':8192},
                       {'n':2},{'n':True},{'reasoning_effort':'max'}):
            changed=dict(base,**change)
            with self.subTest(change=change),self.assertRaises(ValueError):C.prepare(m,C.encoded(changed),i,t,NOW)
        base.pop('max_tokens');base['max_completion_tokens']=8192
        self.assertEqual(C.prepare(m,C.encoded(base),i,t,NOW)['output_parameter_cap'],8192)
    def test_tools_multimodal_missing_marker_and_wrong_model(self):
        m,b,i,t=fixture();base=C.object_from(b)
        for change in ({'tools':[{}]},{'functions':[{}]},{'model':'OTHER'},
                       {'messages':[{'role':'user','content':[{'type':'text','text':'marker'}]}]},
                       {'messages':[{'role':'user','content':'unbound'}]}):
            with self.subTest(change=change),self.assertRaises(ValueError):C.prepare(m,C.encoded(dict(base,**change)),i,t,NOW)
    def test_exact_utf8_material_and_final_body_boundary(self):
        m,b,i,t=fixture();m=('界'*9000).encode();i['material_identity']={'size_bytes':27000,'sha256':C.sha(m)}
        v=C.object_from(b);v['messages'][0]['content']='GOVERNANCE_REQUEST_SHA256:'+C.sha(m)
        b=C.encoded(v);C.prepare(m,b,i,t,NOW)
        i['material_identity']={'size_bytes':27003,'sha256':C.sha(m+'界'.encode())}
        with self.assertRaisesRegex(ValueError,'material_bytes'):C.prepare(m+'界'.encode(),b,i,t,NOW)
        m,b,i,t=fixture();i['limits']['final_body_bytes_cap']=len(b);C.prepare(m,b,i,t,NOW)
        with self.assertRaisesRegex(ValueError,'final_body_bytes'):C.prepare(m,b+b' ',i,t,NOW)
    def test_tariff_is_bound_and_not_a_lock(self):
        m,b,i,t,p=self.packet()
        for change in ({'peak_output':'9'},{'provider_rate_lock':'invented'}, {'financial_authorization':True},
                       {'observed_at':(NOW+timedelta(seconds=1)).isoformat()}):
            with self.subTest(change=change),self.assertRaises(ValueError):C.prepare(m,b,i,C.encoded(dict(C.object_from(t),**change)),NOW)
        with self.assertRaises(ValueError):C.verify_packet(p,b,i,t+b' ',NOW,m)
    def test_cli_writes_held_packet_without_overwriting_or_process(self):
        m,b,i,t=fixture(False)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for name,raw in [('material',m),('body',b),('intent',C.encoded(i)),('tariff',t)]: (d/name).write_bytes(raw)
            args=['--material',str(d/'material'),'--final-body',str(d/'body'),'--intent',str(d/'intent'),
                  '--tariff',str(d/'tariff'),'--out',str(d/'packet')]
            with patch.object(C,'datetime',wraps=datetime) as dt,patch('subprocess.Popen',side_effect=AssertionError('NO_PROCESS')):
                dt.now.return_value=NOW
                self.assertEqual(C.main(args),2); first=(d/'packet').read_bytes()
                self.assertEqual(C.main(args),2);self.assertEqual((d/'packet').read_bytes(),first)
    def test_bounded_file_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'oversize';p.write_bytes(b'x'*101)
            with self.assertRaisesRegex(ValueError,'file_bytes_bound'):C.bounded_read(p,100)

class Reserve(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.d=Path(self.temp.name)
        self.m,self.b,self.i,self.t=fixture()
        self.p=C.prepare(self.m,self.b,self.i,self.t,NOW,billing_profile='SYNTHETIC_BYTE_TOKEN_MODEL_ONLY')
        self.calls=[]
    def tearDown(self):self.temp.cleanup()
    def request(self,body=None,url=None):
        return SimpleNamespace(method='POST',url=url or self.i['request_endpoint'],read=lambda:self.b if body is None else body)
    def guard(self,callback=None,clock=None,packet=None):
        return B.make_offline_guard(WRAPPER,self.d,packet or self.p,self.i,self.t,
            callback or (lambda *args:self.calls.append(args)),material=self.m,clock=clock or (lambda:NOW))
    def test_unchanged_real_wrapper_uses_quote_callback_not_old_constant(self):
        g=self.guard();r=g.reserve(self.request())
        self.assertEqual(self.calls,[('deepseek','deepseek-flash','CNY','0.08')]);self.assertEqual(g.sent,1)
        self.assertIsNone(r['actual_cost']);self.assertFalse(r['provider_permission'])
        log=json.loads((self.d/'outbound.jsonl').read_text());self.assertEqual(log['conservative_peak_cny_ceiling'],2.07)
        self.assertEqual(log['request_body_sha256'],C.sha(self.b))
        with self.assertRaisesRegex(RuntimeError,'exhausted'):g.reserve(self.request())
        self.assertEqual(len(self.calls),1)
    def test_live_install_and_real_quote_are_held_before_reserve(self):
        g=self.guard()
        with self.assertRaisesRegex(ValueError,'NO_PROVIDER_INSTALL'):g.install()
        self.assertEqual(g.sent,0)
        self.p=C.prepare(self.m,self.b,self.i,self.t,NOW)
        g=self.guard()
        with self.assertRaisesRegex(ValueError,'NO_REAL_BILLABLE_TOKEN_BOUND'):g.reserve(self.request())
        self.assertEqual(g.sent,0);self.assertEqual(self.calls,[])
    def test_endpoint_and_body_drift_refused_before_callback(self):
        g=self.guard()
        for request in (self.request(url='https://api.deepseek.com/v1/chat/completions'),self.request(self.b+b' ')):
            with self.assertRaises(ValueError):g.reserve(request)
        self.assertEqual(g.sent,0);self.assertEqual(self.calls,[])
    def test_second_request_read_cannot_replace_verified_bytes(self):
        reads=[]
        def read():reads.append(1);return self.b if len(reads)==1 else b'UNBOUND'
        g=self.guard();r=self.request();r.read=read;g.reserve(r)
        self.assertEqual(len(reads),1)
        self.assertEqual(json.loads((self.d/'outbound.jsonl').read_text())['request_body_sha256'],C.sha(self.b))
    def test_caller_mutation_does_not_change_guard_snapshot(self):
        g=self.guard();self.p['synthetic_arithmetic']['rounded_cny']='2.07'
        self.i['expires_at']=(NOW+timedelta(days=1)).isoformat()
        g.reserve(self.request())
        self.assertEqual(self.calls[0][-1],'0.08')
    def test_deadline_after_callback_keeps_reservation_no_retry(self):
        tick=[NOW]
        def callback(*args):self.calls.append(args);tick[0]=NOW+timedelta(seconds=150)
        g=self.guard(callback,lambda:tick[0])
        with self.assertRaisesRegex(ValueError,'deadline_after_durable'):g.reserve(self.request())
        self.assertEqual(g.sent,1);self.assertEqual(len(self.calls),1)
        with self.assertRaises(ValueError):g.reserve(self.request())
        self.assertEqual(len(self.calls),1)
    def test_unknown_callback_keeps_spent_count(self):
        def callback(*args):self.calls.append(args);raise RuntimeError('SYNTHETIC_UNKNOWN_AFTER_RESERVATION')
        g=self.guard(callback)
        with self.assertRaisesRegex(RuntimeError,'UNKNOWN'):g.reserve(self.request())
        with self.assertRaisesRegex(RuntimeError,'exhausted'):g.reserve(self.request())
        self.assertEqual(g.sent,1);self.assertEqual(len(self.calls),1)
    def test_wrapper_pin_drift_refuses_import(self):
        path=self.d/'wrong.py';path.write_text('raise AssertionError("DO_NOT_EXECUTE")')
        with self.assertRaisesRegex(ValueError,'wrapper_source_pin'):
            B.make_offline_guard(path,self.d,self.p,self.i,self.t,lambda *a:None,material=self.m)

class OriginalCAS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.A=load(ADAPTER,ADAPTER_SHA,'cost_test_pinned_adapter')
        cls.K=load(KERNEL,KERNEL_SHA,'cost_test_pinned_kernel')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.engine=self.A.Adapter(self.root,SimpleNamespace(),self.K,None)
        self.record=dict(work='SYNTHETIC_WORK',task_id='SYNTHETIC_TASK',source_id='SYNTHETIC_SOURCE',
            phase='DISPATCH_REQUESTED',provider_calls=0,reserved_cost='0',request_ref={},grant_ref={},acceptance_ref={})
        self.engine.publish('SYNTHETIC_SEED_ONLY',self.record)
    def tearDown(self):self.tmp.cleanup()
    def synthetic_resource(self,*args):
        return {},{'limits':dict(provider='deepseek',model='deepseek-flash',currency='CNY',maximum_cost='0.08')},{},None,None
    def spend(self,engine):return engine.outbound('SYNTHETIC_WORK','deepseek','deepseek-flash','CNY','0.08')
    def test_original_fresh_financial_gate_refuses_before_any_reads(self):
        with patch.object(self.A,'read',side_effect=AssertionError('NO_RESOURCE_READ')):
            with self.assertRaisesRegex(ValueError,'FINANCIAL_ADMISSION_HELD'):self.spend(self.engine)
        self.assertEqual(self.engine.history()[-1]['provider_calls'],0)
    def test_restart_durable_original_cas_rejects_second_reservation(self):
        # Synthetic resource double is structural CAS evidence ONLY, not a grant.
        self.engine.resource=self.synthetic_resource;self.spend(self.engine)
        other=self.A.Adapter(self.root,SimpleNamespace(),self.K,None);other.resource=self.synthetic_resource
        with self.assertRaisesRegex(ValueError,'provider_call_already_spent'):self.spend(other)
        self.assertEqual(other.history()[-1]['provider_calls'],1)
    def test_concurrent_original_cas_has_one_committed_reservation(self):
        def attempt(_):
            engine=self.A.Adapter(self.root,SimpleNamespace(),self.K,None);engine.resource=self.synthetic_resource
            try:self.spend(engine);return 'committed'
            except ValueError:return 'refused'
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,range(2)))
        self.assertEqual(sorted(results),['committed','refused'])
        self.assertEqual(sum(r['provider_calls']==1 for r in self.engine.history()),1)
    def test_callback_unknown_after_commit_does_not_refund_on_restart(self):
        self.engine.resource=self.synthetic_resource
        def callback(*args):self.spend(self.engine);raise RuntimeError('SYNTHETIC_UNKNOWN_AFTER_COMMIT')
        m,b,i,t=fixture();p=C.prepare(m,b,i,t,NOW,billing_profile='SYNTHETIC_BYTE_TOKEN_MODEL_ONLY')
        g=B.make_offline_guard(WRAPPER,self.root,p,i,t,callback,material=m,clock=lambda:NOW)
        r=SimpleNamespace(method='POST',url=i['request_endpoint'],read=lambda:b)
        with self.assertRaisesRegex(RuntimeError,'UNKNOWN'):g.reserve(r)
        other=self.A.Adapter(self.root,SimpleNamespace(),self.K,None);other.resource=self.synthetic_resource
        new=B.make_offline_guard(WRAPPER,self.root,p,i,t,lambda *a:self.spend(other),material=m,clock=lambda:NOW)
        with self.assertRaisesRegex(ValueError,'already_spent'):new.reserve(r)
        self.assertEqual(other.history()[-1]['provider_calls'],1)

if __name__=='__main__':unittest.main(verbosity=2)
