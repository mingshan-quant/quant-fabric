import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'candidate'))
from research_runtime_compatibility import apply_runtime_successor, digest, RELATIVE


class RuntimeCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.old = dict(version='1.1.23.104', package_hash='a'*64, source_hash='b'*64,
                        manifest_identity_hash='c'*64)
        self.new = dict(version='1.1.23.105', package_hash='d'*64, source_hash='e'*64,
                        manifest_identity_hash='f'*64)
        self.program = dict(program_id='test', research_only=True, no_automatic_promotion=True,
                            sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')
        self.task = dict(task_id='same', require_worker_version='V1.1.23.104',
                         params=dict(fee=.0005, strategy_file_content='unchanged',
                                     require_cashflow_worker_identity=self.old))
        proof = dict(builder_checks='PASS', original_execution_rerun=False,
                     from_worker=self.old, to_worker=self.new)
        self.proof_path = self.root/'04_reports/test/compatibility.json'
        self.proof_path.parent.mkdir(parents=True)
        self.proof_path.write_text(json.dumps(proof))
        self.binding = dict(program_id='test', program_semantic_sha256=digest(self.program),
            from_worker=self.old, to_worker=self.new, revision='v105',
            change_class='RESULT_SERIALIZATION_ONLY_WITH_SEPARATE_ACCOUNTING_CORRECTION',
            engineering_evidence=dict(path='04_reports/test/compatibility.json',
                sha256=hashlib.sha256(self.proof_path.read_bytes()).hexdigest()))

    def write(self, bindings=None):
        path = self.root/RELATIVE
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(schema='research_runtime_compatibility_v1',
                                       bindings=bindings if bindings is not None else [self.binding])))

    def test_absent_registry_preserves_legacy(self):
        self.assertEqual(apply_runtime_successor(self.task, self.program, self.root), self.task)

    def test_only_new_envelope_not_economic_fields_changes(self):
        self.write()
        before = copy.deepcopy(self.task)
        result = apply_runtime_successor(self.task, self.program, self.root)
        self.assertEqual(self.task, before)
        self.assertEqual(result['task_id'], before['task_id'])
        result['require_worker_version'] = before['require_worker_version']
        result['params']['require_cashflow_worker_identity'] = before['params']['require_cashflow_worker_identity']
        result['params'].pop('execution_runtime_revision')
        self.assertEqual(result, before)

    def test_changed_program_wrong_runtime_and_mutated_proof_fail(self):
        self.write()
        changed = dict(self.program, cost_model='changed')
        with self.assertRaises(ValueError):
            apply_runtime_successor(self.task, changed, self.root)
        changed_task = copy.deepcopy(self.task)
        changed_task['params']['require_cashflow_worker_identity'] = self.new
        with self.assertRaises(ValueError):
            apply_runtime_successor(changed_task, self.program, self.root)
        self.proof_path.write_text('{}')
        with self.assertRaises(ValueError):
            apply_runtime_successor(self.task, self.program, self.root)

    def test_unknown_override_duplicate_and_protected_scope_fail(self):
        self.binding['fee'] = 0
        self.write()
        with self.assertRaises(ValueError):
            apply_runtime_successor(self.task, self.program, self.root)
        self.binding.pop('fee')
        self.write([self.binding, self.binding])
        with self.assertRaises(ValueError):
            apply_runtime_successor(self.task, self.program, self.root)
        self.program['sample_class'] = 'OOS'
        self.binding['program_semantic_sha256'] = digest(self.program)
        self.write()
        with self.assertRaises(ValueError):
            apply_runtime_successor(self.task, self.program, self.root)

    def test_other_program_unchanged_and_restart_replay_deterministic(self):
        self.write()
        self.assertEqual(apply_runtime_successor(self.task, dict(self.program, program_id='another'), self.root), self.task)
        first = apply_runtime_successor(self.task, self.program, self.root)
        self.assertEqual(first, apply_runtime_successor(self.task, self.program, self.root))


if __name__ == '__main__':
    unittest.main()
