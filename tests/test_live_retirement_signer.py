"""The isolated resident's signature and the actual Hub verifier use one document."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import loop
from executor import live_retirement_v1 as hub
from producer import live_retirement_signer_v1 as mini
from producer.contract_v1 import ContractError, canonical, identity_hash


@unittest.skipUnless(os.geteuid() == 0, 'root-owned install fixture')
class RetirementSigner(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name in ('config', 'state', 'outbox'):
            (self.root / name).mkdir()
        self.request = self.root / 'config' / mini.REQUEST_NAME
        self.signer = Ed25519PrivateKey.generate()
        self.now = datetime(2026, 12, 3, 13, tzinfo=timezone.utc)
        self.scope = {
            'environment': 'LIVE', 'exchange': 'binance', 'account_id': 'fixture-account',
            'live_enabled': True, 'signal_ttl_seconds': 60, 'credentials_file': '/fixture',
            'credentials_identity': 'fixture', 'live_switch_file': '/fixture-switch', 'source_commit': 'c' * 40,
        }
        self.writer = dict(mode='LIVE', producer_id='research-01', run_id='live-' + '1' * 32,
                           package_sha256='a' * 64, account_gate_scope=self.scope,
                           expires_at='2026-12-04T13:00:00Z')
        self.doc = dict(
            schema=hub.RETIREMENT_SCHEMA, producer_id=self.writer['producer_id'],
            writer_run_id=self.writer['run_id'], writer_package_sha256=self.writer['package_sha256'],
            live_scope_sha256=hub.live_scope_sha256(self.writer), successor_package_sha256='b' * 64,
            successor_admission_sha256='d' * 64, issued_at='2026-12-03T12:59:00Z',
            execute_at='2026-12-03T13:05:00Z', expires_at='2026-12-03T13:15:00Z',
            revision=1, previous_retirement_sha256='', order_type='market',
        )
        statvfs = os.statvfs
        self.mount = self.enterContext(patch.object(mini.os, 'statvfs', side_effect=statvfs))
        self.mount.side_effect = lambda path: (
            SimpleNamespace(f_flag=os.ST_RDONLY) if path == self.request.parent else statvfs(path))
        self.clock = self.enterContext(patch.object(mini, 'datetime', wraps=datetime))
        self.clock.now.return_value = self.now

    def put(self, **difference):
        self.request.write_bytes(canonical(dict(self.doc, **difference)))

    def retained(self, result):
        return json.loads((self.root / result['source_ref']).read_bytes())

    def test_resident_signature_is_consumed_by_original_hub_verifier(self):
        self.assertEqual(mini.FIELDS, hub.FIELDS - {'signature'})
        self.put()
        report = mini.retain_request(self.root, self.signer)
        signed = self.retained(report)
        self.assertEqual(report['retirement_sha256'], identity_hash(signed))
        candidate = dict(self.writer, package_sha256=self.doc['successor_package_sha256'],
                         run_id='live-' + '2' * 32)
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE runs(digest, status, record)')
            db.executemany('INSERT INTO runs VALUES (?,?,?)', [
                (self.writer['package_sha256'], 'RUNNING', json.dumps(self.writer)),
                (candidate['package_sha256'], 'PREPARED', json.dumps(candidate)),
            ])
            db.commit()
            consumer = SimpleNamespace(
                _authoritative=lambda writer: writer, connect=lambda: db,
                intake=SimpleNamespace(key=lambda _: mini.public_key_hex(self.signer.public_key())),
                check_live_selection=Mock(return_value=self.doc['successor_admission_sha256']),
            )
            with patch.object(hub, 'ordinary_slot'):
                observed = hub.verify_retirement(consumer, self.writer, signed, now=self.now)
                self.assertEqual(observed['retirement_sha256'], report['retirement_sha256'])
                with self.assertRaisesRegex(ContractError, 'signature_invalid'):
                    hub.verify_retirement(consumer, self.writer, dict(signed, expires_at='2026-12-03T13:20:00Z'),
                                          now=self.now)
            consumer.check_live_selection.assert_called_once_with(
                candidate['package_sha256'], now=self.now, predecessor=self.writer['package_sha256'], connection=db)

    def test_restart_reads_original_and_rejects_a_conflicting_document(self):
        self.put()
        first = mini.retain_request(self.root, self.signer)
        output = self.root / first['source_ref']
        original = output.read_bytes()
        self.clock.now.return_value = self.now + timedelta(hours=1)
        with patch.object(mini.wire, 'sign', side_effect=AssertionError('signature already exists')), \
             patch.object(mini.supply, 'sync_file', wraps=mini.supply.sync_file) as sync:
            self.assertEqual(mini.retain_request(self.root, self.signer), first)
            self.put(successor_package_sha256='e' * 64)
            with self.assertRaisesRegex(ContractError, 'revision_conflict'):
                mini.retain_request(self.root, self.signer)
        self.assertEqual(sync.call_args_list[0].args, (output, original))
        self.assertEqual(output.read_bytes(), original)

    def test_other_authority_paths_and_unsigned_time_fail_before_signing(self):
        self.assertIsNone(mini.retain_request(self.root, self.signer))
        self.put(order_type='limit')
        with patch.object(mini.wire, 'sign', side_effect=AssertionError('invalid authority')):
            with self.assertRaisesRegex(ContractError, 'close_only_scope'):
                mini.retain_request(self.root, self.signer)
            self.put()
            self.mount.side_effect = None
            self.mount.return_value = SimpleNamespace(f_flag=0)
            with self.assertRaisesRegex(ContractError, 'main_config_required'):
                mini.retain_request(self.root, self.signer)
            self.mount.return_value = SimpleNamespace(f_flag=os.ST_RDONLY)
            self.request.chmod(0o666)
            with self.assertRaisesRegex(ContractError, 'document_boundary'):
                mini.retain_request(self.root, self.signer)
            self.request.chmod(0o644)
            self.clock.now.return_value = self.now + timedelta(minutes=6)
            with self.assertRaisesRegex(ContractError, 'signer_time'):
                mini.retain_request(self.root, self.signer)
        self.assertEqual(list((self.root / 'outbox').iterdir()), [])

    def test_original_revision_and_pause_both_gate_new_signatures(self):
        self.put()
        first = mini.retain_request(self.root, self.signer)
        self.put(revision=2, previous_retirement_sha256='0' * 64)
        with self.assertRaisesRegex(ContractError, 'previous_revision'):
            mini.retain_request(self.root, self.signer)
        self.put(revision=2, previous_retirement_sha256=first['retirement_sha256'])
        control = self.root / 'state/research_control.json'
        control.write_text('{"schema_version":1,"pause_new":true,"pause_upload":false}')
        self.assertEqual(mini.retain_request(self.root, self.signer)['state'], 'RETIREMENT_SIGNING_PAUSED')
        control.unlink()
        second = mini.retain_request(self.root, self.signer)
        self.assertEqual(second['revision'], 2)
        self.assertEqual(self.retained(second)['previous_retirement_sha256'], first['retirement_sha256'])

    def test_bad_retirement_document_does_not_block_original_transport(self):
        self.put(producer_id='somewhere-else')
        opener = Mock()
        with patch('refresh_hub_status.native_cycle', return_value={'state': 'ORIGINAL_OK'}) as original, \
             patch.object(loop.S, 'observe'):
            result = loop.native_sidework(self.root, self.signer, opener)
        original.assert_called_once_with(self.root, signer=self.signer, opener_factory=opener)
        self.assertEqual(result['state'], 'ORIGINAL_OK')
        self.assertEqual(result['live_retirement']['state'], 'RETIREMENT_SIGNING_INSPECT')
        self.assertEqual(result['live_retirement']['reason'], 'retirement_signer_close_only_scope')
