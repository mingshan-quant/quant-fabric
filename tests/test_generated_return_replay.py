"""One shared native paper arm. Test data are synthetic."""
import base64
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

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
