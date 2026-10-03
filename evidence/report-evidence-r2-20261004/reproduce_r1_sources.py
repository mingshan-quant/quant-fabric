"""Expected failures on immutable r1, isolated synthetic parser/front cases."""
import copy
from pathlib import Path
import sys
import unittest
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'));sys.path.insert(0,str(HERE/'fixtures'))
import r1_reporting_evidence as E
from source_cases import observe
from reproduce_r1 import fact,report

class R1SourceNegatives(unittest.TestCase):
    def test_window_pending_not_hidden_by_first_history(self):
        h=fact('HISTORY','OLD');h.update(category='owner_action',period='HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT')
        p=fact('PENDING','SYNTHETIC_REVIEW_REQUIRED');p['category']='owner_action'
        r=report([h,p]);line=next(l for l in E.summary_lines(r,lambda v,n:str(v)[:n]) if 'Owner动作' in l)
        self.assertIn('SYNTHETIC_REVIEW_REQUIRED',line)
    def test_unpaid_bill_not_cash_paid(self):
        observed=observe(E,'actual_api_cost',80,unit='CNY',is_billed_cost=True,payment_status='UNPAID',bind_scope=False)
        r=report();r.update(as_of='2026-10-03T22:05:00Z',source_identity='4'*64)
        r['owner_evidence']=E.project(r,observed)
        line=next(l for l in E.summary_lines(r,lambda v,n:str(v)[:n]) if '费用' in l)
        self.assertNotIn('实付',line)
    def test_index_scope_does_not_expand_native_scope(self):
        f=observe(E,'adoption',0,index_scope='ALL_MISSION',coverage_complete=True,bind_scope=False)['facts'][0]
        self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')
    def test_scalar_score_not_field_coverage(self):
        f=observe(E,'knowledge_coverage',87,unit='SCORE',bind_scope=False)['facts'][0]
        self.assertEqual(f['status'],'FIELD_NOT_CONNECTED')
    def test_zero_bill_does_not_mean_zero_business(self):
        f=observe(E,'actual_api_cost',0,unit='CNY',is_billed_cost=True,coverage_complete=True,api_calls=125,bind_scope=False)['facts'][0]
        self.assertEqual(f['status'],'SOURCE_REPORTED')
if __name__=='__main__':unittest.main(verbosity=2)
