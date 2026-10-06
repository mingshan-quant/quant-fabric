"""Only new independent preflight tests. Every data object is SYNTHETIC."""
import copy
from datetime import datetime,timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import types
import unittest
import zipfile

import preflight_material as p
HERE=Path(__file__).parent
SOURCE_MAP=Path(os.environ.get('QF_ENGINEERING_PREFLIGHT_SOURCE_MAP',str(HERE/'local-source-map.json')))

class SyntheticInitial:
    def __init__(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-semantic-preflight-synthetic-');self.root=Path(self.tmp.name).resolve()
        self.sources=json.loads(SOURCE_MAP.read_text())
        with p.pure_closure(self.sources) as (loaded,_,grammar):
            c=loaded['research_development_supply_contract'];m=loaded['research_material_projection']
            self.encode=c.encoded;self.digest=c.digest
            authority=self.put('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/synthetic-owner.txt',b'SYNTHETIC_NOT_AUTHORITY\n')
            pair='BTC/USDT:USDT';timerange='20000111-20000113';start=946684800000;end=start+12*86400000
            source='''raise AssertionError("SYNTHETIC_STRATEGY_MUST_NEVER_EXECUTE")
class Synthetic:
    @informative("1h", "BTC/USDT:USDT", candle_type="mark", fmt="mark_{column}")
    def populate_informative_mark(self, dataframe, metadata):
        return dataframe
    def populate_entry_trend(self, dataframe, metadata):
        dataframe['enter_long'] = dataframe['close'] > 0
        return dataframe
'''
            identity={'candidate_id':'synthetic-preflight-only','strategy_artifact_sha256':p.sha(source.encode()),
                'strategy_contract_sha256':'a'*64,'execution_contract_sha256':'b'*64,'pair':pair,'pairs':[pair],
                'timeframe':'1h','timerange':timerange}
            contents={};components=[]
            for kind in ['ohlcv','mark','funding']:
                rows=[[start+i*3600000,100,102,99,101,1] for i in range(288)]
                raw=self.encode(rows);name=kind+'.json';contents[name]=raw
                components.append({'component':kind,'artifact_path':name,'sha256':p.sha(raw),'expected_cadence_ms':3600000,
                    'coverage':{'start_inclusive_ms':start,'end_exclusive_ms':end},'first_timestamp_ms':start,
                    'last_timestamp_ms':end-3600000,'timestamp_alignment':'exact','source':{'kind':'synthetic_only'}})
            manifest={'schema_version':'quant_fabric_research_input_artifact_v1','artifact_type':'freqtrade_offline_research_input',
                'source_mode':'hub_prepared_offline','artifact_id':'synthetic-preflight','artifact_version':1,
                'research_identity':identity,'research_identity_sha256':self.digest(identity),
                'development_rebinding':{'sample_class':c.SAMPLE},'fill_policy':'forbidden','duplicate_policy':'duplicate_timestamp_reject',
                'missing_data_policy':'no_fill_fail_closed','future_data_policy':'requested_end_exclusive_reject',
                'time_semantics':{'boundary':'start_inclusive_end_exclusive_utc_v1','event_time_field':'row[0]',
                    'timestamp_unit':'milliseconds','timezone':'UTC'},
                'requested_window':{'start_inclusive_ms':start,'end_exclusive_ms':end,'research_timerange':timerange},
                'components':components,'source_identity':'synthetic','source_provenance':'synthetic','producer_node':'synthetic',
                'acquisition':{'acquired_at_utc':'2000-01-14T00:00:00Z'}}
            manifest_raw=self.encode(manifest);bundle=io.BytesIO()
            with zipfile.ZipFile(bundle,'w') as z:
                z.writestr('manifest.json',manifest_raw)
                for name,raw in contents.items():z.writestr(name,raw)
            bundle_raw=bundle.getvalue()
            params={**identity,'research_input_artifact':{**{k:manifest[k] for k in ['source_mode','artifact_id','artifact_version',
                'research_identity','research_identity_sha256']},'bundle_sha256':p.sha(bundle_raw),'manifest_sha256':p.sha(manifest_raw)},
                'research_only':True,'live_forbidden':True,'deploy_forbidden':True,'dry_run_forbidden':True,
                'market_type':'futures','exchange':'binance','fee':0.0005,'slippage_assumption':0.0005,
                'stress_slippage_assumption':0.001,'stake_amount':100,'leverage':1,
                'cost_model':{'version':'actual-notional-fee-funding-slippage-v1','fee_per_side':0.0005,'slippage_per_side':0.0005,
                    'stress_slippage_per_side':0.001,'stake_amount_usdt':100.0,'leverage':1.0,'funding':'native_actual_settlements_signed'},
                'strategy_file_content':source,'strategy_file_sha256':p.sha(source.encode()),'strategy_class':'Synthetic',
                'parent_lineage':[],'informative_pairs':[{'pair':pair,'timeframe':'1h','candle_type':'mark'}]}
            task_raw=self.encode({'params':params})
            refs={'bundle':self.put('11_packages/research_artifacts/synthetic.zip',bundle_raw),
                'manifest':self.put('11_packages/research_artifacts/synthetic.json',manifest_raw),
                'task':self.put('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/synthetic.task.json',task_raw)}
            self.bundle_ref=refs['bundle']
            template={'market_input':refs['bundle'],'sample_class':c.SAMPLE,'materializer':{'dsl_source':{
                'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':p.PINS['deterministic_hypothesis_dsl.py']}}}
            template_ref=self.put('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/synthetic.template.json',self.encode(template))
            self.policy={'policy_id':'synthetic-engineering-only','asset':pair,'expires_at':'2000-02-01T00:00:00Z',
                'mission_source':authority,'template':template_ref,'risk_limits':{'max_lookback_bars':240,'max_loss_fraction':0.1,
                    'max_roi_fraction':0.2,'max_roi_minutes':4320}}
            self.policy_ref=self.put('11_packages/research_supply/synthetic-engineering-only/policy.json',self.encode(self.policy))
            spec={'contract':m.FEATURE_CONTRACT,'authority_reference':authority,
                'expected_inputs':{k+'_sha256':refs[k]['sha256'] for k in refs},
                'selector':{'mode':'fixed_end_contiguous','end_exclusive_ms':end,'bars':48},
                'parent_selectors':[{'class':'Synthetic','method':'populate_entry_trend'}],
                'feature_bindings':[{'kind':'informative','component':'mark','pair':pair,'timeframe':'1h','candle_type':'mark',
                    'fmt':'mark_{column}','method_name':'populate_informative_mark','columns':['close']}]}
            projection=m.build_material_projection(bundle_raw,manifest_raw,task_raw,spec)
            spec_ref=self.put('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/synthetic.spec.json',self.encode(spec))
            projection_ref=self.put('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/synthetic.projection.json',self.encode(projection))
            descriptor={'schema_version':'research_supply_initial_material_v1','policy_sha256':self.digest(self.policy),
                'policy_reference':self.policy_ref,'authority_reference':authority,'expires_at':self.policy['expires_at'],
                'material_role':'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION','source_inputs':refs,'specification_reference':spec_ref,
                'projection_reference':projection_ref,'material_fingerprint':m.material_fingerprint(projection)}
            desc_ref=self.put('11_packages/research_supply/synthetic-engineering-only/initial-material.json',self.encode(descriptor))
            self.context={'material_initial':{'schema_version':'research_supply_initial_material_v1','descriptor_reference':desc_ref,
                'projection_reference':projection_ref,'authority_reference':authority,'material_fingerprint':descriptor['material_fingerprint'],
                'material_role':descriptor['material_role']},'material_projection':projection,
                'request_grammar_projection':{'schema_version':grammar['schema_version'],'execution_schema':'deterministic_hypothesis_dsl_v3',
                    'renderer':template['materializer']['dsl_source']}}
            self.update_request()
    def put(self,name,raw):
        target=self.root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        return {'path':name,'sha256':p.sha(raw)}
    def update_request(self):
        ref=self.put('11_packages/research_supply/synthetic-engineering-only/requests/001/request.json',
            self.encode({'context':self.context,'context_sha256':self.digest(self.context)}))
        self.job={'schema':p.SCHEMA,'mode':'HISTORICAL_INITIAL_CONTEXT_WITH_GRAMMAR',
            'policy_reference':self.policy_ref,'request_reference':ref}
    def run(self):return p.preflight(self.root,self.sources,self.job)
    def hashes(self):return {str(f.relative_to(self.root)):p.sha(f.read_bytes()) for f in self.root.rglob('*') if f.is_file()}
    def close(self):self.tmp.cleanup()

class Boundaries(unittest.TestCase):
    def setUp(self):self.f=SyntheticInitial();self.addCleanup(self.f.close)
    def test_full_original_initial_and_renderer_semantics_never_qualification(self):
        before=self.f.hashes();old=sys.getprofile();r=self.f.run()
        self.assertEqual(r['outcome'],'ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID',r)
        self.assertEqual(r['status'],'NOT_QUALIFIED');self.assertFalse(r['formal_admission']);self.assertFalse(r['runtime_acceptance'])
        self.assertEqual(r['material_summary']['ohlcv_rows'],48);self.assertEqual(r['material_summary']['feature_rows'],[48])
        names={x['function'].split('.')[-1] for x in r['function_trace']}
        self.assertTrue({'initial_material','verify_material_projection','build_feature_material_projection','request_expression_v3',
            'strict_validate','_validate_dsl','validate_execution_contract'}<=names)
        self.assertEqual(before,self.f.hashes());self.assertIs(sys.getprofile(),old)
        self.assertTrue(all(name[:-3] not in sys.modules for name in p.PINS))
    def test_changed_context_cannot_pass_by_rehashing_request(self):
        self.f.context['material_projection']['ohlcv']['rows'][0][4]=1;self.f.update_request()
        self.assertIn('INITIAL_CONTEXT_CHANGED',self.f.run()['reason'])
    def test_grammar_marker_mismatch_rejected_without_runtime_resolve(self):
        self.f.context['request_grammar_projection']['renderer']['sha256']='c'*64;self.f.update_request()
        r=self.f.run();self.assertEqual(r['reason'],'engineering_preflight:ENGINEERING_GRAMMAR_BINDING')
        self.assertFalse(r['runtime_acceptance'])
    def test_missing_bundle_precise_incomplete_no_fake_material(self):
        (self.f.root/self.f.bundle_ref['path']).unlink();r=self.f.run()
        self.assertEqual(r['outcome'],'INCOMPLETE_REQUIRED_ORIGINAL');self.assertEqual(r['missing_reference'],self.f.bundle_ref)
        self.assertNotIn('material_summary',r)
    def test_material_byte_drift_rejected_not_reconstructed_from_context(self):
        (self.f.root/self.f.bundle_ref['path']).write_bytes(b'SYNTHETIC_CORRUPTED');r=self.f.run()
        self.assertEqual(r['outcome'],'REJECTED');self.assertEqual(r['reason'],'material_reopen:reference_hash')
    def test_source_drift_before_any_closure_or_data_read(self):
        name='research_development_material_reopen.py';q=self.f.root/name;q.write_bytes(Path(self.f.sources[name]).read_bytes()+b'\n')
        self.f.sources[name]=str(q);r=self.f.run();self.assertEqual(r['outcome'],'REJECTED')
        self.assertEqual(r['function_trace'],[]);self.assertEqual(r['read_references'],[])
        self.assertTrue(all(name[:-3] not in sys.modules for name in p.PINS))
    def test_no_reopen_or_future_acceptance_used_as_initial_preflight(self):
        self.f.context['material_reopen']={};self.f.update_request();r=self.f.run()
        self.assertEqual(r['reason'],'engineering_preflight:INITIAL_ONLY')
        fake=types.ModuleType('research_supply_migration');fake._QF_VERIFIED_SOURCE_SHA=p.PINS['research_supply_migration.py']
        sys.modules[fake.__name__]=fake
        try:self.assertEqual(self.f.run()['reason'],'engineering_preflight:SOURCE_NAMESPACE_ALREADY_LOADED')
        finally:sys.modules.pop(fake.__name__)
    def test_wrong_role_or_symlink_no_secrets_or_original_file_write(self):
        bad=copy.deepcopy(self.f.job);bad['policy_reference']['path']='09_configs/synthetic-secret.yaml'
        self.assertEqual(p.preflight(self.f.root,self.f.sources,bad)['reason'],'engineering_preflight:DATA_ROLE_OUTSIDE_ENGINEERING_SCOPE')
        target=self.f.root/self.f.bundle_ref['path'];raw=target.read_bytes();target.unlink()
        other=self.f.root/'synthetic-other';other.write_bytes(raw);target.symlink_to(other)
        self.assertEqual(self.f.run()['reason'],'engineering_preflight:REFERENCE_SYMLINK')
    def test_isolated_cli_exit0_is_explicitly_not_runtime_qualification(self):
        jobfile=self.f.root/'synthetic-cli-input.json';jobfile.write_text(json.dumps(self.f.job))
        before=self.f.hashes()
        r=subprocess.run([sys.executable,'-B','-I','-S',str(HERE/'preflight_material.py'),'--root',str(self.f.root),
            '--source-map',str(SOURCE_MAP),'--input',str(jobfile)],capture_output=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr.decode());self.assertEqual(r.stderr,b'')
        out=json.loads(r.stdout);self.assertEqual(out['status'],'NOT_QUALIFIED')
        self.assertEqual(out['outcome'],'ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID')
        self.assertFalse(out['runtime_acceptance']);self.assertEqual(before,self.f.hashes())

if __name__=='__main__':unittest.main(verbosity=2)
