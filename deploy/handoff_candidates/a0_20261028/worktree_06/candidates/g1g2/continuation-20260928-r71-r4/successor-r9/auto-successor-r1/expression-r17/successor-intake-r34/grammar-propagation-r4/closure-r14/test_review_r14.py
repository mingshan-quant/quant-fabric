"""Pure phase/resource negatives; no Hub imports or native/model execution."""
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('phase_driver_test', Path(__file__).with_name('scoped_review_r14_v2.py'))
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)


class Guard:
    def raw(self, path):
        return path.read_bytes()

    def decode(self, raw):
        return json.loads(raw)

    def reference(self, root, path):
        return {'path': str(path.relative_to(root)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}

    def checked(self, root, ref):
        path = root / ref['path']
        Q.require(self.reference(root, path) == ref, 'test_hash')
        return path.read_bytes()


class PhaseResourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.guard = Guard()
        self.refs = []
        self.inventory = {}
        for i in range(65):
            p = self.root / f'historical/{i}.json'
            p.parent.mkdir(exist_ok=True)
            p.write_text(json.dumps({'unit': f'old-{i}', 'status': 'charged'}))
            ref = self.guard.reference(self.root, p)
            self.refs.append(ref)
            self.inventory[ref['path']] = json.loads(p.read_text())
        old = self.root / 'old'
        old.mkdir()
        (old / 'scoped_review_r13.py').write_text('original')
        self.patches = [patch.object(Q, 'ROOT', self.root), patch.object(Q, 'OLD', old),
                        patch.object(Q, 'HERE', self.root / 'new-review'),
                        patch.object(Q, 'OLD_DRIVER_SHA', self.guard.reference(self.root, old / 'scoped_review_r13.py')['sha256']),
                        patch.object(Q, 'CONTROL', self.root / 'control')]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.value = {'historical_intents': self.refs, 'historical_qualification': {}}
        inventory = self.inventory
        self.old = type('Old', (), {'inventory': lambda _, root: inventory})()

    def check(self, allow=False):
        Q.history_check(self.guard, self.old, self.value, allow)

    def test_all_65_original_debits_required(self):
        self.check()
        self.value['historical_intents'] = self.refs[:64]
        with self.assertRaises(ValueError):
            self.check()

    def test_historical_mutation_fails(self):
        (self.root / self.refs[0]['path']).write_text('{}')
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_original_charge_fails(self):
        self.inventory.pop(self.refs[0]['path'])
        with self.assertRaises(ValueError):
            self.check()

    def test_ref_dictionary_not_compared_to_intent_payload(self):
        self.check()
        self.inventory[self.refs[0]['path']] = self.refs[0]
        with self.assertRaises(ValueError):
            self.check()

    def test_competing_extra_charge_fails(self):
        self.inventory['other/launch-intent.json'] = {'status': 'charged'}
        with self.assertRaises(ValueError):
            self.check(True)

    def test_only_current_new_intent_allowed_after_reservation(self):
        path = str(Q.intent('qualification').relative_to(self.root))
        self.inventory[path] = {'status': 'charged'}
        with self.assertRaises(ValueError):
            self.check(False)
        self.check(True)

    def test_missing_future_native_capture_not_prereview_dependency(self):
        self.check()
        self.assertFalse((self.root / 'capture-proof.json').exists())
        self.assertFalse((self.root / 'signature.json').exists())

    def test_pinned_prior_qualification_is_not_optional(self):
        p = self.root / 'prior.json'
        p.write_text('{}')
        self.value['historical_qualification'] = {'manifest': self.guard.reference(self.root, p)}
        self.check()
        p.write_text('{"changed": true}')
        with self.assertRaises(ValueError):
            self.check()

    def test_no_research_or_runtime_purpose(self):
        with self.assertRaises(ValueError):
            Q.purpose('governance')
        with self.assertRaises(ValueError):
            Q.intent('runtime')

    def test_global_limits_are_new_single_charge_not_old_refill(self):
        self.assertEqual(Q.LIMITS['historical_debits'], 65)
        self.assertEqual(Q.LIMITS['additional_calls'], 1)
        self.assertEqual(Q.LIMITS['global_total'], 66)
        self.assertEqual(Q.LIMITS['paid_retries'], 0)


if __name__ == '__main__':
    unittest.main()
