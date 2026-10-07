"""No SDK, exchange, Worker, archive CLI or provider. Exact core data replay."""
import ast
from copy import deepcopy
from decimal import Decimal, getcontext
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;D=HERE.parents[1];F=HERE/'fixtures'
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

class CashflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.legacy=load('qf_research_cashflow',F/'legacy_cashflow.py')
        assert hashlib.sha256((F/'legacy_cashflow.py').read_bytes()).hexdigest()=='bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'
        cls.modules=patch.dict(sys.modules,{'qf_research_cashflow':cls.legacy});cls.modules.start();cls.addClassCleanup(cls.modules.stop)
        cls.cash=load('qf_native_cashflow_v2',D/'runtime/worker/qf_native_cashflow_v2.py')
        cls.native_modules=patch.dict(sys.modules,{'qf_native_cashflow_v2':cls.cash});cls.native_modules.start();cls.addClassCleanup(cls.native_modules.stop)
        cls.native=load('new_native',D/'runtime/worker/qf_native_execution_contract.py')
        cls.old=load('old_native',F/'legacy_native_contract.py')
    def setUp(self):
        f=json.loads((F/'synthetic_export.json').read_text())
        self.export,self.metadata,self.params=f['export'],f['metadata'],f['params'];self.strategy=f['embedded_strategy_utf8'].encode()
        self.old_params=deepcopy(self.params)
        self.params['freqtrade_version']='2026.9';c=self.params['cashflow_evidence_contract']
        c.update(schema='cashflow_evidence_v2',freqtrade_version='2026.9',source_commit=self.cash.PROFILE['source_commit'],export_order_profile='native_bt_data_columns_minified',funding_basis='native_signed_trade_aggregate_positive_income_added_once')
        self.audit=dict(self.cash.PROFILE,freqtradebot_sha256=self.native.FREQTRADE_2026_9_PROJECT_BOT_SHA256)
        self.profile=dict(self.audit,schema=self.native.NATIVE_FACTS_V3_SCHEMA,cashflow_schema=self.cash.SCHEMA)
    def cash_call(self,**kwargs):
        return self.cash.build_cashflow_evidence_v2(self.export,'SyntheticOnly',self.params,runtime_version=kwargs.pop('runtime_version','2026.9'),runtime_identity=kwargs.pop('runtime_identity',self.audit),**kwargs)
    def native_call(self,**kwargs):
        return self.native.check_execution_v3(self.export,self.metadata,self.params,'SyntheticOnly',self.strategy,'2026.9',execution_contract=kwargs.pop('execution_contract',self.profile),runtime_identity=kwargs.pop('runtime_identity',self.audit),**kwargs)
    def core_projection(self,version):
        # Native dataframe/order rows are untouched. The small stats envelope
        # is explicitly derived engineering metadata, never a native CLI ZIP.
        core=json.loads((F/f'actual-core-{version}.json').read_text());rows=core['native_result_dataframe']
        total=sum((Decimal(str(x['profit_abs'])) for x in rows),Decimal(0))
        return {'strategy':{'SyntheticOnly':{'trades':rows,'total_trades':len(rows),'profit_total_abs':str(total),'trading_mode':'futures','stake_currency':'USDT'}}}
    def test_real_fixed_core_exports_have_same_cashflows(self):
        old=self.core_projection('2026.8');new=self.core_projection('2026.9');self.assertEqual(old,new)
        old_result=self.legacy.build_cashflow_evidence(old,'SyntheticOnly',self.old_params)
        self.export=new;result=self.cash_call()
        self.assertTrue(result['valid'],result['errors']);self.assertTrue(old_result['valid'],old_result['errors'])
        self.assertEqual(result['totals'],old_result['totals']);self.assertEqual(result['transactions'],old_result['transactions']);self.assertEqual(result['count']['emitted'],14)
        self.assertNotEqual(result['schema'],old_result['schema']);self.assertFalse(result['formal_acceptance'])
    def test_success_and_summary_binding(self):
        result=self.native_call();cash=result['cashflow'];self.assertTrue(cash['valid']);self.assertEqual(result['fee_observation'],'RECONCILED_MINIFIED_NATIVE_LEGS')
        summary={'native_profit_fields':self.legacy.native_profit_fields_for_json(self.export['strategy']['SyntheticOnly']),'total_trades':1,'profit_total_abs':9.79,'profit_total_pct':.979,'strategy':'SyntheticOnly','pairs':['BTC/USDT:USDT'],'timeframe':'1h','timerange':'20000101-20000103','trade_cashflow_evidence':cash}
        self.assertEqual(self.native_call(summary=summary)['checks']['result_binding']['quality'],'MATCH')
        summary['trade_cashflow_evidence']['totals']['fees']='0'
        self.assertEqual(self.native_call(summary=summary)['checks']['result_binding']['quality'],'MISMATCH')
    def test_old_entry_and_v2_outputs_preserved(self):
        args=(self.export,self.metadata,self.old_params,'SyntheticOnly',self.strategy,'2026.8')
        self.assertEqual(self.old.check_execution(*args),self.native.check_execution(*args))
        old_source=(F/'legacy_native_contract.py').read_text();new_source=(D/'runtime/worker/qf_native_execution_contract.py').read_text()
        for n in ['check_execution','need','integer','number','cli_float']:
            def node(s):return ast.dump(next(x for x in ast.parse(s).body if isinstance(x,ast.FunctionDef) and x.name==n),include_attributes=False)
            self.assertEqual(node(old_source),node(new_source))
        p=deepcopy(self.old_params);p['cashflow_evidence_contract']['freqtrade_version']='2026.9'
        c={k:self.audit[k] for k in ['freqtrade_version','source_commit','freqtradebot_sha256']};c['schema']=self.native.NATIVE_FACTS_V2_SCHEMA
        r=self.native.check_execution_v2(self.export,self.metadata,p,'SyntheticOnly',self.strategy,'2026.9',execution_contract=c,runtime_identity=self.audit)
        self.assertEqual(r['cashflow']['status'],'UNKNOWN');self.assertIsNone(r['cashflow']['totals'])
    def test_old_request_not_upgraded(self):
        self.params=self.old_params;result=self.cash_call();self.assertFalse(result['complete']);self.assertIsNone(result['totals'])
        result=self.native.check_execution(self.export,self.metadata,self.old_params,'SyntheticOnly',self.strategy,'2026.9')
        self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')
    def test_source_drift_or_missing_runtime_fail_closed(self):
        for field in self.cash.PROFILE:
            with self.subTest(field=field):
                r=self.cash_call(runtime_identity=self.audit|{field:None});self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['totals'])
                r=self.cash_call(runtime_identity=self.audit|{field:'DRIFT'});self.assertEqual(r['status'],'MISMATCH')
        self.assertEqual(self.cash_call(runtime_version=None)['status'],'UNKNOWN')
    def test_missing_rows_boolean_count_and_amount_fail_closed(self):
        baseline=deepcopy(self.export)
        for mutate in [lambda n:n.update(total_trades=True),lambda n:n.update(total_trades=2),lambda n:n['trades'][0].update(amount=True),lambda n:n['trades'][0]['orders'].pop()]:
            self.export=deepcopy(baseline);mutate(self.export['strategy']['SyntheticOnly']);r=self.cash_call();self.assertFalse(r['complete']);self.assertIsNone(r['totals'])
    def test_missing_fee_and_wrong_fee_contract_not_zeroed(self):
        baseline=deepcopy(self.export)
        for value in (None,'NaN',False,'-0.001','0.002'):
            with self.subTest(value=value):
                self.export=deepcopy(baseline);self.export['strategy']['SyntheticOnly']['trades'][0]['fee_open']=value
                r=self.cash_call();self.assertFalse(r['complete']);self.assertFalse(r['valid']);self.assertIsNone(r['totals'])
    def test_offsetting_trade_errors_cannot_hide_in_aggregate(self):
        self.export=self.core_projection('2026.9');rows=self.export['strategy']['SyntheticOnly']['trades']
        rows[0]['profit_abs']=str(Decimal(str(rows[0]['profit_abs']))+1)
        rows[1]['profit_abs']=str(Decimal(str(rows[1]['profit_abs']))-1)
        r=self.cash_call();self.assertFalse(r['valid']);self.assertTrue(r['complete'])
        self.assertTrue(r['reconciliation']['aggregate_agrees']);self.assertFalse(r['reconciliation']['all_trades_agree'])
    def test_v3_core_source_and_schema_bound(self):
        for k in ('trade_model_sha256','exchange_sha256','backtesting_sha256'):
            with self.subTest(key=k):
                result=self.native_call(runtime_identity=self.audit|{k:'DRIFT'})
                self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')
                self.assertFalse(result['cashflow']['valid']);self.assertIsNone(result['cashflow']['totals'])
        with self.assertRaises(self.native.FactError):self.native_call(execution_contract=self.profile|{'schema':'qf_native_execution_contract_v2'})
    def test_unknown_funding_and_full_order_profile_not_silently_dropped(self):
        self.export=self.core_projection('2026.9');t=self.export['strategy']['SyntheticOnly']['trades'][0];t['funding_fees']=None
        self.assertFalse(self.cash_call()['complete'])
        self.export=self.core_projection('2026.9');self.export['strategy']['SyntheticOnly']['trades'][0]['orders'][0]['funding_fee']=None
        r=self.cash_call();self.assertFalse(r['complete']);self.assertEqual(r['errors'][0]['code'],'unsupported_order_export_profile')
    def test_funding_not_added_twice_and_per_trade_mismatch_retained(self):
        self.export=self.core_projection('2026.9');base=self.cash_call();self.assertTrue(base['valid'])
        t=self.export['strategy']['SyntheticOnly']['trades'][0];t['funding_fees']*=2
        r=self.cash_call();self.assertEqual(r['status'],'MISMATCH');self.assertTrue(r['complete']);self.assertFalse(r['valid']);self.assertIsNotNone(r['totals'])
    def test_new_funding_reprocessing_keeps_recorded_order_fee(self):
        results={}
        for version in ('2026.8','2026.9'):
            self_obj=SimpleNamespace(funding_fee_running=0.0);order=SimpleNamespace(ft_order_side='buy',funding_fee=.25)
            source=(F/f'funding-reprocess-{version}.py').read_text();exec(compile(source,'fixed_original_funding_fragment','exec'),{'self':self_obj,'order':order})
            results[version]=order.funding_fee
        self.assertEqual(results,{'2026.8':0.0,'2026.9':.25})
        source=(F/'funding-reprocess-2026.9.py').read_text();o=SimpleNamespace(ft_order_side='buy',funding_fee=None);s=SimpleNamespace(funding_fee_running=None)
        exec(compile(source,'fixed_original_funding_fragment','exec'),{'self':s,'order':o});self.assertEqual(o.funding_fee,0.0)
        # This upstream construction behavior never lets the consumer assume
        # an absent exported funding aggregate is zero.
    def test_inputs_and_decimal_context_unchanged(self):
        before=deepcopy((self.export,self.params,self.audit));prior=getcontext().prec
        try:
            getcontext().prec=7;a=self.cash_call();getcontext().prec=28;b=self.cash_call();self.assertEqual(a,b)
        finally:getcontext().prec=prior
        self.assertEqual(before,(self.export,self.params,self.audit))

if __name__=='__main__':unittest.main(verbosity=2)
