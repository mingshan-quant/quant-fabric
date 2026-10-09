"""Synthetic/no-network regression tests; no SDK/session/actual acceptance."""
import hashlib
import json
import io
from contextlib import redirect_stdout
from pathlib import Path
import sys
import types
import time
import unittest
import zlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import state_fixture as f
import decoded_protocol as d
import ledger_recovery as recovery
import sdk_once_policy as sdk
a,g,entry=f.a,f.g,f.entry

# Exercise the same native Brotli streaming ABI using the already installed
# Cloud C libraries. This is NOT qualification of Hub's brotlicffi dependency.
import cffi
ffi=cffi.FFI()
ffi.cdef('''typedef unsigned char uint8_t; typedef struct BrotliDecoderStateStruct BrotliDecoderState;
BrotliDecoderState *BrotliDecoderCreateInstance(void*,void*,void*);
void BrotliDecoderDestroyInstance(BrotliDecoderState*);
int BrotliDecoderDecompressStream(BrotliDecoderState*,size_t*,const uint8_t**,size_t*,uint8_t**,size_t*);
int BrotliEncoderCompress(int,int,int,size_t,const uint8_t*,size_t*,uint8_t*);''')
lib=ffi.dlopen('libbrotlidec.so.1');encoder=ffi.dlopen('libbrotlienc.so.1')
API=(ffi,lib)


def br(raw):
    size=ffi.new('size_t *',len(raw)+1024);target=ffi.new('uint8_t[]',size[0])
    assert encoder.BrotliEncoderCompress(4,22,0,len(raw),raw,size,target)==1
    return bytes(ffi.buffer(target,size[0]))


def response(reason='stop',content='{"synthetic":true}'):
    return json.dumps({'model':'deepseek-flash','choices':[{'index':0,'finish_reason':reason,
        'message':{'content':content}}],'usage':{'total_tokens':99}}).encode()


class Tests(f.Fixture):
    def setUp(self):
        super().setUp()
        self.api_patch=patch.dict(sys.modules,{'brotlicffi._api':types.SimpleNamespace(ffi=ffi,lib=lib)})
        self.api_patch.start();self.patches.append(self.api_patch)

    def original_unknown(self,stage='governance',upper=None):
        if upper is None:
            self.l.reserve_session(stage,'1'*64,'synthetic')
        else:
            with self.l.locked():
                self.l.append(self.l.rows(),'SESSION',stage=stage,actor='synthetic-existing-R3',
                    request_sha256='1'*64,reserved_upper_micro_cny=upper,provider_required=True,
                    max_potential_provider_requests=2,physical_sends_max=1,repair_qualification_sha256='2'*64)
        if stage=='governance':self.l.physical(stage,'3'*64)
        else:
            with self.l.locked():self.l.append(self.l.rows(),'PHYSICAL',stage=stage,body_sha256='3'*64,
                actual_charge_micro_cny=None,charge_status='UNKNOWN_RESERVED_UPPER_NOT_REFUNDED')
        self.l.terminal(stage,'UNKNOWN',local_sdk_closed=True)
        target=self.d if stage=='governance' else self.d/stage
        if not target.exists():target.mkdir(mode=0o700)
        f.put(target,'execution-terminal-cap100.json',{'local_sdk_closed':True,'status':'UNKNOWN'})
        f.put(target,'physical-send-reservation.json',{'registration_sha256':self.r['raw_sha256'],'body_sha256':'3'*64})
        return target

    def capture(self,target,reason='stop',encoding='br'):
        body=response(reason);raw=br(body) if encoding=='br' else body
        headers={'content-encoding':encoding,'content-length':str(len(raw)),'content-type':'application/json'}
        f.put(target,'provider-response.private',raw,True)
        obs=g.provider_observation(raw,http_complete=True,http_status=200,headers=headers)
        f.put(target,'provider-response-metadata.json',{'schema':'qf_response_representation_v1',
            'headers':headers,'http_status':200,'http_complete':True,'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_bytes':len(raw)})
        f.put(target,'provider-observation.json',obs)
        return obs

    def record(self,stage='cost-after-research',potential=2):
        request=b'SYNTHETIC next original-consumer stage'
        request_ref=f.put(self.d,stage+'.request.md',request,True)
        binding={'schema':'main_governance_qualification_shared_cap100_v1',
            'authorization_scope':'QUALIFIED_COMPLETE_TASK_NEXT_STAGE_ONLY','receiver_task_id':a.RECEIVER,
            'currency':'CNY','provider':'deepseek','model':'deepseek-flash',
            'main_verdict':'VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE','automatic_retry':False,
            'auto_recovery':0,'concurrency':1,'request_sha256':request_ref['sha256'],
            'registration_sha256':self.r['raw_sha256'],'runtime':self.v['governance_source_qualification'],
            'resource_binding':self.v['resource_binding'],'final_wire_sha256':None}
        q=f.put(self.d,stage+'.qualification.json',binding)
        record={'schema':'qf_explicit_next_stage_financial_v1','complete_task_id':a.COMPLETE_TASK,
            'receiver_task_id':a.RECEIVER,'owner_sha256':a.OWNER_SHA,'registration_sha256':self.r['raw_sha256'],
            'journal_sha256':self.l.rows()[-1]['sha256'],'stage':stage,'request_sha256':request_ref['sha256'],
            'actor':'SYNTHETIC_ORIGINAL_CONSUMER','max_potential_provider_requests':potential,
            'local_concurrency':1,'physical_sends_max':1,'timeout_seconds':420,'automatic_retry':False,
            'qualification':q,'resource_binding':self.v['resource_binding']}
        ref=f.put(self.d,'stage-handoff.json',record)
        return ref,record,request

    def test_brotli_exact_complete_and_header_metadata(self):
        raw=br(response());obs=g.provider_observation(raw,http_complete=True,http_status=200,
            headers={'content-encoding':'br'})
        self.assertTrue(obs['complete_provider_stop']);self.assertEqual(obs['raw_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(obs['decoded_sha256'],hashlib.sha256(response()).hexdigest())
    def test_brotli_truncation_and_trailing_fail_closed(self):
        raw=br(response())
        for bad in (raw[:-1],raw+b'x'):
            self.assertFalse(g.provider_observation(bad,http_complete=True,http_status=200,
                headers={'content-encoding':'br'})['provider_request_terminal'])
    def test_brotli_expansion_is_native_output_bounded(self):
        with self.assertRaisesRegex(ValueError,'decoded_bound'):d.brotli_bytes(br(b'x'*10000),100,API)
    def test_gzip_complete_truncated_tail_and_bomb(self):
        c=zlib.compressobj(wbits=31);raw=c.compress(response())+c.flush()
        self.assertEqual(d.decode(raw,{'content-encoding':'gzip'})[0],response())
        for bad in (raw[:-1],raw+b'x'):
            with self.assertRaises(ValueError):d.decode(bad,{'content-encoding':'gzip'})
        c=zlib.compressobj(wbits=31);bomb=c.compress(b'x'*(d.DECODED_LIMIT+1))+c.flush()
        with self.assertRaisesRegex(ValueError,'decoded_bound'):d.decode(bomb,{'content-encoding':'gzip'})
    def test_wrong_unknown_encoding_length_and_header_rejected(self):
        for headers in ({'content-encoding':'zstd'},{'content-encoding':'br, gzip'},
            {'content-length':'1'},{'content-type':'x\nsecret'},{'set-cookie':'SECRET'}):
            with self.assertRaises(ValueError):d.decode(response(),headers)
        import httpx
        with self.assertRaisesRegex(ValueError,'duplicate_header'):
            d.safe_headers(httpx.Headers([('content-encoding','br'),('content-encoding','gzip')]))
    def test_capture_preserves_compressed_raw_and_only_safe_headers(self):
        raw=br(response())
        guard=types.SimpleNamespace(directory=self.d,monotonic_deadline=time.monotonic()+30,
            wall=lambda:f.datetime.now(f.timezone.utc),registration=self.r)
        stream=g.ObservedStream(iter([raw[:5],raw[5:]]),guard,200,
            {'content-encoding':'br','content-type':'application/json','set-cookie':'DO_NOT_CAPTURE'})
        self.assertEqual(b''.join(stream),raw)
        self.assertEqual((self.d/'provider-response.private').read_bytes(),raw)
        self.assertTrue(g.read_provider_observation(self.d)['complete_provider_stop'])
        self.assertNotIn('DO_NOT_CAPTURE',(self.d/'provider-response-metadata.json').read_text())
    def test_stream_exception_preserves_original_and_not_terminal(self):
        def chunks():
            yield br(response())[:-1]
            raise KeyboardInterrupt('SYNTHETIC')
        guard=types.SimpleNamespace(directory=self.d,monotonic_deadline=time.monotonic()+30,
            wall=lambda:f.datetime.now(f.timezone.utc),registration=self.r)
        with self.assertRaises(KeyboardInterrupt):b''.join(g.ObservedStream(chunks(),guard,200,{'content-encoding':'br'}))
        self.assertTrue((self.d/'provider-response.private').exists())
        self.assertFalse(g.read_provider_observation(self.d)['provider_request_terminal'])
    def test_length_filter_terminal_but_never_business_success(self):
        for reason in ('length','content_filter','tool_calls'):
            obs=g.provider_observation(response(reason),http_complete=True,http_status=200)
            self.assertTrue(obs['provider_request_terminal']);self.assertFalse(obs['complete_provider_stop'])
    def test_stop_requires_actual_sdk_final_equality(self):
        obs=g.provider_observation(response(),http_complete=True,http_status=200)
        value={'completed':True,'failed':False,'turn_exit_reason':'text_response(finish_reason=stop)',
            'final_response':'{"synthetic":true}'}
        self.assertTrue(g.terminal_qualified(value,obs));value['final_response']='different'
        self.assertFalse(g.terminal_qualified(value,obs))
    def test_bad_model_multi_choices_or_content_not_promoted(self):
        for change in ('model','choices','message'):
            v=json.loads(response())
            if change=='model':v['model']='another'
            elif change=='choices':v['choices']*=2
            else:v['choices'][0]['message']['content']=[]
            self.assertFalse(g.provider_observation(json.dumps(v).encode(),http_complete=True,http_status=200)['complete_provider_stop'])
    def test_reconcile_r3_twice_risk_append_and_idempotent_receipt(self):
        self.original_unknown();target=self.original_unknown('governance-repair-02',2228224)
        self.capture(target);before=self.l.path.read_bytes();old=self.l.status()
        row=self.l.reconcile_provider('governance-repair-02')
        self.assertFalse(row['replayed']);self.assertTrue(self.l.path.read_bytes().startswith(before))
        after=self.l.status();self.assertEqual(after['unknown_provider_stages'],['governance'])
        self.assertEqual(after['reserved_or_committed_risk_micro_cny'],4390912)
        self.assertEqual(after['consumed_stages'],old['consumed_stages']);self.assertIsNone(after['actual_charge_micro_cny'])
        raw=self.l.path.read_bytes();self.assertTrue(self.l.reconcile_provider('governance-repair-02')['replayed'])
        self.assertEqual(self.l.path.read_bytes(),raw)
    def test_reconcile_changed_original_or_no_local_close_rejected(self):
        target=self.original_unknown();self.capture(target)
        f.put(target,'execution-terminal-cap100.json',{'local_sdk_closed':False})
        before=self.l.path.read_bytes()
        with self.assertRaises(ValueError):self.l.reconcile_provider('governance')
        self.assertEqual(self.l.path.read_bytes(),before)
    def test_reconcile_corrupted_body_or_metadata_rejected(self):
        target=self.original_unknown();self.capture(target)
        (target/'provider-response.private').write_bytes(b'bad')
        with self.assertRaises(RuntimeError):self.l.reconcile_provider('governance')
    def test_legacy_inference_not_available_for_arbitrary_original(self):
        target=self.original_unknown('governance-repair-02',2228224);self.capture(target)
        ref=f.put(self.d,'review.json',{'synthetic':True})
        with self.assertRaisesRegex(ValueError,'legacy_review_identity'):
            self.l.reconcile_provider('governance-repair-02',legacy_review=ref)
    def test_preflight_next_stage_no_session_or_file_creation(self):
        self.original_unknown();ref,_,_=self.record();before=self.l.path.read_bytes()
        result=self.l.reserve_next_stage(ref,preflight_only=True)
        self.assertEqual(result['status'],'FINANCIAL_PREFLIGHT_NOT_STAGE_AUTHORIZATION')
        self.assertEqual(self.l.path.read_bytes(),before);self.assertFalse((self.d/'cost-after-research').exists())
    def test_native_cli_stage_preflight_reaches_real_abi_without_sdk(self):
        self.original_unknown();ref,_,_=self.record();before=self.l.path.read_bytes()
        out=io.StringIO()
        with redirect_stdout(out):
            code=entry.main(['--preflight-stage','--directory',str(self.d),
                '--stage-record-file',ref['file'],'--stage-record-sha256',ref['sha256']])
        self.assertEqual(code,0);self.assertEqual(json.loads(out.getvalue())['sdk_initialized'],False)
        self.assertEqual(self.l.path.read_bytes(),before);self.assertFalse((self.d/'cost-after-research').exists())
    def test_recovery_length_closes_remote_but_not_business_success(self):
        target=self.original_unknown();obs=self.capture(target,'length')
        row=self.l.reconcile_provider('governance')
        self.assertFalse(obs['complete_provider_stop']);self.assertEqual(row['observation']['provider_terminal_kind'],'LENGTH')
        self.assertEqual(self.l.status()['unknown_provider_stages'],[])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.PER_SEND)
    def test_reconcile_duplicate_after_original_drift_rejected(self):
        target=self.original_unknown();self.capture(target);self.l.reconcile_provider('governance')
        f.put(target,'execution-terminal-cap100.json',{'local_sdk_closed':True,'status':'CHANGED'})
        with self.assertRaisesRegex(ValueError,'recovery_replay_drift'):self.l.reconcile_provider('governance')
    def test_new_stage_can_finish_then_later_stage_not_permanently_twice_capped(self):
        self.original_unknown();ref,_,_=self.record();self.l.reserve_next_stage(ref)
        self.l.physical('cost-after-research','4'*64)
        self.l.terminal('cost-after-research','HELD',local_sdk_closed=True,provider_terminal_observed=True)
        ref,_,_=self.record('successor-reception');self.l.reserve_next_stage(ref)
        self.l.physical('successor-reception','5'*64)
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),3)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],3*a.PER_SEND)
    def test_next_native_stage_same_registration_once_and_old_risk_kept(self):
        self.original_unknown();ref,_,request=self.record()
        binding=(self.d/'cost-after-research.qualification.json').read_bytes()
        guard=g.BudgetGuard(self.d,request,binding,continuation_ref=ref);guard.policy_check=lambda:None
        guard.start_execution();guard.reserve(self.wire_request(guard))
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],2*a.PER_SEND)
        with self.assertRaises(RuntimeError):guard.reserve(self.wire_request(guard))
        self.l.terminal('cost-after-research','HELD',local_sdk_closed=True,provider_terminal_observed=True)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
        with self.assertRaises(ValueError):self.l.reserve_next_stage(ref)
    def test_two_unknown_flights_block_third_until_real_recovery(self):
        self.original_unknown();target=self.original_unknown('governance-repair-02',2228224)
        ref,_,_=self.record()
        with self.assertRaisesRegex(ValueError,'potential_remote_concurrency_bound'):self.l.reserve_next_stage(ref)
        self.capture(target);self.l.reconcile_provider('governance-repair-02')
        ref,_,_=self.record();self.l.reserve_next_stage(ref)
        self.assertEqual(self.l.status()['busy_stages'],['cost-after-research'])
    def test_busy_stage_cannot_be_quarantined_by_handoff(self):
        self.reserve();ref,_,_=self.record()
        with self.assertRaisesRegex(ValueError,'global_concurrency_one'):self.l.reserve_next_stage(ref)
    def test_explicit_record_identity_cas_and_missing_resource_rejected(self):
        self.original_unknown()
        for field,value in [('complete_task_id','NEW_TASK'),('registration_sha256','0'*64),
            ('journal_sha256','0'*64),('automatic_retry',True),('max_potential_provider_requests',3),
            ('physical_sends_max',2),('stage','unlimited')]:
            ref,v,_=self.record();v[field]=value;ref=f.put(self.d,'stage-handoff.json',v)
            with self.assertRaises(ValueError):self.l.reserve_next_stage(ref)
        ref,v,_=self.record();(self.d/v['resource_binding']['file']).unlink()
        with self.assertRaises(FileNotFoundError):self.l.reserve_next_stage(ref)
    def test_request_qualification_mismatch_never_constructs_sdk(self):
        self.original_unknown();ref,_,_=self.record();binding=(self.d/'cost-after-research.qualification.json').read_bytes()
        with self.assertRaisesRegex(RuntimeError,'stage_request'):g.BudgetGuard(self.d,b'wrong',binding,continuation_ref=ref)
    def test_startup_install_failure_closes_only_new_stage_no_refund(self):
        self.original_unknown();ref,_,request=self.record()
        guard=g.BudgetGuard(self.d,request,(self.d/'cost-after-research.qualification.json').read_bytes(),continuation_ref=ref)
        guard.start_execution()
        primary=KeyboardInterrupt('FIRST')
        def fail():raise primary
        guard.install=fail
        result=entry.run_native(g,guard)
        self.assertEqual(result['provider_requests_reserved'],0);self.assertTrue(result['local_sdk_closed'])
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
        self.assertEqual(self.l.status()['busy_stages'],[])
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],2*a.PER_SEND)
    def test_late_handoff_drift_blocks_physical_after_reservation(self):
        self.original_unknown();ref,v,_=self.record();self.l.reserve_next_stage(ref)
        v['actor']='changed';f.put(self.d,'stage-handoff.json',v)
        with self.assertRaises(ValueError):self.l.physical('cost-after-research','4'*64)
        self.assertFalse(any(r['stage']=='cost-after-research' for r in self.l.rows() if r['kind']=='PHYSICAL'))
    def test_expired_and_low_balance_hold_same_risk(self):
        self.original_unknown();ref,_,_=self.record();before=self.l.path.read_bytes()
        with patch.object(a,'fresh_balance',return_value=(a.PER_SEND,'1'*64)):
            with self.assertRaisesRegex(ValueError,'fresh_balance_retained_risk'):self.l.reserve_next_stage(ref)
        self.assertEqual(self.l.path.read_bytes(),before)
    def test_source_successor_forces_nonstream_before_physical(self):
        guard=self.guard();guard.start_execution()
        with self.assertRaisesRegex(RuntimeError,'nonstream_wire'):guard.reserve(self.wire_request(guard,stream=True))
        self.assertFalse(any(r['kind']=='PHYSICAL' for r in self.l.rows()))
    def test_stage300_supported_defaults_and_smaller_float_config(self):
        import httpx,os
        for config in ({},{'providers':{'deepseek':{'request_timeout_seconds':120,
                'models':{'deepseek-flash':{'timeout_seconds':90}}}}}):
            with patch.dict(os.environ,{},clear=False):
                binding=sdk.RequestTimeoutBinding(lambda:config,ceiling=300)
                agent=types.SimpleNamespace(client=types.SimpleNamespace(timeout=90.0),_client_kwargs={})
                self.assertLessEqual(binding.narrow_client(agent)['effective_config_bound_seconds'],300)
                self.assertEqual(os.environ['HERMES_API_TIMEOUT'],'300')
    def test_stage300_rejects_masked_config_and_final_wire420(self):
        with self.assertRaisesRegex(ValueError,'stage_config_conflict'):
            sdk.RequestTimeoutBinding(lambda:{'providers':{'deepseek':{'request_timeout_seconds':420,
                'models':{'deepseek-flash':{'timeout_seconds':90}}}}},ceiling=300)
        self.original_unknown();ref,v,request=self.record();v['timeout_seconds']=300;ref=f.put(self.d,'stage-handoff.json',v)
        guard=g.BudgetGuard(self.d,request,(self.d/'cost-after-research.qualification.json').read_bytes(),continuation_ref=ref)
        guard.policy_check=lambda:None;guard.start_execution()
        with self.assertRaisesRegex(RuntimeError,'timeout'):guard.reserve(self.wire_request(guard))
        self.assertFalse(any(r['kind']=='PHYSICAL' and r['stage']=='cost-after-research' for r in self.l.rows()))


if __name__=='__main__':unittest.main()
