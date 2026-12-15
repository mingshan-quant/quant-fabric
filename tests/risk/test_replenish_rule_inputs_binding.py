"""Binding tests for LiveAccountRoot.replenish_rule_inputs.

Admitted rules are added to the published revision only under a clean,
signed net-target control with no live offer, only when the published
revision is the latest and byte-exact, and only for new entry identities.
"""
import json
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.account_native_client as client_module  # noqa: E402
import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
WRITER = {'run_id': 'r', 'package_sha256': 'w' * 64}


def rule(package, identity='i1', *, expires=3600, **over):
    return dict({'package_sha256': package, 'strategy_class': identity, 'strategy_sha256': 's',
                 'params_sha256': 'p', 'config_fragment_sha256': 'c',
                 'expires_at': stamp(NOW + timedelta(seconds=expires))}, **over)


class ReplenishRuleInputs(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''CREATE TABLE live_rule_publications(scope,run_id,revision,revision_sha256);
            CREATE TABLE live_rule_revisions(scope,revision,revision_sha256,body);''')
        self.original = {'writer_run_id': 'r', 'writer_package_sha256': WRITER['package_sha256'],
                         'rules': [rule('old')]}
        self.pin = self.publish(self.original)
        self.control = {'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'reconciliation': 'PASS',
                        'live_rule_revision_sha256': self.pin}
        self.sources = {'new': rule('new', 'i2', minimum_validation_authority={'a': 1})}
        self.published = set()
        self.activation = True
        self.enabled = True
        self.gate_after = None
        self.stage_calls = []
        self.publish_calls = []
        self.checks = 0

    def publish(self, body, *, revision=1, published=True, raw=None):
        pin = digest(body)
        self.db.execute('INSERT INTO live_rule_revisions VALUES(?,?,?,?)',
                        ('S', revision, pin, encoded(body) if raw is None else raw))
        if published:
            self.db.execute('INSERT INTO live_rule_publications VALUES(?,?,?,?)', ('S', 'r', revision, pin))
        return pin

    def replenish(self, packages=('new',), *, report_waiting=False):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.record = {'run_id': 'r'}
        root.consumer = SimpleNamespace(_authoritative=lambda record: dict(WRITER))
        root.base = Path('/base')
        root.owner = 0
        root.clock = lambda: NOW

        @contextmanager
        def tx():
            yield self.db
        root.gate = SimpleNamespace(scope='S', tx=tx)

        def check(writer, control, now):
            self.checks += 1

        def member(s, connection, package, writer, now):
            value = self.sources[package]
            if isinstance(value, Exception):
                raise value
            return value, {}

        def stage(s, connection, writer, packages, expected):
            self.stage_calls.append((set(packages), expected))
            return {'revision': 2, 'revision_sha256': 'next'}

        with patch.object(client_module, 'check_entry_control', check), \
                patch.object(client_module, 'net_activation_enabled', lambda gate, owner, writer: self.activation), \
                patch.object(L.LiveAccountRoot, 'enabled', lambda s: self.enabled), \
                patch.object(L.LiveAccountRoot, '_previously_published_rules', lambda s, c: set(self.published)), \
                patch.object(L.LiveAccountRoot, '_rule_member', member), \
                patch.object(L.LiveAccountRoot, '_stage_rule_revision', stage), \
                patch.object(L, 'read_fixed', lambda path, owner, limit: self.control if self.gate_after is None
                             else self.gate_after), \
                patch.object(L.LiveAccountRoot, '_publish_rule_inputs',
                             lambda s, c, control, revision: self.publish_calls.append(revision)):
            return root.replenish_rule_inputs(dict(self.control), list(packages), report_waiting=report_waiting)

    def test_new_identity_is_added_and_published(self):
        out = self.replenish()
        self.assertEqual(out, {'revision': 2, 'revision_sha256': 'next', 'added': ['new']})
        self.assertEqual(self.stage_calls, [({'old', 'new'}, self.pin)])
        self.assertEqual(self.publish_calls, [{'revision': 2, 'revision_sha256': 'next'}])
        self.assertEqual(self.checks, 2)

    def test_each_control_guard_alone_returns_none(self):
        cases = {'execution': lambda: self.control.update(live_rule_execution=None),
                 'reconciliation': lambda: self.control.update(reconciliation='UNKNOWN_OR_FAILED'),
                 'capacity': lambda: self.control.update(capacity_blocker='full'),
                 'retirement': lambda: self.control.update(live_retirement={'a': 1}),
                 'retirement hold': lambda: self.control.update(live_retirement_hold=True),
                 'retirement error': lambda: self.control.update(live_retirement_error='e'),
                 'live offer': lambda: self.control.update(
                     live_target_order={'valid_until': stamp(NOW + timedelta(milliseconds=1))}),
                 'activation off': lambda: setattr(self, 'activation', False),
                 'disabled': lambda: setattr(self, 'enabled', False)}
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.assertIsNone(self.replenish())
                self.assertEqual(self.stage_calls, [])

    def test_offer_expiring_now_no_longer_blocks(self):
        self.control['live_target_order'] = {'valid_until': stamp(NOW)}
        self.assertEqual(self.replenish()['added'], ['new'])

    def test_published_revision_must_be_latest_and_current(self):
        cases = {'none published': lambda: self.db.execute('DELETE FROM live_rule_publications'),
                 'newer staged': lambda: self.publish({'x': 1}, revision=2, published=False),
                 'control pin': lambda: self.control.update(live_rule_revision_sha256='other')}
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.assertIsNone(self.replenish())

    def test_changed_published_revision_is_refused(self):
        cases = {'bytes': dict(raw=json.dumps(self.original)),
                 'writer run': dict(body=dict(self.original, writer_run_id='r2')),
                 'writer package': dict(body=dict(self.original, writer_package_sha256='x' * 64))}
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                self.db.execute('DELETE FROM live_rule_publications')
                self.db.execute('DELETE FROM live_rule_revisions')
                pin = self.publish(kw.get('body', self.original), raw=kw.get('raw'))
                self.control['live_rule_revision_sha256'] = pin
                with self.assertRaisesRegex(ContractError, 'live_rule_published_revision_changed'):
                    self.replenish()

    def test_rule_expiring_now_is_not_active(self):
        self.setUp()
        self.db.execute('DELETE FROM live_rule_publications')
        self.db.execute('DELETE FROM live_rule_revisions')
        self.original['rules'] = [rule('old', 'i2', expires=0), rule('keep', 'i3')]
        self.control['live_rule_revision_sha256'] = self.publish(self.original)
        self.assertEqual(self.replenish()['added'], ['new'])
        self.assertEqual(self.stage_calls[0][0], {'keep', 'new'})

    def test_active_identity_waits_but_exit_only_carry_does_not(self):
        self.db.execute('DELETE FROM live_rule_publications')
        self.db.execute('DELETE FROM live_rule_revisions')
        self.original['rules'] = [rule('old', 'i2')]
        self.control['live_rule_revision_sha256'] = self.publish(self.original)
        self.assertIsNone(self.replenish())
        self.assertEqual(self.replenish(report_waiting=True), {'waiting_same_rule': ['new']})
        self.setUp()
        self.db.execute('DELETE FROM live_rule_publications')
        self.db.execute('DELETE FROM live_rule_revisions')
        self.original['rules'] = [rule('old', 'i2', exit_only_carry=True)]
        self.control['live_rule_revision_sha256'] = self.publish(self.original)
        self.assertEqual(self.replenish()['added'], ['new'])

    def test_second_package_with_same_identity_waits(self):
        self.sources['twin'] = rule('twin', 'i2', minimum_validation_authority={'a': 1})
        out = self.replenish(('twin', 'new'))
        self.assertEqual(out['added'], ['new'])

    def test_skipped_packages(self):
        self.sources.update(bad=ValueError('x'), noauth=rule('noauth', 'i4'))
        self.published = {'new'}
        self.assertIsNone(self.replenish(('new', 'bad', 'noauth'), report_waiting=True))
        self.assertEqual(self.stage_calls, [])

    def test_gate_changed_during_staging_is_refused(self):
        self.gate_after = dict(self.control, reconciliation='UNKNOWN_OR_FAILED')
        with self.assertRaisesRegex(ContractError, 'live_rule_replenishment_gate_changed'):
            self.replenish()
        self.assertEqual(self.publish_calls, [])


if __name__ == '__main__':
    unittest.main()
