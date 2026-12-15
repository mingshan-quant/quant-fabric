"""Each fresh gate takes the published rule revision only when it still binds.

LiveAccountRoot.published_rule_control projects the newest published rule
revision of this run into the control: the revision pin, the entry deadline of
signed net-target rules still in their window, and the expired packages that
may only exit.  Every part (writer, publication row, staged revision text,
the revision file and the last stored net targets) must agree, or it refuses.
Existing tests cover the projection end to end; here each condition and each
time edge is taken alone.
"""
import json
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

RUN, PACKAGE, SCOPE = 'run-1', 'a' * 64, 'scope-a'
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
P1, P2, P3 = '1' * 64, '2' * 64, '3' * 64


def at(minutes):
    return stamp(NOW + timedelta(minutes=minutes))


def rule(package, source, expires, **over):
    row = {'package_sha256': package, 'source_at': at(source), 'expires_at': at(expires)}
    row.update(over)
    return row


class PublishedRuleControl(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute('''CREATE TABLE live_rule_revisions (scope TEXT NOT NULL, revision INTEGER NOT NULL,
            revision_sha256 TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(scope,revision))''')
        self.db.execute('''CREATE TABLE live_rule_publications (scope TEXT NOT NULL, run_id TEXT NOT NULL,
            revision INTEGER NOT NULL, revision_sha256 TEXT NOT NULL, published_at TEXT NOT NULL,
            PRIMARY KEY(scope, run_id, revision))''')
        self.account = LiveAccountRoot.__new__(LiveAccountRoot)
        self.account.record = {'run_id': RUN, 'package_sha256': PACKAGE}
        self.account.gate = SimpleNamespace(scope=SCOPE)
        self.account.consumer = SimpleNamespace(connect=lambda: self.db)
        self.account.base = Path('/live')
        self.account.owner = 0
        self.account.clock = lambda: NOW
        self.files = {}
        reader = patch.object(L, 'read_fixed_bytes', side_effect=lambda path, owner, limit: self.files[path.name])
        self.read = reader.start()
        self.addCleanup(reader.stop)
        self.control = {'run_id': RUN, 'package_sha256': PACKAGE, 'reconciliation': 'PASS',
                        'live_rule_execution': 'SIGNED_NET_TARGET_V1',
                        'live_rule_exit_only_packages': ['stale'], 'live_rule_entry_until': 'stale'}

    def revision(self, rules, *, number=1, scope=SCOPE, run=RUN, **over):
        body = {'revision': number, 'writer_run_id': RUN, 'writer_package_sha256': PACKAGE, 'rules': rules}
        body.update(over)
        text = encoded(body)
        pin = digest(body)
        self.db.execute('INSERT INTO live_rule_revisions VALUES (?,?,?,?)', (scope, number, pin, text))
        self.db.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?,?)', (scope, run, number, pin, at(0)))
        self.files[pin + '.json'] = text.encode()
        return pin, body

    def targets(self, pin, accepted, *, revision=1, boundary='b', continuing=None, until=None, **over):
        self.db.execute('''CREATE TABLE IF NOT EXISTS live_rule_net_targets (scope TEXT NOT NULL,
            run_id TEXT NOT NULL, boundary TEXT NOT NULL, revision INTEGER NOT NULL, targets_sha256 TEXT NOT NULL,
            body TEXT NOT NULL, PRIMARY KEY (scope,run_id,boundary,revision))''')
        payload = {'revision_sha256': pin, 'contributions': accepted, 'decision_sha256': 'd' * 64}
        if continuing is not None:
            payload.update(exit_only_packages=continuing, exit_only_valid_until=until)
        payload.update(over)
        body = dict(payload, targets_sha256=digest(payload))
        self.db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)',
                        (SCOPE, RUN, boundary, revision, body['targets_sha256'], encoded(body)))
        return body

    def project(self, control=None):
        return self.account.published_rule_control(dict(control or self.control))

    def test_other_writer_is_refused(self):
        for key in ('run_id', 'package_sha256'):
            with self.subTest(key), self.assertRaisesRegex(ContractError, 'live_rule_publication_writer_changed'):
                self.project(dict(self.control, **{key: 'other'}))

    def test_nothing_published_keeps_the_control(self):
        self.assertEqual(self.project(), self.control)
        self.revision([rule(P1, -5, 5)], run='run-2')
        self.revision([rule(P1, -5, 5)], scope='scope-b')
        self.assertEqual(self.project(), self.control)
        with self.subTest('no publication table'):
            self.db.execute('DROP TABLE live_rule_publications')
            self.assertEqual(self.project(), self.control)

    def test_newest_revision_of_this_run_is_projected_and_stale_fields_dropped(self):
        self.revision([rule(P1, -5, 5)], number=1)
        pin, _ = self.revision([rule(P2, -5, 9)], number=2)
        got = self.project(dict(self.control, live_rule_execution='OTHER'))
        self.assertEqual(got['live_rule_revision_sha256'], pin)
        self.assertNotIn('live_rule_entry_until', got)
        self.assertNotIn('live_rule_exit_only_packages', got)
        self.assertEqual(self.read.call_args.args[0], Path('/live/control/rule-revisions') / (pin + '.json'))

    def changed(self, name, change, error='live_rule_published_revision_changed'):
        with self.subTest(name):
            self.setUp()
            pin, body = self.revision([rule(P1, -5, 5)])
            change(pin, body)
            with self.assertRaisesRegex(ContractError, error):
                self.project()

    def test_published_revision_must_match_its_staged_text_and_file(self):
        def stage(text, pin=None):
            def change(old_pin, body):
                self.db.execute('UPDATE live_rule_revisions SET body=?', (text(body),))
                if pin is not None:
                    self.db.execute('UPDATE live_rule_revisions SET revision_sha256=?', (pin(body),))
                    self.db.execute('UPDATE live_rule_publications SET revision_sha256=?', (pin(body),))
            return change
        self.changed('staged pin differs', lambda pin, body: self.db.execute(
            "UPDATE live_rule_revisions SET revision_sha256=?", ('f' * 64,)))
        self.changed('pin not hex', lambda pin, body: (
            self.db.execute("UPDATE live_rule_revisions SET revision_sha256=?", ('Z' * 64,)),
            self.db.execute("UPDATE live_rule_publications SET revision_sha256=?", ('Z' * 64,))))
        self.changed('pin not text', lambda pin, body: (
            self.db.execute("UPDATE live_rule_revisions SET revision_sha256=?", (pin.encode(),)),
            self.db.execute("UPDATE live_rule_publications SET revision_sha256=?", (pin.encode(),))))
        self.changed('text not text', lambda pin, body: self.db.execute(
            "UPDATE live_rule_revisions SET body=CAST(body AS BLOB)"))
        self.changed('not an object', stage(lambda body: '[1]', lambda body: digest([1])))
        self.changed('other revision number', stage(lambda body: encoded(dict(body, revision=2)),
                                                    lambda body: digest(dict(body, revision=2))))
        self.changed('other writer run', stage(lambda body: encoded(dict(body, writer_run_id='run-2')),
                                               lambda body: digest(dict(body, writer_run_id='run-2'))))
        self.changed('other writer package', stage(lambda body: encoded(dict(body, writer_package_sha256='b' * 64)),
                                                   lambda body: digest(dict(body, writer_package_sha256='b' * 64))))
        self.changed('not canonical text', stage(lambda body: json.dumps(body, indent=1),
                                                 lambda body: sha256(json.dumps(body, indent=1).encode())))
        self.changed('pin is not the text digest', stage(lambda body: encoded(dict(body, note='x'))))
        self.changed('file differs', lambda pin, body: self.files.update({pin + '.json': b'{}'}),
                     'live_rule_published_file_changed')

    def test_oversized_revision_text_is_refused_before_parsing(self):
        pin, body = self.revision([rule(P1, -5, 5)])
        size = len(encoded(body).encode())
        with patch.object(L, 'LIVE_SOURCE_BYTES', size):
            self.assertEqual(self.project()['live_rule_revision_sha256'], pin)
        with patch.object(L, 'LIVE_SOURCE_BYTES', size - 1), \
                self.assertRaisesRegex(ContractError, 'live_rule_published_revision_changed'):
            self.project()

    def test_entry_deadline_is_the_earliest_rule_still_in_its_window(self):
        rules = [rule(P1, -5, 30), rule(P2, 0, 20), rule(P3, -9, 10, exit_only_carry=True),
                 rule('4' * 64, 1, 5), rule('5' * 64, -10, 0)]
        self.revision(rules)
        self.assertEqual(self.project()['live_rule_entry_until'], at(20))
        with self.subTest('carry rules alone give no deadline'):
            self.setUp()
            self.revision([rule(P3, -9, 10, exit_only_carry=True), rule(P1, 1, 5), rule(P2, -9, 0)])
            self.assertNotIn('live_rule_entry_until', self.project())

    def test_expired_packages_may_exit_when_accepted_or_still_continuing(self):
        pin, _ = self.revision([rule(P1, -60, -1), rule(P2, -60, 0), rule(P3, -60, 1), rule('4' * 64, -60, -2)])
        self.targets(pin, {P1: '0.5', P2: '0.25', P3: '0.25', '4' * 64: 0}, continuing=['4' * 64], until=at(1))
        self.assertEqual(self.project()['live_rule_exit_only_packages'], sorted([P1, P2, '4' * 64]))

    def test_continuing_packages_need_this_revision_and_an_open_window(self):
        for name, over in (('other revision', dict(revision_pin='f' * 64)),
                           ('window closed now', dict(until=at(0))),
                           ('window missing', dict(until=None))):
            with self.subTest(name):
                self.setUp()
                pin, _ = self.revision([rule(P1, -60, -1)])
                self.targets(over.get('revision_pin', pin), {}, continuing=[P1], until=over['until']
                             if 'until' in over else at(1))
                self.assertNotIn('live_rule_exit_only_packages', self.project())

    def test_no_accepted_expired_package_leaves_no_exit_list(self):
        pin, _ = self.revision([rule(P1, -60, 5), rule(P2, -60, -1)])
        self.targets(pin, {P1: '1', P2: 0})
        self.assertNotIn('live_rule_exit_only_packages', self.project())

    def test_newest_stored_targets_must_still_bind(self):
        pin, _ = self.revision([rule(P1, -60, -1)])
        self.targets(pin, {P1: '1'}, revision=1, boundary='a')
        self.targets(pin, {}, revision=1, boundary='b')
        self.assertNotIn('live_rule_exit_only_packages', self.project())
        for name, sql in (('row pin differs', "UPDATE live_rule_net_targets SET targets_sha256='%s' WHERE boundary='b'"
                           % ('e' * 64)),
                          ('row text not canonical', "UPDATE live_rule_net_targets SET body=body||' ' WHERE boundary='b'")):
            with self.subTest(name):
                self.setUp()
                pin, _ = self.revision([rule(P1, -60, -1)])
                self.targets(pin, {}, boundary='b')
                self.db.execute(sql)
                with self.assertRaisesRegex(ContractError, 'live_net_previous_target_changed'):
                    self.project()
        with self.subTest('stored digest is not the payload digest'):
            self.setUp()
            pin, _ = self.revision([rule(P1, -60, -1)])
            body = {'revision_sha256': pin, 'contributions': {}, 'decision_sha256': 'd' * 64,
                    'targets_sha256': 'e' * 64}
            self.targets(pin, {})
            self.db.execute('UPDATE live_rule_net_targets SET targets_sha256=?, body=?',
                            (body['targets_sha256'], encoded(body)))
            with self.assertRaisesRegex(ContractError, 'live_net_previous_target_changed'):
                self.project()


if __name__ == '__main__':
    unittest.main()
