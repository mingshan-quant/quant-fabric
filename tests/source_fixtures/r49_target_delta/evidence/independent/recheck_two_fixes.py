"""Focused independent recheck of revision1, preserving revision0 failures."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import importlib.util,json,hashlib
from decimal import Decimal
ROOT=Path('/workspace/scratch/bba193edfd51/r49/target_runtime')
OUT=Path(__file__).parent
PIN='b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478'
assert hashlib.sha256((ROOT/'target_delta_prototype.py').read_bytes()).hexdigest()==PIN
spec=importlib.util.spec_from_file_location('recheck_target',ROOT/'target_delta_prototype.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
lots=[{'filterType':'LOT_SIZE','minQty':'0.1','maxQty':'10','stepSize':'0.1'},
 {'filterType':'MARKET_LOT_SIZE','minQty':'0','maxQty':'10','stepSize':'0'},
 {'filterType':'MIN_NOTIONAL','notional':'5'}]
base=dict(scope='account-A',revision=3,pair='BTC/USDT:USDT',target='5',holding='2',
 orders=[],filters=lots,price='100',minimum_entry='0.1')
rows=[]
def run(**kw):return P.plan_delta(**dict(base,**kw))
def check(name,v,ok):rows.append(dict(case=name,passed=bool(ok),observed=v))
v=run(target_valid=False,risk_epoch_seen=1,risk_epoch=2)
check('original_stopped_epoch_expiry_exits',v,v['action']=='REDUCE' and Decimal(v['order_quantity'])==-2)
v=run(target_valid=False,risk_epoch_seen=1,risk_epoch=2,
      orders=[dict(order_id='close-old',status='OPEN',quantity='-2',filled='0')])
check('original_existing_stop_exit_is_retained',v,v['action']=='WAIT_ORIGINAL_ORDERS')
v=[run(holding=q,target_valid=False,risk_epoch_seen=2,risk_epoch=2) for q in ('2','0')]
check('ordinary_expiry_never_revives_old_alpha',v,all(x['action']=='NOOP' for x in v))
v=run(holding='0',target_valid=False,risk_epoch_seen=1,risk_epoch=2)
check('old_stopped_epoch_at_flat_does_not_reopen',v,v['action']=='NOOP')
bounded=lots+[{'filterType':'NOTIONAL','minNotional':'5','maxNotional':'100'}]
v=[run(target=t,holding='0',filters=bounded) for t in ('5','-5')]
check('original_max_notional_both_directions',v,
 all(x['action']=='OPEN_OR_ADD' and abs(Decimal(x['order_quantity']))==1 for x in v))
v=run(target='-5',holding='2',filters=bounded)
check('cross_zero_remains_reduce_only_under_cap',v,
 v['action']=='REDUCE' and v['reduce_only'] and Decimal(v['order_quantity'])==-1)
small=[dict(x,notional='50') if x['filterType']=='MIN_NOTIONAL' else x for x in bounded]
v=run(target='0',holding='0.1',filters=small,minimum_entry='0.5')
check('new_minimum_entry_does_not_block_small_reduction',v,
 v['action']=='REDUCE' and Decimal(v['order_quantity'])==Decimal('-0.1'))
grid=[{'filterType':'LOT_SIZE','minQty':'0.002','maxQty':'10','stepSize':'0.002'},
 {'filterType':'MARKET_LOT_SIZE','minQty':'0.003','maxQty':'10','stepSize':'0.003'},
 {'filterType':'NOTIONAL','minNotional':'0.1','maxNotional':'1'}]
v=run(target='0.024',holding='0',filters=grid,minimum_entry='0.006')
check('cap_then_common_step_rounds_toward_zero',v,Decimal(v['order_quantity'])==Decimal('0.006'))
tiny=lots+[{'filterType':'NOTIONAL','minNotional':'0','maxNotional':'5'}]
v=run(holding='0',filters=tiny)
check('ceiling_smaller_than_step_never_emits_zero_order',v,
 v['action']=='DUST' and Decimal(v['order_quantity'])==0)
v=run(holding='0',filters=bounded,allow_increase=False)
check('filter_fix_does_not_bypass_new_risk_halt',v,v['action']=='NEW_RISK_BLOCKED')
doc=dict(candidate_sha256=PIN,source_ref='f95c7c9070a2bc4f42f91b2775f2e844a043fb14',
 scope='two fixes and necessary neighboring pure-function branches only',cases=rows)
(OUT/'RECHECK_RESULT.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(cases=len(rows),passed=sum(x['passed'] for x in rows),
 failed=[x for x in rows if not x['passed']]),ensure_ascii=False))

