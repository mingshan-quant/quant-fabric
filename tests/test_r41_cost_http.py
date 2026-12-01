"""Temporary SQLite + real Ed25519 registration lookup + real ASGI cost HTTP.

Only the external Root observer is a declared synthetic snapshot. No stubs of
_authenticate/_envelope/_consumer/_native_results; no Root/native/live acceptance.
For a private review copy set QF_COST_HTTP_SOURCE_ROOT to the reviewed repo.
"""
import asyncio
from copy import deepcopy
import gzip
import importlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SOURCE = Path(os.environ.get('QF_COST_HTTP_SOURCE_ROOT', Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(SOURCE)); sys.path.insert(0, str(SOURCE / 'tests'))
import test_read_projection_v1 as B
from test_r41_cost_status_v1 import zero_fill_cost_orders
from producer.contract_v1 import canonical, sha256
from executor import read_projection_v1 as RP
from executor import cost_quote_status_v2 as Q, cost_status_v1 as CS
from executor.feedback_v1 import RESULT_SNAPSHOT, native_bytes, retain_result_snapshot

LOCAL = 'local-01-qfthin'
UNSET = object()


@unittest.skipIf(B.FastAPI is None or B.Ed25519PrivateKey is None,
                 'FastAPI/Ed25519 absent: real HTTP authentication UNVERIFIED')
class CostHTTP(B.Fixtures, unittest.TestCase):
    def setUp(self):
        self.setup_fixture(); self.addCleanup(self.tmp.cleanup)
        with sqlite3.connect(self.db) as db:
            db.execute('UPDATE producers SET producer=?', (LOCAL,))
        self.add_package(producer=LOCAL); self.add_consumer()
        with sqlite3.connect(self.consumer) as db:
            record = json.loads(db.execute('SELECT record FROM runs').fetchone()[0])
            record['producer_id'] = LOCAL
            db.execute('UPDATE runs SET status=?,record=?', ('STOPPED', B.encoded(record)))
        self.native = self.consumer.parent / B.DIGEST / 'state/trades.dryrun.sqlite'
        self.native.parent.mkdir(parents=True)
        self.file = self.root / 'PIPELINE.md'; self.file.write_bytes(b'SYNTHETIC HTTP cost fixture')
        self.observer_calls = []
        self.write_native(1)

    def write_native(self, count, pad=0, bad_cost=False):
        self.trades, self.orders = [], []
        for tid in range(1, count + 1):
            close = '2026-10-23 11:%02d:00.000000' % (20 + tid)
            opened = '2026-10-23 11:%02d:00.000000' % tid
            self.trades.append({'id': tid, 'strategy': 'SYNTHETICDiagnosticStrategy',
                'pair': 'ETH/USDT:USDT', 'is_open': 0, 'is_short': 0,
                'close_date': close, 'fee_open': '0.0002', 'fee_close': '0.0002', 'funding_fees': '0.0'})
            for side, at, average in (('buy', opened, '2377.28'), ('sell', close, '2377.86')):
                oid = 'dry_run_%s_ETH/USDT:USDT_SYNTHETIC_%d_%s' % (side, tid, 'x' * pad)
                self.orders.append({'order_id': oid, 'ft_trade_id': tid, 'ft_pair': 'ETH/USDT:USDT',
                    'ft_order_side': side, 'order_type': 'limit', 'filled': '0.008', 'average': average,
                    'price': average, 'cost': '19', 'order_filled_date': at, 'order_date': at,
                    'status': 'closed', 'ft_is_open': 0})
        if bad_cost:
            self.orders.extend(zero_fill_cost_orders(self.orders[0]))
        with sqlite3.connect(self.native) as db:
            for name, rows in (('trades', self.trades), ('orders', self.orders)):
                db.execute('DROP TABLE IF EXISTS ' + name)
                columns = list(rows[0]); db.execute('CREATE TABLE ' + name + '(' + ','.join(columns) + ')')
                db.executemany('INSERT INTO ' + name + ' VALUES(' + ','.join('?' for _ in columns) + ')',
                               [tuple(r[k] for k in columns) for r in rows])
        with sqlite3.connect(self.native) as db:
            db.row_factory = sqlite3.Row
            tables = {n: [dict(r) for r in db.execute('SELECT * FROM ' + n + ' LIMIT 257')]
                      for n in ('trades', 'orders')}
        snapshot = sha256(json.dumps(tables, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode())
        self.observation = {'run_id': 'SYNTHETIC-run', 'run_status': 'STOPPED',
            'source_at': '2026-10-23T11:59:00Z', 'valid_until': '2026-10-23T11:59:00Z',
            'reconciliation': 'PASS', 'snapshot_sha256': snapshot,
            'reconcile_state': 'STALE', 'runtime_state': 'NOT_RUNNING', 'fresh': False}

    def app(self, engineering=None):
        app = B.FastAPI(); app.get('/original-health')(lambda: {'preserved': True})
        RP.attach_read_routes(app, self.db, producer_id=LOCAL, consumer_db=self.consumer,
            artifact_files={'PIPELINE.md': self.file}, source_commit=B.COMMIT,
            clock=lambda: B.NOW, engineering_root=engineering)
        return app

    def request(self, app, *, compressed=False, envelope=UNSET):
        signed = self.envelope(producer_id=LOCAL) if envelope is UNSET else envelope
        def observer(run):
            self.observer_calls.append(run['run_id'])
            return deepcopy(self.observation) if run['run_id'] == 'SYNTHETIC-run' else None
        with patch.object(RP.ReadProjection, '_native_observation', side_effect=observer):
            code, wire, headers = asyncio.run(B.http(app, envelope=signed,
                extra_headers=[(b'accept-encoding', b'gzip')] if compressed else []))
        body = gzip.decompress(wire) if headers.get(b'content-encoding') == b'gzip' else wire
        return code, body, headers

    def parsed(self, app, **kwargs):
        code, body, headers = self.request(app, **kwargs)
        self.assertEqual(code, 200, body)
        return json.loads(body), body, headers

    def parsed_without_costs(self, *, engineering=None, **kwargs):
        with patch.object(RP, 'collect', return_value=None):
            return self.parsed(self.app(engineering=engineering), **kwargs)

    def business(self, value):
        return {k: v for k, v in value.items() if k not in CS.KEYS + Q.KEYS}

    def test_missing_wrong_key_and_unregistered_requests_are_real_401_before_observer(self):
        app = self.app()
        wrong = B.Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        for envelope in (None, self.envelope(producer_id=LOCAL, signing_key=wrong)):
            self.assertEqual(self.request(app, envelope=envelope)[0], 401)
        with sqlite3.connect(self.db) as db: db.execute('DELETE FROM producers')
        self.assertEqual(self.request(app)[0], 401)
        self.assertEqual(self.observer_calls, [])

    def test_signed_http_cost_is_source_only_and_preserves_business_fields(self):
        before, _, _ = self.parsed_without_costs()
        after, body, _ = self.parsed(self.app())
        self.assertEqual(self.business(after), before)
        self.assertEqual(len(after['simulation']['result_events']), 1)
        event = after['cost_observations'][0]
        self.assertEqual(event['round_event_id'], after['simulation']['result_events'][0]['event_id'])
        self.assertEqual(event['costs']['fee_configuration']['open_rate'], '0.0002')
        self.assertEqual(event['costs']['entry']['price_notional_quote'], 'UNKNOWN')
        self.assertNotIn('source_scope', event)
        self.assertEqual(after['cost_observation_status']['cost_application'], 'NOT_APPLIED')
        self.assertEqual(after['cost_observation_status']['cross_pair_transfer'], 'NOT_PERFORMED')
        for forbidden in (b'MUST-NOT-LEAK', b'NEVER-RETURN-ARCHIVE', self.pub.encode()):
            self.assertNotIn(forbidden, body)

    def test_signed_plain_and_gzip_have_exact_same_canonical_body(self):
        app = self.app(); before = {p: p.read_bytes() for p in (self.db, self.consumer, self.native)}
        plain, raw_plain, headers = self.parsed(app)
        zipped, raw_zipped, gzip_headers = self.parsed(app, compressed=True)
        self.assertEqual(raw_plain, raw_zipped); self.assertEqual(plain, zipped)
        self.assertEqual(gzip_headers[b'content-encoding'], b'gzip')
        self.assertEqual(headers[b'cache-control'], b'no-store')
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def retain_observer_tables(self):
        tables = RP._native_result_tables(self.native)
        with sqlite3.connect(self.consumer) as db:
            record = json.loads(db.execute("SELECT record FROM runs").fetchone()[0])
        snapshot = {**tables, "snapshot_sha256": self.observation["snapshot_sha256"]}
        gate = {**self.observation, "package_sha256": record["package_sha256"]}
        base = self.native.parent.parent
        (base / "control").mkdir(exist_ok=True)
        return base / "control" / RESULT_SNAPSHOT, (base, record, snapshot, gate)

    def test_private_root_snapshot_preserves_signed_results_and_costs(self):
        path, inputs = self.retain_observer_tables()
        self.assertTrue(retain_result_snapshot(*inputs))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        inode = path.stat().st_ino
        self.assertTrue(retain_result_snapshot(*inputs))
        self.assertEqual(path.stat().st_ino, inode)
        app = self.app()
        _, direct, _ = self.parsed(app)
        with patch.object(RP, '_native_result_tables', side_effect=PermissionError):
            _, protected, _ = self.parsed(app)
        self.assertEqual(direct, protected)
        self.assertEqual(len(json.loads(protected)['cost_observations']), 1)

    def test_denied_native_read_rejects_unbound_or_unsafe_snapshot(self):
        path, inputs = self.retain_observer_tables()
        self.assertTrue(retain_result_snapshot(*inputs))
        original = path.read_bytes()
        gate = dict(inputs[3], reconciliation="UNKNOWN_OR_FAILED")
        self.assertFalse(retain_result_snapshot(*inputs[:3], gate))
        self.assertEqual(path.read_bytes(), original)
        app = self.app()
        with patch.object(RP, '_native_result_tables', side_effect=PermissionError):
            cases = [
                (native_bytes(dict(json.loads(original), run_id="wrong-run")), 0o600),
                (native_bytes(dict(json.loads(original), mode="LIVE")), 0o600),
                (native_bytes(dict(json.loads(original), tables={"trades": [], "orders": []})), 0o600),
                (original, 0o644),
            ]
            for raw, mode in cases:
                with self.subTest(mode=mode, digest=sha256(raw)):
                    path.write_bytes(raw)
                    path.chmod(mode)
                    response, _, _ = self.parsed(app)
                    self.assertEqual(response['simulation']['result_sources'][0]['state'], 'UNKNOWN')
                    self.assertEqual(response['simulation']['result_events'], [])
                    self.assertNotIn('cost_observations', response)

    def test_cost_body_overflow_preserves_all_eleven_native_rounds(self):
        self.write_native(11, bad_cost=True)
        old, _, _ = self.parsed_without_costs(compressed=True)
        new, _, _ = self.parsed(self.app(), compressed=True)
        self.assertEqual(self.business(new), old)
        self.assertEqual(len(new['simulation']['result_events']), 11)
        self.assertEqual(len(new['cost_observations']), 10)
        self.assertEqual(new['cost_observation_status']['failed_events'], 1)
        self.assertNotIn(1, {c['trade_id'] for c in new['cost_observations']})

    def test_optional_builder_failure_keeps_all_eleven_signed_http_rounds(self):
        self.write_native(11)
        old, _, _ = self.parsed_without_costs(compressed=True)
        with patch('executor.cost_observation_v1.build_cost_observation_v1',
                   side_effect=RuntimeError('SYNTHETIC_OPTIONAL_FAILURE')):
            new, _, _ = self.parsed(self.app(), compressed=True)
        self.assertEqual(self.business(new), old)
        self.assertEqual(len(new['simulation']['result_events']), 11)
        self.assertEqual(new['cost_observations'], [])
        self.assertEqual(new['cost_observation_status']['failed_events'], 11)

    def make_engineering_receipts(self):
        root = self.root / 'engineering'
        for kind in ('inventories', 'sources'):
            for number in range(8):
                digest = sha256(('%s:%d' % (kind, number)).encode())
                parent = root / LOCAL / kind / digest; parent.mkdir(parents=True)
                row = {'receipt_id': ('synthetic-receipt-%s-%d-' % (kind, number)).ljust(128, 'r'),
                       'status': 'RECEIVED_FOR_REVIEW'}
                row['inventory_sha256' if kind == 'inventories' else 'archive_sha256'] = digest
                if kind == 'sources': row['manifest_sha256'] = sha256(('manifest:%d' % number).encode())
                (parent / 'receipt.json').write_bytes(canonical(row))
        result = RP.engineering_receipts(root, LOCAL)
        self.assertEqual(result['state'], 'AVAILABLE')
        self.assertEqual((len(result['inventories']), len(result['sources'])), (8, 8))
        return root, result

    def test_actual_late_engineering_receipts_defer_costs_without_trimming_eleven_rounds(self):
        engineering, receipts = self.make_engineering_receipts(); self.write_native(11)
        full, raw, _ = self.parsed(self.app(), compressed=True)
        self.assertEqual(len(full['cost_observations']), 11)
        overhead = len(CS._raw({**full, 'engineering_receipts': receipts})) - len(raw)
        target = CS.MAX_WIRE - overhead // 2
        # Deterministic boundary fixture: IDs remain valid native dry-run IDs.
        # Only their padding length changes; economic/source values do not.
        pad = max(0, math.ceil((target - len(raw)) / 44))
        self.assertLessEqual(pad, 180, ('boundary fixture exceeds native ID bound', len(raw), overhead))
        self.write_native(11, pad=pad)
        before, raw_before, _ = self.parsed(self.app())
        self.assertEqual(len(before['cost_observations']), 11)
        self.assertLessEqual(len(raw_before), CS.MAX_WIRE)
        self.assertGreater(len(CS._raw({**before, 'engineering_receipts': receipts})), CS.MAX_WIRE)
        old, _, _ = self.parsed_without_costs(engineering=engineering)
        after, wire, _ = self.parsed(self.app(engineering=engineering))
        self.assertEqual(self.business(after), old)
        self.assertEqual(after['engineering_receipts'], receipts)
        self.assertEqual(len(after['simulation']['result_events']), 11)
        self.assertEqual(after['cost_observations'], [])
        self.assertEqual(after['cost_observation_status']['state'], 'WAIT_STATUS_RESPONSE_CAPACITY')
        self.assertLessEqual(len(wire), 50000)


if __name__ == '__main__': unittest.main()
