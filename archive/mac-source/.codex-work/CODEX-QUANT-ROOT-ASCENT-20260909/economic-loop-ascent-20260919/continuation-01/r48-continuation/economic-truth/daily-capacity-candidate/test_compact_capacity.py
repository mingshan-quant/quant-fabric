import ast
import copy
import json
from pathlib import Path
import unittest
from test_deploy_capacity import module, Q, io

old=module(Q/'preimage/operating_report.py','old_report')
new=module(Q/'candidate/operating_report.py','new_report')


class CompactTests(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Q/'runtime-report-readback.json').read_bytes())['report']

    def test_only_relevant_method_changed(self):
        def without(path):
            tree=ast.parse(path.read_bytes())
            tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name!='_compact_operating_markdown']
            return ast.dump(tree,include_attributes=False)
        self.assertEqual(without(Q/'preimage/operating_report.py'),without(Q/'candidate/operating_report.py'))

    def test_actual_report_compact_routing_and_bounds(self):
        report=json.loads(json.dumps(self.report))
        rendered=new.render_markdown(report)
        self.assertEqual(rendered,new._compact_operating_markdown(report))
        self.assertIn('BATCH_NET',rendered);self.assertIn('2158604288B',rendered)
        self.assertIn('目标未达',rendered);self.assertLessEqual(len(rendered),3900)
        self.assertNotIn('2158604288B',old.render_markdown(report))

    def test_absent_optional_identical(self):
        self.report['seven_dimensions'].pop('batch_capacity',None)
        self.report['seven_dimensions'].pop('batch_capacity_source',None)
        self.assertEqual(old._compact_operating_markdown(self.report),new._compact_operating_markdown(self.report))

    def test_bad_source_visible_unknown(self):
        ext=self.report['seven_dimensions'];ext['batch_capacity']=None
        ext['batch_capacity_source']={'status':'UNKNOWN','reason':'CAPACITY_BAD_HASH'}
        s=new.render_markdown(self.report)
        self.assertIn('CAPACITY_BAD_HASH',s);self.assertNotIn('仅算术达标',s)

    def test_wrong_type_scope_arithmetic_fail_closed(self):
        for key,value in [('scope','CURRENT_MOUNT_SAMPLE'),('u0',True),('shortfall_bytes',0)]:
            report=copy.deepcopy(self.report);report['seven_dimensions']['batch_capacity'][key]=value
            self.assertIn('BATCH_NET UNKNOWN',new.render_markdown(report))

    def test_false_status_cannot_promote(self):
        self.report['seven_dimensions']['batch_capacity']['target_status']='PASS'
        self.assertIn('目标未达',new.render_markdown(self.report))
        self.assertNotIn('PASS',new.render_markdown(self.report))

    def test_functional_isolated_restore(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'operating_report.py'
            before=(Q/'preimage/operating_report.py').read_bytes();after=(Q/'candidate/operating_report.py').read_bytes()
            p.write_bytes(before)
            baseline=module(p,'restore_baseline').render_markdown(self.report)
            io.replace_checked(p,before,after)
            deployed=module(p,'restore_deployed').render_markdown(self.report)
            self.assertIn('2158604288B',deployed)
            io.replace_checked(p,after,before)
            self.assertEqual(module(p,'restore_restored').render_markdown(self.report),baseline)


if __name__=='__main__':unittest.main(verbosity=2)
