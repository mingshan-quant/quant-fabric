"""Temporary consumer + fake reader only; no keys, SSH or exchange network."""
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = next(path for path in Path(__file__).resolve().parents if (path / 'AGENTS.md').is_file())
sys.path.insert(0, str(ROOT))
from tools import claude_field_exchange_counts as C


class Counts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.runtime = self.root/'09_configs/research_executor_v1/native_live_runtime.json'
        self.runtime.parent.mkdir(parents=True)
        self.release = self.root/'06_services/research-executor-v1/releases/fixture'
        self.release.mkdir(parents=True)
        self.cfg = dict(selected_package_sha256='a'*64, limits=dict(release_root=str(self.release)))
        self.runtime.write_text(json.dumps(self.cfg))
        self.db = self.root/'14_ledgers/research_live_consumer_v1/consumer.sqlite3'
        self.db.parent.mkdir(parents=True)
        self.scope = dict(environment='LIVE', exchange='binance', package_sha256='a'*64,
            run_id='fixture-run', credentials_file='/synthetic/protected',
            credentials_identity={'ino':123}, live_enabled=False, account_id='DO_NOT_PRINT_ACCOUNT')
        self.record = dict(mode='LIVE', package_sha256='a'*64, run_id='fixture-run',
                           account_gate_scope=self.scope)
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE runs(digest TEXT,record TEXT)')
        self.save()
        self.snapshot = dict(positions=[{}, {}], open_orders=[{}, {}, {}], modes_ok=False,
            account={'account_id':'DO_NOT_PRINT_ACCOUNT'}, sources=['DO_NOT_PRINT_RAW_RESPONSE'])
        self.factory = Mock(return_value=Mock(snapshot=Mock(return_value=self.snapshot)))

    def save(self):
        with sqlite3.connect(self.db) as c:
            c.execute('DELETE FROM runs')
            c.execute('INSERT INTO runs VALUES(?,?)', ('a'*64, json.dumps(self.record)))

    def run_main(self):
        out, err = io.StringIO(), io.StringIO()
        rc = C.main([], get_counts=lambda: C.read_counts(self.root, reader_factory=self.factory),
                    stdout=out, stderr=err)
        return rc, out.getvalue(), err.getvalue()

    def test_counts_modes_false_and_no_raw_response_or_account(self):
        before = self.db.read_bytes()
        rc, out, err = self.run_main()
        self.assertEqual((rc, json.loads(out), err), (0,
            dict(positions_count=2, open_orders_count=3, modes_ok=False), ''))
        self.assertNotIn('DO_NOT_PRINT', out+err)
        self.factory.assert_called_once_with('/synthetic/protected', credential_identity={'ino':123})
        self.assertEqual(self.db.read_bytes(), before)

    def test_flat_account_and_modes_true(self):
        self.snapshot.update(positions=[], open_orders=[], modes_ok=True)
        self.assertEqual(json.loads(self.run_main()[1]),
            dict(positions_count=0, open_orders_count=0, modes_ok=True))

    def test_reader_failure_is_unknown_without_error_or_trace(self):
        self.factory.return_value.snapshot.side_effect = ValueError('DO_NOT_PRINT_ACCOUNT RAW_RESPONSE')
        rc, out, err = self.run_main()
        self.assertEqual((rc, json.loads(out), err),
            (2, dict.fromkeys(C.FIELDS, 'UNKNOWN'), 'CURRENT_EXCHANGE_READ_UNKNOWN\n'))

    def test_runtime_selection_or_release_rotation_during_get_is_unknown(self):
        other = json.loads(json.dumps(self.record))
        other['package_sha256'] = other['account_gate_scope']['package_sha256'] = 'b'*64
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO runs VALUES(?,?)', ('b'*64, json.dumps(other)))
        other_release = self.release.with_name('other-fixture')
        other_release.mkdir()
        for field, value in (('selected_package_sha256', 'b'*64),
                             ('release_root', str(other_release))):
            with self.subTest(field=field):
                target = self.cfg if field == 'selected_package_sha256' else self.cfg['limits']
                original = target[field]
                def rotate():
                    target[field] = value
                    self.runtime.write_text(json.dumps(self.cfg))
                    return self.snapshot
                self.factory.return_value.snapshot.side_effect = rotate
                self.factory.return_value.snapshot.reset_mock()
                rc, out, err = self.run_main()
                self.assertEqual((rc, json.loads(out), err),
                    (2, dict.fromkeys(C.FIELDS, 'UNKNOWN'), 'CURRENT_EXCHANGE_READ_UNKNOWN\n'))
                self.factory.return_value.snapshot.assert_called_once_with()
                target[field] = original
                self.runtime.write_text(json.dumps(self.cfg))

    def test_record_binding_rotation_during_get_is_unknown(self):
        original = json.dumps(self.record)
        for field in ('mode', 'run_id', 'package_sha256', 'account_id', 'credentials_identity'):
            with self.subTest(field=field):
                self.record = json.loads(original)
                self.save()
                def rotate():
                    scope = self.record['account_gate_scope']
                    if field == 'run_id':
                        self.record[field] = scope[field] = 'new-run'
                    elif field in ('mode', 'package_sha256'):
                        self.record[field] = 'TEST' if field == 'mode' else 'b'*64
                    else:
                        scope[field] = {'ino':456} if field == 'credentials_identity' else 'NEW_PRIVATE_ACCOUNT'
                    self.save()
                    return self.snapshot
                self.factory.return_value.snapshot.side_effect = rotate
                self.factory.return_value.snapshot.reset_mock()
                rc, out, err = self.run_main()
                self.assertEqual((rc, json.loads(out), err),
                    (2, dict.fromkeys(C.FIELDS, 'UNKNOWN'), 'CURRENT_EXCHANGE_READ_UNKNOWN\n'))
                self.factory.return_value.snapshot.assert_called_once_with()

    def test_wrong_live_digest_and_scope_reject_before_reader(self):
        for target, key, value in ((self.record,'mode','TEST'),
                (self.record,'package_sha256','b'*64), (self.scope,'environment','TEST'),
                (self.scope,'exchange','other'), (self.scope,'package_sha256','b'*64),
                (self.scope,'run_id','other')):
            old = target[key]
            target[key] = value
            self.save()
            self.assertEqual(self.run_main()[0], 2)
            self.factory.assert_not_called()
            target[key] = old

    def test_missing_selection_never_creates_db_or_calls_reader(self):
        self.db.unlink()
        self.assertEqual(self.run_main()[0], 2)
        self.assertFalse(self.db.exists())
        self.factory.assert_not_called()

    def test_missing_record_and_outside_release_reject_before_reader(self):
        with sqlite3.connect(self.db) as c:
            c.execute('DELETE FROM runs')
        self.assertEqual(self.run_main()[0], 2)
        self.save()
        self.cfg['limits']['release_root'] = str(self.root)
        self.runtime.write_text(json.dumps(self.cfg))
        self.assertEqual(self.run_main()[0], 2)
        self.factory.assert_not_called()

    def test_malformed_snapshot_does_not_turn_unknown_into_zero(self):
        self.snapshot['positions'] = None
        self.assertEqual(json.loads(self.run_main()[1]), dict.fromkeys(C.FIELDS, 'UNKNOWN'))

    def test_cli_extra_argument_rejected_without_any_runtime(self):
        result = subprocess.run([sys.executable, '-I', '-B', C.__file__, '--anything'],
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout), dict.fromkeys(C.FIELDS, 'UNKNOWN'))
        self.assertEqual(result.stderr, b'CURRENT_EXCHANGE_READ_UNKNOWN\n')

    def test_launcher_receives_one_exact_fixed_command(self):
        from tools.macos_claude_launch import field_command
        root = ROOT
        # New layout first, then the old-layout compatibility view (#1220).
        settings = next(root/name for name in ('deploy/mini/claude-field-permissions.json',
                                               'tools/macos_claude_field_permissions.json') if (root/name).is_file())
        allowed = json.loads(settings.read_bytes())['permissions']['allow']
        rules = [rule for rule in allowed if 'readonly-tools/claude_field_exchange_counts.py' in rule]
        self.assertEqual(len(rules), 1)
        self.assertTrue(rules[0].startswith('Bash(/usr/bin/ssh -T '))
        self.assertNotIn('*', rules[0])
        self.assertNotIn(' -c ', rules[0])
        argv = field_command('/not-run/claude', root, settings, issue=233)
        self.assertEqual(argv.count(rules[0]), 1)
        self.assertIn(rules[0], json.loads(argv[argv.index('--settings')+1])['permissions']['allow'])


if __name__ == '__main__':
    unittest.main()
