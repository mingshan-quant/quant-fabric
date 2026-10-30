"""Synthetic real SQLite capacity boundaries; no Hub, network or research engine."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor import intake_v1 as I
from executor import research_result_v1 as L
from producer.contract_v1 import canonical, sha256, sign, identity_hash, ContractError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class ExpandedCapacity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.store = I.Intake(self.root / 'intake')
        self.key = Ed25519PrivateKey.generate()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        at = self.now.isoformat().replace('+00:00', 'Z')
        # A real registration proof-of-possession, not an admitted strategy ZIP
        # or economic qualification. All four declared bytes are synthetic.
        files = {'strategy.py': b'class SyntheticCapacity: pass\n',
                 'params.json': b'{}', 'config_fragment.json': b'{}',
                 'evidence.json': b'{}'}
        sample = sign(dict(schema_version=1, producer_id='local-01-qfthin',
            package_version='synthetic-capacity', test=True,
            strategy_class='SyntheticCapacity', generated_at=at,
            expires_at=(self.now + timedelta(days=1)).isoformat().replace('+00:00', 'Z'),
            files={name: {'bytes': len(raw), 'sha256': sha256(raw)}
                   for name, raw in files.items()}), self.key)
        public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.store.register('local-01-qfthin', public, sample,
            trusted_receipt_sha256='a' * 64, receiver='Main')

    def result(self, nonce='result-1', decision='TEST'):
        at = self.now.isoformat().replace('+00:00', 'Z')
        body = dict(candidate_sha256='1' * 64, input_sha256='2' * 64,
            evaluation_sha256='3' * 64, original_decision=decision,
            result_file_sha256='4' * 64, completed_at=at,
            original_ref=r'D:\qf_thin\results\synthetic.json')
        return sign(dict(schema_version=1, kind='RESEARCH_RESULT',
            producer_id='local-01-qfthin', result=body,
            result_sha256=sha256(canonical(body)), sent_at=at, nonce=nonce), self.key)

    def seed(self, documents, transports):
        """Original valid signatures/identities, bulk SQL seed (not throughput)."""
        original = self.result()
        first = self.store.research_result(canonical(original))
        docs, rows = [], []
        at = self.now.isoformat()
        for n in range(1, documents):
            v = self.result('seed-result-' + str(n))
            v['result']['candidate_sha256'] = format(n + 1000, '064x')
            v['result_sha256'] = sha256(canonical(v['result']))
            v = sign(v, self.key)
            receipt = 'research-result-' + sha256(canonical([v['producer_id'], v['result_sha256']]))
            docs.append((v['producer_id'], v['result_sha256'], receipt, canonical(v['result']), at))
            rows.append((v['producer_id'], v['nonce'], identity_hash(v), receipt, canonical(v), at))
        for n in range(documents, transports):
            v = self.result('seed-transport-' + str(n))
            rows.append((v['producer_id'], v['nonce'], identity_hash(v), first['receipt_id'], canonical(v), at))
        with self.store.connect() as c:
            c.executemany('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)', docs)
            c.executemany('INSERT INTO research_result_transports_v1 VALUES(?,?,?,?,?,?)', rows)
        return canonical(original), first

    def counts(self):
        with self.store.connect() as c:
            return L.retained_usage(c)

    def different(self, nonce='new-result'):
        v = self.result(nonce)
        v['result']['candidate_sha256'] = '9' * 64
        v['result_sha256'] = sha256(canonical(v['result']))
        return canonical(sign(v, self.key))

    def test_fixed_result_limits_do_not_expand_packages_or_requests(self):
        self.assertEqual((L.MAX_RESULTS, L.MAX_TRANSPORTS, L.MAX_RETAINED_BYTES),
                         (16384, 32768, 64000000))
        self.assertEqual((I.MAX_STORED_PACKAGES, I.MAX_UPLOAD, L.MAX_RESULT_BYTES),
                         (32, 2000000, 12000))
        self.assertEqual(I.MAX_STORED_ARCHIVE_BYTES, 128000000)

    def test_real_sqlite_crosses_both_old_row_caps_without_new_trial_identity(self):
        original, first = self.seed(4096, 8192)
        reply = self.store.research_result(self.different())
        usage = self.counts()
        self.assertEqual((usage['result_documents'], usage['result_transports']), (4097, 8193))
        self.assertFalse(reply['duplicate'])
        before = self.counts()
        self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
        self.assertEqual(self.counts(), before)

    def test_actual_document_cap_rejects_new_identity_but_old_receipt_survives(self):
        original, first = self.seed(L.MAX_RESULTS, L.MAX_RESULTS)
        before = self.counts()
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.store.research_result(self.different())
        self.assertEqual(before, self.counts())
        self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])

    def test_actual_transport_cap_and_more_than_old_8mb_preserve_one_body(self):
        original, first = self.seed(1, L.MAX_TRANSPORTS)
        usage = self.counts()
        self.assertEqual(usage['result_documents'], 1)
        self.assertGreater(usage['total_research_result_bytes'], 8000000)
        self.assertLess(usage['total_research_result_bytes'], L.MAX_RETAINED_BYTES)
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.store.research_result(canonical(self.result('over-transport-cap')))
        self.assertEqual(usage, self.counts())
        self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])

    def test_postinsert_page_growth_rolls_back_original_bytes_and_receipts(self):
        original, first = self.seed(1, 1)
        with self.store.connect() as c:
            cap = L.storage_usage(c)['database_page_bytes']
        before = self.store.db.read_bytes()
        value = canonical(self.result('large-valid-transport'))
        value += b' ' * (11999 - len(value))
        with patch.object(L, 'MAX_DATABASE_BYTES', cap):
            with self.assertRaisesRegex(ContractError, 'physical_capacity_reached'):
                self.store.research_result(value)
            self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
        self.assertEqual(self.store.db.read_bytes(), before)
        self.assertEqual(self.counts()['result_transports'], 1)

    def test_real_wal_growth_backpressures_new_consumption_not_old_receipt(self):
        original, first = self.seed(1, 1)
        reader = sqlite3.connect(self.store.db)
        try:
            reader.execute('PRAGMA journal_mode=WAL')
            reader.execute('BEGIN')
            reader.execute('SELECT COUNT(*) FROM research_results_v1').fetchone()
            # Historical WAL bytes are a real SQLite fixture, not a request
            # admitted by the new DELETE-only capacity policy.
            value = self.result('historical-wal-append')
            with self.store.connect() as c:
                c.execute('INSERT INTO research_result_transports_v1 VALUES(?,?,?,?,?,?)',
                    (value['producer_id'], value['nonce'], identity_hash(value),
                     first['receipt_id'], canonical(value), self.now.isoformat()))
            with self.store.connect() as c:
                observed = L.storage_usage(c)
            self.assertGreater(observed['sidecars']['-wal'], 0)
            with self.assertRaisesRegex(ContractError, 'storage_mode_requires_review'):
                self.store.research_result(canonical(self.result('wal-held')))
            self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
            self.assertEqual(self.counts()['result_transports'], 2)
        finally:
            reader.close()

    def test_unreviewed_schema_modes_and_transaction_headroom_stop_only_new_growth(self):
        original, first = self.seed(1, 1)
        before = self.store.db.read_bytes()
        class Low:
            f_bavail = L.TRANSACTION_RESERVE_BYTES + L.MIN_FREE_BYTES - 1
            f_frsize = 1
        with patch.object(L.os, 'statvfs', return_value=Low()):
            with self.assertRaisesRegex(ContractError, 'physical_capacity_reached'):
                self.store.research_result(canonical(self.result('no-headroom')))
            self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
        self.assertEqual(self.store.db.read_bytes(), before)
        with self.store.connect() as c:
            c.execute('CREATE TRIGGER synthetic_unreviewed AFTER INSERT ON research_results_v1 BEGIN SELECT 1; END')
        with self.assertRaisesRegex(ContractError, 'storage_mode_requires_review'):
            self.store.research_result(canonical(self.result('unreviewed-trigger')))
        self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
        with self.store.connect() as c:
            c.execute('DROP TRIGGER synthetic_unreviewed')
            c.execute('PRAGMA locking_mode=EXCLUSIVE')
            with self.assertRaisesRegex(ContractError, 'storage_mode_requires_review'):
                L.guard_storage_growth(c)
        with self.store.connect() as c:
            c.execute('PRAGMA auto_vacuum=FULL')
            c.execute('VACUUM')  # Owned fixture only; production never sets a mode.
        with self.assertRaisesRegex(ContractError, 'storage_mode_requires_review'):
            self.store.research_result(canonical(self.result('unreviewed-auto-vacuum')))
        self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])

    def test_unknown_sidecar_or_io_fails_closed_without_renaming_or_deleting(self):
        original, first = self.seed(1, 1)
        target = Path(str(self.store.db) + '-shm')
        target.symlink_to(self.store.db)
        try:
            with self.assertRaisesRegex(ContractError, 'sidecar_identity_unknown'):
                self.store.research_result(canonical(self.result('bad-sidecar')))
            self.assertTrue(target.is_symlink())
            self.assertEqual(self.store.research_result(original)['receipt_id'], first['receipt_id'])
        finally:
            target.unlink()
        with self.store.connect() as c:
            with patch.object(Path, 'lstat', side_effect=PermissionError('synthetic unreadable')):
                with self.assertRaisesRegex(ContractError, 'physical_storage_unknown'):
                    L.storage_usage(c)

    def test_alert_interface_has_stable_event_and_no_delivery_or_admission_claim(self):
        self.seed(1, 1)
        with patch.object(L, 'MAX_RESULTS', 1):
            a = self.store.result_capacity()
            b = self.store.result_capacity()
        self.assertEqual(a, b)
        self.assertIn({'event_id': L.CAPACITY_VERSION + ':results', 'dimension': 'results',
                       'used': 1, 'limit': 1, 'severity': 'RED'}, a['alerts'])
        for name in ('notification_delivery', 'seven_day_capacity', 'restore_verified'):
            self.assertEqual(a[name], 'UNKNOWN')
        self.assertEqual(a['producer_admission'], 'NOT_GRANTED')


if __name__ == '__main__':
    unittest.main(verbosity=2)
