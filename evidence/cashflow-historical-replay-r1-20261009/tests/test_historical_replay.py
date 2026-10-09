"""Synthetic offline capsule/claim custody tests; no market, DB or Provider."""
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
RUNTIME=HERE.parent/'runtime'
sys.path.insert(0,str(RUNTIME));sys.path.insert(0,str(HERE))
import qf_research_cashflow as cash
import qf_native_execution_contract as native
import qf_native_execution_artifact as artifact
import native_execution_result_custody as custody


def digest(value): return hashlib.sha256(cash.canonical_bytes(value)).hexdigest()


def seal(value):
    value.pop('canonical_sha256',None);value['canonical_sha256']=digest(value);return value


def synthetic_old(current):
    value=deepcopy(current);value['implementation_version']='1.0.1';return seal(value)


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m);return m


class Tests(unittest.TestCase):
    def setUp(self):
        fixture=json.loads((HERE/'synthetic_export.json').read_text())
        self.export,self.params,self.metadata=fixture['export'],fixture['params'],fixture['metadata']
        self.strategy=fixture['embedded_strategy_utf8'].encode();self.name='SyntheticOnly'
        self.window=(946684900,946684901)
        self.params.update(require_native_execution_contract_v1=True,research_only=True,candidate_stage='discovery',
            live_forbidden=True,dry_run_forbidden=True,strategy_class=self.name,
            require_cashflow_worker_identity={'version':'SYNTHETIC','package_hash':'1'*64,'source_hash':'2'*64,
                'manifest_identity_hash':'3'*64},deterministic_validator_metadata={'bundle_sha256':'4'*64,
                'execution_contract_sha256':'5'*64,'freqtrade_version_expected':'2026.8'})
        self.current=cash.build_cashflow_evidence(self.export,self.name,self.params)
        assert self.current['valid'] and self.current['complete']
        self.old=synthetic_old(self.current)
        n=self.export['strategy'][self.name]
        self.summary={'native_profit_fields':cash.native_profit_fields_for_json(n),'total_trades':1,
            'profit_total_abs':9.79,'profit_total_pct':.979,'strategy':self.name,'pairs':n['pairlist'],
            'timeframe':'1h','timerange':n['timerange'],'trade_cashflow_evidence':self.old}
        self.capsule=self.make_capsule()

    def make_capsule(self):
        snapshot={'stats':cash.canonical_bytes(self.export),'metadata':cash.canonical_bytes(self.metadata),
            'embedded':self.strategy,'basename':'SYNTHETIC.zip','archive':b'SYNTHETIC_NOT_NATIVE_ZIP'}
        audit={'schema_version':'freqtrade_offline_metadata_runtime_audit_v1','status':'installed',
            'installed_at':'2000-01-01T00:01:40+00:00','bundle_sha256':'4'*64,'contract_sha256':'5'*64,
            'network_block':'ccxt_sync_and_async_fetch_for_binanceusdm','freqtrade_version':'2026.8'}
        return artifact.make_capsule(snapshot,cash.canonical_bytes(audit),self.window)

    def check(self):
        return native.check_execution(self.export,self.metadata,self.params,self.name,self.strategy,'2026.8',
            summary=self.summary,expected_run_seconds=self.window)

    def recompute(self):
        return artifact.recompute_native_execution(self.capsule,self.params,self.summary,self.window)

    def test_explicit_old_projection_verifies_both_hashes_and_no_mutation(self):
        before=deepcopy((self.current,self.old))
        result=cash.replay_historical_cashflow_report(self.current,self.old)
        self.assertEqual(result,self.old);self.assertNotEqual(result['canonical_sha256'],self.current['canonical_sha256'])
        self.assertEqual((self.current,self.old),before)
        self.assertEqual(result['totals'],self.current['totals']);self.assertEqual(result['trades'],self.current['trades'])
    def test_current_identity_and_no_summary_behavior_preserved(self):
        old=load('old_cashflow',HERE/'original_cashflow_1_0_2.py')
        with patch.dict(sys.modules,{'qf_research_cashflow':old}):
            contract=load('old_contract',HERE/'original_native_contract.py')
        args=(self.export,self.metadata,self.params,self.name,self.strategy,'2026.8')
        self.assertEqual(old.build_cashflow_evidence(self.export,self.name,self.params),self.current)
        self.assertEqual(contract.check_execution(*args),native.check_execution(*args))
        self.summary['trade_cashflow_evidence']=self.current
        self.assertEqual(contract.check_execution(*args,summary=self.summary,expected_run_seconds=self.window),self.check())
    def test_real_contract_and_capsule_reproduce_original_identity(self):
        result=self.check();self.assertEqual(result['checks']['result_binding']['quality'],'MATCH')
        self.assertEqual(result['cashflow'],self.old)
        report=self.recompute();self.assertTrue(report['conformant']);self.assertEqual(report['cashflow_sha256'],self.old['canonical_sha256'])
    def test_previous_contract_rejects_same_synthetic_old_report(self):
        old=load('old_cashflow',HERE/'original_cashflow_1_0_2.py')
        with patch.dict(sys.modules,{'qf_research_cashflow':old}):
            contract=load('old_contract',HERE/'original_native_contract.py')
        r=contract.check_execution(self.export,self.metadata,self.params,self.name,self.strategy,'2026.8',
            summary=self.summary,expected_run_seconds=self.window)
        self.assertEqual(r['checks']['result_binding']['quality'],'MISMATCH')
    def test_unknown_version_and_schema_even_self_hashed_rejected(self):
        for version in ('1.0.0','1.0.3','2026.9',None):
            value=deepcopy(self.old);value['implementation_version']=version;seal(value)
            with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
        value=deepcopy(self.old);value['schema']='other';seal(value)
        with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
    def test_arbitrary_historical_canonical_hash_rejected(self):
        value=deepcopy(self.old);value['canonical_sha256']='0'*64
        with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
        current=deepcopy(self.current);current['canonical_sha256']='0'*64
        with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(current,self.old)
    def test_fee_totals_or_rows_mutation_self_hashed_rejected(self):
        for change in (lambda v:v['totals'].update(fees='0'),lambda v:v['trades'][0].update(fee_open='0'),
            lambda v:v['transactions'][0].update(cashflow='0')):
            value=deepcopy(self.old);change(value);seal(value)
            with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
    def test_input_contract_source_count_and_boolean_alias_mutations_rejected(self):
        for change in (lambda v:v.update(input_sha256='0'*64),lambda v:v.update(contract_sha256='0'*64),
            lambda v:v['source'].update(commit='0'*40),lambda v:v['count'].update(emitted=True),
            lambda v:v.update(extra='unreviewed')):
            value=deepcopy(self.old);change(value);seal(value)
            with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
    def test_invalid_incomplete_or_current_math_changed_not_projected(self):
        for change in (lambda v:v.update(valid=False),lambda v:v.update(complete=False),
            lambda v:v.update(status='UNKNOWN'),lambda v:v.update(errors=[{'code':'failure'}])):
            value=deepcopy(self.old);change(value);seal(value)
            with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(self.current,value)
        self.export['strategy'][self.name]['trades'][0]['funding_fees']='1'
        bad=cash.build_cashflow_evidence(self.export,self.name,self.params)
        self.assertFalse(bad['valid'])
        with self.assertRaises(cash.CashflowError):cash.replay_historical_cashflow_report(bad,self.old)
    def test_wrong_fee_in_actual_capsule_cannot_be_hidden_by_old_report(self):
        self.export['strategy'][self.name]['trades'][0]['fee_open']='0.002';self.capsule=self.make_capsule()
        self.assertFalse(self.recompute()['conformant'])
    def test_missing_trade_not_fabricated_from_report(self):
        self.export['strategy'][self.name]['trades']=[];self.capsule=self.make_capsule()
        self.assertFalse(self.recompute()['conformant'])

    def custody_args(self,root):
        task,claim,generation='SYNTHETIC_TASK','SYNTHETIC_CLAIM','SYNTHETIC_GENERATION'
        runtime=self.params['require_cashflow_worker_identity']
        att={'node_id':'local-01','attestation_status':'VERIFIED','runtime_identity_match':True,
            'authenticated_scope':'node_bound','conflicts':[],
            'lineage':{'task_id':task,'claim_id':claim,'node_id':'local-01'},
            'runtime_identity':dict(runtime,runtime_instance_id=generation,worker_version=runtime['version'])}
        result={'task_id':task,'result_id':'SYNTHETIC_RESULT','node_id':'local-01','kernel_commit_seq':4,
            'producer_attestation':deepcopy(att)}
        source={'task_id':task,'evidence_id':'SYNTHETIC_SOURCE','evidence_type':artifact.ARCHIVE_TYPE,
            'stored_as':'SYNTHETIC.zip','content_sha256':artifact.sha(self.capsule),'kernel_commit_seq':3,
            'timestamp':'2000-01-01T00:01:43+00:00','node_id':'local-01','producer_attestation':deepcopy(att)}
        claim_row={'task_id':task,'claim_id':claim,'worker_generation':generation,'target_node':'local-01',
            '_v8_commit_seq':2,'claimed_at':'2000-01-01T00:01:39+00:00'}
        report=self.recompute();self.assertTrue(report['conformant'])
        self.summary['native_execution_conformance']={'schema_version':artifact.SCHEMA,'requested':True,'report':report,
            'producer_claim':{'task_id':task,'claim_id':claim,'worker_generation':generation}}
        ev={'structured_backtest_result':self.summary,'backtest_command':{
            'started_at':'2000-01-01T00:01:40+00:00','finished_at':'2000-01-01T00:01:41+00:00'}}
        path=root/'03_evidence/inbox';path.mkdir(parents=True);(path/'SYNTHETIC.zip').write_bytes(self.capsule)
        return ev,result,[source],self.params,claim_row,root

    def test_actual_custody_exact_report_guard_preserved_and_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=self.custody_args(Path(tmp));result=custody.recompute_received(*args)
            self.assertTrue(result['hub_recomputed']);self.assertFalse(result['formal_acceptance'])
            self.assertEqual(result['report']['cashflow_sha256'],self.old['canonical_sha256'])
    def test_custody_original_report_tamper_still_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=self.custody_args(Path(tmp));self.summary['native_execution_conformance']['report']['cashflow_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'producer_report_not_reproduced'):custody.recompute_received(*args)
    def test_custody_claim_source_and_receipt_guards_not_bypassed(self):
        for field in ('claim','source','order'):
            with tempfile.TemporaryDirectory() as tmp:
                args=list(self.custody_args(Path(tmp)))
                if field=='claim':args[4]=dict(args[4],worker_generation='DIFFERENT')
                elif field=='source':args[2]=[dict(args[2][0],content_sha256='0'*64)]
                else:args[2]=[dict(args[2][0],kernel_commit_seq=5)]
                with self.assertRaises(ValueError):custody.recompute_received(*args)
    def test_decimal_context_and_all_source_inputs_preserved(self):
        from decimal import getcontext
        before=deepcopy((self.export,self.params,self.summary));prior=getcontext().prec
        try:
            getcontext().prec=7;x=self.recompute();getcontext().prec=28;y=self.recompute()
            self.assertEqual(x,y)
        finally:getcontext().prec=prior
        self.assertEqual((self.export,self.params,self.summary),before)


if __name__=='__main__':unittest.main(verbosity=2)
