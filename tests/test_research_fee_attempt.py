"""Fee-bound original attempt identity and crash recovery; synthetic only."""
import base64,json,sys,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools'),str(ROOT/'core/producer')]
import run_research_block as R
from producer import pit_history as P

class FeeAttempt(unittest.TestCase):
    def test_original_pending_receipt_and_restart_preserve_same_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp).resolve();(state/'receipts').mkdir();(state/'fee-bindings').mkdir()
            now=datetime.now(timezone.utc);source=json.dumps({'valid_until':(now+timedelta(hours=1)).isoformat()}).encode()
            quote={'state':'QUOTE_BRIDGE','source_base64':base64.b64encode(source).decode(),
                   'source_sha256':P.digest(source),'source_bytes':len(source),'base_fee_bps':'5',
                   'as_of':(now-timedelta(seconds=1)).isoformat(),'pairs':['AAA/USDT:USDT'],
                   'actual_costs':'UNKNOWN','transport_sha256':'b'*64}
            raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':quote})
            pin=P.digest(raw);path=state/'fee-bindings'/f'{pin}.json';path.write_bytes(raw)
            spec={'generator':'xs_grid','window':['2026-01-01','2026-02-01'],'pool':['AAAUSDT'],'fee_bps':5.0}
            block={'spec':spec,'block_id':R._sha(spec)}
            with mock.patch.object(R,'inputs_of',return_value=('f'*64,None)):
                pending=R.start_attempt(state,block,{}, {},pin)
            self.assertEqual(pending['fee_binding_sha256'],pin)
            self.assertEqual(R.pending_attempt(state,b'')[0],pending)
            self.assertEqual(R.fee_binding(state,pin,spec)['quote'],quote)
            with self.assertRaisesRegex(ValueError,'scope'):
                R.fee_binding(state,pin,dict(spec,pool=['BBBUSDT']))
            with self.assertRaisesRegex(ValueError,'fee'):
                R.fee_binding(state,pin,dict(spec,fee_bps=10))
            with self.assertRaisesRegex(ValueError,'expired'):
                R.fee_binding(state,pin,spec,at=now+timedelta(days=1))
            path.write_bytes(raw+b' ')
            with self.assertRaisesRegex(ValueError,'block_pending_invalid'):
                R.pending_attempt(state,b'')
            path.write_bytes(raw)
            with mock.patch.object(R,'list_survivors',return_value=[]),mock.patch.object(R,'credited_ids',return_value={}):
                recovered=R.recover_attempt(state,[])
            self.assertEqual(len(recovered),1)
            self.assertEqual(recovered[0]['attempt_start']['fee_binding_sha256'],pin)
            receipt=json.loads((state/'receipts'/R.receipt_name(recovered[0])).read_bytes())
            self.assertEqual(receipt['attempt_start']['fee_binding_sha256'],pin)
            self.assertFalse((state/R.PENDING_ATTEMPT).exists())

if __name__=='__main__': unittest.main()
