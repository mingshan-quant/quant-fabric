"""One shared native paper arm. Test data are synthetic."""
import base64
import sys
import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO/'core/producer')]
import generated_return_replay as R
import supply_core as S


class ReturnReplay(unittest.TestCase):
    def test_stale_and_missing_pair_are_independent(self):
        scope = dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='a'*40)
        body = S.canonical(dict(symbol='ETHUSDT',makerCommissionRate='.0002',takerCommissionRate='.0005'))
        ref = dict(body_base64=base64.b64encode(body).decode(),bytes=len(body),sha256=S.digest(body),
                   endpoint='/fapi/v1/commissionRate',http_status=200,received_at='2026-01-01T07:00:00Z')
        doc = dict(schema_version=1,producer_id='fixture',original_sources=[ref],valid_until='2026-01-01T08:00:00Z',**scope)
        at = datetime(2026,1,1,8,tzinfo=timezone.utc)
        _, gaps = R.checked_quote(S.canonical(doc),scope,'fixture',['ETH/USDT:USDT','BNB/USDT:USDT'],at)
        self.assertEqual(gaps,['generated_return_current_commission_expired',
                               'generated_return_current_commission_missing:BNB/USDT:USDT'])
        with self.assertRaisesRegex(ValueError,'scope'):
            R.checked_quote(S.canonical(doc),scope,'other-owner',['ETH/USDT:USDT'],at)

    def test_seal_is_content_addressed_and_refuses_a_changed_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ref = R.seal(root,b'example registration',{'config.json':b'{}'})
            self.assertEqual(ref,R.seal(root,b'example registration',{'config.json':b'{}'}))
            (root/ref['path']).write_bytes(b'x'*ref['bytes'])
            with self.assertRaisesRegex(ValueError,'original_changed'):
                R.originals_for(root,ref)
            with self.assertRaisesRegex(ValueError,'original_ref'):
                R.originals_for(root,dict(ref,path='../outside'))

    def test_paper_original_unavailable_waits_until_frozen_end_only(self):
        pair = 'ETH/USDT:USDT'
        start, signal = '2026-01-01T00:00:00Z', '2026-01-01T01:00:00Z'
        closed, end = '2026-01-01T03:00:00Z', '2026-01-03T00:00:00Z'
        event = dict(mode='LIVE', event_id='feedback', observed_at=closed, closed_at=closed,
                     package_sha256='f'*64, strategy_class='Rule', reconcile='PASS', pair=pair)
        execution = dict(kind='NATIVE_LIVE_ROUND_EXECUTION_V1', direction='LONG', engine='2026.10',
                         timeframe_minutes=60, fee_basis='EXCHANGE_ORDER_TRADES_AND_INCOME_RECEIPTS',
                         opened_at=signal, source_sha256='a'*64, fees={}, funding_fees='0', net_profit='0')
        requests = dict(status='AVAILABLE', requests=[dict(body='{"signal_at":"'+signal+'"}', body_sha256='b'*64)])
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root/'paper.db'
            rule = dict(comparison_scope='SINGLE_SHARED_PAPER_SAME_PAIR_AND_ENTRY_HOUR_COSTS',
                        declared_at=start, sampling=dict(start=start, end=closed), entry_rule=dict(hold_hours=2),
                        paper_end=end, producer_id='fixture', package_sha256=event['package_sha256'],
                        strategy_class='Rule', execution_pairs=[pair], engine='2026.10', timeframe_minutes=60,
                        paper_database=str(path), paper_freeze_sha256=S.digest(b'{}'), paper_config_sha256=S.digest(b'{}'))
            def observe(at):
                # CI's temporary directory is writable; source queries and contention use real SQLite.
                with patch.object(R, 'verify_rule'), patch.object(S, 'now', return_value=at), \
                        patch.object(R.os, 'statvfs', return_value=SimpleNamespace(f_flag=R.os.ST_RDONLY)):
                    return R.observe(root, dict(event=event, owner_producer_id='fixture'), rule, execution, requests)

            self.assertEqual(observe(closed)['gap'], 'return_replay_paper_original_missing')
            self.assertEqual(observe(closed)['status'], R.WAIT_CLOSE)
            self.assertEqual(observe(end)['status'], 'INCOMPLETE')
            (root/'strategies').mkdir()
            (root/'strategies/FORWARD.json').write_bytes(b'{}')
            (root/'config.json').write_bytes(b'{}')
            db = sqlite3.connect(path)
            try:
                db.execute('CREATE TABLE KeyValueStore(key TEXT,string_value TEXT)')
                db.execute('BEGIN EXCLUSIVE')
                self.assertEqual(observe(closed)['gap'], 'return_replay_paper_database_busy')
                self.assertEqual(observe(closed)['status'], R.WAIT_CLOSE)
                self.assertEqual(observe(end)['reason'], 'RETURN_PAPER_ORIGINAL_UNAVAILABLE_AT_DEADLINE')
            finally:
                db.close()
            # A readable book with the wrong ownership remains a terminal evidence failure.
            actual = observe(closed)
            self.assertEqual((actual['status'], actual['gap']), ('INCOMPLETE', 'return_replay_unbound_paper_book'))
