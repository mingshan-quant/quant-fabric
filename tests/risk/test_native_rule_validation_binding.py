"""A worker's native validation receipt is used only when every field binds.

LiveAccountRoot._native_rule_validation reads the worker's retained
validation file and requires exactly the decision's scope plus pairs, the same
canonical bytes, a pin over the body that matches the heartbeat's evidence,
and a pair set equal to the revision's validation pairs.  Each pair's envelope
is then replayed, and an unavailable pair maps to None.

The replay and the pair list are stand-ins so each check can be broken alone.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

ETH, BTC = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
TICKS, COMMIT = 4242, 'c' * 40
UNAVAILABLE = {'state': 'NATIVE_VALIDATION_UNAVAILABLE'}


class NativeRuleValidation(unittest.TestCase):

    def setUp(self):
        self.decision = {'run_id': 'run-1', 'writer_package_sha256': 'a' * 64, 'revision_sha256': '1' * 64,
                         'decision_sha256': '2' * 64, 'boundary': '2026-12-15T06:00:00Z',
                         'valid_until': '2026-12-15T06:00:50Z', 'market_sha256': '4' * 64, 'extra': 'ignored'}
        self.revision = {'rules': []}
        self.loaded = {'process_start_ticks': TICKS}
        self.pairs = {BTC: {'envelope': 'b'}, ETH: UNAVAILABLE}
        self.expected_pairs = [BTC, ETH]
        self.build()
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.base = Path('/nonexistent')
        account.uid = 65532
        account.cfg = {'source_commit': COMMIT}
        self.account = account
        for target, value in (
                ('executor.position_policy.live_validation_pairs',
                 Mock(side_effect=lambda revision, decision: list(self.expected_pairs))),
                ('executor.position_policy.replay_live_validation_envelope',
                 Mock(side_effect=lambda row: ('replayed', row['envelope'])))):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)
        started = patch.object(L, 'read_fixed_bytes', Mock(side_effect=self.read_fixed_bytes))
        started.start()
        self.addCleanup(started.stop)

    def build(self, **over):
        body = {key: self.decision[key] for key in ('run_id', 'writer_package_sha256', 'revision_sha256',
                                                   'decision_sha256', 'boundary', 'valid_until', 'market_sha256')}
        body.update(schema_version=1, process_start_ticks=TICKS, writer_source_commit=COMMIT, pairs=self.pairs)
        body.update(over)
        self.value = dict(body, validation_sha256=digest(body))
        self.raw = encoded(self.value).encode()
        self.status = {'native_validation': {'state': 'NATIVE_VALIDATION_RETAINED',
                                             'validation_sha256': self.value['validation_sha256']}}

    def read_fixed_bytes(self, path, owner, limit):
        self.assertEqual((path, owner), (Path('/nonexistent/state/live_rule_validation.json'), 65532))
        return self.raw

    def validate(self):
        return self.account._native_rule_validation(self.loaded, self.decision, self.status, self.revision)

    def assertChanged(self):
        with self.assertRaisesRegex(ContractError, 'live_net_worker_validation_changed'):
            self.validate()

    def test_accepts_bound_receipt_and_replays_each_pair(self):
        pin, raw, amounts = self.validate()
        self.assertEqual((pin, raw), (self.value['validation_sha256'], self.raw))
        self.assertEqual(amounts, {BTC: ('replayed', 'b'), ETH: None})

    def test_receipt_must_be_retained(self):
        for evidence in ({'state': 'NATIVE_VALIDATION_PENDING'}, None):
            with self.subTest(evidence=evidence):
                self.status = {'native_validation': evidence}
                with self.assertRaisesRegex(ContractError, 'live_net_worker_validation_unavailable'):
                    self.validate()

    def test_every_scope_field_binds(self):
        for key, value in (('run_id', 'run-2'), ('writer_package_sha256', 'b' * 64), ('revision_sha256', '9' * 64),
                           ('decision_sha256', '9' * 64), ('boundary', '2026-12-15T06:01:00Z'),
                           ('valid_until', '2026-12-15T06:00:51Z'), ('market_sha256', '9' * 64),
                           ('schema_version', 2), ('process_start_ticks', TICKS + 1),
                           ('writer_source_commit', 'd' * 40)):
            with self.subTest(key=key):
                self.setUp()
                self.build(**{key: value})
                self.assertChanged()

    def test_field_set_must_be_exact(self):
        for change in ('extra', 'missing'):
            with self.subTest(change=change):
                self.setUp()
                if change == 'extra':
                    self.build(note='x')
                else:
                    self.build()
                    self.value.pop('market_sha256')
                    body = {k: v for k, v in self.value.items() if k != 'validation_sha256'}
                    self.value['validation_sha256'] = digest(body)
                    self.raw = encoded(self.value).encode()
                    self.status['native_validation']['validation_sha256'] = self.value['validation_sha256']
                self.assertChanged()

    def test_bytes_and_pin_bind(self):
        changes = {
            'bytes': lambda: setattr(self, 'raw', self.raw + b' '),
            'pin over body': lambda: self.repin('9' * 64, evidence=True),
            'evidence': lambda: self.status['native_validation'].__setitem__('validation_sha256', '9' * 64),
            'no evidence pin': lambda: self.status['native_validation'].pop('validation_sha256'),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertChanged()

    def repin(self, pin, *, evidence):
        self.value['validation_sha256'] = pin
        self.raw = encoded(self.value).encode()
        if evidence:
            self.status['native_validation']['validation_sha256'] = pin

    def test_pairs_must_be_the_revisions_pairs(self):
        for name in ('missing pair', 'extra pair'):
            with self.subTest(change=name):
                self.setUp()
                if name == 'missing pair':
                    self.expected_pairs = [BTC, ETH, 'SOL/USDT:USDT']
                else:
                    self.expected_pairs = [BTC]
                self.assertChanged()

    def test_pairs_as_list_with_matching_names_is_refused(self):
        # A list whose sorted items equal the expected names must still be refused for not being a mapping.
        self.pairs = [ETH, BTC]
        self.build()
        self.assertChanged()


if __name__ == '__main__':
    unittest.main()
