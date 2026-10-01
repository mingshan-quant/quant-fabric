"""Preserve old WAIT evidence; add three narrow umbrella rejection cases."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import unittest

import test_wait as previous
import wait_policy_umbrella as policy
import activate_v9_wait_umbrella as successor

HERE = Path(__file__).resolve().parent
PREIMAGES = {
    'wait_policy.py': 'd4dfc6e85781425f76776ddc460b8b681dee516ee3ee0e6e57ef5bb7b775c3b3',
    'activate_v9_wait.py': '20bcc74dd39c11d2a505c2f61742c3559a0c99798424e7f81aecea40500bfd5e',
    'WAIT_TEST_RECEIPT.json': '52e2ad783dbf13a75254332fe7a2dcd81a7f93d792e212f421a2b552e0e22f4d',
    'test_wait.py': 'c2ab791fda48a79aa51a26127c7f68b63b1789ffc3432889dc6f1c8a401d274d',
    'activate_v9.py': '3efac499b93558637cbaa93de54eac599ec82969e221e827628b20deef1cdf6b',
}


def verify():
    for name, digest in PREIMAGES.items():
        successor.require(successor.sha((HERE / name).read_bytes()) == digest, 'preimage_changed:' + name)


verify()
previous.wait = policy
previous.successor = successor
previous.original.a = successor


class UmbrellaTests(previous.WaitTests):
    def test_umbrella01_actual_native_mixed_case_but_empty_denied(self):
        self.write('14_ledgers/durable_worker_autonomy_state.json', {
            'status': 'SUPERVISOR_PROOF_PENDING',
            'workers': {'local-01': {'blockers': [policy.UMBRELLA]}}})
        proof = self.check()
        self.assertIn(policy.UMBRELLA, proof['blockers'])
        self.assertTrue(policy.CONCRETE_MISMATCHES.intersection(proof['blockers']))
        self.assertEqual(proof['native_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertFalse(proof['dispatch_eligible'])
        self.assertEqual(proof['registration_state'], 'WAIT')
        with self.assertRaises(ValueError):
            self.check(self.changed_gate(blockers=[]))

    def test_umbrella02_alone_or_no_concrete_desired_mismatch_denied(self):
        for blockers in ([policy.UMBRELLA],
                         [policy.UMBRELLA, 'canonical_runtime_stale'],
                         [policy.UMBRELLA, 'required_worker_version_below_minimum'],
                         [policy.UMBRELLA, 'missing_capabilities:' + successor.CAP]):
            with self.subTest(blockers=blockers), self.assertRaisesRegex(ValueError, 'umbrella_requires_concrete'):
                self.check(self.changed_gate(blockers=blockers))

    def test_umbrella03_current_exact109_denied_even_with_concrete_marker(self):
        self.worker.update(worker_version='V1.1.23.109', package_hash=successor.WORKER['package_hash'],
            runtime_source_hash=successor.WORKER['source_hash'],
            manifest_identity_hash=successor.WORKER['manifest_identity_hash'])
        self.save_worker()
        for blockers in ([policy.UMBRELLA, 'canonical_runtime_stale'],
                         [policy.UMBRELLA, 'desired_package_hash_mismatch']):
            with self.subTest(blockers=blockers), self.assertRaisesRegex(ValueError, 'umbrella_requires_concrete'):
                self.check(self.changed_gate(blockers=blockers))


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(previous.original.Tests),
        unittest.TestSuite(previous.WaitTests(n) for n in sorted(previous.WaitTests.__dict__) if n.startswith('test_wait')),
        unittest.TestSuite(UmbrellaTests(n) for n in sorted(UmbrellaTests.__dict__) if n.startswith('test_umbrella'))])
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    verify()
    print(json.dumps({'schema': 'local_v9_wait_umbrella_successor_tests_v1',
        'observed_at_utc': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'passed': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
        'preserved_preimages': PREIMAGES,
        'files': {n: successor.sha((HERE / n).read_bytes()) for n in (
            'activate_v9_wait_umbrella.py', 'wait_policy_umbrella.py', 'test_wait_umbrella.py')},
        'output': output.getvalue(), 'scope': 'original21 plus three umbrella boundary tests; pinned native gate on local snapshots',
        'native_gate_changed': False, 'strict_changed': False, 'production_main_executed': False,
        'canonical_writes': 0, 'network_calls': 0, 'enqueue': False, 'formal_acceptance': False}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
