"""Isolated operator deployment/rollback tests; no Hub or network calls."""
import importlib.util
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
ROUTE = BASE/'worker-v106/runtime-investigation/route'
sys.path.insert(0, str(ROUTE))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


f = load('maintenance_operator_fixture', ROUTE/'test_maintenance_close.py')


class Operator(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.module = load('isolated_operator', BASE/'research/close_failed_update106.py')
        m = self.module
        m.ROOT = self.root
        m.D = self.root/'04_reports/MISSION'
        m.CANDIDATE = m.D/'research/maintenance-close-candidate'
        m.KERNEL = self.root/'10_scripts/v8_canonical_kernel.py'
        m.KERNEL.parent.mkdir(parents=True)
        m.CANDIDATE.mkdir(parents=True)
        shutil.copyfile(ROUTE/'base/v8_canonical_kernel.py', m.KERNEL)
        for name in ('maintenance_stage_failure_close.py', 'v8_canonical_kernel.py'):
            shutil.copyfile(ROUTE/name, m.CANDIDATE/name)
        history, raw, auth, runtime = f.fixture()
        self.values = history, history[0], history[1], raw, runtime
        self.host = patch.object(m, 'host_proof', return_value={'SYNTHETIC_ONLY':True})
        self.host.start()
        self.addCleanup(self.host.stop)
        if not hasattr(m.os, 'listxattr'):
            platform_attrs = patch.object(m.os, 'listxattr', return_value=[], create=True)
            platform_attrs.start()
            self.addCleanup(platform_attrs.stop)
        class Clock(m.datetime):
            @classmethod
            def now(cls, tz=None):
                return f.NOW
        m.datetime = Clock

    def operation(self):
        return next(p for p in (self.module.D/'research').iterdir()
                    if p.name.startswith('maintenance-close106-'))

    def test_conditional_commit_durable_receipt_and_preimage(self):
        m = self.module
        with patch.object(m, 'inputs', return_value=self.values):
            m.apply()
        op = self.operation()
        receipt = m.json.loads((op/'RECEIPT.json').read_text())
        self.assertEqual(receipt['status'], 'MAINTENANCE_LIFECYCLE_COMMITTED_WAITING_REAL_RELEASE')
        self.assertEqual(m.sha(m.KERNEL.read_bytes()), m.NEW)
        self.assertEqual(m.sha((op/'kernel.preimage.py').read_bytes()), m.BASE)
        rows = [m.json.loads(line) for line in (self.root/'14_ledgers/tasks.jsonl').read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'superseded')
        self.assertFalse((self.root/'14_ledgers/results.jsonl').exists())
        self.assertEqual(receipt['restore_probe']['status'], 'PASS')

    def test_transaction_failure_restores_code_and_actual_old_behavior(self):
        m = self.module
        with patch.object(m, 'inputs', side_effect=[self.values, ValueError('SYNTHETIC_RACE')]):
            with self.assertRaisesRegex(ValueError, 'SYNTHETIC_RACE'):
                m.apply()
        receipt = m.json.loads((self.operation()/'FAILURE.json').read_text())
        self.assertTrue(receipt['code_restored'])
        self.assertEqual(receipt['restored_behavior']['status'], 'PASS')
        self.assertIsNone(receipt['canonical_command_after_failure'])
        self.assertEqual(m.sha(m.KERNEL.read_bytes()), m.BASE)

    def test_postcommit_receipt_failure_does_not_hide_commit(self):
        m = self.module
        original = m.durable
        def fail_receipt(path, value):
            if path.name == 'RECEIPT.json':
                raise OSError('SYNTHETIC_RECEIPT_FAILURE')
            return original(path, value)
        with patch.object(m, 'inputs', return_value=self.values), patch.object(m, 'durable', fail_receipt):
            with self.assertRaisesRegex(OSError, 'SYNTHETIC_RECEIPT_FAILURE'):
                m.apply()
        receipt = m.json.loads((self.operation()/'FAILURE.json').read_text())
        self.assertTrue(receipt['canonical_command_after_failure'])
        self.assertTrue(receipt['rollback_does_not_undo_canonical_history'])
        self.assertEqual(m.sha(m.KERNEL.read_bytes()), m.BASE)
        self.assertIn('superseded', (self.root/'14_ledgers/tasks.jsonl').read_text())

    def test_foreign_source_cas_refuses_before_authorizing_or_writing(self):
        m = self.module
        m.KERNEL.write_bytes(b'# SYNTHETIC UNEXPECTED SOURCE\n')
        with self.assertRaisesRegex(ValueError, 'kernel_source_cas'):
            m.apply()
        self.assertEqual(list((m.D/'research').iterdir()), [m.CANDIDATE])

    def test_status_lookup_failure_cannot_skip_source_restore(self):
        m = self.module
        with patch.object(m, 'inputs', side_effect=[self.values, ValueError('SYNTHETIC_ORIGINAL_FAILURE')]), \
                patch.object(m, 'connection', side_effect=OSError('SYNTHETIC_STATUS_UNAVAILABLE')):
            with self.assertRaisesRegex(ValueError, 'SYNTHETIC_ORIGINAL_FAILURE'):
                m.apply()
        receipt = m.json.loads((self.operation()/'FAILURE.json').read_text())
        self.assertEqual(receipt['canonical_command_after_failure'], 'UNKNOWN')
        self.assertEqual(receipt['canonical_status_error_class'], 'OSError')
        self.assertEqual(receipt['error_class'], 'ValueError')
        self.assertTrue(receipt['code_restored'])
        self.assertEqual(receipt['restored_behavior']['status'], 'PASS')
        self.assertEqual(m.sha(m.KERNEL.read_bytes()), m.BASE)


if __name__ == '__main__':
    unittest.main(verbosity=2)
