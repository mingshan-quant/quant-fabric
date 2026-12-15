"""Binding tests for LiveAccountRoot._expired_rule_members.

An expired published rule is carried only for exit, only while the writer's
recorded net-target contribution for it is still non-zero, and only when the
recorded target row, the published revision and every original source blob
are byte-exact for this scope, this run and this writer package.
"""
import hashlib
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
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
WRITER = {'run_id': 'r', 'package_sha256': 'w' * 64}
BLOBS = {name: name.encode() * 3 for name in ('strategy', 'params', 'config')}
PINS = {name: hashlib.sha256(raw).hexdigest() for name, raw in BLOBS.items()}


def source(package, *, expires=-60):
    return {'package_sha256': package, 'strategy_class': 'C' + package,
            'strategy_sha256': PINS['strategy'], 'params_sha256': PINS['params'],
            'config_fragment_sha256': PINS['config'],
            'expires_at': stamp(NOW + timedelta(seconds=expires))}


class ExpiredRuleMembers(unittest.TestCase):
    def setUp(self):
        self.db = self.database()
        self.files = {PINS[name]: raw for name, raw in BLOBS.items()}
        self.reads = []
        self.recorded = {'run_id': 'r', 'writer_package_sha256': WRITER['package_sha256'],
                         'contributions': {'a': '1.5'}}
        self.revision = {'writer_run_id': 'r', 'writer_package_sha256': WRITER['package_sha256'],
                         'rules': [source('a')]}

    def database(self, *, revisions_view=False):
        db = sqlite3.connect(':memory:')
        db.executescript('''CREATE TABLE live_rule_net_targets(scope,run_id,revision,boundary,targets_sha256,body);
            CREATE TABLE live_rule_publications(scope,run_id,revision,revision_sha256);''')
        if revisions_view:
            # A temp table and a view are not listed as tables in sqlite_schema.
            db.executescript('''CREATE TEMP TABLE store(scope,revision,revision_sha256,body);
                CREATE TEMP VIEW live_rule_revisions AS SELECT * FROM store;''')
        else:
            db.execute('CREATE TABLE live_rule_revisions(scope,revision,revision_sha256,body)')
        return db

    def write_targets(self, body=None, *, column=None, raw=None, scope='S', run='r', revision=1, boundary=1):
        body = dict(self.recorded) if body is None else body
        payload = {k: v for k, v in body.items() if k != 'targets_sha256'}
        body.setdefault('targets_sha256', digest(payload))
        self.db.execute('INSERT INTO live_rule_net_targets VALUES(?,?,?,?,?,?)',
                        (scope, run, revision, boundary, body['targets_sha256'] if column is None else column,
                         encoded(body) if raw is None else raw))

    def write_revision(self, body=None, *, pin=None, raw=None, table='live_rule_revisions', run='r', revision=1):
        body = self.revision if body is None else body
        pin = digest(body) if pin is None else pin
        self.db.execute(f'INSERT INTO {table} VALUES(?,?,?,?)',
                        ('S', revision, pin, encoded(body) if raw is None else raw))
        self.db.execute('INSERT INTO live_rule_publications VALUES(?,?,?,?)', ('S', run, revision, pin))

    def run_members(self, *, now=NOW):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.gate = SimpleNamespace(scope='S')
        root.base = Path('/base')
        root.owner = 7

        def read(path, owner, limit):
            self.reads.append((path, owner, limit))
            return self.files[path.name[:-len('.blob')]]
        with patch.object(L, 'read_fixed_bytes', read):
            return root._expired_rule_members(self.db, dict(WRITER), now)

    def ready(self):
        self.write_targets()
        self.write_revision()

    def test_carries_expired_contributing_rule_with_exact_blobs(self):
        self.ready()
        result = self.run_members()
        self.assertEqual(set(result), {'a'})
        carried, blobs = result['a']
        self.assertEqual(carried, dict(source('a'), exit_only_carry=True))
        self.assertEqual(blobs, {PINS[n]: BLOBS[n] for n in BLOBS})
        self.assertEqual(self.reads, [(Path('/base/control/rule-sources') / (PINS[n] + '.blob'), 7, L.RULE_SOURCE_BYTES)
                                      for n in ('strategy', 'params', 'config')])

    def test_missing_tables_return_empty(self):
        for missing in ('live_rule_net_targets', 'live_rule_publications'):
            with self.subTest(missing=missing):
                self.db = self.database()
                self.ready()
                self.db.execute(f'DROP TABLE {missing}')
                self.assertEqual(self.run_members(), {})

    def test_exactly_the_two_required_tables_still_carry(self):
        # live_rule_revisions as a view leaves exactly the two required tables.
        self.db = self.database(revisions_view=True)
        self.assertEqual({r[0] for r in self.db.execute("SELECT name FROM sqlite_schema WHERE type='table'")},
                         {'live_rule_net_targets', 'live_rule_publications'})
        self.write_targets()
        self.write_revision(table='store')
        self.assertEqual(set(self.run_members()), {'a'})

    def test_no_target_row_for_this_scope_and_run_is_empty(self):
        for scope, run in (('T', 'r'), ('S', 'x')):
            with self.subTest(scope=scope, run=run):
                self.db = self.database()
                self.write_targets(scope=scope, run=run)
                self.write_revision()
                self.assertEqual(self.run_members(), {})

    def test_latest_target_row_is_the_one_checked(self):
        self.write_targets(dict(self.recorded, contributions={}), revision=1, boundary=9)
        self.write_targets(revision=2, boundary=1)
        self.write_revision()
        self.assertEqual(set(self.run_members()), {'a'})

    def test_changed_target_record_rejected(self):
        good = dict(self.recorded)
        good['targets_sha256'] = digest(self.recorded)
        cases = {
            'raw_not_canonical': dict(raw=encoded(good) + ' '),
            'column_differs': dict(body=dict(good), column='0' * 64),
            'recorded_field_differs': dict(body=dict(good, targets_sha256='0' * 64), column='0' * 64),
            'run_differs': dict(body=dict(self.recorded, run_id='other')),
            'writer_package_differs': dict(body=dict(self.recorded, writer_package_sha256='x' * 64)),
        }
        for name, kwargs in cases.items():
            with self.subTest(name=name):
                self.db = self.database()
                self.write_targets(**kwargs)
                self.write_revision()
                with self.assertRaisesRegex(ContractError, 'live_net_previous_target_changed'):
                    self.run_members()

    def test_missing_publication_rejected(self):
        self.write_targets()
        with self.assertRaisesRegex(ContractError, 'live_rule_published_revision_changed'):
            self.run_members()

    def test_changed_published_revision_rejected(self):
        cases = {
            'raw_not_canonical': dict(raw=encoded(self.revision) + ' '),
            'pin_differs': dict(pin='0' * 64),
            'writer_run_differs': dict(body=dict(self.revision, writer_run_id='other')),
            'writer_package_differs': dict(body=dict(self.revision, writer_package_sha256='x' * 64)),
        }
        for name, kwargs in cases.items():
            with self.subTest(name=name):
                self.db = self.database()
                self.write_targets()
                self.write_revision(**kwargs)
                with self.assertRaisesRegex(ContractError, 'live_rule_published_revision_changed'):
                    self.run_members()

    def test_only_expired_and_contributing_rules_are_carried(self):
        self.revision['rules'] = [source('live', expires=60), source('edge', expires=0),
                                  source('zero'), source('absent'), source('a')]
        self.recorded['contributions'] = {'live': '2', 'edge': '3', 'zero': 0, 'a': '1'}
        self.ready()
        self.assertEqual(set(self.run_members()), {'edge', 'a'})

    def test_unexpired_rule_with_contribution_is_not_carried(self):
        self.revision['rules'] = [source('a', expires=1)]
        self.ready()
        self.assertEqual(self.run_members(), {})
        self.assertEqual(self.reads, [])

    def test_bad_source_pin_or_blob_rejected(self):
        for field in ('strategy_sha256', 'params_sha256', 'config_fragment_sha256'):
            for name, value in (('not_hex', 'Z' * 64), ('short', 'a' * 63)):
                with self.subTest(field=field, case=name):
                    self.db = self.database()
                    self.reads = []
                    self.revision['rules'] = [dict(source('a'), **{field: value})]
                    self.ready()
                    with self.assertRaisesRegex(ContractError, 'live_rule_original_source_changed'):
                        self.run_members()
        for name in BLOBS:
            with self.subTest(blob=name):
                self.db = self.database()
                self.revision['rules'] = [source('a')]
                self.ready()
                self.files = {PINS[n]: raw for n, raw in BLOBS.items()}
                self.files[PINS[name]] = b'changed'
                with self.assertRaisesRegex(ContractError, 'live_rule_original_source_changed'):
                    self.run_members()


if __name__ == '__main__':
    unittest.main()
