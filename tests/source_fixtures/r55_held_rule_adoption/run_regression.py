"""Focused legacy-migration replay against two pinned, actual source originals.

The original QFHistoricalReturn methods are compiled unchanged from their AST;
the Freqtrade package is not replaced with a second implementation of the rule.
This exercises ownership/data routing, not a native LIVE worker or fills.
"""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace

import numpy as np
import pandas as pd

H = None  # Loaded from the explicit candidate root in main().


MAIN_SHA = 'c6f467f3db52e605e2b6016af286c44bfa34cc46'
MAIN_SOURCE_SHA256 = 'fa19b34982debb3c3e5066edc8d4ad0a51fbe483e694fde58258751da9593587'
PR1027_SHA = '5fdb69cf24aeab14a6a02a3f03feb2053bf6606a'
PLANNER_SHA256 = 'b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478'
BASE = datetime(2026, 12, 3, tzinfo=timezone.utc)
BTC, ETH = 'BTC/USDT:USDT', 'ETH/USDT:USDT'
POLICY = 'a' * 64
CASES = []


def check(name, expected, actual):
    CASES.append(dict(case=name, passed=actual == expected, expected=expected, actual=actual))


def rejects(name, reason, operation):
    try:
        operation()
    except ValueError as exc:
        actual = str(exc)
    else:
        actual = 'DID_NOT_REJECT'
    check(name, reason, actual)


def seconds(hour):
    return int((BASE + timedelta(hours=hour)).timestamp())


def rule(name='shared_alpha', *, pairs=(BTC,), hold=4, lookback=8, end=24):
    return dict(rule_id=name, source_sha256=MAIN_SOURCE_SHA256,
        timeframe='1h', startup_candles=lookback + 2, pairs=list(pairs),
        starts_at=seconds(-24), expires_at=seconds(end),
        parameters=dict(signal_kind='past_return', lookback_hours=lookback,
                        hold_hours=hold, threshold=0.1, stoploss=-0.99, can_short=False))


def target(revision, members, *, end=24, quantities=None):
    return dict(scope='fixture-account', complete=True, revision=revision,
        as_of=seconds(0), expires_at=seconds(end), legacy_exit_policy='ORIGINAL_RULE',
        target_rules_policy=dict(kind='NET_TARGET_DELTA', policy_sha256=POLICY),
        quantities=quantities or {},
        rules=[dict(state=state, rule=deepcopy(item)) for state, item in members])


def trade(identity=17, pair=BTC):
    return dict(id=identity, run_id='original-writer-A', package_sha256='1' * 64,
        pair=pair, is_short=False, open_date=BASE.isoformat().replace('+00:00', 'Z'),
        enter_tag='original-entry-tag', birth_entry_order_ids=['original-order-1007'],
        entry_order_ids=['original-order-1007'],
        timeframe=60, is_open=True, amount='0.004')


def load_originals(main_path, planner_path):
    raw = main_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MAIN_SOURCE_SHA256:
        raise ValueError('main_source_pin_mismatch')
    cls, = [node for node in ast.parse(raw).body
            if isinstance(node, ast.ClassDef) and node.name == 'QFHistoricalReturn']
    names = {'populate_indicators', 'populate_entry_trend', 'populate_exit_trend', 'custom_exit'}
    nodes = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in nodes} != names:
        raise ValueError('original_methods_missing')
    env = dict(pd=pd, np=np, timedelta=timedelta)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(main_path), 'exec'), env)
    if hashlib.sha256(planner_path.read_bytes()).hexdigest() != PLANNER_SHA256:
        raise ValueError('planner_source_pin_mismatch')
    spec = importlib.util.spec_from_file_location('original_pr1027', planner_path)
    planner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(planner)
    return env, planner


def native_rule(env, spec):
    return SimpleNamespace(**spec['parameters'], timeframe=spec['timeframe'], entry_windows_ms=None,
        end=datetime.fromtimestamp(spec['expires_at'], timezone.utc))


def original_exit(env, spec, original_trade, hour):
    original = SimpleNamespace(id=original_trade['id'], pair=original_trade['pair'],
        open_date_utc=datetime.fromisoformat(original_trade['open_date'].replace('Z', '+00:00')))
    return env['custom_exit'](native_rule(env, spec), original.pair, original,
                             BASE + timedelta(hours=hour), 100.0, 0.0)


def signal_frame(hour=1):
    dates = pd.date_range(BASE + timedelta(hours=hour - 12), periods=12, freq='h')
    return pd.DataFrame(dict(date=dates, close=[100.0] * 10 + [150.0, 160.0],
                             high=[101.0] * 10 + [151.0, 161.0], volume=[1.0] * 12))


def plan(planner, *, pair=BTC, holding='0.004', quantity='0', valid=True):
    filters = [dict(filterType='LOT_SIZE', minQty='0.001', maxQty='100', stepSize='0.001'),
               dict(filterType='MARKET_LOT_SIZE', minQty='0.001', maxQty='20', stepSize='0.001')]
    return planner.plan_delta(scope='fixture-account', revision=2, pair=pair, target=quantity,
        holding=holding, orders=[], filters=filters, price='60000', minimum_entry='0.002',
        target_valid=valid)


def exercise(env, planner):
    old, new = rule(), rule(pairs=(ETH,), hold=1, lookback=2, end=3)
    original = trade()
    original_before = deepcopy(original)
    _, state = H.adopt(H.new_state('fixture-account'), target(1, [('ACTIVE', old)]), now=seconds(0))
    state = H.bind_original_trade(state, original, old, original_binding_sha256='2' * 64)
    legacy_owner = deepcopy(state['owners'][H.trade_key(original)])
    change = target(2, [('NORMAL_RETIRE', old), ('ACTIVE', new)], quantities={BTC: '0', ETH: '0.002'})
    status, migrated = H.adopt(state, change, now=seconds(1))
    view = H.execution_view(migrated, [original], now=seconds(1))
    route = view['exits'][0]
    routed = lambda hour: H.dispatch_exit(route, original,
        original_exit=lambda spec, same_trade: original_exit(env, spec, same_trade, hour))
    check('adopt_with_legacy_position_without_waiting_flat', 'ACCEPTED', status)
    check('same_rule_id_has_distinct_content_versions', True,
          old['rule_id'] == new['rule_id'] and H.rule_digest(old) != H.rule_digest(new))
    check('legacy_owner_and_original_trade_identity_unchanged', legacy_owner,
          migrated['owners'][H.trade_key(original)])
    check('new_hold_one_hour_does_not_replace_legacy_hold_four',
          [None, 'historical_return_duration'], [routed(1), original_exit(env, new, original, 1)])
    check('legacy_exits_at_its_original_four_hours', 'historical_return_duration', routed(4))
    check('old_parameters_remain_complete', old['parameters'], route['rule']['parameters'])
    check('normal_retire_does_not_mean_permanent_hold', [None, 'historical_return_duration'], [routed(3), routed(4)])

    # The original planner's zero-target behavior is correct under its own net
    # policy. It is the counterexample to treating that policy as legacy proof.
    zero = planner.aggregate([dict(rule_id='A', state='RETIRED', quantities={BTC: '0.004'})])[BTC]
    before = plan(planner, quantity=zero)
    opposite = plan(planner, quantity='-0.004')
    check('net_target_retirement_correctly_reduces', ['REDUCE', '-0.004'],
          [before['action'], before['order_quantity']])
    check('net_target_reverse_is_not_legacy_natural_exit', ['REDUCE', None], [opposite['action'], routed(1)])

    entry = view['entries'][0]
    obj = native_rule(env, entry['rule'])
    frame = env['populate_indicators'](obj, signal_frame(), dict(pair=ETH))
    frame = env['populate_entry_trend'](obj, frame, dict(pair=ETH))
    new_plan = plan(planner, pair=ETH, holding='0', quantity=change['quantities'][ETH])
    check('new_rule_actual_original_signal_runs_while_old_trade_open', [1, [ETH], True],
          [int(frame.iloc[-1]['enter_long']), entry['pairs'], original['is_open']])
    check('new_coin_uses_original_planner_without_flat_wait', ['OPEN_OR_ADD', '0.002'],
          [new_plan['action'], new_plan['order_quantity']])

    requests = {(r['pair'], r['timeframe']): r for r in view['data_requests']}
    check('data_union_retains_omitted_legacy_coin', [BTC, ETH], sorted(r[0] for r in requests))
    check('legacy_warmup_survives_new_shorter_rule', old['startup_candles'], requests[(BTC, '1h')]['startup_candles'])
    clocks = {BTC: 0, ETH: 0}
    def fetch(pair, frame, count):
        clocks[pair] += 1
        return dict(last_closed_at=seconds(clocks[pair]), timeframe=frame, requested=count)
    first, second = H.refresh_data(view, fetch), H.refresh_data(view, fetch)
    check('held_coin_market_data_is_refreshed_each_cycle', [seconds(1), seconds(2)],
          [first[0]['value']['last_closed_at'], second[0]['value']['last_closed_at']])
    # This is a synthetic cross-sectional dependency contract, not a claim that
    # the actual QF13 30-member source/worker has been loaded or verified here.
    sol, ada, bnb = 'SOL/USDT:USDT', 'ADA/USDT:USDT', 'BNB/USDT:USDT'
    cross = rule(name='legacy-cross-section', pairs=(BTC, ETH, sol))
    cross['data_requirements'] = [dict(pair=bnb, timeframe='4h', startup_candles=32)]
    cross_state = H.bind_original_trade(H.new_state('fixture-account'), original, cross,
                                       original_binding_sha256='6' * 64)
    fresh_only = rule(name='new-ada', pairs=(ada,), hold=1, lookback=2)
    _, cross_state = H.adopt(cross_state, target(1, [('ACTIVE', fresh_only)]), now=seconds(1))
    cross_view = H.execution_view(cross_state, [original], now=seconds(1))
    calls = []
    def capture(pair, frame, count):
        calls.append((pair, frame, count))
        return len(calls)
    H.refresh_data(cross_view, capture)
    first_cycle = list(calls)
    H.refresh_data(cross_view, capture)
    check('legacy_exit_keeps_unheld_cross_section_members_and_informative_stream',
          [(ada, '1h', 4), (bnb, '4h', 32), (BTC, '1h', 10), (ETH, '1h', 10), (sol, '1h', 10)],
          first_cycle)
    check('all_original_exit_dependencies_refresh_on_each_later_cycle', first_cycle, calls[len(first_cycle):])
    def failed_new(pair, frame, count):
        if pair == ETH:
            raise OSError('synthetic_stream_unavailable')
        return dict(last_closed_at=seconds(4))
    refreshed = H.refresh_data(view, failed_new)
    check('new_stream_failure_does_not_skip_legacy_refresh_or_duration_exit',
          ['READ', 'UNAVAILABLE', 'historical_return_duration'],
          [refreshed[0]['status'], refreshed[1]['status'], routed(4)])

    _, expired = H.adopt(migrated, dict(change, revision=3, expires_at=seconds(2)), now=seconds(3))
    expired_view = H.execution_view(expired, [original], now=seconds(3))
    check('expired_target_stops_entries_but_preserves_original_exit', [0, 1],
          [len(expired_view['entries']), len(expired_view['exits'])])
    check('expired_high_revision_prevents_older_reviving_target', 'STALE', H.adopt(expired, change, now=seconds(3))[0])
    check('exact_target_duplicate_is_idempotent', 'DUPLICATE', H.adopt(migrated, change, now=seconds(1))[0])
    conflict = deepcopy(change); conflict['quantities'][ETH] = '0.004'
    check('same_revision_different_contents_conflict', 'CONFLICT', H.adopt(migrated, conflict, now=seconds(1))[0])
    future = dict(change, revision=4, as_of=seconds(2))
    check('future_target_does_not_advance_watermark', ['FUTURE', 2],
          (lambda result: [result[0], result[1]['target']['revision']])(H.adopt(migrated, future, now=seconds(1))))

    _, omitted = H.adopt(migrated, target(4, [('ACTIVE', new)]), now=seconds(1))
    check('omitting_legacy_rule_keeps_its_owner_and_data', [1, [BTC, ETH]],
          (lambda v: [len(v['exits']), [r['pair'] for r in v['data_requests']]])(
              H.execution_view(omitted, [original], now=seconds(1))))
    same_coin = rule(pairs=(BTC,), hold=1, lookback=2)
    _, overlap = H.adopt(migrated, target(4, [('ACTIVE', same_coin), ('ACTIVE', new)]), now=seconds(1))
    overlap_view = H.execution_view(overlap, [original], now=seconds(1))
    check('legacy_same_coin_is_temporary_adapter_conflict_not_global_flat_gate', [[BTC], [ETH]],
          [overlap_view['entries'][0]['blocked_pairs'], overlap_view['entries'][1]['pairs']])
    closed = dict(original, is_open=False)
    after_close = H.execution_view(overlap, [closed], now=seconds(1))
    check('legacy_same_coin_released_after_actual_close', [BTC], after_close['entries'][0]['pairs'])

    unknown = deepcopy(migrated); unknown['owners'].clear()
    unknown_view = H.execution_view(unknown, [original], now=seconds(1))
    check('unknown_owner_is_not_relabelled_and_other_new_coin_remains_eligible', [1, 0, [ETH], {}],
          [len(unknown_view['unknown_owners']), len(unknown_view['exits']),
           unknown_view['entries'][0]['pairs'], unknown['owners']])
    corrupted = deepcopy(migrated)
    corrupted['rules'][H.rule_digest(old)]['parameters']['hold_hours'] = 1
    corruption_view = H.execution_view(corrupted, [original], now=seconds(1))
    check('mutated_old_rule_is_not_replaced_by_active_rule', [1, [ETH]],
          [len(corruption_view['unknown_owners']), corruption_view['entries'][0]['pairs']])
    changed_identity = dict(original, enter_tag='new-tag')
    check('trade_tag_mutation_detected_without_rewriting_other_pairs', [1, [ETH]],
          (lambda v: [len(v['unknown_owners']), v['entries'][0]['pairs']])(
              H.execution_view(migrated, [changed_identity], now=seconds(1))))
    rejects('known_legacy_cannot_be_rebound_to_new_version', 'original_owner_conflict',
            lambda: H.bind_original_trade(migrated, original, same_coin, original_binding_sha256='3' * 64))
    rejects('known_legacy_cannot_be_relabelled_target_native', 'original_owner_conflict',
            lambda: H.bind_target_trade(migrated, original, target_rules_policy_sha256=POLICY,
                                        original_binding_sha256='3' * 64))

    # An explicit already-verified policy can retire a legacy position earlier;
    # removing it from the target is not implicitly that separate instruction.
    policy = dict(trade_key=H.trade_key(original), owner_rule_sha256=H.rule_digest(old),
                  action='EXIT', policy_sha256='4' * 64, reason='signed-risk-exit')
    risk_view = H.execution_view(migrated, [original], now=seconds(1), verified_exit_policies=[policy])
    check('explicit_verified_exit_policy_can_override_legacy_duration', 'signed-risk-exit',
          H.dispatch_exit(risk_view['exits'][0], original,
            original_exit=lambda *_: 'WRONG_ORIGINAL_CALLBACK', policy_exit=lambda p, t: p['reason']))

    native = trade(18, ETH)
    target_state = H.bind_target_trade(migrated, native, target_rules_policy_sha256=POLICY,
                                     original_binding_sha256='5' * 64)
    _, target_retired = H.adopt(target_state, target(4, [('RETIRED', new)], quantities={ETH: '0'}), now=seconds(1))
    target_view = H.execution_view(target_retired, [native], now=seconds(1))
    position = target_view['target_positions'][0]
    planned = plan(planner, pair=ETH, quantity=position['target_quantity'], valid=position['target_valid'])
    check('target_native_retirement_keeps_approved_zero_target_semantics', [0, 'REDUCE', '-0.004'],
          [len(target_view['exits']), planned['action'], planned['order_quantity']])
    _, target_add = H.adopt(target_state, target(5, [('ACTIVE', new)], quantities={ETH: '0.006'}), now=seconds(1))
    target_add_view = H.execution_view(target_add, [native], now=seconds(1))
    planned = plan(planner, pair=ETH, quantity=target_add_view['target_positions'][0]['target_quantity'])
    check('target_native_same_coin_not_permanently_blocked_by_legacy_adapter', [[ETH], 'OPEN_OR_ADD', '0.002'],
          [target_add_view['entries'][0]['pairs'], planned['action'], planned['order_quantity']])
    added = deepcopy(native)
    added['entry_order_ids'].append('original-order-1008')
    added['amount'] = '0.006'
    appended_view = H.execution_view(target_add, [added], now=seconds(1))
    check('same_coin_actual_second_entry_order_preserves_target_owner_and_route',
          [0, 1, target_add['owners'][H.trade_key(native)]],
          [len(appended_view['unknown_owners']), len(appended_view['target_positions']),
           H.bind_target_trade(target_add, added, target_rules_policy_sha256=POLICY,
                               original_binding_sha256='5' * 64)['owners'][H.trade_key(native)]])
    missing_birth = dict(added, entry_order_ids=['original-order-1008'])
    check('new_order_cannot_replace_or_hide_original_birth_order', 1,
          len(H.execution_view(target_add, [missing_birth], now=seconds(1))['unknown_owners']))

    # Reopen actual SQLite state; no new production DB or writer is proposed.
    with tempfile.TemporaryDirectory(prefix='qf-r55-held-') as temporary:
        path = Path(temporary) / 'existing_book_fixture.sqlite3'
        with sqlite3.connect(path) as connection:
            connection.execute('CREATE TABLE state (id INTEGER PRIMARY KEY, body TEXT NOT NULL)')
            connection.execute('INSERT INTO state VALUES (1, ?)', (H.canonical(migrated),))
        with sqlite3.connect(path) as connection:
            restored = json.loads(connection.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
        check('sqlite_reopen_preserves_rule_owner_target_and_data_union', view,
              H.execution_view(restored, [original], now=seconds(1)))
        check('restart_duplicate_target_no_new_owner_or_trade', ['DUPLICATE', migrated['owners']],
              (lambda result: [result[0], result[1]['owners']])(H.adopt(restored, change, now=seconds(1))))
    check('caller_native_trade_record_was_never_mutated', original_before, original)
    callback_objects = []
    H.dispatch_exit(route, original, original_exit=lambda s, t: callback_objects.append(t is original))
    check('exit_callback_receives_same_original_trade_object', [True], callback_objects)


def main():
    global H
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate-root', type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument('--main-source', type=Path, required=True)
    parser.add_argument('--planner', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    module_path = args.candidate_root.resolve()/'executor/held_rule_adoption.py'
    spec = importlib.util.spec_from_file_location('held_rule_adoption_candidate', module_path)
    H = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(H)
    env, planner = load_originals(args.main_source, args.planner)
    exercise(env, planner)
    result = dict(scope='offline legacy ownership compatibility; not production acceptance',
        main_sha=MAIN_SHA, main_source_sha256=MAIN_SOURCE_SHA256,
        pr1027_sha=PR1027_SHA, planner_sha256=PLANNER_SHA256,
        adapter_sha256=hashlib.sha256(Path(H.__file__).read_bytes()).hexdigest(),
        cases_passed=sum(case['passed'] for case in CASES), cases_total=len(CASES),
        venue_calls=0, native_freqtrade_worker_executed=False, cases=CASES)
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'}, indent=2))
    for case in CASES:
        if not case['passed']:
            print(json.dumps(case, ensure_ascii=False))
    raise SystemExit(0 if result['cases_passed'] == result['cases_total'] else 1)


if __name__ == '__main__':
    main()
