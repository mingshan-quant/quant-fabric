#!/usr/bin/env python3
"""Read-only frozen-code checks and pure proposed net-target counterexamples.

Python stdlib only. Creates only a temporary fixture DB; no network, order client,
credential, production path, scheduler, environment variable or installed FT.
Run next to execution_sources/: python execution_repro.py
"""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime, timezone, timedelta
from tempfile import TemporaryDirectory
import hashlib
import json
import sqlite3
import sys

BASE = Path(__file__).resolve().parent
SRC = BASE / 'execution_sources'
REF = '3be0d1262476d83b2d4b90a40edfdbec31de5a44'
REPORT = {'source_ref': REF, 'production_execution': False, 'checks': []}

def record(name, **fields):
    REPORT['checks'].append(dict(name=name, result='PASS', **fields))

for row in json.loads((SRC / 'source_manifest.json').read_text()):
    raw = (SRC / row['path']).read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    assert actual == row['sha'], row['path']
record('frozen_project_git_blob_verification', files=21)
sys.path.insert(0, str(SRC))
from executor.position_policy import allocation, dynamic_policy
from executor.account_gate_v1 import AccountGate

ARGS = dict(equity='10000', available='10000', unreflected_reservations='0',
            weights={'AAA/USDT:USDT': '9'}, pair='AAA/USDT:USDT', volatility='.01',
            stop_distance='.1', fee_rate='.001')
plans = [allocation(**ARGS, exchange_max_leverage=str(l)) for l in (8, 20)]
exposures = [D(p['margin']) * D(p['leverage']) for p in plans]
assert D(plans[1]['leverage']) == 10 and exposures[1] > 500
assert exposures[0] != exposures[1]
record('actual_dynamic_has_no_legacy_1x_50_500_caps', leverage=plans[1]['leverage'],
       notional=str(exposures[1]), scope='pure allocation; not a trade recommendation')
record('margin_first_leverage_changes_exposure_counterexample', max_leverages=[8,20],
       notionals=[str(v) for v in exposures])
plans = [allocation(**ARGS, exchange_max_leverage=str(l), notional_first=True) for l in (8, 20)]
assert plans[0]['target_notional'] == plans[1]['target_notional']
record('notional_first_holds_exposure_constant', target_notional=plans[0]['target_notional'],
       selected_leverages=[p['leverage'] for p in plans])

with TemporaryDirectory(prefix='r53-execution-') as temporary:
    path = Path(temporary) / 'fixture.sqlite3'
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE runs(digest TEXT, run_id TEXT, status TEXT, record TEXT)')
        connection.execute('CREATE TABLE order_events(id TEXT)')
    path.chmod(0o600)
    now = [datetime(2026, 12, 3, tzinfo=timezone.utc)]
    stamp = lambda: now[0].isoformat().replace('+00:00', 'Z')
    policy = dynamic_policy()
    pairs = [name + '/USDT:USDT' for name in ('AAA','BBB','CCC','DDD')]
    run = dict(run_id='fixture-run', package_sha256='a'*64, strategy_class='Fixture',
               mode='DRYRUN', pairs=pairs, expires_at='2026-12-04T00:00:00Z',
               account_gate_scope={'account_policy':policy})
    with sqlite3.connect(path) as connection:
        connection.execute('INSERT INTO runs VALUES(?,?,?,?)', ('a'*64, 'fixture-run', 'RUNNING', json.dumps(run)))
    gate = AccountGate(path, environment='TEST', exchange='binance', account_id='fixture',
                       policy=policy, clock=lambda:now[0])
    observation = dict(environment='TEST', exchange='binance', account_id='fixture',
        source_kind='SIMULATOR_ALL_RUNS', source_sha256='b'*64, observed_at=stamp(),
        equity='10000', position_margin='0', pair_notionals={}, unknown_orders=0,
        reconciled=True, execution_version='fixture-v1', available_balance='10000',
        reflected_client_order_ids=[])
    gate.observe_account(observation)
    def intent(name, pair):
        return dict(intent_id=name, client_order_id='qf-'+name, signal_id='signal-'+name,
            signal_at=stamp(), run_id='fixture-run', package_sha256='a'*64,
            execution_version='fixture-v1', strategy_id='Fixture', pair=pair,
            notional='100', leverage='10', fee_rate='0.001',
            position_plan=dict(leverage='10', notional='100', margin='10', policy=policy,
                price='100', stop_price='99', liquidation_price='90', side='long'))
    a, b = intent('first', pairs[0]), intent('second', pairs[1])
    assert gate.reserve_intent(a)['state'] == 'RESERVED'
    assert gate.reserve_intent(b)['reason'] == 'EXECUTION_SLOT_FULL'
    assert gate.begin_submit('first')['submit_once'] is True
    assert gate.begin_submit('first')['submit_once'] is False
    gate.order_returned('first', 'fixture-order-1')
    assert gate.reserve_intent(b)['state'] == 'RESERVED'
    assert gate.begin_submit('second')['submit_once'] is True
    gate.order_returned('second', 'fixture-order-2')
    record('actual_single_submit_slot_allows_two_known_orders_on_different_pairs',
           configured_max_pending_intents=1, known_orders=2)
    same = gate.reserve_intent(intent('same-pair', pairs[0]))
    assert same['reason'] == 'SAME_PAIR_ALREADY_OWNED'
    record('actual_same_pair_block_remains', reason=same['reason'])
    gate = AccountGate(path, environment='TEST', exchange='binance', account_id='fixture',
                       policy=policy, clock=lambda:now[0])
    assert gate.begin_submit('first')['submit_once'] is False
    assert gate.reserve_intent(a)['state'] == 'ORDER_KNOWN'
    record('actual_restart_and_retry_do_not_create_second_submit_permission')
    gate.unknown('first')
    now[0] += timedelta(seconds=121)
    observation.update(observed_at=stamp(), source_sha256='c'*64)
    gate.observe_account(observation)
    rejected = gate.reserve_intent(intent('after-timeout', pairs[2]))
    assert rejected['reason'] == 'EXECUTION_SLOT_FULL'
    assert gate.begin_submit('first')['submit_once'] is False
    record('actual_unknown_order_survives_signal_expiry', reason=rejected['reason'])

# Proposed pure accounting contract, not implemented in the frozen executor.
def delta(targets, actual, pending, *, unknown=False):
    if unknown:
        return None
    return sum(map(D, targets.values()), D(0)) - D(actual) - D(pending)

targets = {'ruleA': '3', 'ruleB': '2'}
assert delta(targets, '2', '3') == 0
assert delta(targets, '2', '0') == 3
assert delta(targets, '2', '0', unknown=True) is None
record('proposed_net_target_partial_fill_counterexample', target='5', filled='2',
       pending_remaining='3', correct_new_delta='0', naive_repeated_order='5',
       after_confirmed_cancel_delta='3', unknown_result='WAIT_ORIGINAL_ORDER')
target, actual = D('-2'), D('3')
close_first = -actual
assert actual + close_first == 0
assert target - actual == -5
record('proposed_reversal_requires_flat_confirmation', current='3', target='-2',
       first_reduce_only_delta=str(close_first), second_after_terminal_flat='-2',
       naive_unsplit_delta='-5')
fill, fee = D('2'), D('.02')
weights = {'ruleA':D('3')/5, 'ruleB':D('2')/5}
allocated = {k:{'quantity':str(fill*w),'fee':str(fee*w)} for k,w in weights.items()}
assert sum(D(x['quantity']) for x in allocated.values()) == fill
assert sum(D(x['fee']) for x in allocated.values()) == fee
record('proposed_same_direction_rule_contribution_conservation', allocations=allocated,
       limitation='No opposing-rule netting, funding, slippage, PnL or native FT integration claimed')
REPORT['passed'] = len(REPORT['checks'])
print(json.dumps(REPORT, ensure_ascii=False, indent=2))
