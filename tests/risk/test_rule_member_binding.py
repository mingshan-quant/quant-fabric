"""Binding tests for LiveAccountRoot._rule_member.

A rule member is accepted only for the running writer's account, financial
policy and engine, only on the fixed timeframe and the writer's pairs, and
only when the prepared record matches the signed package byte for byte and
the package is inside its signed entry window. The returned source pins
exactly the bytes it was verified from.
"""
import hashlib
import json
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
import executor.live_timed_exit as timed_exit  # noqa: E402
from executor.account_gate_v1 import digest, stamp  # noqa: E402
from executor.live_first_entry_v1 import EVALUATED_MINIMUM, RENEWAL  # noqa: E402
from executor.position_policy import MINIMUM_ENTRY_SIZING  # noqa: E402
from producer.contract_v1 import ContractError, canonical, utc  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
SCOPE_KEYS = ('environment', 'exchange', 'account_id', 'credentials_file',
              'credentials_identity', 'live_switch_file', 'source_commit')
PACKAGE = 'p' * 64
WRITER_PACKAGE = 'w' * 64


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class RuleMember(unittest.TestCase):
    def setUp(self):
        self.cfg = {key: 'cfg-' + key for key in SCOPE_KEYS}
        self.files = {'strategy.py': b'class K: pass\n', 'params.json': b'{"a":1}',
                      'config_fragment.json': b'{"pairs":["A/USDT:USDT"],"timeframe":"5m"}'}
        self.manifest = {'producer_id': 'P', 'strategy_class': 'K', 'expires_at': 'E',
                         'generated_at': stamp(NOW - timedelta(hours=1))}
        self.record = {'account_gate_scope': dict(self.cfg, policy='POL', entry_sizing='OTHER'),
                       'execution_profile': {'engine': 'ENG'}, 'producer_id': 'P', 'strategy_class': 'K',
                       'expires_at': 'E', 'pairs': ['A/USDT:USDT'],
                       'strategy_sha256': sha(self.files['strategy.py']),
                       'params_sha256': sha(self.files['params.json']), 'params_mode': 'TUNED',
                       'deadline': stamp(NOW + timedelta(hours=1))}
        self.writer = {'package_sha256': WRITER_PACKAGE, 'run_id': 'r',
                       'pairs': ['A/USDT:USDT', 'B/USDT:USDT'], 'execution_profile': {'engine': 'ENG'}}
        self.proof = None
        self.fixed = {'timeframe': '5m'}
        self.hours = 6
        self.authorized = True
        self.calls = []
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE runs(digest,prepared_at)')
        self.db.execute('INSERT INTO runs VALUES(?,?)', (WRITER_PACKAGE, stamp(NOW - timedelta(hours=2))))

    def member(self, package=PACKAGE, *, now=NOW):
        test = self

        class Consumer:
            def _verified_live_selection(self, connection, package, *, now, predecessor):
                test.calls.append(('selection', connection, package, now, predecessor))
                return test.record, test.manifest, test.files, test.proof

            def _verified_package(self, package, prepared_at):
                test.calls.append(('package', package, prepared_at))
                return test.manifest, test.files

            def live_entry_authorized(self, record, now):
                test.calls.append(('authorized', record is test.writer, now))
                return test.authorized

        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.consumer = Consumer()
        root.cfg = self.cfg
        root.gate = SimpleNamespace(policy='POL')
        root.base = Path('/base')
        root.owner = 7

        def read_fixed(path, owner, limit):
            self.calls.append(('fixed', path, owner, limit))
            return self.fixed

        def hours(source, strategy_class):
            self.calls.append(('hours', source, strategy_class))
            return self.hours
        with patch.object(L, 'read_fixed', read_fixed), \
                patch.object(L, 'policy_for', lambda scope: scope['policy']), \
                patch.object(L, 'entry_deadline', lambda record: utc(record['deadline'])), \
                patch.object(timed_exit, 'signed_duration_hours', hours):
            return root._rule_member(self.db, package, self.writer, now)

    def expected(self, **over):
        return dict({'package_sha256': PACKAGE, 'prepared_sha256': digest(self.record), 'admission_sha256': None,
                     'strategy_class': 'K', 'strategy_sha256': sha(self.files['strategy.py']),
                     'params_sha256': sha(self.files['params.json']),
                     'config_fragment_sha256': sha(self.files['config_fragment.json']),
                     'params_mode': 'TUNED', 'timeframe': '5m', 'pairs': ['A/USDT:USDT'],
                     'source_at': self.manifest['generated_at'], 'expires_at': self.record['deadline']}, **over)

    def test_accepted_member_pins_verified_bytes(self):
        source, blobs = self.member()
        self.assertEqual(source, self.expected())
        self.assertEqual(blobs, {sha(raw): raw for raw in self.files.values()})
        self.assertIn(('selection', self.db, PACKAGE, NOW, WRITER_PACKAGE), self.calls)
        self.assertIn(('fixed', Path('/base/input/config.json'), 7, 50_000), self.calls)

    def test_writer_package_uses_prepared_run_and_entry_authorization(self):
        self.writer = dict(self.record, **self.writer)
        self.writer['pairs'] = list(self.record['pairs'])
        self.record = self.writer
        source, _ = self.member(WRITER_PACKAGE)
        self.assertEqual(source['package_sha256'], WRITER_PACKAGE)
        self.assertEqual(source['prepared_sha256'], digest(self.writer))
        self.assertIn(('package', WRITER_PACKAGE, NOW - timedelta(hours=2)), self.calls)
        self.assertIn(('authorized', True, NOW), self.calls)
        self.assertFalse([c for c in self.calls if c[0] == 'selection'])
        self.authorized = False
        with self.assertRaisesRegex(ContractError, 'live_rule_original_entry_closed'):
            self.member(WRITER_PACKAGE)

    def test_account_policy_or_engine_change_rejected(self):
        cases = {key: ('scope', key) for key in SCOPE_KEYS}
        cases.update(policy=('scope', 'policy'), engine=('engine', None))
        for name, (kind, key) in cases.items():
            with self.subTest(name=name):
                self.setUp()
                if kind == 'scope':
                    self.record['account_gate_scope'][key] = 'changed'
                else:
                    self.record['execution_profile'] = {'engine': 'OTHER'}
                with self.assertRaisesRegex(ContractError, 'live_rule_account_or_engine_changed'):
                    self.member()

    def test_market_scope_must_fit_writer(self):
        for name, value in (('timeframe', {'timeframe': '1h'}),):
            with self.subTest(name=name):
                self.fixed = value
                with self.assertRaisesRegex(ContractError, 'live_rule_market_scope_unavailable'):
                    self.member()
        self.setUp()
        self.files['config_fragment.json'] = b'{"pairs":["A/USDT:USDT","C/USDT:USDT"],"timeframe":"5m"}'
        self.record['pairs'] = ['A/USDT:USDT', 'C/USDT:USDT']
        with self.assertRaisesRegex(ContractError, 'live_rule_market_scope_unavailable'):
            self.member()

    def test_fragment_pairs_equal_to_writer_pairs_accepted(self):
        self.files['config_fragment.json'] = json.dumps(
            {'pairs': self.writer['pairs'], 'timeframe': '5m'}).encode()
        self.record['pairs'] = list(self.writer['pairs'])
        source, _ = self.member()
        self.assertEqual(source['pairs'], self.writer['pairs'])

    def test_signed_member_fields_must_match(self):
        for field in ('producer_id', 'strategy_class', 'expires_at', 'pairs', 'strategy_sha256', 'params_sha256'):
            with self.subTest(field=field):
                self.setUp()
                self.record[field] = ['Z/USDT:USDT'] if field == 'pairs' else 'changed'
                with self.assertRaisesRegex(ContractError, 'live_rule_signed_member_binding'):
                    self.member()

    def test_signed_entry_window_edges(self):
        generated = utc(self.manifest['generated_at'])
        deadline = utc(self.record['deadline'])
        for now in (generated, deadline - timedelta(microseconds=1)):
            with self.subTest(now=now):
                self.assertEqual(self.member(now=now)[0]['package_sha256'], PACKAGE)
        for now in (generated - timedelta(microseconds=1), deadline):
            with self.subTest(now=now):
                with self.assertRaisesRegex(ContractError, 'live_rule_signed_member_binding'):
                    self.member(now=now)

    def test_admission_proof_and_minimum_validation_authority(self):
        for kind in (*EVALUATED_MINIMUM, RENEWAL):
            with self.subTest(kind=kind):
                self.setUp()
                self.record['account_gate_scope']['entry_sizing'] = MINIMUM_ENTRY_SIZING
                self.proof = {'kind': kind, 'n': 1}
                source, _ = self.member()
                self.assertEqual(source, self.expected(admission_sha256=sha(canonical(self.proof)),
                                                       minimum_validation_authority=kind))
        for name, sizing, kind in (('other_kind', MINIMUM_ENTRY_SIZING, 'SOMETHING_ELSE'),
                                   ('other_sizing', 'OTHER', RENEWAL)):
            with self.subTest(name=name):
                self.setUp()
                self.record['account_gate_scope']['entry_sizing'] = sizing
                self.proof = {'kind': kind}
                source, _ = self.member()
                self.assertNotIn('minimum_validation_authority', source)
                self.assertEqual(source['admission_sha256'], sha(canonical(self.proof)))
        self.setUp()
        self.record['account_gate_scope']['entry_sizing'] = MINIMUM_ENTRY_SIZING
        self.assertNotIn('minimum_validation_authority', self.member()[0])

    def test_holding_duration_only_from_frozen_or_empty_default_params(self):
        cases = (('SOURCE_FROZEN_METADATA', b'{"a":1}', 6, True), ('DEFAULTS', b'{}', 6, True),
                 ('DEFAULTS', b'{"a":1}', 6, False), ('TUNED', b'{}', 6, False),
                 ('SOURCE_FROZEN_METADATA', b'{}', None, False))
        for mode, params, hours, present in cases:
            with self.subTest(mode=mode, params=params, hours=hours):
                self.setUp()
                self.files['params.json'] = params
                self.record.update(params_mode=mode, params_sha256=sha(params))
                self.hours = hours
                source, _ = self.member()
                if present:
                    self.assertEqual(source['holding_duration_hours'], hours)
                    self.assertIn(('hours', self.files['strategy.py'], 'K'), self.calls)
                else:
                    self.assertNotIn('holding_duration_hours', source)


if __name__ == '__main__':
    unittest.main()
