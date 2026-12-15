"""Root grants an ordinary entry only for a request file it can bind.

NativeAccountRoot.update reads the worker's account_request.json after
reconciling.  The file must hold exactly schema_version (the integer 1) and
intent; the intent must be an object of the current run and package; and
the worker's committed request for that client must equal it.  Each case
starts from a real request written by the worker in the shared synthetic
bridge fixture, changes one thing, and checks Root refuses before any
reservation, then grants once the original file is back.  Synthetic SQLite
only; no key, network or order.
"""
import json
from pathlib import Path
import sqlite3
import sys

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_ordinary_account_bridge as base  # noqa: E402
from executor.account_native_client import atomic  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402


class RootRequestFile(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    def setUp(self):
        super().setUp()
        self.assertFalse(self.enter())
        self.path = self.state / 'account_request.json'
        self.original = json.loads(self.path.read_text())
        self.assertEqual(set(self.original), {'schema_version', 'intent'})
        self.intent = self.original['intent']
        self.assertEqual(self.local()[0][1], 'REQUESTED')

    def write(self, value):
        atomic(self.path, value)

    def refused(self, why, value):
        self.write(value)
        with self.assertRaisesRegex(ContractError, why):
            self.poll()
        self.assertEqual(self.roots(), [])
        self.assertEqual(self.local()[0][1:], ('REQUESTED', None))
        self.assertEqual(self.exchange.calls, [])

    def granted(self):
        self.write(self.original)
        self.assertEqual(self.poll()['permit_state'], 'AUTHORIZED')
        self.assertEqual(self.roots(), [('SUBMITTING', None)])

    def test_worker_request_as_written_is_granted(self):
        self.assertEqual(self.poll()['permit_state'], 'AUTHORIZED')

    def test_request_file_needs_exactly_schema_one_and_an_intent(self):
        cases = {
            'schema two': {'schema_version': 2, 'intent': self.intent},
            'schema zero': {'schema_version': 0, 'intent': self.intent},
            'schema as text': {'schema_version': '1', 'intent': self.intent},
            'schema as true': {'schema_version': True, 'intent': self.intent},
            'schema as float': {'schema_version': 1.0, 'intent': self.intent},
            'no schema': {'intent': self.intent},
            'no intent': {'schema_version': 1},
            'extra key': {'schema_version': 1, 'intent': self.intent, 'note': 'x'},
        }
        for name, value in cases.items():
            with self.subTest(name):
                self.refused('account_request_schema', value)
        self.granted()

    def test_request_intent_must_be_of_the_current_run_and_package(self):
        cases = {
            'intent as a list': [self.intent],
            'intent as text': json.dumps(self.intent),
            'other run': dict(self.intent, run_id='dry-' + 'b' * 32),
            'no run': {k: v for k, v in self.intent.items() if k != 'run_id'},
            'other package': dict(self.intent, package_sha256='b' * 64),
            'no package': {k: v for k, v in self.intent.items() if k != 'package_sha256'},
        }
        for name, intent in cases.items():
            with self.subTest(name):
                self.refused('account_request_runtime_binding', {'schema_version': 1, 'intent': intent})
        self.granted()

    def test_request_intent_must_equal_the_committed_worker_request(self):
        with sqlite3.connect(self.guard.db) as c:
            committed = json.loads(c.execute('SELECT body FROM account_native_requests').fetchone()[0])
        self.assertEqual(committed, self.intent)
        cases = {
            'other notional': dict(self.intent, notional='49'),
            'extra field': dict(self.intent, note='x'),
            'field missing': {k: v for k, v in self.intent.items() if k != 'leverage'},
        }
        for name, intent in cases.items():
            with self.subTest(name):
                self.refused('account_request_original_journal_required', {'schema_version': 1, 'intent': intent})
        self.granted()
