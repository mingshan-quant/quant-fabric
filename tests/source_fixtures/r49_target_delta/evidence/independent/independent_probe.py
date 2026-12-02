"""Non-author offline probe of a pure planner; no venue/client/source mutation."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import importlib.util
import sqlite3
import tempfile
import json
import hashlib
from decimal import Decimal

ROOT = Path('/workspace/scratch/bba193edfd51/r49/target_runtime')
OUT = Path(__file__).parent
PIN = 'e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca'
raw = (ROOT/'target_delta_prototype.py').read_bytes()
assert hashlib.sha256(raw).hexdigest() == PIN, 'candidate changed; refreeze required'

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

P = module('review_target', ROOT/'target_delta_prototype.py')
R = module('review_position', ROOT/'source/executor/position_policy.py')
lots = [
    {'filterType':'LOT_SIZE','minQty':'0.1','maxQty':'10','stepSize':'0.1'},
    {'filterType':'MARKET_LOT_SIZE','minQty':'0','maxQty':'10','stepSize':'0'},
    {'filterType':'MIN_NOTIONAL','notional':'5'},
]
base = dict(scope='account-A',revision=3,pair='BTC/USDT:USDT',
    target='10',holding='0',orders=[],filters=lots,price='100',minimum_entry='0.1')
results=[]

def check(name, observed, ok, expected):
    results.append({'case':name,'passed':bool(ok),'expected':expected,'observed':observed})

def plan(**kw):
    return P.plan_delta(**dict(base, **kw))

order={'order_id':'one','status':'PARTIALLY_FILLED','quantity':'10','filled':'4'}
v=plan(holding='4',orders=[order])
check('filled_already_in_position_only_remainder_counts',v,
    v['action']=='WAIT_ORIGINAL_ORDERS' and Decimal(v['outstanding_remaining'])==6
    and Decimal(v['residual_after_orders'])==0,'WAIT with remaining 6, residual 0')
v=plan(holding='4',orders=[dict(order,status='PENDING_CANCEL')])
check('pending_cancel_still_counts_until_terminal',v,
    v['action']=='WAIT_ORIGINAL_ORDERS' and Decimal(v['outstanding_remaining'])==6,
    'WAIT until terminal cancellation/fill')
v=plan(holding='4',target='2',orders=[order])
check('changed_target_cancels_old_increase_before_new_order',v,
    v['action']=='CANCEL_THEN_RECONCILE' and v['cancel_ids']==['one'],
    'CANCEL_THEN_RECONCILE')
v=plan(holding='3',target='-2')
w=plan(holding='0',target='-2',child_sequence=1)
check('cross_zero_is_two_observed_stages',{'first':v,'after_flat':w},
    v['action']=='REDUCE' and Decimal(v['order_quantity'])==-3 and v['reduce_only']
    and w['action']=='OPEN_OR_ADD' and Decimal(w['order_quantity'])==-2,
    'reduce -3 first; open -2 only after observed flat')

with tempfile.TemporaryDirectory(dir=OUT,prefix='cursor-') as td:
    path=Path(td)/'state.db'
    c=sqlite3.connect(path)
    P.create_probe_tables(c)
    body=dict(scope='A',revision=2,complete=True,as_of=1,expires_at=10,quantities={'BTC':'1'})
    first=P.accept_target(c,body,2);c.commit();c.close()
    c=sqlite3.connect(path)
    duplicate=P.accept_target(c,body,2)
    conflict=P.accept_target(c,dict(body,quantities={'BTC':'2'}),2)
    stale=P.accept_target(c,dict(body,revision=1),2)
    expired=P.accept_target(c,dict(body,revision=3),20)
    stale_after=P.accept_target(c,body,20)
    future=P.accept_target(c,dict(body,revision=4,as_of=30,expires_at=40),20)
    cursor=c.execute('SELECT revision FROM target_cursor WHERE scope=?',('A',)).fetchone()[0]
    c.close()
    observed=dict(first=first,duplicate=duplicate,conflict=conflict,stale=stale,
                  expired=expired,stale_after=stale_after,future=future,watermark=cursor)
    check('restart_old_conflict_expired_and_future_cursor',observed,
        list(observed.values())==['ACCEPTED','DUPLICATE','CONFLICT','STALE','EXPIRED','STALE','FUTURE',3],
        'persisted revision rejects replay/conflict; expired high revision holds watermark; future does not')

fresh=plan(holding='2',target='5',risk_epoch_seen=1,risk_epoch=2)
expired=plan(holding='2',target='5',risk_epoch_seen=1,risk_epoch=2,target_valid=False)
check('risk_epoch_stop_survives_alpha_expiry',{'valid_target':fresh,'expired_target':expired},
    fresh['action']==expired['action']=='REDUCE'
    and fresh['order_quantity']==expired['order_quantity'],
    'same stopped epoch retains zero target after alpha expires')
closing={'order_id':'close-old','status':'OPEN','quantity':'-2','filled':'0'}
fresh=plan(holding='2',target='5',risk_epoch_seen=1,risk_epoch=2,orders=[closing])
expired=plan(holding='2',target='5',risk_epoch_seen=1,risk_epoch=2,target_valid=False,orders=[closing])
check('expired_stopped_epoch_does_not_cancel_its_existing_exit',
    {'valid_target':fresh,'expired_target':expired},
    fresh['action']==expired['action']=='WAIT_ORIGINAL_ORDERS',
    'existing compatible reducing order remains live under the same stopped epoch')

bounded=lots+[{'filterType':'NOTIONAL','minNotional':'5','maxNotional':'100'}]
minimum=R.minimum_entry_quantity(bounded,'market','100','0.1')
v=plan(target='5',filters=bounded,minimum_entry=str(minimum))
check('notional_upper_filter_uses_current_price',
    {'real_minimum_entry':str(minimum),'plan':v,'notional':str(abs(Decimal(v['order_quantity']))*100)},
    v['action'] not in ('OPEN_OR_ADD','REDUCE') or abs(Decimal(v['order_quantity']))*100<=100,
    'no order above maxNotional=100; quantity<=1 at price100')

grid=[
 {'filterType':'LOT_SIZE','minQty':'0.002','maxQty':'10','stepSize':'0.002'},
 {'filterType':'MARKET_LOT_SIZE','minQty':'0.003','maxQty':'10','stepSize':'0.003'},
 {'filterType':'MIN_NOTIONAL','notional':'0.1'},
]
v=plan(target='0.010',filters=grid,minimum_entry='0.006')
check('intersect_market_and_lot_grids_before_order',v,
    Decimal(v['order_quantity'])==Decimal('0.006'),'common grid .006, round .010 toward zero')
v=plan(target='0.05')
check('do_not_round_small_target_up_to_minimum',v,
    v['action'] in ('BELOW_ENTRY_MINIMUM','DUST') and Decimal(v['order_quantity'])==0,
    'defer target below entry minimum or step; do not force-size up')
v=plan(holding='0',target='5',risk_epoch_seen=1,risk_epoch=2)
check('stopped_epoch_does_not_reopen_from_flat',v,v['action']=='NOOP','NOOP for old epoch at flat')
v=plan(holding='2',target='5',risk_epoch_seen=1,risk_epoch=2,target_valid=False,risk_exit=True)
check('explicit_native_risk_exit_has_priority',v,
    v['action']=='REDUCE' and Decimal(v['order_quantity'])==-2,'explicit native risk exit still closes')
units={}
for short,qty,name in [(False,'2','long_add'),(False,'-2','long_reduce'),
                       (True,'-2','short_add'),(True,'2','short_reduce')]:
    units[name]=str(P.freqtrade_adjustment_stake(delta_quantity=qty,trade_amount='4',
        trade_stake='100',trade_is_short=short,price='150',leverage='3'))
check('base_amount_to_native_stake_units',units,
    [Decimal(units[k]) for k in ('long_add','long_reduce','short_add','short_reduce')]
      ==[Decimal(100),Decimal(-50),Decimal(100),Decimal(-50)],
    'add uses quantity*price/leverage; reduction uses quantity*trade_stake/trade_amount')
try:
    P.freqtrade_adjustment_stake(delta_quantity='-5',trade_amount='4',trade_stake='100',
        trade_is_short=False,price='150',leverage='3')
    rejected=False
except ValueError as exc:
    rejected=str(exc)=='close_before_crossing_zero'
check('native_adjustment_rejects_reduce_crossing_zero',rejected,rejected,'reject reduce beyond open base amount')

doc={'candidate_sha256':PIN,'source_ref':'f95c7c9070a2bc4f42f91b2775f2e844a043fb14',
     'scope':'independent pure-function and scratch-SQLite checks; no author outcomes read',
     'cases':results}
(OUT/'INDEPENDENT_RESULT.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'cases':len(results),'passed':sum(x['passed'] for x in results),
    'failed':[x for x in results if not x['passed']]},ensure_ascii=False,indent=2))

