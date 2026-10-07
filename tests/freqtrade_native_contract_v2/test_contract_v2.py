"""Synthetic, no-dispatch checks for explicit native-facts version branching."""
import ast
from copy import deepcopy
from datetime import datetime, timezone
from decimal import getcontext
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[1]


def pinned_fixture(name):
    pins = json.loads((TESTS / 'SOURCE_INDEX.json').read_text())['fixture_pins']
    data = (TESTS / 'fixtures' / name).read_bytes()
    assert len(data) == pins[name]['size_bytes']
    assert hashlib.sha256(data).hexdigest() == pins[name]['sha256']
    return data


def module(name, source):
    spec = importlib.util.spec_from_loader(name, loader=None)
    obj = importlib.util.module_from_spec(spec)
    exec(compile(source, name, 'exec'), obj.__dict__)
    return obj


class NativeContractV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # These fixed modules have only stdlib imports. There is no Freqtrade
        # constructor, CLI, Worker, provider or production config invocation.
        cls.cash = module('qf_research_cashflow', pinned_fixture('legacy_cashflow.py'))
        cls.modules = patch.dict(sys.modules, {'qf_research_cashflow': cls.cash})
        cls.modules.start()
        cls.addClassCleanup(cls.modules.stop)
        cls.legacy_source = pinned_fixture('legacy_native_contract.py')
        cls.candidate_source = (REPO / 'runtime/worker/qf_native_execution_contract.py').read_bytes()
        cls.legacy = module('legacy_contract', cls.legacy_source)
        cls.current = module('candidate_contract', cls.candidate_source)

    def setUp(self):
        f = json.loads(pinned_fixture('synthetic_export.json'))
        self.export, self.metadata, self.params = f['export'], f['metadata'], f['params']
        self.strategy = f['embedded_strategy_utf8'].encode()
        self.native = self.export['strategy']['SyntheticOnly']
        self.profile = {'schema': self.current.NATIVE_FACTS_V2_SCHEMA,
                        'freqtrade_version':'2026.9',
                        'source_commit':self.current.FREQTRADE_2026_9_COMMIT,
                        'freqtradebot_sha256':self.current.FREQTRADE_2026_9_PROJECT_BOT_SHA256}
        self.audit = {k:v for k,v in self.profile.items() if k != 'schema'}

    def call(self, module=None, version='2026.8', **kwargs):
        return (module or self.current).check_execution(self.export, self.metadata,
            self.params, 'SyntheticOnly', self.strategy, version, **kwargs)

    def call_v2(self, version='2026.9', **kwargs):
        return self.current.check_execution_v2(self.export, self.metadata,
            self.params, 'SyntheticOnly', self.strategy, version,
            execution_contract=kwargs.pop('execution_contract',self.profile),
            runtime_identity=kwargs.pop('runtime_identity',self.audit), **kwargs)

    def v2_params(self):
        # A distinct synthetic request; never rewrite an accepted old request.
        self.params = deepcopy(self.params)
        self.params['cashflow_evidence_contract']['freqtrade_version'] = '2026.9'

    def test_legacy_public_entry_and_basic_helpers_ast_unchanged(self):
        for name in ['check_execution','need','integer','number','cli_float']:
            with self.subTest(name=name):
                def tree(source):
                    return ast.dump(next(n for n in ast.parse(source).body
                        if isinstance(n, ast.FunctionDef) and n.name==name),include_attributes=False)
                self.assertEqual(tree(self.legacy_source),tree(self.candidate_source))

    def test_legacy_complete_cashflow_and_native_outputs_unchanged(self):
        old, new = self.call(self.legacy), self.call()
        self.assertEqual(old,new)
        self.assertTrue(new['cashflow']['complete'])
        self.assertTrue(new['cashflow']['valid'])
        self.assertEqual(new['cashflow']['totals']['reconstructed_net_profit'],'9.79')
        self.assertFalse(new['formal_acceptance'])

    def test_legacy_negative_and_unknown_outputs_unchanged(self):
        fixture = deepcopy((self.export,self.metadata,self.params,self.strategy))
        cases = [
            lambda:self.native.update(freqtrade_version='2026.9'),
            lambda:self.native.update(pairlist=['ETH/USDT:USDT']),
            lambda:self.metadata['SyntheticOnly'].update(backtest_start_ts=True),
            lambda:self.native.update(starting_balance=999),
            lambda:self.native.update(max_open_trades=4),
            lambda:self.native.update(stake_amount='NaN'),
            lambda:self.native.update(total_trades=2),
            lambda:self.native['trades'][0].update(funding_fees=None),
            lambda:self.native['trades'][0]['orders'].pop(),
            lambda:self.native['trades'][0].update(pair='ETH/USDT:USDT'),
            lambda:self.params.update(timerange='UNSUPPORTED'),
            lambda:self.params.pop('initial_balance'),
            lambda:self.params['cashflow_evidence_contract'].update(freqtrade_version='2026.9'),
            lambda:self.params['cashflow_evidence_contract'].update(fee_rate_per_leg='0.002'),
            lambda:self.native.update(trades=[],total_trades=0,profit_total_abs='0'),
        ]
        for i, mutate in enumerate(cases):
            with self.subTest(case=i):
                self.export,self.metadata,self.params,self.strategy=deepcopy(fixture)
                self.native=self.export['strategy']['SyntheticOnly']
                mutate()
                self.assertEqual(self.call(self.legacy),self.call())
        for version in [None,'2026.9','2026.8.dev','2026.10']:
            with self.subTest(version=version):
                self.assertEqual(self.call(self.legacy,version),self.call(version=version))

    def test_old_entry_refuses_new_version_even_with_new_profile_in_params(self):
        self.v2_params()
        self.params['native_execution_contract']=self.profile
        result=self.call(version='2026.9')
        self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')
        self.assertFalse(result['cashflow']['valid'])

    def test_v2_exact_profile_checks_facts_but_never_calls_legacy_cashflow(self):
        self.v2_params()
        with patch.object(self.current,'build_cashflow_evidence',side_effect=AssertionError('legacy engine must not run')):
            result=self.call_v2()
        self.assertEqual(result['checks']['runtime_version_consistency_only'],{'quality':'MATCH'})
        for group in ['strategy_bytes_and_metadata','requested_dimensions','time_units_and_windows','resolved_settings','balance_agreement','trade_dimensions']:
            self.assertEqual(result['checks'][group],{'quality':'MATCH'})
        self.assertEqual(result['cashflow']['status'],'UNKNOWN')
        self.assertIsNone(result['cashflow']['totals'])
        self.assertIsNone(result['cashflow']['count']['observed'])
        self.assertFalse(result['cashflow']['complete'])
        self.assertFalse(result['cashflow']['valid'])
        self.assertEqual(result['fee_observation'],'UNRECONCILED')
        self.assertEqual(result['cashflow_qualification'],'NOT_QUALIFIED_FOR_2026.9')
        self.assertFalse(result['formal_acceptance'])

    def test_old_cashflow_request_is_not_reinterpreted_as_new_version(self):
        with patch.object(self.current,'build_cashflow_evidence',side_effect=AssertionError('no reuse')):
            result=self.call_v2()
        self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')
        self.assertFalse(result['cashflow']['complete'])

    def test_v2_requires_exact_explicit_schema_and_source(self):
        self.v2_params()
        for profile in [None,{},self.profile|{'schema':'v1'},self.profile|{'freqtrade_version':'2026.8'},self.profile|{'source_commit':'0'*40},self.profile|{'freqtradebot_sha256':'0'*64},self.profile|{'signature':'SYNTHETIC_NOT_ACCEPTED'}]:
            with self.subTest(profile=profile):
                with self.assertRaises(self.current.FactError): self.call_v2(execution_contract=profile)

    def test_bound_audit_absence_is_unknown_and_never_falls_back_to_params(self):
        self.v2_params()
        self.params['runtime_identity']=dict(self.audit)
        for identity in [None,{},self.audit|{'source_commit':None}]:
            with self.subTest(identity=identity):
                result=self.call_v2(runtime_identity=identity)
                self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'UNKNOWN')
        self.assertEqual(self.call_v2(version=None)['checks']['runtime_version_consistency_only']['quality'],'UNKNOWN')

    def test_bound_runtime_version_commit_or_actual_bot_drift_rejected(self):
        self.v2_params()
        for key,value in [('freqtrade_version','2026.8'),('source_commit','0'*40),('freqtradebot_sha256','0'*64)]:
            with self.subTest(key=key):
                result=self.call_v2(runtime_identity=self.audit|{key:value})
                self.assertEqual(result['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')
        for version in ['2026.8','2026.9.dev','2026.10']:
            self.assertEqual(self.call_v2(version)['checks']['runtime_version_consistency_only']['quality'],'MISMATCH')

    def test_contradictory_native_version_not_ignored(self):
        self.v2_params()
        self.native['freqtrade_version']='2026.8'
        result=self.call_v2()
        self.assertEqual(result['checks']['runtime_version_consistency_only']['field'],'native.freqtrade_version')

    def test_v2_inherits_time_pair_and_balance_guards(self):
        self.v2_params()
        self.native['pairlist']=['ETH/USDT:USDT']
        self.metadata['SyntheticOnly']['backtest_start_ts']*=1000
        self.native['starting_balance']=999
        self.native['dry_run_wallet']=999
        result=self.call_v2()
        for group in ['requested_dimensions','time_units_and_windows','balance_agreement']:
            self.assertEqual(result['checks'][group]['quality'],'MISMATCH')

    def test_v2_does_not_upgrade_legacy_valid_summary_to_cashflow_acceptance(self):
        old_cash=self.call()['cashflow']
        self.v2_params()
        summary={'native_profit_fields':self.cash.native_profit_fields_for_json(self.native),
                 'total_trades':1,'profit_total_abs':9.79,'profit_total_pct':0.979,
                 'strategy':'SyntheticOnly','pairs':self.native['pairlist'],
                 'timeframe':'1h','timerange':'20000101-20000103',
                 'trade_cashflow_evidence':old_cash}
        result=self.call_v2(summary=summary)
        self.assertEqual(result['checks']['result_binding']['quality'],'MISMATCH')
        self.assertEqual(result['checks']['result_binding']['field'],'summary.cashflow_recompute')
        summary['trade_cashflow_evidence']=result['cashflow']
        result=self.call_v2(summary=summary)
        self.assertEqual(result['checks']['result_binding'],{'quality':'MATCH'})
        self.assertFalse(result['cashflow']['complete'])
        self.assertFalse(result['formal_acceptance'])

    def test_inputs_not_mutated_and_decimal_context_restored(self):
        self.v2_params()
        before=deepcopy((self.export,self.metadata,self.params,self.profile,self.audit))
        prior=getcontext().prec
        try:
            getcontext().prec=7
            self.call_v2()
            self.assertEqual(getcontext().prec,7)
        finally: getcontext().prec=prior
        self.assertEqual(before,(self.export,self.metadata,self.params,self.profile,self.audit))

    def test_actual_upstream_export_metadata_seconds_and_no_version_fallback(self):
        source=pinned_fixture('upstream_optimize_reports.py')
        node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='generate_backtest_stats')
        # Only this original function body executes. Strategy statistics and
        # comparison/market data are explicit synthetic boundaries, not a run.
        env={'get_BacktestResultType_default':lambda:{'strategy':{}},
             'calculate_market_change':lambda *a,**k:0,
             'generate_strategy_stats':lambda *a,**k:deepcopy(self.native),
             'generate_strategy_comparison':lambda **k:[],}
        future=ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[future,node],type_ignores=[])),'fixed-upstream-generator','exec'),env)
        content={'SyntheticOnly':{'run_id':'a'*40,'backtest_start_time':946684900,'config':{'timeframe':'1h'}}}
        result=env['generate_backtest_stats']({'BTC/USDT:USDT':object()},content,datetime(2000,1,1,tzinfo=timezone.utc),datetime(2000,1,3,tzinfo=timezone.utc))
        self.assertEqual(result['metadata']['SyntheticOnly']['backtest_start_ts']*1000,self.native['backtest_start_ts'])
        self.assertEqual(result['metadata']['SyntheticOnly']['backtest_end_ts']*1000,self.native['backtest_end_ts'])
        self.assertNotIn('freqtrade_version',result['metadata']['SyntheticOnly'])
        self.v2_params(); self.metadata=result['metadata']
        self.assertEqual(self.call_v2()['checks']['time_units_and_windows'],{'quality':'MATCH'})


if __name__=='__main__':
    unittest.main(verbosity=2)
