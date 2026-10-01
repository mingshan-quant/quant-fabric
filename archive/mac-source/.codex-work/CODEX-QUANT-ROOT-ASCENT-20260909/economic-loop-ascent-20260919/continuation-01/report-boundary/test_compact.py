import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

B=Path(__file__).resolve().parent
C=B.parent
sys.path.insert(0,str(C/'operations/candidate/10_scripts'))

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
    return obj

r=module(B/'candidate/operating_report.py','candidate_report')
old=module(C/'operations/candidate/10_scripts/operating_report.py','prior_report')
record=json.loads((C/'natural-report-20260920-seal.json').read_bytes())
REPORT=next(x['value'] for x in record['files'] if x['path'].endswith('0001.json'))

class Compact(unittest.TestCase):
    def test_exact_natural_failure_reproduced(self):
        body=old.render_markdown(REPORT)
        self.assertEqual(len(body),4338)
        with self.assertRaisesRegex(ValueError,'FULL_BODY_EXCEEDS'):
            old._single_body_guard(body.encode(),body,4000)

    def test_same_snapshot_essential_scopes_and_native_guard(self):
        before=copy.deepcopy(REPORT);body=r.render_markdown(REPORT)
        self.assertLessEqual(len(body),3900)
        r._single_body_guard(body.encode(),body,4000)
        self.assertEqual(REPORT,before)
        for expected in ('-55.38112419','-50.98814109','UNKNOWN','WAIT_SAME_CONTRACT_REPAIR',
                         '不自动晋级','04_reports/operating_daily/qf-daily-20260920-bj0600/current.json',
                         'RESULT_TERMINAL_COMMIT_BINDING','不是实付'):
            self.assertIn(expected,body)
        for d in REPORT['seven_dimensions']['dimensions']:
            self.assertIn(d['name'],body)

    def test_many_events_are_summary_not_clipped_body_or_false_zero(self):
        report=copy.deepcopy(REPORT)
        report['changes']*=200
        body=r.render_markdown(report)
        self.assertLessEqual(len(body),3900)
        self.assertIn('正文最多列2条',body)
        self.assertIn('缺账户订单/成交账本',body)
        r._single_body_guard(body.encode(),body,4000)

    def test_missing_sources_do_not_become_account_profit(self):
        report=copy.deepcopy(REPORT);report.pop('seven_dimensions',None)
        body=r._compact_operating_markdown(report)
        self.assertIn('SEVEN_DIMENSION_SOURCE_NOT_BOUND',body)
        self.assertIn('已实现净收益：UNKNOWN',body)

    def test_nonterminal_receipts_are_not_economic(self):
        report=copy.deepcopy(REPORT)
        report['separations']={'status':'READ','buckets':{'operations':24},'nonterminal_receipt_count':3}
        body=r._compact_operating_markdown(report)
        self.assertIn('非终态回执 3，不计经济终态',body)
        self.assertIn('开发经济执行 2',body)

    def test_replay_is_deterministic(self):
        self.assertEqual(r.render_markdown(REPORT),r.render_markdown(copy.deepcopy(REPORT)))

if __name__=='__main__':unittest.main()
