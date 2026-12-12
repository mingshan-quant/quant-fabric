"""Synthetic unit-provenance integration, never real Root/Windows/HTTP."""
from pathlib import Path
from datetime import timedelta
import copy, hashlib, importlib, importlib.util, json, os, sys, types, unittest
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r41_cost_quote_wiring_v2 as T
U=importlib.import_module('producer.cost_quote_units_v2')

class PriceUnits(unittest.TestCase):
    def setUp(self):
        self.f=T.Wiring('test_01_default_absent_no_store_or_file');self.f.setUp()
        self.stack=ExitStack()
        self.install=self.f.base/'clean-install'/'D'
        units=self.install/'producer/cost_quote_units_v2.py';units.parent.mkdir(parents=True)
        raw=(T.C/'producer/cost_quote_units_v2.py').read_bytes()
        # Same bytes as the retired fixture's fixed 9d8ed168 runtime.
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '0e0f10f9627cd8961fe0e0dbca36bbba2db55040735155dad85a5536fe4567c8')
        units.write_bytes(raw)
        self.stack.enter_context(patch.object(sys,'path',[str(self.install/'producer'),*sys.path]))
        self.stack.enter_context(patch.dict(sys.modules))
        sys.modules.pop('cost_quote_units_v2',None)
        fixture=json.loads((T.HERE/'fixtures/r41_cost_quote_units.synthetic.json').read_bytes())
        self.summary=fixture['synthetic_result']
        f=self.f;f.run.update(fixture['run']);f.window=fixture['window']
        f.config.update(window=f.window)
        f.trade.update(pair=f.window['body']['pair'],strategy=f.run['strategy_class'])
        start=T.utc(f.window['body']['starts_at'])
        self.request=start+timedelta(seconds=1);self.received=self.request+timedelta(milliseconds=100)
        self.fill=start+timedelta(seconds=2);self.snapshot_at=start+timedelta(seconds=3)
        f.order.update(ft_pair=f.trade['pair'],order_date=(start+timedelta(milliseconds=500)).isoformat(),
            order_filled_date=self.fill.isoformat())
        f.raw=T.js({'symbol':'ETHUSDT','time':int(self.request.timestamp()*1000),
                    'bidPrice':'100','askPrice':'101','bidQty':'2','askQty':'3'})
    def tearDown(self):self.stack.close();self.f.tearDown()
    def event(self):
        f=self.f;p=f.base/'control'/T.R.CONFIG;p.write_bytes(T.js(f.config));p.chmod(0o600)
        at=T.utc(f.window['body']['frozen_at']).timestamp()+.1;os.utime(p,(at,at))
        observer=T.R.open_observer(f.base,f.run)
        observer.capture(f.trade['pair'],f.raw,self.request.isoformat(),self.received.isoformat())
        with patch.object(U,'load_price_only_units',return_value=copy.deepcopy(self.summary)):
            got=observer.observe(f.snapshot(),self.snapshot_at.isoformat())
        self.assertEqual(got['received'],1)
        doc=f.project(observer);doc['generated_at']=(self.snapshot_at+timedelta(seconds=1)).isoformat()
        rows=doc[T.P.KEYS[0]];self.assertEqual(len(rows),1)
        self.assertLessEqual(len(T.js(rows[0])),7000)
        return observer,doc,rows[0]
    def rehash(self,item):
        ref=item['reference'];core={k:v for k,v in ref.items()if k not in ('evidence','reference_id')}
        ref['reference_id']='cost-ref-'+T.Q.raw_hash(T.Q.canonical(core))
    def test_full_projection_receives_price_only_once_not_applied(self):
        observer,doc,item=self.event();ref=item['reference']
        self.assertEqual(ref['units'],U.PRICE_ONLY)
        self.assertEqual(ref['readiness']['level'],'PRICE_ONLY')
        self.assertNotEqual(ref['signed_adverse_deviation_bps'],'UNKNOWN')
        self.assertEqual(ref['price_notional_quote'],'UNKNOWN')
        self.assertEqual(doc[T.P.KEYS[1]]['source_units'],'PRICE_ONLY_PER_REFERENCE')
        worker=self.f.worker(doc);a=T.D.consume(worker);b=T.D.consume(worker)
        self.assertEqual((a['received'],b['received'],b['duplicates']),(1,0,1))
        self.assertEqual(a['applied'],0)
        self.assertEqual(len(list((observer.window_dir/'events').iterdir())),1)
    def test_unit_evidence_missing_or_tampered_rejects(self):
        _,_,original=self.event()
        for change in ('missing','source','binding','symbol'):
            with self.subTest(change=change):
                item=copy.deepcopy(original);e=item['reference']['evidence']
                if change=='missing':e.pop('unit_evidence')
                elif change=='source':e['unit_evidence']['sources'][0]['sha256']='0'*64
                elif change=='binding':e['unit_evidence']['binding']['run_id']='wrong'
                else:e['unit_evidence']['symbol']['quoteAsset']='BTC'
                with self.assertRaises(ValueError):T.D.validate(item)
    def test_quantity_and_derived_price_cannot_self_promote(self):
        _,_,original=self.event()
        for field,value in (('units',dict(U.PRICE_ONLY,amount_unit='BASE')),
                            ('signed_adverse_deviation_bps','999'),
                            ('price_notional_quote','10.11'),
                            ('fill_basis','PER_FILL_EXECUTIONS_PROVEN'),
                            ('native_fill_event_count','7'),
                            ('schema_version',True),
                            ('qualification','LIVE_SLIPPAGE')):
            with self.subTest(field=field):
                item=copy.deepcopy(original);item['reference'][field]=value;self.rehash(item)
                with self.assertRaises(ValueError):T.D.validate(item)
    def test_partial_order_remains_diagnostic_despite_price_proof(self):
        self.f.order.update(status='open',ft_is_open=True,amount=1,remaining=.9)
        _,_,item=self.event();ref=item['reference']
        self.assertFalse(ref['readiness']['closed_sample'])
        self.assertEqual(ref['signed_adverse_deviation_bps'],'UNKNOWN')
        self.assertEqual(ref['readiness']['level'],'DIAGNOSTIC_ONLY')
        self.assertIsInstance(T.D.validate(item),str)
    def test_optional_receiver_fault_preserves_both_original_uploads(self):
        path=(T.C / ("core" if (T.C / "core").is_dir() else "producer/windows_runtime")) / 'producer/loop.py'
        spec=importlib.util.spec_from_file_location('synthetic_price_loop',path)
        loop=importlib.util.module_from_spec(spec);spec.loader.exec_module(loop)
        called=[]
        def receive(*a):raise ValueError('synthetic cost-only failure')
        modules={
            'refresh_hub_status':types.SimpleNamespace(refresh=lambda *a,**k:{}),
            'consume_feedback':types.SimpleNamespace(consume=lambda *a:{}),
            'consume_cost_observation':types.SimpleNamespace(consume=lambda *a:{}),
            'consume_cost_quote_v2':types.SimpleNamespace(consume=receive),
            'pack_new':types.SimpleNamespace(upload_once=lambda *a:called.append('package')),
            'result_delivery':types.SimpleNamespace(upload_once=lambda *a:called.append('result'))}
        with patch.dict(sys.modules,modules),patch.object(loop.S,'observe'):
            loop.SideWork(self.f.base).tick()
        self.assertEqual(called,['package','result'])

if __name__=='__main__':unittest.main(verbosity=2)
