"""Three new error-envelope cases; reuse fixed synthetic fixture, no old suite."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import preflight_material as p

R1=Path(os.environ.get('QF_ENGINEERING_PREFLIGHT_R1','/workspace/material-semantic-preflight-r1-20261006'))
assert p.sha((R1/'test_preflight_boundary.py').read_bytes())=='4b461ed7c32e7391700a86a420be1c48f0212c8716303aaee65fedffdf0c210e'
spec=importlib.util.spec_from_file_location('original_r1_fixture_only',R1/'test_preflight_boundary.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
HERE=Path(__file__).parent

class ErrorReceipts(unittest.TestCase):
    def setUp(self):self.f=fixture.SyntheticInitial();self.addCleanup(self.f.close)
    def cli(self,entry):
        job=self.f.root/'synthetic-error-input.json';job.write_text(json.dumps(self.f.job))
        return subprocess.run([sys.executable,'-B','-I','-S',str(entry),'--root',str(self.f.root),
            '--source-map',str(fixture.SOURCE_MAP),'--input',str(job)],capture_output=True,timeout=10)
    def rebind_risk(self):
        self.f.policy['risk_limits']['max_loss_fraction']=0.01
        self.f.policy_ref=self.f.put(self.f.policy_ref['path'],self.f.encode(self.f.policy))
        ref=self.f.context['material_initial']['descriptor_reference']
        descriptor=json.loads((self.f.root/ref['path']).read_bytes())
        descriptor['policy_reference']=self.f.policy_ref;descriptor['policy_sha256']=self.f.digest(self.f.policy)
        self.f.context['material_initial']['descriptor_reference']=self.f.put(ref['path'],self.f.encode(descriptor))
        self.f.update_request()
    def test_bound_risk_failure_preserves_original_exception_as_json(self):
        self.rebind_risk();old=self.cli(R1/'preflight_material.py')
        self.assertEqual(old.returncode,1);self.assertEqual(old.stdout,b'');self.assertIn(b'InterfaceDrift',old.stderr)
        evidence={'scope':'SYNTHETIC_INDEPENDENT_REVIEW_REPRODUCTION','original_r1_exit':old.returncode,
            'original_stdout_bytes':len(old.stdout),'original_stderr_bytes':len(old.stderr),
            'original_stderr_sha256':p.sha(old.stderr),'original_exception':'InterfaceDrift',
            'policy_descriptor_request_rebound':True,'no_original_file_changed':True}
        (HERE/'r1-negative-reproduction.json').write_text(json.dumps(evidence,indent=2)+'\n')
        now=self.cli(HERE/'preflight_material.py');self.assertEqual(now.returncode,2);self.assertEqual(now.stderr,b'')
        r=json.loads(now.stdout);self.assertEqual(r['status'],'NOT_QUALIFIED');self.assertEqual(r['outcome'],'REJECTED')
        self.assertEqual(r['error_class'],'InterfaceDrift');self.assertEqual(r['error_module'],'research_proposal_interface')
        self.assertIn('risk_stoploss_bound',r['reason']);self.assertFalse(r['runtime_acceptance'])
    def test_success_still_engineering_only_not_qualified(self):
        r=self.cli(HERE/'preflight_material.py');self.assertEqual(r.returncode,0);self.assertEqual(r.stderr,b'')
        obj=json.loads(r.stdout);self.assertEqual(obj['outcome'],'ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID')
        self.assertEqual(obj['status'],'NOT_QUALIFIED');self.assertFalse(obj['formal_admission'])
    def test_unknown_program_fault_is_distinct_and_no_exception_text(self):
        for exception in (RuntimeError('SYNTHETIC_PRIVATE_TRACE_NOT_EXPORT'),NameError('SYNTHETIC_PRIVATE_TRACE_NOT_EXPORT')):
            with patch.object(p,'selected_module',side_effect=exception):r=self.f.run()
            self.assertEqual(r['outcome'],'FAILED_CLOSED_PROGRAM_ERROR');self.assertEqual(r['status'],'NOT_QUALIFIED')
            self.assertEqual(r['reason'],'UNEXPECTED_PROGRAM_ERROR');self.assertEqual(r['error_class'],type(exception).__name__)
            self.assertNotIn('SYNTHETIC_PRIVATE_TRACE',json.dumps(r));self.assertFalse(r['runtime_acceptance'])
    def test_existing_value_error_keeps_rejection_and_original_class(self):
        bad=dict(self.f.job);bad['mode']='NOT_THE_ALLOWED_ENGINEERING_SCOPE'
        r=p.preflight(self.f.root,self.f.sources,bad)
        self.assertEqual(r['outcome'],'REJECTED');self.assertEqual(r['status'],'NOT_QUALIFIED')
        self.assertEqual(r['error_class'],'ValueError');self.assertEqual(r['reason'],'engineering_preflight:INPUT_SCOPE')

if __name__=='__main__':unittest.main(verbosity=2)
