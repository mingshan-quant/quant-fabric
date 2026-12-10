from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from executor.account_gate_v1 import encoded, utc
from runtime.hub import live_rule_horizon


class PublishedHorizonTest(unittest.TestCase):
    start = '2026-12-03T00:00:00Z'
    deadline = '2026-12-12T00:00:00Z'
    now = '2026-12-10T11:00:00Z'
    writer_package = 'a' * 64
    account = dict(environment='LIVE', exchange='binance', account_id='test', source_commit='b' * 40)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve()
        self.control = self.directory / self.writer_package / 'control'
        (self.control / 'rule-revisions').mkdir(parents=True)
        self.db = self.directory / 'consumer.sqlite3'
        self.scope = encoded(['LIVE', 'binance', 'test'])
        self.writer = dict(run_id='writer', package_sha256=self.writer_package,
                           mode='LIVE', account_gate_scope=self.account)
        with sqlite3.connect(self.db) as conn:
            conn.executescript('''CREATE TABLE runs(digest,run_id,status,record);
                CREATE TABLE live_rule_publications(scope,run_id,revision,revision_sha256);
                CREATE TABLE live_rule_revisions(scope,revision,revision_sha256,body);''')
            conn.execute('INSERT INTO runs VALUES (?,?,?,?)',
                         (self.writer_package, 'writer', 'RUNNING', encoded(self.writer)))
        self.db.chmod(0o600)
        activation = dict(schema_version=1, run_id='writer', package_sha256=self.writer_package,
                          source_commit=self.account['source_commit'])
        (self.control / 'live_rule_net_activation.json').write_text(encoded(activation))
        self.rules = [dict(package_sha256='1' * 64, source_at=self.start, expires_at=self.deadline),
                      dict(package_sha256='2' * 64, source_at=self.start, expires_at=self.deadline),
                      dict(package_sha256='3' * 64, source_at=self.start, expires_at=self.deadline),
                      dict(package_sha256='4' * 64, source_at=self.start, expires_at=self.deadline,
                           exit_only_carry=True)]
        self.publish(self.rules)
        self.write_gate()

    def publish(self, rules, number=4):
        revision = dict(schema_version=1, revision=number, staged_at=self.start, writer_run_id='writer',
                        writer_package_sha256=self.writer_package, rules=rules)
        body = encoded(revision)
        self.pin = hashlib.sha256(body.encode()).hexdigest()
        self.revision_path = self.control / 'rule-revisions' / (self.pin + '.json')
        self.revision_path.write_text(body)
        with sqlite3.connect(self.db) as conn:
            conn.execute('DELETE FROM live_rule_revisions WHERE revision=?', (number,))
            conn.execute('DELETE FROM live_rule_publications WHERE revision=?', (number,))
            conn.execute('INSERT INTO live_rule_revisions VALUES (?,?,?,?)', (self.scope, number, self.pin, body))
            conn.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?)',
                         (self.scope, 'writer', number, self.pin))

    def write_gate(self, **overrides):
        gate = dict(run_id='writer', package_sha256=self.writer_package, observed_at=self.now,
                    valid_until='2026-12-10T11:00:15Z', reconciliation='PASS', new_entries_allowed=False,
                    drawdown_halt=True, live_rule_execution='SIGNED_NET_TARGET_V1',
                    live_rule_revision_sha256=self.pin, live_rule_entry_until=self.deadline)
        gate.update(overrides)
        (self.control / 'entry_gate.json').write_text(encoded(gate))

    def read(self, now=None):
        return live_rule_horizon.read_horizon(self.directory, clock=lambda: utc(now or self.now))

    def test_three_signed_members_due_and_drawdown_still_blocks(self):
        before = self.db.read_bytes()
        result = self.read()
        self.assertEqual(result['status'], 'RENEWAL_DUE')
        self.assertEqual(result['active_rule_count'], 3)
        self.assertEqual(result['next_renewal_due_at'], '2026-12-09T00:00:00Z')
        self.assertEqual(result['first_entry_expiry_at'], self.deadline)
        self.assertFalse(result['new_entries_allowed'])
        self.assertTrue(result['drawdown_halt'])
        self.assertEqual(self.db.read_bytes(), before)

    def test_last_expiry_retains_future_and_excludes_exit_only(self):
        future = dict(package_sha256='5' * 64, source_at='2026-12-13T00:00:00Z', expires_at='2026-12-20T00:00:00Z')
        self.publish(self.rules + [future])
        self.write_gate(observed_at=self.deadline, valid_until='2026-12-12T00:00:15Z', live_rule_entry_until=None)
        result = self.read(self.deadline)
        self.assertEqual((result['status'], result['active_rule_count'], result['future_rule_count']),
                         ('NO_ACTIVE_RULES', 0, 1))

    def test_renewal_becomes_due_at_two_thirds_of_member_lifetime(self):
        self.write_gate(observed_at='2026-12-08T23:59:59Z', valid_until='2026-12-09T00:00:14Z')
        self.assertEqual(self.read('2026-12-08T23:59:59Z')['status'], 'BEFORE_RENEWAL')
        self.assertEqual(self.read('2026-12-09T00:00:00Z')['status'], 'RENEWAL_DUE')

    def run_cli(self, *, watchdog=True, at=None):
        args = ['live_rule_horizon', str(self.directory)]
        if watchdog:
            args.append('--watchdog')
        stdout, stderr = StringIO(), StringIO()
        with (patch('sys.argv', args), redirect_stdout(stdout), redirect_stderr(stderr),
              patch.object(live_rule_horizon, 'read_horizon', return_value=self.read(at))):
            code = live_rule_horizon.main()
        return code, stdout.getvalue(), stderr.getvalue()

    def test_watchdog_leaves_the_machine_output_and_publishes_a_stable_due_reason(self):
        code, raw, err = self.run_cli(watchdog=False)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(raw)['status'], 'RENEWAL_DUE')
        due = self.run_cli()
        self.assertEqual(due[:2], (1, ''))
        self.assertIn('2026-12-12 09:00:00 JST', due[2])
        self.assertEqual(due, self.run_cli(at='2026-12-10T11:00:10Z'))

    def test_watchdog_suppresses_healthy_input_and_distinguishes_expiry_from_unknown(self):
        self.write_gate(observed_at='2026-12-08T23:59:59Z', valid_until='2026-12-09T00:00:14Z')
        self.assertEqual(self.run_cli(at='2026-12-08T23:59:59Z'), (0, '', ''))
        self.write_gate(observed_at=self.deadline, valid_until='2026-12-12T00:00:15Z', live_rule_entry_until=None)
        expired = self.run_cli(at=self.deadline)
        self.assertEqual(expired[:2], (1, ''))
        self.assertIn('已无允许新开', expired[2])
        self.revision_path.write_text('tampered')
        missing = self.run_cli(at=self.deadline)
        self.assertEqual(missing[:2], (2, ''))
        self.assertIn('无法核对', missing[2])

    def test_bad_publication_fails_without_disclosing_original_record(self):
        self.revision_path.write_text('tampered')
        result = self.read()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertNotIn('run_id', result)

    def test_duplicate_member_is_unknown(self):
        self.publish(self.rules + [self.rules[0]])
        self.write_gate()
        self.assertEqual(self.read()['reason'], 'RULE_MEMBER_BINDING')

    def test_stale_gate_is_unknown(self):
        self.assertEqual(self.read('2026-12-10T11:00:16Z')['status'], 'UNKNOWN')

    def test_gate_cannot_substitute_a_later_deadline(self):
        self.write_gate(live_rule_entry_until='2026-12-20T00:00:00Z')
        self.assertEqual(self.read()['reason'], 'PUBLISHED_DEADLINE_MISMATCH')

    def test_gate_pointing_at_previous_publication_is_unknown(self):
        old_pin = self.pin
        self.publish(self.rules, number=5)
        self.write_gate(live_rule_revision_sha256=old_pin)
        self.assertEqual(self.read()['reason'], 'PUBLICATION_NOT_BOUND')

    def test_multiple_live_writers_are_unknown(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute('INSERT INTO runs VALUES (?,?,?,?)',
                         ('c' * 64, 'other-writer', 'RUNNING', encoded(dict(self.writer, run_id='other-writer'))))
        self.assertEqual(self.read()['reason'], 'SINGLE_LIVE_WRITER_REQUIRED')


if __name__ == '__main__':
    unittest.main()
