"""Replay the immutable FAIL suite with only its two candidate pins rebound."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE / 'test_component.py'
ORIGINAL_SHA = 'c22f6672608a97f609405b39aea185984fc61da19c27a6f1981f6212af35eff6'
CONTROLLER_SHA = 'a1b8f1d6b17aab8a0c5d062c668d274829a5675e9086760a5eb831e0d0692831'
RECOVERY_SHA = '7f0ecb195c52d8ac3759fa4659102016450a589a2f804e7f348777a9625e42b4'
FREEZER_SHA = '66e2192470d915aec060d4c3e69f718ea9f480b30e79aa70795e7948febb91bb'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


raw = ORIGINAL.read_bytes()
if sha(raw) != ORIGINAL_SHA:
    raise RuntimeError('immutable_test_preimage_changed')
tree = ast.parse(raw)
pins = next(n for n in tree.body if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'PINS')
values = ast.literal_eval(pins.value)
values['research/local-materialization-recovery/candidate/research_program_controller.py'] = CONTROLLER_SHA
values['research/local-materialization-recovery/candidate/research_program_recovery.py'] = RECOVERY_SHA
pins.value = ast.parse(repr(values), mode='eval').body
ast.fix_missing_locations(tree)
base = types.ModuleType('successor_replay')
base.__file__ = str(ORIGINAL)
exec(compile(tree, str(ORIGINAL), 'exec'), vars(base))
freezer_path = HERE.parent / 'freeze_repair.py'
if sha(freezer_path.read_bytes()) != FREEZER_SHA:
    raise RuntimeError('freezer_changed')
freezer = base.module('freezer_pure_derive_only', freezer_path)


class Additional(base.RuntimeTests):
    def test_new_same_claim_exact_body_replay_allowed(self):
        self.evidence_rows.append(self.received('same-body.json', base.RAW, 31))
        self.assertEqual(self.run_runtime()[0]['status'], 'READY')

    def test_new_distinct_claim_body_replay_denied(self):
        self.rows.append(dict(copy.deepcopy(self.rows[-1]), claim_id='second-claim', _v8_commit_seq=21))
        row = self.received('second-claim.json', base.RAW, 31)
        row['producer_attestation']['lineage']['claim_id'] = 'second-claim'
        self.evidence_rows.append(row)
        with self.assertRaisesRegex(ValueError, 'conflicting_claim'):
            self.run_runtime()

    def test_new_complete_pin_shapes_version_and_caps(self):
        original = copy.deepcopy(self.successor)
        for key in ('source_hash', 'package_hash', 'manifest_identity_hash', 'version'):
            for invalid in (None, [], {}, True, '', 'A' * 64, 'not-a-pin'):
                self.successor = copy.deepcopy(original)
                identity = self.successor['params']['require_cashflow_worker_identity']
                identity[key] = invalid
                self.reference['repair']['target_worker_identity'] = copy.deepcopy(identity)
                with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                    base.r.validate_materialization_repair(self.reference, self.previous, self.successor)
        for caps in (None, base.CAP, {base.CAP: True}, [base.CAP, 1]):
            self.successor = copy.deepcopy(original)
            self.reference['repair']['target_worker_identity'] = copy.deepcopy(original['params']['require_cashflow_worker_identity'])
            self.successor['required_capabilities'] = caps
            with self.assertRaises(ValueError):
                base.r.validate_materialization_repair(self.reference, self.previous, self.successor)

    def test_new_all_stage_shapes_deny_without_crash(self):
        for path in (('research_input_artifact', 'failure_stage'),
                     ('research_input_artifact', 'download_failure', 'stage'),
                     ('research_input_artifact', 'download_failure', 'phase')):
            for invalid in ([], {}, None, True, 1):
                value = copy.deepcopy(base.EVIDENCE)
                base.set_path(value, path, invalid)
                self.assertIs(base.r.pre_execution_local_materialization_failure(value), False)

    def test_new_freezer_v_prefix_and_economic_intent(self):
        original = copy.deepcopy(base.PROGRAM)
        task = json.loads(base.TASK_RAW)
        identity = copy.deepcopy(self.successor['params']['require_cashflow_worker_identity'])
        program, successor = freezer.derive(original, task, identity, base.NOW.isoformat())
        self.assertEqual(successor['require_worker_version'], 'V' + identity['version'])
        self.assertEqual(base.r.economic_execution_identity(task), base.r.economic_execution_identity(successor))
        self.assertEqual(program['continuation_lineage']['old_attempts_charged'], 5)
        self.assertEqual(original, base.PROGRAM)


if __name__ == '__main__':
    classes = (base.PureTests, base.RuntimeTests)
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(base.old)] +
        [unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in classes] +
        [unittest.TestSuite(base.SafetyInvariants(n) for n in sorted(base.SafetyInvariants.__dict__) if n.startswith('test_f')),
         unittest.TestSuite(Additional(n) for n in sorted(Additional.__dict__) if n.startswith('test_new'))])
    output = io.StringIO()
    with patch.object(tempfile, 'TemporaryDirectory', base.isolated_directory):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    base.verify_pins()
    print(json.dumps({'schema': 'independent_materialization_successor_review_v1',
        'observed_at_utc': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'passed': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
        'pins': base.PINS, 'freezer_sha256': FREEZER_SHA, 'test_sha256': sha(Path(__file__).read_bytes()),
        'original_fail_test_sha256': ORIGINAL_SHA,
        'original_fail_receipt_sha256': sha((HERE / 'TEST_RECEIPT.json').read_bytes()),
        'output': output.getvalue(), 'canonical_writes': 0, 'network_calls': 0,
        'research_executions': 0, 'candidate_files_modified': False, 'formal_acceptance': False,
        'scope': '49 immutable safety/regression tests plus five focused fixes; only two AST pin literals rebound'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
