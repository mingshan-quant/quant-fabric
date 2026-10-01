"""Inert receipt-commit counterexamples; no services, source switch or ledgers."""
import ast
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).with_name('deploy.py')
TREE = ast.parse(SOURCE.read_text())
FUNCTION = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'commit_runtime_receipt')

class CommitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.target = self.root / 'deployment.json'
        self.destination = self.root / 'runtime/manifest.json'
        self.acceptance = self.root / 'qualification.json'
        self.probe = self.root / 'probe.json'
        self.helper = self.root / 'helper.py'
        for p in (self.acceptance, self.probe, self.helper):
            p.write_bytes(b'fixed-input')
        def require(ok, reason):
            if not ok:
                raise ValueError(reason)
        def enc(value):
            return (json.dumps(value, sort_keys=True) + '\n').encode()
        def ref(path):
            return dict(path=str(path.relative_to(self.root)), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.U = SimpleNamespace(require=require, encoded=enc, raw=lambda p:p.read_bytes(), ref=ref,
                                 sha=lambda b:hashlib.sha256(b).hexdigest())
        namespace = {'ROOT':self.root, '__file__':str(self.helper), 'Path':Path, 'time':time}
        exec(compile(ast.Module(body=[FUNCTION], type_ignores=[]), str(SOURCE), 'exec'), namespace)
        self.function = namespace['commit_runtime_receipt']
        self.calls = []
        self.fail_path, self.fail_after = None, False
        def atomic(path, data):
            self.calls.append(path)
            if path == self.fail_path:
                self.fail_path = None
                if self.fail_after:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                raise OSError('controlled_once')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.R = SimpleNamespace(atomic=atomic)
        self.manifest = dict(manifest_id='same-original-qualification', files=[],candidate_deployed=False)
        self.receipt = dict(status='DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED', database_restored=False,
                            historical_observation_only=True,requires_current_pointer_and_pins=True)
    def commit(self):
        return self.function(self.U,self.R,self.manifest,self.receipt,self.acceptance,self.probe,self.target,self.destination)
    def test_success_marker_last_and_bound(self):
        result = self.commit()
        self.assertEqual(self.calls, [self.destination,self.target])
        self.assertEqual(result['deployment'], self.U.ref(self.target))
        runtime = json.loads(self.destination.read_text())
        self.assertEqual(runtime['deployment'], self.U.ref(self.target))
        self.assertTrue(runtime['requires_final_deployment_receipt_identity'])
    def test_manifest_helper_deduplicated(self):
        self.manifest['files'] = [dict(**self.U.ref(self.helper), bytes=len(self.helper.read_bytes()))]
        self.commit()
        rows = json.loads(self.destination.read_text())['files']
        self.assertEqual(len(rows), len({r['path'] for r in rows}))
        self.assertEqual(sum(r['path'] == 'helper.py' for r in rows), 1)
    def test_conflicting_reference_rejected_before_writes(self):
        self.manifest['files'] = [dict(path='helper.py', sha256='wrong', bytes=11)]
        with self.assertRaisesRegex(ValueError, 'runtime_reference_conflict'):
            self.commit()
        self.assertEqual(self.calls, [])
    def test_existing_runtime_refused_before_writes(self):
        self.destination.parent.mkdir();self.destination.write_bytes(b'old')
        with self.assertRaisesRegex(ValueError,'commit_outputs_unique'):self.commit()
        self.assertEqual(self.calls,[]);self.assertFalse(self.target.exists())
    def test_existing_receipt_refused_unchanged(self):
        self.target.write_bytes(b'history')
        with self.assertRaisesRegex(ValueError,'commit_outputs_unique'):self.commit()
        self.assertEqual(self.target.read_bytes(),b'history');self.assertEqual(self.calls,[])
    def test_runtime_write_failure_no_success_marker(self):
        self.fail_path = self.destination
        with self.assertRaisesRegex(OSError,'controlled_once'):self.commit()
        self.assertFalse(self.target.exists())
    def test_receipt_write_failure_before_rename_no_success_marker(self):
        self.fail_path = self.target
        with self.assertRaisesRegex(OSError,'controlled_once'):self.commit()
        self.assertFalse(self.target.exists());self.assertTrue(self.destination.exists())
    def test_receipt_durability_failure_cannot_leave_current_success_claim(self):
        self.fail_path,self.fail_after = self.target,True
        with self.assertRaisesRegex(OSError,'controlled_once'):self.commit()
        current = json.loads(self.target.read_text())
        self.assertEqual(current,self.receipt)
        self.assertTrue(current['historical_observation_only'])
        runtime=json.loads(self.destination.read_text())
        self.assertNotIn('candidate_deployed',runtime)
        self.assertEqual(runtime['current_deployment_state'],'REQUIRES_LIVE_AUTHORITY_CHECK')
        self.assertEqual(self.calls,[self.destination,self.target])
    def test_legacy_success_marker_rejected(self):
        self.receipt['status']='QUALIFIED_PARENT_BINDING_DEPLOYED_FULL_MATERIALIZER_PASS'
        with self.assertRaisesRegex(ValueError,'historical_receipt_not_current_authority'):self.commit()
        self.assertEqual(self.calls,[])
    def test_missing_input_fails_before_writes(self):
        self.probe.unlink()
        with self.assertRaises(FileNotFoundError):self.commit()
        self.assertEqual(self.calls,[])
    def test_retry_does_not_overwrite_committed_outcome(self):
        self.commit();old=self.target.read_bytes();count=len(self.calls)
        with self.assertRaisesRegex(ValueError,'commit_outputs_unique'):self.commit()
        self.assertEqual(self.target.read_bytes(),old);self.assertEqual(len(self.calls),count)
    def test_success_print_outside_transaction_try(self):
        main = next(n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        prints = [n for n in ast.walk(main) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='print']
        self.assertEqual(len(prints),1)
        for n in ast.walk(main):
            if isinstance(n,ast.Try):self.assertNotIn(prints[0],list(ast.walk(n)))
    def test_output_uniqueness_precedes_service_stop(self):
        main = next(n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        gates = [n for n in ast.walk(main) if isinstance(n,ast.Call) and any(isinstance(a,ast.Constant) and a.value in ('output_unique_before_transition','fenced_output_unique') for a in n.args)]
        stops = [n for n in ast.walk(main) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='stop_owners']
        self.assertEqual(len(gates),2);self.assertEqual(len(stops),1)
        self.assertTrue(all(n.lineno < stops[0].lineno for n in gates))

if __name__ == '__main__':
    unittest.main(verbosity=2)
