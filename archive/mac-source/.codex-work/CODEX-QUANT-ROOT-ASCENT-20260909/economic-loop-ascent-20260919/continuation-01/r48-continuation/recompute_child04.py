"""Builder arithmetic over recorded development cashflows, not a rerun."""
import datetime
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import save,stage_files,SSH
SSH.insert(1,'-C')
source=W/'observations/child04-economic-20260920T232924Z.json'
value=json.loads(source.read_bytes())
path,entry=next((p,v) for p,v in value['files'].items() if 'freqtrade_min_backtest' in p)
cash=entry['value']['structured_backtest_result']['trade_cashflow_evidence']
rows=cash['trades'];totals=cash['totals'];D=Decimal
mapping={'price_pnl':'gross_price_pnl','funding_pnl':'funding_cashflow','native_profit_abs':'native_profit_abs',
         'fee_open':'fee_open','fee_close':'fee_close','slippage_open':'slippage_open','slippage_close':'slippage_close',
         'net_after_slippage':'net_after_slippage','stress_net':'stress_net'}
sums={key:sum((D(t[field]) for t in rows),D(0)) for key,field in mapping.items()}
for key,value in sums.items():
    assert value==D(totals[key]),key
for row in rows:
    for side in ('open','close'):
        notional=D(row[side+'_notional'])
        assert D(row['fee_'+side])==notional*D('0.0005')
        assert D(row['slippage_'+side])==notional*D('0.0005')
        assert D(row['stress_slippage_'+side])==notional*D('0.001')
    assert D(row['net_after_slippage'])==D(row['native_profit_abs'])-D(row['slippage_open'])-D(row['slippage_close'])
    assert D(row['stress_net'])==D(row['native_profit_abs'])-D(row['stress_slippage_open'])-D(row['stress_slippage_close'])-D(row['stress_additional_fee'])-D(row['stress_adverse_funding'])
result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'BUILDER_RECOMPUTATION_REPORTED_CASHFLOWS_NOT_INDEPENDENT_ACCEPTANCE_OR_FULL_REEXECUTION',
 'source_path':path,'source_sha256':entry['sha256'],'custody_capture_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
 'trades':len(rows),'totals':{k:str(v) for k,v in sums.items()},'each_leg_cost_checks':True,
 'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS','independent_positive_delta':0,'economic_reexecution':False}
p=save('r48-continuation/child04-cashflow-recomputation.json',result)
print(json.dumps(result));print(json.dumps(stage_files([p])))
