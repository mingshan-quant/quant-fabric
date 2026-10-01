"""Final protected-invocation delta; no consumer main or registrar execution."""
import io
import json
import unittest

import consumer_recheck_tests as prior


class FinalTests(prior.RecheckTests):
    def test_protected_invocation_mismatch_refuses(self):
        path = self.state / 'native-attempts/acceptor/invocation.json'
        value = self.g.decode(self.g.raw(path))
        value['request_sha256'] = '0' * 64
        self.write_json(path, value)
        with self.assertRaisesRegex(ValueError, 'invocation'):
            self.run_check()


if __name__ == '__main__':
    inputs = {'consumer': prior.SOURCE, 'adapter': prior.OUT.parent.parent / 'qualification_adapter34.py',
              'runner': prior.base.SOURCES['runner'], 'relay': prior.base.SOURCES['relay'],
              'guard': prior.base.SOURCES['guard'], 'old_snapshot': prior.OUT / 'consumer-source-ce280.py',
              'old_evidence': prior.OUT / 'consumer-predicate-evidence.json',
              'old_report': prior.OUT / 'CONSUMER_REVIEW.md',
              'prior_recheck': prior.OUT / 'consumer-recheck-evidence.json'}
    before = {k: prior.base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FinalTests))
    after = {k: prior.base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = dict(scope='FINAL_EXTRACTED_READ_ONLY_CAPTURE_CUSTODY_NOT_CONSUMER_EXECUTION',
                    consumer_main_executed=False, register_calls=0, sign_calls=0, paid_calls=0, hub_mutations=0,
                    inputs_before=before, inputs_after=after, inputs_unchanged=before == after,
                    tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                    unittest_output=stream.getvalue())
    with (prior.OUT / 'consumer-final-evidence.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
