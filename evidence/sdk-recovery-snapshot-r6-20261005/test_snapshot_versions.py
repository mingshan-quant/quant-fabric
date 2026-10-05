"""Offline tests of functions extracted from the real versioned acceptor.
No main, Root loader, key, canonical write, Registry or Provider is executed.
"""
import ast
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest
from datetime import datetime
from unittest.mock import patch

SOURCE = Path(__file__).with_name('hub_canonical_accept.py')

def functions(snapshot_root):
    names = {'sha256_file', 'snapshot_destinations', 'copy_snapshot', 'signing_payload'}
    tree = ast.parse(SOURCE.read_text())
    body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = dict(Path=Path, hashlib=hashlib, json=json, os=os, stat=stat,
                     tempfile=tempfile, Any=object, SNAPSHOTS=snapshot_root)
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return namespace

class SnapshotVersions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.f = functions(self.root / 'snapshots')
        self.source = self.root / 'p2.json'
        self.source.write_text('{"review":"old"}\n')
    def bound(self):
        p = self.f['snapshot_destinations']({'p2': self.source}, 'a' * 64)['p2']
        return p, p.name.rsplit('.', 2)[1]
    def test_new_p2_keeps_old_signed_version_and_v3_fields(self):
        old, digest = self.bound()
        self.f['copy_snapshot'](self.source, old, digest)
        payload = {'schema_version': 'canonical_delivery_acceptance_v3',
                   'delivery_identity': 'a' * 64, 'p2_snapshot_path': str(old),
                   'p2_snapshot_sha256': digest, 'signature': ''}
        # Explicitly synthetic HMAC for compatibility only, never acceptance.
        synthetic_key = b'SYNTHETIC_OFFLINE_NOT_A_SIGNING_KEY'
        signature = hmac.new(synthetic_key, self.f['signing_payload'](payload), hashlib.sha256).hexdigest()
        self.source.write_text('{"review":"new"}\n')
        new, new_digest = self.bound()
        self.f['copy_snapshot'](self.source, new, new_digest)
        self.assertNotEqual(old, new)
        self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(), digest)
        self.assertEqual(signature, hmac.new(synthetic_key, self.f['signing_payload'](payload), hashlib.sha256).hexdigest())
        self.assertEqual(new.read_bytes(), self.source.read_bytes())
    def test_identical_concurrent_replay_is_idempotent(self):
        p, digest = self.bound()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.f['copy_snapshot'](self.source, p, digest), range(8)))
        self.assertEqual(p.read_bytes(), self.source.read_bytes())
        self.assertEqual(list(p.parent.glob('*.tmp')), [])
    def test_conflicting_destination_never_overwritten(self):
        p, digest = self.bound()
        p.parent.mkdir()
        p.write_bytes(b'old signed bytes')
        with self.assertRaisesRegex(ValueError, 'destination conflict'):
            self.f['copy_snapshot'](self.source, p, digest)
        self.assertEqual(p.read_bytes(), b'old signed bytes')
    def test_symlink_destination_refused(self):
        p, digest = self.bound()
        p.parent.mkdir()
        target = self.root / 'old.json'
        target.write_bytes(b'old signed bytes')
        p.symlink_to(target)
        with self.assertRaises(OSError):
            self.f['copy_snapshot'](self.source, p, digest)
        self.assertEqual(target.read_bytes(), b'old signed bytes')
    def test_source_drift_and_invalid_json_leave_no_destination(self):
        p, digest = self.bound()
        self.source.write_text('{"drift":true}')
        with self.assertRaisesRegex(ValueError, 'source changed'):
            self.f['copy_snapshot'](self.source, p, digest)
        self.assertFalse(p.exists())
        self.source.write_text('[]')
        p, digest = self.bound()
        with self.assertRaisesRegex(ValueError, 'JSON object required'):
            self.f['copy_snapshot'](self.source, p, digest)
        self.assertFalse(p.exists())
    def test_existing_legacy_snapshot_is_never_targeted(self):
        legacy = self.root / 'snapshots' / ('a' * 64 + '.p2.json')
        legacy.parent.mkdir()
        legacy.write_text('{"legacy":"signed"}')
        p, digest = self.bound()
        self.f['copy_snapshot'](self.source, p, digest)
        self.assertEqual(legacy.read_text(), '{"legacy":"signed"}')
        self.assertNotEqual(p, legacy)

    def registry(self):
        namespace = dict(Path=Path, hashlib=hashlib, hmac=hmac, json=json,
                         os=os, datetime=datetime, Any=object,
                         REPORTS=self.root,
                         ACCEPTANCE_SNAPSHOT_DIR=self.root / 'snapshots',
                         ACCEPTANCE_SIGNING_KEY_ENV='QF_OFFLINE_SYNTHETIC_KEY',
                         ACCEPTANCE_SIGNING_KEY_FILE=self.root / 'NEVER_READ_REAL_KEY')
        source = Path(__file__).with_name('registry_contract_excerpt.py')
        exec(compile(source.read_text(), str(source), 'exec'), namespace)
        return namespace

    def contract_payload(self, legacy=False):
        p, digest = self.bound()
        if legacy:
            p = p.with_name('a' * 64 + '.p2.json')
        self.f['copy_snapshot'](self.source, p, digest)
        payload = dict(schema_version='canonical_delivery_acceptance_v3',
                       decision='ACCEPTED', delivery_id='SYNTHETIC_OFFLINE_ONLY',
                       delivery_identity='a' * 64, manifest_path=str(self.source),
                       manifest_sha256='b' * 64, active_root_sha256='c' * 64,
                       reviewed_at='2026-10-05T00:00:00Z',
                       reviewed_by='cloud-hub-01 / Hermes',
                       signature_algorithm='HMAC-SHA256', signature='')
        for layer in ('p0', 'p1', 'p2'):
            payload[layer + '_snapshot_path'] = str(p)
            payload[layer + '_snapshot_sha256'] = digest
        payload['signature'] = hmac.new(b'SYNTHETIC_OFFLINE_KEY_' * 4,
            self.f['signing_payload'](payload), hashlib.sha256).hexdigest()
        return payload

    def test_actual_registry_contract_accepts_both_path_versions_offline(self):
        registry = self.registry()
        with patch.dict(os.environ, {'QF_OFFLINE_SYNTHETIC_KEY': 'SYNTHETIC_OFFLINE_KEY_' * 4}):
            for legacy in (True, False):
                self.assertEqual(registry['acceptance_contract_errors'](self.contract_payload(legacy)), [])

    def test_actual_registry_contract_still_rejects_snapshot_drift(self):
        registry = self.registry()
        payload = self.contract_payload()
        Path(payload['p2_snapshot_path']).write_text('{"drift":true}')
        with patch.dict(os.environ, {'QF_OFFLINE_SYNTHETIC_KEY': 'SYNTHETIC_OFFLINE_KEY_' * 4}):
            self.assertIn('p2_snapshot_sha256_mismatch', registry['acceptance_contract_errors'](payload))

if __name__ == '__main__':
    unittest.main()
