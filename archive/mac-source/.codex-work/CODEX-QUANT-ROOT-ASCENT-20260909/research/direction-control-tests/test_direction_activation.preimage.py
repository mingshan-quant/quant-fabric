"""Pure registry/budget attack tests; no remote or database execution."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import unittest

SOURCE=Path(__file__).with_name('activate_direction_control.py')
tree=ast.parse(SOURCE.read_bytes())
parts=[n for n in tree.body if isinstance(n,ast.Assign) or isinstance(n,ast.FunctionDef) and n.name in {'sha','candidate','budget'}]
api={'Path':Path,'copy':copy,'json':json,'hashlib':hashlib}
exec(compile(ast.Module(body=parts,type_ignores=[]),str(SOURCE),'exec'),api)


class Tests(unittest.TestCase):
    def registry(self):
        return {'schema_version':'governed_research_program_registry_v1','programs':[
            {'enabled':False,'path':'old-audit/program.json','sha256':'c'*64},
            {'enabled':True,'path':api['OLD_PATH'],'sha256':api['OLD_SHA']}]}

    def rows(self):
        ids=['root-ascent-20260909-carry-001','root-ascent-20260909-carry-001-r1',
             'root-ascent-20260909-carry-001-r1-compat1','root-ascent-20260909-v7-baseline-001']
        return [dict(id=t,type='freqtrade_min_backtest',status='completed',claim=str(i),
                     program='carry-cashflow-development-20260909-v7',semantic='old',strategy_sha='old') for i,t in enumerate(ids)]

    def budget(self,rows):
        return api['budget'](rows,'new','new-source',{'TERMINAL':{'completed','failed'}})

    def test_history_preserved(self):
        old=self.registry(); raw=json.dumps(old).encode(); new=api['candidate'](raw)
        self.assertEqual(new['programs'][0],old['programs'][0])
        self.assertFalse(new['programs'][1]['enabled'])
        self.assertTrue(new['programs'][1]['historical_economic_result_preserved'])
        self.assertEqual(sum(bool(x['enabled']) for x in new['programs']),1)

    def test_duplicate_revision_denied(self):
        with self.assertRaises(AssertionError): api['candidate'](json.dumps(api['candidate'](json.dumps(self.registry()).encode())).encode())

    def test_foreign_active_denied(self):
        r=self.registry();r['programs'][1]['sha256']='bad'
        with self.assertRaises(AssertionError):api['candidate'](json.dumps(r).encode())

    def test_four_charged_and_replay_same_claim_dedup(self):
        rows=self.rows(); rows.insert(0,dict(rows[0]))
        self.assertEqual(self.budget(rows)['attempts_charged'],4)

    def test_no_refund_of_extra_attempt(self):
        rows=self.rows();rows.insert(0,dict(rows[0],claim='another'))
        with self.assertRaises(AssertionError):self.budget(rows)

    def test_inflight_denied(self):
        rows=self.rows();rows[0]['status']='running'
        with self.assertRaises(AssertionError):self.budget(rows)

    def test_renamed_duplicate_denied(self):
        rows=self.rows();rows.append(dict(rows[0],id='renamed',semantic='new'))
        with self.assertRaises(AssertionError):self.budget(rows)

    def test_strategy_duplicate_denied(self):
        rows=self.rows();rows[0]['strategy_sha']='new-source'
        with self.assertRaises(AssertionError):self.budget(rows)

    def test_missing_history_denied(self):
        with self.assertRaises(AssertionError):self.budget(self.rows()[1:])

    def test_failed_parent_not_result(self):
        rows=self.rows();rows[-1]['status']='failed'
        with self.assertRaises(AssertionError):self.budget(rows)


if __name__=='__main__':
    import io
    output=io.StringIO()
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    report={'tests':result.testsRun,'passed':result.wasSuccessful(),'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            'scope':'pure_budget_registry_only_no_activation','output':output.getvalue()}
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
