"""Portable offline replay of the reviewed planner. Standard library only.

Historical scripts in evidence/ retain original captured paths; this entry point
never imports or executes them and never needs frozen repository source files.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from decimal import Decimal as D
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
APPROVED = 'b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478'
HISTORICAL = 'e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca'


def load_candidate(path, expected):
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        raise ValueError('candidate_sha256_mismatch')
    spec = importlib.util.spec_from_file_location('portable_candidate', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ('aggregate','create_probe_tables','accept_target','reserve_probe_intent',
                 'plan_delta','freqtrade_adjustment_stake'):
        globals()[name] = getattr(module, name)
    return actual


# Synthetic BTC-like stress fixture; no claim of current Binance filters.
FILTERS = [
    {'filterType':'LOT_SIZE','minQty':'0.001','maxQty':'100','stepSize':'0.001'},
    {'filterType':'MARKET_LOT_SIZE','minQty':'0.001','maxQty':'20','stepSize':'0.001'},
    {'filterType':'MIN_NOTIONAL','notional':'100'},
]
PAIR = 'BTC/USDT:USDT'
PRICE = D('60000')
MINIMUM = D('0.002')  # Explicit fixture input; native minimum planner is not bundled.
cases = []


def check(name, expected, actual):
    success = actual == expected
    cases.append({'case':name,'pass':success,'expected':expected,'actual':actual})


def rule(identity, quantity, state='ACTIVE'):
    return {'rule_id':identity,'state':state,'quantities':{PAIR:quantity}}


def plan(**overrides):
    inputs=dict(scope='account-1/portfolio-1',revision=5,pair=PAIR,target='0.010',
        holding='0',orders=[],filters=FILTERS,price=str(PRICE),minimum_entry=str(MINIMUM))
    inputs.update(overrides)
    return plan_delta(**inputs)


def order(identity, quantity, filled='0', status='OPEN', **extra):
    return dict(order_id=identity,quantity=quantity,filled=filled,status=status,**extra)


def core_checks():
    check('net_equal_opposite_rules', {PAIR:'0.000'}, aggregate([rule('a','0.010'),rule('b','-0.010')]))
    check('net_target_is_holdings_not_order_delta', '0.004',
          plan(target=aggregate([rule('a','0.010'),rule('b','-0.003')])[PAIR], holding='0.003')['order_quantity'])
    check('retire_removes_only_own_contribution', {PAIR:'0.004'},
          aggregate([rule('a','0.010','RETIRED'),rule('b','0.004')]))
    check('last_rule_retired_keeps_explicit_zero', {PAIR:'0'}, aggregate([],managed_symbols=[PAIR]))
    check('active_wait_zero_not_retirement', {PAIR:'0'}, aggregate([rule('waiting','0')]))
    check('retired_coin_actual_position_reduces', ('REDUCE','-0.004',True),
          (lambda p:(p['action'],p['order_quantity'],p['reduce_only']))(plan(target='0',holding='0.004')))
    check('do_not_minimum_round_each_rule_before_net', ('DUST','0'),
          (lambda p:(p['action'],p['order_quantity']))(
              plan(target=aggregate([rule('a','0.0016'),rule('b','-0.0010')])[PAIR])))
    # The exact outcome under the lattice is DUST (0.0006 < 0.001 step), also no order.
    check('net_below_step_no_order', ('DUST','0'),
          (lambda p:(p['action'],p['order_quantity']))(plan(target='0.0006')))
    check('net_below_notional_no_round_up', ('BELOW_ENTRY_MINIMUM','0'),
          (lambda p:(p['action'],p['order_quantity']))(plan(target='0.0016')))
    check('aggregate_subminimum_rules_can_make_valid_net', ('OPEN_OR_ADD','0.002'),
          (lambda p:(p['action'],p['order_quantity']))(
              plan(target=aggregate([rule('a','0.0011'),rule('b','0.0011')])[PAIR])))
    p=plan(holding='0.007',orders=[order('o1','0.010','0.007','PARTIALLY_FILLED')])
    check('partial_fill_uses_unfilled_not_original_quantity', ('WAIT_ORIGINAL_ORDERS','0.003','0.000','0'),
          (p['action'],p['outstanding_remaining'],p['residual_after_orders'],p['order_quantity']))
    check('remaining_order_smaller_than_target_wait_existing_slot', ('WAIT_ORIGINAL_ORDERS','0.003'),
          (lambda p:(p['action'],p['residual_after_orders']))(
              plan(holding='0.004',orders=[order('o1','0.003')])))
    check('short_partial_fill_uses_signed_remaining', ('WAIT_ORIGINAL_ORDERS','-0.003','0.000'),
          (lambda p:(p['action'],p['outstanding_remaining'],p['residual_after_orders']))(
              plan(target='-0.010',holding='-0.007',orders=[order('o1','-0.010','-0.007','PARTIALLY_FILLED')])))
    check('opposite_live_orders_do_not_vanish_by_net_zero', 'CANCEL_THEN_RECONCILE',
          plan(orders=[order('o1','0.002'),order('o2','-0.002')])['action'])
    check('retirement_cancels_old_increase_before_zero_exit', ('CANCEL_THEN_RECONCILE',['o1'],'0'),
          (lambda p:(p['action'],p['cancel_ids'],p['order_quantity']))(
              plan(target='0',holding='0.007',orders=[order('o1','0.010','0.007','PARTIALLY_FILLED')])))
    check('cancel_request_is_not_terminal', 'CANCEL_THEN_RECONCILE',
          plan(target='0',holding='0.007',orders=[order('o1','0.010','0.007','PENDING_CANCEL')])['action'])
    check('unknown_order_never_new_client_id', 'RECONCILE',
          plan(orders=[order('o1','0.010',status='UNKNOWN')])['action'])
    check('dispatch_crash_before_order_seen_never_resubmit', 'RECONCILE',
          plan(unresolved_intent=True)['action'])
    check('unreconciled_native_venue_blocks_plan', 'RECONCILE', plan(reconciled=False)['action'])
    check('cross_zero_first_reduce_only', ('REDUCE','-0.006',True,'0'),
          (lambda p:(p['action'],p['order_quantity'],p['reduce_only'],p['stage_target']))(
              plan(target='-0.004',holding='0.006')))
    check('cross_zero_after_flat_readback_opens_latest', ('OPEN_OR_ADD','-0.004',False),
          (lambda p:(p['action'],p['order_quantity'],p['reduce_only']))(plan(target='-0.004',holding='0')))
    check('stop_exit_overrides_same_direction_target', ('REDUCE','-0.006'),
          (lambda p:(p['action'],p['order_quantity']))(plan(holding='0.006',risk_exit=True)))
    check('stop_old_risk_epoch_cannot_reopen_even_new_revision', 'NOOP',
          plan(revision=99,risk_epoch_seen=4,risk_epoch=5)['action'])
    check('stop_new_evaluated_epoch_still_needs_existing_risk_allow', 'NEW_RISK_BLOCKED',
          plan(revision=100,risk_epoch_seen=5,risk_epoch=5,allow_increase=False)['action'])
    check('entry_halt_does_not_block_reduction', ('REDUCE','-0.004'),
          (lambda p:(p['action'],p['order_quantity']))(
              plan(target='0.002',holding='0.006',allow_increase=False)))
    check('entry_halt_cancels_unfilled_increase', ('CANCEL_THEN_RECONCILE',['o1']),
          (lambda p:(p['action'],p['cancel_ids']))(
              plan(holding='0.006',orders=[order('o1','0.004')],allow_increase=False)))
    check('expired_target_no_late_entry', 'NOOP',plan(target_valid=False)['action'])
    check('protective_untriggered_is_not_assumed_fill', 'NOOP',
          plan(holding='0.010',orders=[order('stop1','-0.010',protective=True,triggered=False)])['action'])
    check('short_reduce_buy_never_reverse', ('REDUCE','0.004',True),
          (lambda p:(p['action'],p['order_quantity'],p['reduce_only']))(
              plan(target='-0.002',holding='-0.006')))
    # Freqtrade partial reductions use original native stake basis, not current
    # notional. At 2 coins, stake 100, current price 200: -0.5 coins -> -25 stake.
    check('native_partial_exit_conversion_uses_trade_basis','-25.0',str(freqtrade_adjustment_stake(
        delta_quantity='-0.5',trade_amount='2',trade_stake='100',trade_is_short=False,price='200',leverage='1')))
    check('native_short_add_positive_stake','10.0',str(freqtrade_adjustment_stake(
        delta_quantity='-0.5',trade_amount='2',trade_stake='100',trade_is_short=True,price='200',leverage='10')))
    # Storage and replay exercise SQLite persisted state across connection reopen.
    with tempfile.TemporaryDirectory(prefix="qf-target-regression-") as temporary:
        db=Path(temporary)/'probe_state.sqlite3'
        body=dict(scope='account-1/portfolio-1',revision=5,complete=True,as_of=100,expires_at=200,
                  quantities={PAIR:'0.010'},risk_epoch_seen=0)
        with sqlite3.connect(db) as c:
            create_probe_tables(c)
            check('target_first_accept','ACCEPTED',accept_target(c,body,110))
            check('target_exact_duplicate','DUPLICATE',accept_target(c,body,110))
            changed=deepcopy(body);changed['quantities'][PAIR]='0.020'
            check('target_same_revision_different_content','CONFLICT',accept_target(c,changed,110))
            late=dict(body,revision=4)
            check('target_late_revision','STALE',accept_target(c,late,110))
            check('intent_first_reserve','RESERVED',reserve_probe_intent(c,plan()))
        with sqlite3.connect(db) as c:
            check('restart_preserves_target_watermark','DUPLICATE',accept_target(c,body,110))
            check('restart_duplicate_plan_no_second_dispatch','DUPLICATE',reserve_probe_intent(c,plan()))
            expired=dict(body,revision=6,expires_at=105)
            check('expired_high_revision_records_no_entry','EXPIRED',accept_target(c,expired,110))
            check('older_still_time_valid_target_not_revived','STALE',accept_target(c,body,110))
    # Exhaustive small-grid sign/overfill check independently asserts finance
    # invariants, not a second implementation of the planner.
    checked=0
    for held in range(-20,21):
        for wanted in range(-20,21):
            p=plan(holding=str(D(held)/1000),target=str(D(wanted)/1000))
            q=D(p['order_quantity']);h=D(held)/1000;t=D(wanted)/1000
            if q:
                if p['reduce_only']:
                    assert h*q<0 and abs(q)<=abs(h)
                    assert (h+q)*h>=0
                else:
                    assert h==0 or h*q>0
                assert abs(D(p['stage_target'])-(h+q)) <= abs(D(p['stage_target'])-h)
            checked+=1
    return checked

LOTS = [
    {'filterType':'LOT_SIZE','minQty':'0.1','maxQty':'10','stepSize':'0.1'},
    {'filterType':'MARKET_LOT_SIZE','minQty':'0','maxQty':'10','stepSize':'0'},
    {'filterType':'MIN_NOTIONAL','notional':'5'},
]
BASE = dict(scope='account-A',revision=3,pair='BTC/USDT:USDT',target='5',
    holding='0',orders=[],filters=LOTS,price='100',minimum_entry='0.1')


def finding_plan(**values):
    return plan_delta(**dict(BASE,**values))


def bounded(maximum):
    return LOTS+[{'filterType':'NOTIONAL','minNotional':'5','maxNotional':maximum}]



def findings_checks():
    def finding(name, ok, observed, expected):
        cases.append(dict(case=name,pass_=bool(ok),expected=expected,actual=observed))
        cases[-1]['pass'] = cases[-1].pop('pass_')
    risk=dict(holding='2',risk_epoch_seen=1,risk_epoch=2)
    fresh=finding_plan(**risk)
    expired=finding_plan(**risk,target_valid=False)
    finding('stopped_epoch_survives_target_expiry',
        fresh['action']==expired['action']=='REDUCE'
        and D(fresh['order_quantity'])==D(expired['order_quantity'])==-2,
        dict(fresh=fresh,expired=expired),'Both REDUCE -2 regardless of alpha expiry')
    closing=dict(order_id='close-old',status='OPEN',quantity='-2',filled='0')
    fresh=finding_plan(**risk,orders=[closing])
    expired=finding_plan(**risk,orders=[closing],target_valid=False)
    finding('expired_stopped_epoch_preserves_original_exit',
        fresh['action']==expired['action']=='WAIT_ORIGINAL_ORDERS',
        dict(fresh=fresh,expired=expired),'Both WAIT; do not cancel close-old')
    filters=bounded('100')
    floor=D('0.1')  # Fixed legal floor from the historical counterexample.
    value=finding_plan(filters=filters,minimum_entry=str(floor))
    finding('maximum_notional_caps_original_long_counterexample',
        value['action']=='OPEN_OR_ADD' and D(value['order_quantity'])==1,
        dict(minimum_entry=str(floor),plan=value),'Quantity 1 at price 100; notional <= 100')
    value=finding_plan(target='-5',filters=filters,minimum_entry=str(floor))
    finding('maximum_notional_caps_short_quantity_by_absolute_value',
        value['action']=='OPEN_OR_ADD' and D(value['order_quantity'])==-1,
        value,'Quantity -1 at price 100; absolute notional <= 100')
    value=finding_plan(target='0',holding='2',filters=bounded('95'))
    finding('reduction_notional_cap_rounds_toward_zero_to_common_step',
        value['action']=='REDUCE' and value['reduce_only'] and D(value['order_quantity'])==D('-0.9'),
        value,'reduceOnly -0.9, not -1.0, under max notional 95')
    value=finding_plan(filters=bounded('5'))
    finding('maximum_below_minimum_never_enlarges_order',
        value['action'] in ('BELOW_ENTRY_MINIMUM','DUST') and D(value['order_quantity'])==0,
        value,'No order when allowed notional cannot fit one minimum step')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--historical-failures', action='store_true',
                        help='Replay only the two findings against preserved revision0; expected exit 1.')
    parser.add_argument('--output', type=Path, help='Optional JSON result path; otherwise no artifact is written.')
    args = parser.parse_args()
    path = ROOT/'evidence/revision0/target_delta_prototype.py' if args.historical_failures else ROOT/'target_delta_prototype.py'
    expected = HISTORICAL if args.historical_failures else APPROVED
    actual = load_candidate(path, expected)
    checked = 0 if args.historical_failures else core_checks()
    findings_checks()
    passed = sum(row['pass'] for row in cases)
    result = dict(candidate_sha256=actual,scope='portable author replay; independent verdict is preserved evidence',
                  historical_candidate=args.historical_failures,cases_passed=passed,cases_total=len(cases),
                  grid_invariants_checked=checked,venue_calls=0,production_source_required=False,cases=cases)
    if args.output:
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({key:result[key] for key in ('candidate_sha256','historical_candidate','cases_passed',
          'cases_total','grid_invariants_checked','venue_calls','production_source_required')},indent=2))
    raise SystemExit(0 if passed == len(cases) else 1)


if __name__ == '__main__':
    main()
