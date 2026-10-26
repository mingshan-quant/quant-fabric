from pathlib import Path
import unittest,json,copy,ast,importlib.util,hashlib,sys
from unittest.mock import patch
from contextlib import ExitStack
TESTS=Path(__file__).resolve().parent
ROOT=TESTS.parent
sys.path[:0]=[str(ROOT),str(TESTS)]
from executor import keyless_test_incident_root_source_v1 as P
spec=importlib.util.spec_from_file_location('warm_authority_candidate',ROOT/'tools/r44_stopped098_authority.py');A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
class WarmBuilder(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        # SYNTHETIC pure-builder inputs: no Root record or authority is copied.
        history=sorted('dry-'+format(i,'032x')for i in range(6))
        scope={'environment':'TEST','exchange':'binance','account_id':'qfthin-binance-test',
          'source_commit':A.EXECUTION_SOURCE,'signal_ttl_seconds':60,'live_enabled':False,
          'legacy_run_ids':history,'entry_mode':'STRATEGY','max_order_notional':'50','leverage':'1'}
        r={'package_sha256':A.WARM_PACKAGE,'run_id':A.WARM_RUN,'producer_id':A.PRODUCER,
          'mode':'DRYRUN','account_execution_role':'ORIGINAL_STRATEGY','pairs':['ETH/USDT:USDT'],
          'strategy_class':'SyntheticWarmBuilder','expires_at':'2026-11-03T18:36:02Z',
          'account_gate_scope':scope,'account_gate_config_sha256':A.sha(A.canonical(scope)),
          'daily_support_sha256':{}}
        profile={k:scope[k]for k in('environment','source_commit','signal_ttl_seconds','legacy_run_ids','exchange','account_id')}
        profile.update(daily_diagnostic=False,support_sha256=r['daily_support_sha256']);profile_raw=A.canonical(profile);r['native_profile_sha256']=A.sha(profile_raw)
        proofs={n:{'synthetic_original_cold':n}for n in A.PROOFS}
        proof={'schema':'native_freqtrade_preflight_v1','run_id':r['run_id'],'plan_sha256':'b'*64,'uid':65532,
          'network_mode':'IPTABLES_OWNER_UID_FROZEN_HOSTS','proofs':{n:A.sha(A.canonical(v))for n,v in proofs.items()},
          'network_negatives':{n:'DENIED'for n in A.NEGATIVES},'binance_public_https':'TLS_VERIFIED_PUBLIC_DATA',
          'observed_at':'2026-10-26T19:42:39Z','valid_until':'2026-10-26T20:12:39Z'}
        cfg={'selected_package_sha256':r['package_sha256'],'limits':{'release_root':A.RELEASES+'/'+A.EXECUTION_SOURCE,'local_preflight_sha256':A.sha(A.canonical(proof))},'preflight':proof}
        baseline=A.canonical({'runs':{rid:{}for rid in scope['legacy_run_ids']}})
        reference=A.canonical({'financial_admission':False,'restore_authorized':False,'baseline351':A.pin(baseline),'old_native_config_reference':{'limits':cfg['limits']}})
        stop=A.canonical({'disposition':'STOP_UNRECONCILED','restore_authorized':False,'at':'2026-10-26T02:58:53.981313Z'})
        self.assertEqual(len(P.SOURCE_MEMBERS),27)
        files={name:A.pin(('SYNTHETIC27_NONEXECUTABLE|'+name+'\n').encode('ascii'))for name in P.SOURCE_MEMBERS}
        execution_manifest_raw=A.canonical({'fixture':'SYNTHETIC27_NOT_ROOT_SOURCE','target_source_commit_label':A.EXECUTION_SOURCE,'files':copy.deepcopy(files)})
        ordinary_raw=('INCIDENT_TARGET_PACKAGE_SHA256 = '+repr(A.WARM_PACKAGE)+'\n').encode('ascii')
        files['executor/account_native_ordinary.py']=A.pin(ordinary_raw)
        for name in('account_gate_v1.py','account_native_root.py','freqtrade_native_supervisor.py','keyless_test_incident_v1.py','keyless_test_incident_root_source_v1.py'):
            files['executor/'+name]=A.pin((ROOT/'executor'/name).read_bytes())
        warm_reference_raw=b'{"fixture":"SYNTHETIC_HEALTH_NOT_ROOT"}'
        failure_gate_raw=b'{"fixture":"SYNTHETIC_CLOSED_GATE_NOT_ROOT"}'
        for name,data in(('EXECUTION_MANIFEST',execution_manifest_raw),('WARM_REFERENCE',warm_reference_raw),('FAILURE_GATE',failure_gate_raw)):
            self.stack.enter_context(patch.object(A,name,A.pin(data)))
        manifest=A.canonical({'target_source_commit_label':'e'*40,'files':files});custody=A.canonical({'source_commit_label':'e'*40,'files':files,'release_manifest':A.pin(manifest),'strategy_started':False,'LIVE':False})
        prior=A.canonical({'target_record':r,'target_prepared_at':'2026-10-26T19:40:21.898720Z','effective_source_commit':A.EXECUTION_SOURCE,'target_intent':{'signal_at':'2026-10-26T20:06:00Z'}})
        prior_d=A.canonical({'native_config':A.pin(A.canonical(cfg)),'target':{'profile':A.pin(profile_raw)}})
        for name,data in [('BASELINE_PIN',baseline),('REFERENCE_PIN',reference),('STOP_PIN',stop),('PRIOR_DOCUMENT',prior),('PRIOR_DESCRIPTOR',prior_d)]:self.stack.enter_context(patch.object(A,name,A.pin(data)))
        self.kw=dict(baseline_raw=baseline,reference_raw=reference,stop_raw=stop,manifest_raw=manifest,custody_raw=custody,record_raw=A.canonical(r),
          prepared_at='2026-10-26T19:40:21.898720Z',profile_raw=profile_raw,native_config_raw=A.canonical(cfg),archive_pin={'bytes':2578,'sha256':'a'*64},
          sdk_facts={'sdk_root':A.ROOT+'/06_services/freqtrade/freqtrade-2026.9-20261007-candidate/freqtrade','sdk_files':{n:{'bytes':1,'sha256':'f'*64}for n in A.SDK}},
          signal_at='2026-10-26T21:41:00Z',strategy_window={'start':'2026-10-26T20:00:00Z','end':'2026-10-26T22:00:00Z','interval_seconds':300,'signal_offset_seconds':60},proof_objects=proofs,
          created_at='2026-10-26T21:37:00Z',ordinary_raw=ordinary_raw,
          execution_manifest_raw=execution_manifest_raw,warm_reference_raw=warm_reference_raw,
          failure_gate_raw=failure_gate_raw,prior_document_raw=prior,prior_descriptor_raw=prior_d,nonce='1'*32)
        self.called=[]
        def sample(b,doc,d,nonce):self.called.append((copy.deepcopy(doc),copy.deepcopy(d)));return {'sampled_at':'2026-10-26T21:37:16Z','nonce':nonce,'execution_authorized':False}
        self.sample=self.stack.enter_context(patch.object(A,'_warm_live_witness',side_effect=sample))
    def test_fresh_sample_then_new_future_single_intent_keeps_execution89(self):
        out=A.build_warm(**self.kw);doc=json.loads(out['files']['keyless_test_incident_r3.json']);d=json.loads(out['files']['keyless_test_incident_provider_descriptor_v1.json'])
        self.assertEqual(len(self.called),1);self.assertEqual(doc['schema_version'],2);self.assertEqual(d['schema_version'],2)
        self.assertEqual(doc['effective_source_commit'],'e'*40);self.assertEqual(doc['execution_source_commit'],A.EXECUTION_SOURCE)
        self.assertEqual(doc['target_intent']['execution_version'],A.EXECUTION_SOURCE);self.assertEqual(doc['target_intent']['signal_at'],'2026-10-26T21:41:00Z')
        self.assertEqual(doc['target_record'],json.loads(self.kw['record_raw']));self.assertFalse(out['execution_authorized'])
    def test_v1_function_ast_and_source_are_unchanged(self):
        # Fixed original-v1 source and AST hashes; no old source fixture needed.
        raw=(ROOT/'tools/r44_stopped098_authority.py').read_bytes();new=raw.decode()
        node=next(n for n in ast.parse(new).body if isinstance(n,ast.FunctionDef)and n.name=='build')
        self.assertEqual(hashlib.sha256(raw[:12027]).hexdigest(),'0c0cc1ead5f8385a8f4b5992a75df893b1047f19beefe3816c1b3d829af65a34')
        self.assertEqual(hashlib.sha256(ast.get_source_segment(new,node).encode()).hexdigest(),'736ff3c2c9c814fca2fbb845612ecdfb0b9ae4e99a97a1b2d8e9320193eb7a75')
        self.assertEqual(hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest(),'132b48adcae6a8cd49cfaa769a52fa835474ed85b9b268f5e51dce2d4d7975fc')
    def test_v1_old_cold_age_remains_hard(self):
        kw={k:v for k,v in self.kw.items()if k not in ('execution_manifest_raw','warm_reference_raw','failure_gate_raw','prior_document_raw','prior_descriptor_raw','nonce')}
        m=json.loads(kw['manifest_raw']);m['target_source_commit_label']=A.EXECUTION_SOURCE;m['files']['executor/keyless_test_incident_root_source_v1.py']['sha256']=A.PROVIDER_SHA
        kw['manifest_raw']=A.canonical(m);cu=json.loads(kw['custody_raw']);cu.update(source_commit_label=A.EXECUTION_SOURCE,files=m['files'],release_manifest=A.pin(kw['manifest_raw']));kw['custody_raw']=A.canonical(cu)
        with self.assertRaisesRegex(ValueError,'actual_proof_age'):A.build(**kw)
        self.sample.assert_not_called()
    def test_old_signal_and_late_or_off_grid_future_slot_refused(self):
        for signal in ('2026-10-26T20:06:00Z','2026-10-26T21:38:00Z','2026-10-26T21:42:00Z','2026-10-26T22:01:00Z'):
            with self.subTest(signal=signal),self.assertRaises(ValueError):A.build_warm(**{**self.kw,'signal_at':signal})
    def test_actual_sample_uses_remaining_120_seconds_after_read(self):
        self.sample.side_effect=None;self.sample.return_value={'sampled_at':'2026-10-26T21:39:01Z'}
        with self.assertRaisesRegex(ValueError,'future_slot_after_actual_warm_sample_120s'):A.build_warm(**self.kw)
    def test_any_live_guard_failure_propagates_without_document(self):
        self.sample.side_effect=ValueError('changed_child_or_journal')
        with self.assertRaisesRegex(ValueError,'changed_child_or_journal'):A.build_warm(**self.kw)
    def test_retained_cold_bytes_cannot_be_extended_for_warm(self):
        cfg=json.loads(self.kw['native_config_raw']);cfg['preflight']['valid_until']='2026-10-26T22:12:39Z'
        with self.assertRaises(ValueError):A.build_warm(**{**self.kw,'native_config_raw':A.canonical(cfg)})
    def test_manifest_reference_old_authority_nonce_or_window_tamper_refused(self):
        changes=[{'nonce':None},{'execution_manifest_raw':b'{}'},{'warm_reference_raw':b'{}'},{'prior_document_raw':b'{}'},
          {'strategy_window':{**self.kw['strategy_window'],'end':'2026-10-26T23:00:00Z'}}]
        for value in changes:
            with self.subTest(value=list(value)),self.assertRaises(ValueError):A.build_warm(**{**self.kw,**value})
    def test_default_runtime_without_actual_Root_refuses_before_any_Root_read(self):
        self.sample.stop() if False else None
        original=spec.loader.get_code('warm_authority_candidate')
        env={'__name__':'warm_authority_nonroot'};exec(original,env)
        with self.assertRaisesRegex(ValueError,'actual_reviewed_Root_provider_required'):env['_warm_live_witness'](b'{}',{}, {},'1'*32)

if __name__=='__main__':unittest.main(verbosity=2)
