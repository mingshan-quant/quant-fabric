"""Offline synthetic outbox regression. No real key, socket, or Windows state."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str((HERE / ("core" if (HERE / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
import supply_core as S
import contract_v1 as C
import pack_new as P
import refresh_hub_status as H


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OLD = load('original_delivery', HERE/'tests/source_fixtures/r44_result_delivery_original.py')
NEW = load('candidate_delivery', (HERE / ("core" if (HERE / "core").is_dir() else "producer/windows_runtime")) / 'producer/result_delivery.py')
NOW = datetime(2026, 10, 26, 18, 0, tzinfo=timezone.utc).timestamp()


class FixtureSigner:
    """Deterministic synthetic bytes, not a real private key or signature."""
    def sign(self, raw):
        return hashlib.sha256(raw).digest()*2


class FixtureHub:
    """In-process idempotent receipt seam; no HTTP socket or actual Hub."""
    def __init__(self):
        self.requests = []
        self.accepted = {}
        self.lose_reply_once = False

    def open(self, request, timeout):
        self.requests.append(request.data)
        env = json.loads(request.data)
        assert env['result_sha256'] == S.digest(C.canonical_bytes(env['result']))
        identity = (env['producer_id'], env['result_sha256'])
        duplicate = identity in self.accepted
        if not duplicate:
            self.accepted[identity] = {
                'schema_version': 1,
                'receipt_id': 'research-result-'+S.digest(C.canonical_bytes(list(identity))),
                'status': 'VERIFIED', 'purpose': 'RESEARCH_RESULT_ONLY',
                'result_sha256': env['result_sha256'],
                'candidate_sha256': env['result']['candidate_sha256'],
                'original_decision': env['result']['original_decision'],
                'first_received_at': '2026-10-26T18:00:00Z',
                'duplicate': False, 'execution_qualification': 'NOT_GRANTED', 'live': False,
            }
        if self.lose_reply_once:
            self.lose_reply_once = False
            raise TimeoutError('synthetic accepted response was lost')
        raw = C.canonical_bytes(dict(self.accepted[identity], duplicate=duplicate))

        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, maximum): return raw[:maximum]
        return Response()


class OutboxFixture:
    def __init__(self, module):
        self.module = module
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.temp.name)
        self.hub = FixtureHub()
        self.signer = FixtureSigner()
        self.seed = 0
        self.item = 0
        S.atomic(self.root/'freeze/result_delivery.json', {
            'schema_version': 1, 'enabled': True, 'path': '/api/research/result',
            'compatible_reader_commit': 'a'*40, 'authority_ref': 'SYNTHETIC_ONLY',
            'full_package_candidates': {},
        })
        S.atomic(self.root/'handoff/HANDOFF.json', {'producer_id': 'fixture-producer'})

    def close(self): self.temp.cleanup()

    def queued(self, created='2026-10-26T17:00:00Z', match=lambda identity: True):
        self.item += 1
        item = str(self.item)
        source = self.root/'items'/item/'result.json'
        # Select synthetic actual SHA256 values; do not substitute arbitrary
        # filenames or mock the production identity validator.
        for _ in range(10000):
            self.seed += 1
            result = {
                'candidate_hash': S.digest(('fixture'+str(self.seed)).encode()),
                'input_binding': {'evaluation_sha256': 'e'*64, 'data_sha256': {'fixture': 'd'*64}},
                'completed_at': '2026-10-26T16:00:00Z', 'stage': 'IS', 'timerange': 'SYNTHETIC',
            }
            S.atomic(source, result)
            doc = {'candidate_sha256': result['candidate_hash'],
                   'input_sha256': S.digest(result['input_binding']['data_sha256']),
                   'evaluation_sha256': 'e'*64, 'original_decision': 'TEST',
                   'result_file_sha256': S.file_hash(source),
                   'completed_at': result['completed_at'], 'original_ref': 'items/'+item+'/result.json'}
            identity = S.digest(C.canonical_bytes(doc))
            if match(identity):
                with patch.object(S, 'now', return_value=created):
                    row = self.module.queue(self.root, item, 'FIXTURE', result, 'TEST')
                assert row['result_sha256'] == identity
                return self.root/'outbox'/('result-'+identity+'.result-queued'), row, source
        raise AssertionError('bounded deterministic hash fixture search exhausted')

    def upload(self, epoch=NOW, **kwargs):
        with patch.object(self.module.time, 'time', return_value=epoch), \
             patch.object(H, 'opener', side_effect=AssertionError('real network prohibited')):
            return self.module.upload_once(self.root, opener=lambda: self.hub,
                                           signer=self.signer, **kwargs)


def sustained_low_hash(module, rounds=16):
    f = OutboxFixture(module)
    try:
        path, old, original = f.queued(match=lambda identity: identity.startswith('ff'))
        raw = original.read_bytes()
        selected = []
        for turn in range(rounds):
            f.queued(created='2026-10-26T17:%02d:00Z' % (turn+1),
                     match=lambda identity: identity.startswith('0'))
            selected.append(f.upload()['result_sha256'])
        current = S.load(path)
        assert original.read_bytes() == raw
        return {'rounds': rounds, 'original_result': old['result_sha256'],
                'original_created_at': old['created_at'], 'old_status': current['status'],
                'old_attempts': current['attempts'], 'selected': selected,
                'first_selected_round': selected.index(old['result_sha256'])+1
                    if old['result_sha256'] in selected else None,
                'network_calls': len(f.hub.requests), 'original_bytes_unchanged': True}
    finally:
        f.close()


class FairOrder(unittest.TestCase):
    def setUp(self):
        self.f = OutboxFixture(NEW)
        self.addCleanup(self.f.close)

    def test_original_starvation_is_reproduced_with_real_result_hashes(self):
        result = sustained_low_hash(OLD)
        self.assertEqual((result['old_status'], result['old_attempts']), ('QUEUED', 0))
        self.assertIsNone(result['first_selected_round'])
        self.assertEqual(result['network_calls'], result['rounds'])

    def test_continuous_new_lower_hash_does_not_starve_old_due_result(self):
        result = sustained_low_hash(NEW)
        self.assertEqual((result['old_status'], result['old_attempts']), ('VERIFIED', 1))
        self.assertEqual(result['first_selected_round'], 1)
        self.assertEqual(result['network_calls'], result['rounds'])

    def test_oldest_future_retry_does_not_preempt_due_or_change_backoff(self):
        path, row, _ = self.f.queued('2026-10-26T16:00:00Z')
        row.update(status='RETRY', attempts=3, next_attempt_epoch=NOW+300,
                   error_history=[{'signature': 'synthetic', 'count': 3}])
        S.atomic(path, row); before = path.read_bytes()
        _, due, _ = self.f.queued('2026-10-26T17:00:00Z')
        self.assertEqual(self.f.upload()['result_sha256'], due['result_sha256'])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.f.upload()['state'], 'NO_DUE_RESULT_OUTBOX')
        self.assertEqual(len(self.f.hub.requests), 1)
        self.assertEqual(self.f.upload(epoch=NOW+300)['result_sha256'], row['result_sha256'])

    def test_verified_and_needs_repair_rows_never_resend(self):
        frozen = []
        for state in ('VERIFIED', 'NEEDS_REPAIR'):
            path, row, _ = self.f.queued('2026-10-26T16:00:00Z')
            row.update(status=state, created_at='unusable ignored terminal metadata')
            S.atomic(path, row); frozen.append((path, path.read_bytes()))
        _, due, _ = self.f.queued()
        self.assertEqual(self.f.upload()['result_sha256'], due['result_sha256'])
        self.assertEqual(self.f.upload()['state'], 'NO_DUE_RESULT_OUTBOX')
        self.assertEqual(len(self.f.hub.requests), 1)
        for path, raw in frozen: self.assertEqual(path.read_bytes(), raw)

    def test_unknown_response_retries_same_identity_and_receipt_without_duplicate_acceptance(self):
        path, row, original = self.f.queued()
        before = original.read_bytes(); self.f.hub.lose_reply_once = True
        self.assertEqual(self.f.upload()['state'], 'RETRY')
        unknown = S.load(path)
        self.assertEqual(unknown['attempts'], 1)
        self.assertEqual(unknown['next_attempt_epoch'], NOW+60)
        self.assertEqual(self.f.upload()['state'], 'NO_DUE_RESULT_OUTBOX')
        self.assertEqual(self.f.upload(epoch=NOW+60)['state'], 'VERIFIED')
        final = S.load(path)
        self.assertTrue(final['receipt']['duplicate'])
        self.assertEqual(len(self.f.hub.accepted), 1)
        requests = [json.loads(raw) for raw in self.f.hub.requests]
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(requests[0]['nonce'], requests[1]['nonce'])
        for envelope in requests:
            self.assertEqual(envelope['result_sha256'], row['result_sha256'])
            self.assertEqual(envelope['result'], row['result'])
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual(final['created_at'], row['created_at'])
        self.assertEqual(self.f.upload(epoch=NOW+120)['state'], 'NO_DUE_RESULT_OUTBOX')

    def test_legacy_unknown_status_keeps_original_retry_semantics(self):
        path, row, _ = self.f.queued()
        row['status'] = 'UNKNOWN'; S.atomic(path, row)
        self.assertEqual(self.f.upload()['state'], 'VERIFIED')
        self.assertEqual(len(self.f.hub.requests), 1)

    def test_equal_creation_instant_uses_stable_identity_not_glob_order(self):
        a = self.f.queued('2026-10-26T17:00:00Z')
        b = self.f.queued('2026-10-26T17:00:00.000000+00:00')
        want = min(a[0].name, b[0].name)
        self.assertEqual(self.f.upload()['result_sha256'], want[7:-14])
        self.assertEqual(len(self.f.hub.requests), 1)

    def test_timestamp_is_chronological_not_lexical(self):
        # Lexical comparison would put the fractional timestamp before Z.
        _, later, _ = self.f.queued('2026-10-26T17:00:00.100000Z', match=lambda h: h.startswith('0'))
        _, earlier, _ = self.f.queued('2026-10-26T17:00:00Z', match=lambda h: h.startswith('f'))
        self.assertEqual(self.f.upload()['result_sha256'], earlier['result_sha256'])

    def test_invalid_due_created_time_refuses_before_sign_or_network_and_preserves_row(self):
        for stamp in (None, 'bad', '2026-10-26T17:00:00', '2026-10-26T17:00:00+09:00'):
            with self.subTest(stamp=stamp):
                path, row, _ = self.f.queued()
                if stamp is None: row.pop('created_at')
                else: row['created_at'] = stamp
                S.atomic(path, row); before = path.read_bytes()
                with patch.object(self.f.signer, 'sign') as sign:
                    with self.assertRaisesRegex(ValueError, 'result_outbox_created_time_utc'):
                        self.f.upload()
                    sign.assert_not_called()
                self.assertEqual(path.read_bytes(), before)
                row['status'] = 'NEEDS_REPAIR'; S.atomic(path, row)
        self.assertEqual(self.f.hub.requests, [])

    def test_error_history_bound_preserved_without_send_or_extra_attempt(self):
        path, row, _ = self.f.queued('2026-10-26T16:00:00Z')
        row.update(attempts=64, error_history=[{'signature': str(i)} for i in range(P.ERROR_HISTORY_LIMIT)])
        S.atomic(path, row)
        _, later, _ = self.f.queued()
        self.assertEqual(self.f.upload()['state'], 'NEEDS_REPAIR')
        self.assertEqual(S.load(path)['attempts'], 64)
        self.assertEqual(self.f.hub.requests, [])
        self.assertEqual(self.f.upload()['result_sha256'], later['result_sha256'])

    def test_identity_error_propagates_without_network_or_queue_change(self):
        path, row, _ = self.f.queued()
        row['result']['candidate_sha256'] = '0'*64; S.atomic(path, row); before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'result_outbox_identity'): self.f.upload()
        self.assertEqual(path.read_bytes(), before); self.assertEqual(self.f.hub.requests, [])

    def test_single_writer_lock_covers_selection_and_send(self):
        self.f.queued()
        with S.lock(self.f.root/'state/.core-result-upload.lock', wait=False):
            with self.assertRaises(BlockingIOError): self.f.upload()
        self.assertEqual(self.f.hub.requests, [])
        self.assertEqual(self.f.upload()['state'], 'VERIFIED')

    def test_interruption_propagates_and_does_not_select_a_second_result(self):
        path, _, _ = self.f.queued('2026-10-26T16:00:00Z')
        self.f.queued(); before = path.read_bytes()
        with patch.object(self.f.hub, 'open', side_effect=KeyboardInterrupt) as call:
            with self.assertRaises(KeyboardInterrupt): self.f.upload()
            self.assertEqual(call.call_count, 1)
        self.assertEqual(path.read_bytes(), before)

    def test_post_network_queue_write_failure_propagates_and_replay_is_idempotent(self):
        path, row, _ = self.f.queued(); before = path.read_bytes()
        with patch.object(S, 'atomic', side_effect=OSError('synthetic queue write failed')):
            with self.assertRaisesRegex(OSError, 'synthetic queue write failed'): self.f.upload()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.f.upload()['state'], 'VERIFIED')
        self.assertTrue(S.load(path)['receipt']['duplicate'])
        self.assertEqual(len(self.f.hub.accepted), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
