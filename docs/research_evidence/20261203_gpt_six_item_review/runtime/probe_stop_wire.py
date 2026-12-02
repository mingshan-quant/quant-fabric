"""Inert test of the frozen project's actual order journal; vendor is never called."""
from pathlib import Path
import json
import sqlite3
import sys
import tempfile

import os
SOURCE=Path(os.environ.get('QF_R52_SOURCE_ROOT', str(Path(__file__).resolve().parent/'sources'))).resolve()
sys.path.insert(0,str(SOURCE))
from executor.live_orders_v1 import WireJournal,WireError


class NeverVenue:
    options={}
    calls=0
    def create_order(self,*args,**kwargs):
        self.calls+=1
        raise AssertionError('This isolated probe must never send a venue order')
    def milliseconds(self):return 1796140800000


def run():
    outputs={}
    with tempfile.TemporaryDirectory(prefix='r52-stop-') as td:
        database=Path(td)/'synthetic.sqlite'
        sqlite3.connect(database).close()
        api=NeverVenue()
        binding=dict(mode='LIVE',run_id='live-synthetic-stop',
            account_gate_scope=dict(environment='LIVE',live_enabled=True))
        journal=WireJournal(database,binding,api)
        try:journal.create_once('SOL/USDT:USDT','stop_market','sell','1',None,{'reduceOnly':True,'stopPrice':'95'})
        except WireError as exc:outputs['uncovered_stop_call']=str(exc)
        else:raise AssertionError('Unexpected stop acceptance')
        with journal.operation('qf-r52-synthetic-stop',{'kind':'EXIT','trade_id':1}):
            try:journal.create_once('SOL/USDT:USDT','stop_market','sell','1',None,{'reduceOnly':True,'stopPrice':'95'})
            except WireError as exc:outputs['stop_with_original_operation']=str(exc)
            else:raise AssertionError('Unexpected stop acceptance')
        assert outputs['uncovered_stop_call']=='live_wire_original_operation_required'
        assert outputs['stop_with_original_operation']=='live_wire_order_type'
        assert api.calls==0
        outputs['vendor_create_calls']=api.calls
        with sqlite3.connect(database) as connection:
            outputs['persisted_orders']=connection.execute('SELECT COUNT(*) FROM live_wire_v1').fetchone()[0]
        assert outputs['persisted_orders']==0
    return outputs


if __name__=='__main__':print(json.dumps(run(),indent=2))
