"""Fee-bound original attempt identity and crash recovery; synthetic only."""
import base64,json,os,sys,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools'),str(ROOT/'core/producer')]
import run_research_block as R
from qf.research import pit_history as P

class FeeAttempt(unittest.TestCase):
    def test_original_pending_receipt_and_restart_preserve_same_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp).resolve();(state/'receipts').mkdir();(state/'fee-bindings').mkdir()
            now=datetime.now(timezone.utc)
            body=json.dumps({'symbol':'AAAUSDT','takerCommissionRate':'0.0005'}).encode()
            source=json.dumps({'valid_until':(now+timedelta(hours=1)).isoformat(),'original_sources':[
                {'body_base64':base64.b64encode(body).decode(),'bytes':len(body),'sha256':P.digest(body),
                 'endpoint':'/fapi/v1/commissionRate'}]}).encode()
            quote={'state':'QUOTE_BRIDGE','source_base64':base64.b64encode(source).decode(),
                   'source_sha256':P.digest(source),'source_bytes':len(source),'base_fee_bps':'5',
                   'as_of':(now-timedelta(seconds=1)).isoformat(),'pairs':['AAA/USDT:USDT'],
                   'actual_costs':'UNKNOWN','transport_sha256':'b'*64}
            raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':quote})
            pin=P.digest(raw);path=state/'fee-bindings'/f'{pin}.json';path.write_bytes(raw)
            spec={'generator':'xs_grid','window':['2026-01-01','2026-02-01'],'pool':['AAAUSDT'],'fee_bps':5.0}
            block={'spec':spec,'block_id':R._sha(spec)}
            with mock.patch.object(R,'inputs_of',return_value=('f'*64,None)):
                with self.assertRaisesRegex(ValueError,'block_fee_host_state_invalid'):
                    R.start_attempt(state,block,{}, {},pin,None)
            child='qf-coarse-'+'1'*32;host_path=state/'HOST_STATE.json'
            host_path.write_bytes(P.canonical({'pit_archive':{'coarse_blocks':{'status':'RUNNING','pid':os.getpid(),
              'child_identity':child,'research_fee_binding_sha256':pin}}}))
            proof=R.fee_host_state(state,host_path,'coarse_blocks',child,pin,os.getpid())
            with mock.patch.object(R,'inputs_of',return_value=('f'*64,None)):
                pending=R.start_attempt(state,block,{}, {},pin,proof)
            self.assertEqual(pending['fee_binding_sha256'],pin)
            self.assertGreaterEqual(datetime.fromisoformat(pending['fee_validated_at']),datetime.fromisoformat(quote['as_of']))
            self.assertEqual(R.pending_attempt(state,b'')[0],pending)
            self.assertEqual(R.fee_binding(state,pin,spec)['quote'],quote)
            with self.assertRaisesRegex(ValueError,'scope'):
                R.fee_binding(state,pin,dict(spec,pool=['BBBUSDT']))
            with self.assertRaisesRegex(ValueError,'fee'):
                R.fee_binding(state,pin,dict(spec,fee_bps=10))
            fake=b'{"valid_until":"2099-01-01T00:00:00Z"}'
            forged=dict(quote,source_base64=base64.b64encode(fake).decode(),source_bytes=len(fake),source_sha256=P.digest(fake))
            forged_raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':forged});forged_pin=P.digest(forged_raw)
            (state/'fee-bindings'/f'{forged_pin}.json').write_bytes(forged_raw)
            with self.assertRaisesRegex(ValueError,'block_fee_binding_invalid'):
                R.fee_binding(state,forged_pin,spec)
            wrong_body=json.dumps({'symbol':'AAAUSDT','takerCommissionRate':'0.0007'}).encode()
            wrong_doc=json.loads(source);wrong_doc['original_sources'][0].update(
                body_base64=base64.b64encode(wrong_body).decode(),bytes=len(wrong_body),sha256=P.digest(wrong_body))
            wrong_source=json.dumps(wrong_doc).encode()
            wrong_quote=dict(quote,source_base64=base64.b64encode(wrong_source).decode(),
                             source_bytes=len(wrong_source),source_sha256=P.digest(wrong_source))
            wrong_raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':wrong_quote});wrong_pin=P.digest(wrong_raw)
            (state/'fee-bindings'/f'{wrong_pin}.json').write_bytes(wrong_raw)
            with self.assertRaisesRegex(ValueError,'fee'):
                R.fee_binding(state,wrong_pin,spec)
            rejected_doc=json.loads(source);rejected_doc['original_sources'][0]['http_status']=503
            rejected_source=json.dumps(rejected_doc).encode()
            rejected_quote=dict(quote,source_base64=base64.b64encode(rejected_source).decode(),
                                source_bytes=len(rejected_source),source_sha256=P.digest(rejected_source))
            rejected_raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':rejected_quote});rejected_pin=P.digest(rejected_raw)
            (state/'fee-bindings'/f'{rejected_pin}.json').write_bytes(rejected_raw)
            with self.assertRaisesRegex(ValueError,'source_row'):
                R.fee_binding(state,rejected_pin,spec)
            with self.assertRaisesRegex(ValueError,'expired'):
                R.fee_binding(state,pin,spec,at=now+timedelta(days=1))
            second=now.replace(microsecond=0)
            fine_quote=dict(quote,as_of=(second+timedelta(microseconds=500000)).isoformat())
            fine_raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':fine_quote});fine_pin=P.digest(fine_raw)
            (state/'fee-bindings'/f'{fine_pin}.json').write_bytes(fine_raw)
            self.assertEqual(R.fee_binding(state,fine_pin,spec,at=second+timedelta(microseconds=700000))['quote'],fine_quote)
            with self.assertRaisesRegex(ValueError,'expired'):
                R.fee_binding(state,fine_pin,spec,at=second+timedelta(microseconds=400000))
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
            self.assertEqual(receipt['attempt_start']['fee_validated_at'],pending['fee_validated_at'])
            self.assertFalse((state/R.PENDING_ATTEMPT).exists())

if __name__=='__main__': unittest.main()
