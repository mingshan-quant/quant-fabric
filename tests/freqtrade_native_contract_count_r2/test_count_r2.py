"""Only the v2 count delta; frozen v1/v2 broad suites are not discovered."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
BASE=REPO/'tests/freqtrade_native_contract_v2/fixtures'


def load(name, source):
    spec=importlib.util.spec_from_loader(name,loader=None)
    obj=importlib.util.module_from_spec(spec)
    exec(compile(source,name,'exec'),obj.__dict__)
    return obj


class CountDelta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cash=load('qf_research_cashflow',(BASE/'legacy_cashflow.py').read_bytes())
        cls.modules=patch.dict(sys.modules,{'qf_research_cashflow':cls.cash});cls.modules.start()
        cls.addClassCleanup(cls.modules.stop)
        cls.prior=load('prior_v2',(HERE/'fixtures/prior_v2.py').read_bytes())
        cls.current=load('count_r2',(REPO/'runtime/worker/qf_native_execution_contract.py').read_bytes())

    def setUp(self):
        f=json.loads((BASE/'synthetic_export.json').read_text())
        self.export,self.meta,self.params=f['export'],f['metadata'],f['params']
        self.strategy=f['embedded_strategy_utf8'].encode()
        self.params['cashflow_evidence_contract']['freqtrade_version']='2026.9'
        self.native=self.export['strategy']['SyntheticOnly']
        self.profile={'schema':self.current.NATIVE_FACTS_V2_SCHEMA,'freqtrade_version':'2026.9','source_commit':self.current.FREQTRADE_2026_9_COMMIT,'freqtradebot_sha256':self.current.FREQTRADE_2026_9_PROJECT_BOT_SHA256}
        self.audit={k:v for k,v in self.profile.items() if k!='schema'}

    def call(self,module=None,count=1):
        module=module or self.current
        held=module._unqualified_cashflow(self.profile)
        summary={'native_profit_fields':self.cash.native_profit_fields_for_json(self.native),'total_trades':count,'profit_total_abs':9.79,'profit_total_pct':0.979,'strategy':'SyntheticOnly','pairs':self.native['pairlist'],'timeframe':'1h','timerange':'20000101-20000103','trade_cashflow_evidence':held}
        return module.check_execution_v2(self.export,self.meta,self.params,'SyntheticOnly',self.strategy,'2026.9',execution_contract=self.profile,runtime_identity=self.audit,summary=summary)

    def test_both_reported_counterexamples_reproduce_on_fixed_predecessor(self):
        for native_count,summary_count in [(2,2),(True,1)]:
            with self.subTest(native_count=native_count):
                self.native['total_trades']=native_count
                before=self.call(self.prior,summary_count)
                self.assertEqual(before['checks']['trade_dimensions'],{'quality':'MATCH'})
                self.assertEqual(before['checks']['result_binding'],{'quality':'MATCH'})
                self.assertFalse(before['cashflow']['complete'])

    def test_two_records_declared_for_one_rejected_by_both_groups(self):
        self.native['total_trades']=2
        result=self.call(count=2)
        for group in ['trade_dimensions','result_binding']:
            self.assertEqual(result['checks'][group],{'quality':'MISMATCH','field':'native.total_trades_vs_records'})

    def test_bool_count_cannot_equal_summary_integer(self):
        self.native['total_trades']=True
        result=self.call(count=1)
        for group in ['trade_dimensions','result_binding']:
            self.assertEqual(result['checks'][group],{'quality':'MISMATCH','field':'native.total_trades'})

    def test_unknown_missing_and_wrong_types_fail_closed(self):
        for value in [None,False,1.0,'1',-1,10001]:
            with self.subTest(value=value):
                self.native['total_trades']=value
                result=self.call()
                expected='UNKNOWN' if value is None else 'MISMATCH'
                for group in ['trade_dimensions','result_binding']:
                    self.assertEqual(result['checks'][group]['quality'],expected)
        del self.native['total_trades']
        self.assertEqual(self.call()['checks']['trade_dimensions']['quality'],'UNKNOWN')

    def test_legal_zero_one_and_upper_bound_counts(self):
        trade=deepcopy(self.native['trades'][0])
        for count in [0,1,10000]:
            with self.subTest(count=count):
                self.native['trades']=[trade]*count
                self.native['total_trades']=count
                result=self.call(count=count)
                self.assertEqual(result['checks']['trade_dimensions'],{'quality':'MATCH'})
                self.assertEqual(result['checks']['result_binding'],{'quality':'MATCH'})
                self.assertEqual(result['cashflow']['status'],'UNKNOWN')
                self.assertIsNone(result['cashflow']['totals'])
                self.assertFalse(result['formal_acceptance'])

    def test_records_over_bound_rejected_even_if_declared_equal(self):
        self.native['trades']*=10001
        self.native['total_trades']=10001
        for group in ['trade_dimensions','result_binding']:
            self.assertEqual(self.call(count=10001)['checks'][group]['field'],'bounded_trades')

    def test_legacy_branch_output_unchanged_for_affected_cases(self):
        self.params['cashflow_evidence_contract']['freqtrade_version']='2026.8'
        for count in [1,2,True,None]:
            with self.subTest(count=count):
                self.native['total_trades']=count
                args=(self.export,self.meta,self.params,'SyntheticOnly',self.strategy,'2026.8')
                self.assertEqual(self.prior.check_execution(*args),self.current.check_execution(*args))

    def test_false_summary_count_remains_rejected(self):
        self.native['total_trades']=1
        result=self.call(count=True)
        self.assertEqual(result['checks']['result_binding']['field'],'summary.total_trades')

    def test_original_task_count_bound_not_lost_with_cashflow_disabled(self):
        self.native['trades']*=2
        self.native['total_trades']=2
        contract=self.params['cashflow_evidence_contract']
        contract['max_trades']=1
        for group in ['trade_dimensions','result_binding']:
            self.assertEqual(self.call(count=2)['checks'][group]['field'],'native.total_trades_bound')
        for value in [None,True,0,10001,'2']:
            with self.subTest(value=value):
                contract['max_trades']=value
                expected='UNKNOWN' if value is None else 'MISMATCH'
                self.assertEqual(self.call(count=2)['checks']['trade_dimensions']['quality'],expected)


if __name__=='__main__':unittest.main(verbosity=2)
