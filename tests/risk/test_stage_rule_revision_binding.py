"""Binding tests for LiveAccountRoot.stage_rule_revision.

A rule revision is staged only for a well-formed package set, the running
original writer and an unchanged prior revision; it reuses an identical
prior revision, refuses a stale expected pin, a regressed clock, an expired
member or an oversized body, and otherwise appends the next revision.
"""
import hashlib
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

import executor.live_account_v1 as L  # noqa: E402
import executor.live_net_targets as net_targets  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
P1, P2, P3 = 'a' * 64, 'b' * 64, 'c' * 64
WRITER = {'run_id': 'r', 'package_sha256': 'w' * 64}


class StageRuleRevision(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE runs(digest,status,record)')
        self.db.execute('INSERT INTO runs VALUES(?,?,?)', (WRITER['package_sha256'], 'RUNNING', json.dumps(WRITER)))
        self.now = NOW
        self.carried = {}
        self.expiry = {}
        self.files = []
        self.staged = []
        self.member_calls = []
        self.limit = L.LIVE_SOURCE_BYTES

    def source(self, package):
        return {'package_sha256': package,
                'expires_at': self.expiry.get(package, stamp(NOW + timedelta(hours=1)))}

    def stage(self, packages=(P1, P2), *, expected=None, method=None):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.record = {'run_id': 'r'}
        root.consumer = SimpleNamespace(_authoritative=lambda record: dict(WRITER))

        @contextmanager
        def tx():
            yield self.db
        root.gate = SimpleNamespace(scope='S', tx=tx)
        root.clock = lambda: self.now

        def member(s, connection, package, writer, now):
            self.member_calls.append(package)
            return (self.source(package), {'raw': package})

        with patch.object(L, 'ordinary_slot', lambda consumer, writer, connection: None), \
                patch.object(L, 'LIVE_SOURCE_BYTES', self.limit), \
                patch.object(net_targets, 'validation_weights', lambda sources: {s['package_sha256']: '1' for s in sources}), \
                patch.object(L.LiveAccountRoot, '_expired_rule_members', lambda s, c, w, now: dict(self.carried)), \
                patch.object(L.LiveAccountRoot, '_rule_member', member), \
                patch.object(L.LiveAccountRoot, '_stage_rule_sources', lambda s, members: self.staged.append(members)), \
                patch.object(L.LiveAccountRoot, '_stage_rule_input_file',
                             lambda s, sub, name, raw, maximum: self.files.append((sub, name, raw))):
            return root.stage_rule_revision(list(packages), expected_previous=expected, validation_method=method)

    def rows(self):
        return self.db.execute('SELECT revision,revision_sha256,body FROM live_rule_revisions ORDER BY revision').fetchall()

    def test_first_revision_is_staged(self):
        out = self.stage((P2, P1))
        (revision, pin, text), = self.rows()
        self.assertEqual((revision, out['revision'], out['revision_sha256']), (1, 1, pin))
        self.assertEqual(pin, hashlib.sha256(text.encode()).hexdigest())
        body = json.loads(text)
        self.assertEqual([s['package_sha256'] for s in body['rules']], [P1, P2])
        self.assertEqual(body['validation_weights']['method'], net_targets.EQUAL_VALIDATION_ENVELOPE)
        self.assertEqual((body['previous_revision_sha256'], body['staged_at']), (None, stamp(NOW)))
        self.assertEqual(self.files, [('rule-revisions', pin + '.json', text.encode())])
        self.assertEqual(self.member_calls, [P1, P2])

    def test_next_revision_links_the_prior_and_carries_method(self):
        first = self.stage(method=net_targets.NET_VALIDATION_ENVELOPE)
        self.now = NOW + timedelta(minutes=1)
        out = self.stage((P1, P2, P3), expected=first['revision_sha256'])
        self.assertEqual((out['revision'], out['previous_revision_sha256']), (2, first['revision_sha256']))
        self.assertEqual(out['validation_weights']['method'], net_targets.NET_VALIDATION_ENVELOPE)
        self.assertEqual(len(self.rows()), 2)

    def test_identical_payload_reuses_prior_revision(self):
        first = self.stage()
        self.files.clear()
        self.now = NOW + timedelta(minutes=5)
        again = self.stage(expected='ignored')
        self.assertEqual(again, first)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.files[0][1], first['revision_sha256'] + '.json')

    def test_package_set_shape_is_checked(self):
        for name, packages in (('set', {P1}), ('text', P1), ('int', [P1, 5]), ('upper', ['A' * 64]),
                               ('short', ['a' * 63]), ('long', ['a' * 65]), ('non hex', ['g' * 64]),
                               ('duplicate', [P1, P1])):
            with self.subTest(name):
                with self.assertRaisesRegex(ContractError, 'live_rule_package_set'):
                    root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
                    root.stage_rule_revision(packages, expected_previous=None)
        self.stage(())

    def test_writer_must_be_the_running_original(self):
        for name, sql in (('missing', 'DELETE FROM runs'), ('stopped', "UPDATE runs SET status='STOPPED'"),
                          ('record', "UPDATE runs SET record='{\"run_id\":\"r2\"}'")):
            with self.subTest(name):
                self.setUp()
                self.db.execute(sql)
                with self.assertRaisesRegex(ContractError, 'live_rule_original_writer_changed'):
                    self.stage()

    def test_prior_revision_must_be_byte_exact(self):
        first = self.stage()
        _, pin, text = self.rows()[0]
        body = json.loads(text)
        cases = {'not object': ("UPDATE live_rule_revisions SET body='[1]'", ()),
                 'revision column': ('UPDATE live_rule_revisions SET revision=7', ()),
                 'bytes': ('UPDATE live_rule_revisions SET body=?', (json.dumps(body),)),
                 'sha column': ('UPDATE live_rule_revisions SET revision_sha256=?', (digest(body)[::-1],))}
        for name, (sql, args) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.stage()
                self.db.execute(sql, args)
                with self.assertRaisesRegex(ContractError, 'live_rule_revision_binding_changed'):
                    self.stage((P1, P3), expected=first['revision_sha256'])

    def test_unknown_method_is_refused(self):
        with self.assertRaisesRegex(ContractError, 'live_net_validation_weights_changed'):
            self.stage(method='OTHER')

    def test_expired_member_is_refused_unless_exit_only_carry(self):
        self.expiry[P1] = stamp(NOW)
        with self.assertRaisesRegex(ContractError, 'live_rule_member_expired'):
            self.stage()
        self.setUp()
        self.expiry[P1] = stamp(NOW + timedelta(milliseconds=1))
        self.stage()
        self.setUp()
        self.carried = {P1: (dict(self.source(P1), expires_at=stamp(NOW - timedelta(hours=1)),
                                  exit_only_carry=True), {})}
        out = self.stage((P1, P2))
        self.assertEqual(self.member_calls, [P2])
        self.assertEqual([s['package_sha256'] for s in out['rules']], [P1, P2])
        self.setUp()
        self.carried = {P1: (dict(self.source(P1), expires_at=stamp(NOW), exit_only_carry=1), {})}
        with self.assertRaisesRegex(ContractError, 'live_rule_member_expired'):
            self.stage()

    def test_expected_previous_must_match(self):
        with self.assertRaisesRegex(ContractError, 'live_rule_previous_revision_changed'):
            self.stage(expected='x')
        first = self.stage()
        with self.assertRaisesRegex(ContractError, 'live_rule_previous_revision_changed'):
            self.stage((P1, P3), expected=None)
        self.stage((P1, P3), expected=first['revision_sha256'])

    def test_clock_may_not_regress_before_prior_staging(self):
        first = self.stage()
        self.now = NOW - timedelta(milliseconds=1)
        with self.assertRaisesRegex(ContractError, 'live_rule_revision_clock_regressed'):
            self.stage((P1, P3), expected=first['revision_sha256'])
        self.now = NOW
        self.stage((P1, P3), expected=first['revision_sha256'])

    def test_body_capacity_is_inclusive(self):
        self.stage()
        size = len(self.files[0][2])
        self.setUp()
        self.limit = size
        self.stage()
        self.setUp()
        self.limit = size - 1
        with self.assertRaisesRegex(ContractError, 'live_rule_revision_capacity'):
            self.stage()
        self.assertEqual(self.files, [])


if __name__ == '__main__':
    unittest.main()
