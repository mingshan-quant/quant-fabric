"""Pure native v3/cashflow v2 edge projection. No runtime or market execution."""
from pathlib import Path
from copy import deepcopy
from decimal import Decimal
import base64,json,sys
HERE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(HERE/'runtime'));sys.dont_write_bytecode=True
import qf_ft9_received_cost_r1 as h
c,_=h.cost();v=json.loads((HERE.parent/'typed-ft9-capsule-forward-r2/verification/SYNTHETIC_REQUEST.json').read_bytes());src,parts=c.read_capsule(base64.b64decode(v['capsule_b64']));cases=[]
for name,funding,profit in [('negative_signed_funding','-1','8.79'),('zero_trades_complete_native_observation',None,'0')]:
 stats=json.loads(parts['stats.json']);native=stats['strategy'][v['params']['strategy_class']]
 if funding is None:native['trades']=[];native['total_trades']=0;stats['strategy_comparison'][0]['trades']=0
 else:native['trades'][0]['funding_fees']=funding;native['trades'][0]['profit_abs']=profit
 native['profit_total_abs']=profit;native['profit_total']=str(Decimal(profit)/1000);native['profit_total_pct']=str(Decimal(profit)/10)
 raw=c.make_capsule(json.dumps(stats).encode(),parts['export_metadata.json'],v['params'],parts['strategy.py'],json.loads(parts['runtime_audit.json']),src['runtime_identity'],src['context'],v['window'])
 summary,paired,bound,source=h.summary(raw,v['params'],src['context'],v['window']);cash=summary['trade_cashflow_evidence']
 assert cash['valid'] is True and cash['complete'] is True and all(x['quality']=='MATCH' for x in bound['report']['checks'].values())
 if funding is not None:assert cash['totals']['funding_pnl']=='-1' and cash['totals']['fees']=='0.21'
 else:assert summary['total_trades']==0 and cash['count']['emitted']==0 and not cash['formal_acceptance']
 cases.append({'name':name,'status':'PASS','funding_pnl':cash['totals']['funding_pnl'],'trades':summary['total_trades'],'formal_acceptance':False})
print(json.dumps({'schema':'FT9_received_cost_edges_r1','tests':len(cases),'cases':cases,'synthetic_only':True,'production_calls':0},sort_keys=True))
