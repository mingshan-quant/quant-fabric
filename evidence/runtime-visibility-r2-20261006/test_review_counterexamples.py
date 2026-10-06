"""Only two independent r1 counterexamples and narrow successor cases."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).parent
OLD=ROOT.parent/'runtime-visibility-r1-20261006'
sys.path.insert(0,str(ROOT/'candidate'))
import runtime_visibility as v

def original_module():
    file=OLD/'candidate/runtime_visibility.py'
    assert hashlib.sha256(file.read_bytes()).hexdigest()=='480ba71b6a8dc7d814172e1c119de2f8df9bcee896f60e5cd7517eec2f0c7898'
    spec=importlib.util.spec_from_file_location('frozen_r1_counterexample_only',file)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def fixture():
    file=OLD/'fixtures/synthetic-input.json'
    assert hashlib.sha256(file.read_bytes()).hexdigest()=='e75ef38a29d39b3921676714a0fb4ee702d53bbec597c9fa6a5a1002f040c5bd'
    return json.loads(file.read_text())

def project(value,module=v):
    return module.project(value['request'],value['sources'],generated_at=value['generated_at'])

def counts(value,raw):
    data=value['sources']['report_summary']['data'];data['counts']=raw
    value['sources']['report_summary']['source']['projection_sha256']=v.digest(data)

def reproduce_original():
    old=original_module();value=fixture();counts(value,[])
    try:
        project(value,old);shape={'unexpected_normal_return':True}
    except AttributeError as exc:
        shape={'exception_class':type(exc).__name__,'uncaught_by_original_project':True}
    value=fixture();value['request']['task_ids']=['requested-but-missing']
    result=project(value,old)['canonical']
    return {'frozen_source_sha256':'480ba71b6a8dc7d814172e1c119de2f8df9bcee896f60e5cd7517eec2f0c7898',
        'counts_list':shape,'missing_requested_task':{
        'coverage_complete':result['coverage_complete'],'active_header_count':result['active_header_count'],
        'tasks':result['tasks'],'query_scope_present':'query_scope' in result}}


class ReviewFixTests(unittest.TestCase):
    def test_frozen_r1_exact_two_reproductions(self):
        out=reproduce_original()
        self.assertEqual(out['counts_list'],{'exception_class':'AttributeError','uncaught_by_original_project':True})
        self.assertEqual(out['missing_requested_task'],{'coverage_complete':True,'active_header_count':0,'tasks':[],'query_scope_present':False})
    def test_counts_invalid_object_shapes_unknown_no_zero(self):
        for raw in [[],None,'not-an-object',0,False,[{'economic':0}],{},
                    {'operations':4,'other':6},{'operations':4,'other':6,'economic':0,'extra':1}]:
            with self.subTest(raw=raw):
                value=fixture();counts(value,raw);out=project(value)
                self.assertEqual(out['closed_window']['status'],'UNKNOWN')
                self.assertEqual(out['closed_window']['counts'],{'operations':None,'other':None,'economic':None})
                self.assertIn({'source':'report_summary','reason':'WINDOW_OR_COVERAGE_OR_COUNTS_UNKNOWN'},out['gaps'])
    def test_counts_value_types_and_missing_field_unknown(self):
        for raw in [False,0.0,'0',None,-1,2**63,[],{}]:
            value=fixture();counts(value,{'operations':4,'other':6,'economic':raw})
            self.assertIsNone(project(value)['closed_window']['counts']['economic'])
        value=fixture();del value['sources']['report_summary']['data']['counts']
        data=value['sources']['report_summary']['data'];value['sources']['report_summary']['source']['projection_sha256']=v.digest(data)
        self.assertEqual(project(value)['closed_window']['status'],'UNKNOWN')
    def test_valid_integer_zero_still_requires_closed_coverage(self):
        value=fixture();out=project(value)
        self.assertEqual(out['closed_window']['counts'],{'operations':4,'other':6,'economic':0})
        value['sources']['report_summary']['source']['coverage_complete']=False
        self.assertIsNone(project(value)['closed_window']['counts']['economic'])
    def test_missing_selected_task_not_complete_zero(self):
        value=fixture();value['request']['task_ids']=['requested-but-missing']
        out=project(value);c=out['canonical']
        self.assertFalse(c['coverage_complete']);self.assertIsNone(c['active_header_count']);self.assertEqual(c['tasks'],[])
        self.assertEqual(c['query_scope']['mode'],'REQUESTED_TASK_IDS')
        self.assertEqual(c['query_scope']['missing_requested_task_ids'],['requested-but-missing'])
        self.assertFalse(c['query_scope']['system_total_coverage'])
        self.assertIn({'source':'canonical','task_id':'requested-but-missing','reason':'REQUESTED_TASK_HEADER_NOT_OBSERVED'},out['gaps'])
    def test_mixed_selected_found_missing_no_complete_count(self):
        value=fixture();value['request']['task_ids']=['doctor-task','requested-but-missing']
        c=project(value)['canonical']
        self.assertEqual(c['query_scope']['observed_task_ids'],['doctor-task'])
        self.assertEqual(c['query_scope']['missing_requested_task_ids'],['requested-but-missing'])
        self.assertEqual(c['task_header_count'],1);self.assertIsNone(c['active_header_count'])
    def test_positive_selected_zero_explicitly_subset_not_system_zero(self):
        value=fixture();value['request']['task_ids']=['doctor-task']
        c=project(value)['canonical']
        self.assertEqual(c['active_header_count'],0);self.assertTrue(c['coverage_complete'])
        self.assertEqual(c['query_scope']['requested_task_ids'],['doctor-task'])
        self.assertEqual(c['query_scope']['observed_task_ids'],['doctor-task'])
        self.assertEqual(c['query_scope']['count_scope'],'REQUESTED_TASK_IDS_ONLY')
        self.assertFalse(c['query_scope']['system_total_coverage'])
        self.assertEqual(c['query_scope']['missing_requested_task_ids'],[])
        # Another running task exists, but is outside this subset.
        value['request']['task_ids']=[];all_headers=project(value)['canonical']
        self.assertEqual(all_headers['active_header_count'],1)
        self.assertEqual(all_headers['query_scope']['mode'],'ALL_AVAILABLE_BOUNDED_TASK_HEADERS')
        self.assertFalse(all_headers['query_scope']['system_total_coverage'])
    def test_missing_or_invalid_source_retains_filter_and_unknown(self):
        for how in ['missing','invalid']:
            value=fixture();value['request']['task_ids']=['running-task']
            if how=='missing':del value['sources']['canonical']
            else:value['sources']['canonical']['data']['rows'][0]['timestamp']='2026-10-07T00:00:00Z';data=value['sources']['canonical']['data'];value['sources']['canonical']['source']['projection_sha256']=v.digest(data)
            c=project(value)['canonical']
            self.assertEqual(c['query_scope']['missing_requested_task_ids'],['running-task'])
            self.assertIsNone(c['active_header_count']);self.assertFalse(c['coverage_complete'])
    def test_cli_invalid_counts_returns_explicit_unknown_no_traceback_or_secret(self):
        value=fixture();counts(value,[])
        out=project(value);self.assertNotIn('SYNTHETIC_SECRET',v.encoded(out).decode())
        result=subprocess.run([sys.executable,str(ROOT/'candidate/runtime_visibility.py')],input=v.encoded(value),capture_output=True,timeout=5)
        self.assertEqual(result.returncode,0);self.assertEqual(result.stderr,b'')
        self.assertEqual(json.loads(result.stdout),out)
        self.assertEqual(out['research']['programs']['freshness']['status'],'STALE')
        self.assertEqual(out['account_trades'],'UNKNOWN');self.assertIsNone(out['realized_net'])


if __name__=='__main__':unittest.main(verbosity=2)
