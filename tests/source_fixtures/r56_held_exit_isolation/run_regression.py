"""Reproduce the two-position failures reviewed on PR1056, without a venue.

The fixtures are synthetic. This proves fault isolation, not Freqtrade loading,
production adoption, a real signal, an actual fill, or policy authentication.
"""
from copy import deepcopy
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json


BTC, ETH = 'BTC/USDT:USDT', 'ETH/USDT:USDT'


def fixture(h):
    rule = dict(rule_id='original', source_sha256='1' * 64,
        parameters=dict(stoploss=-0.05), pairs=[BTC, ETH], timeframe='1h',
        startup_candles=24, starts_at=0, expires_at=100)
    trades = [dict(id=i, run_id='original-writer', package_sha256='2' * 64,
        pair=pair, is_short=False, open_date='2026-12-03T00:00:00Z',
        enter_tag='original-entry', birth_entry_order_ids=[f'order-{i}'],
        entry_order_ids=[f'order-{i}'], timeframe=60, is_open=True, amount='0.01')
        for i, pair in enumerate([BTC, ETH], start=1)]
    state = h.new_state('synthetic-original-account')
    for trade in trades:
        state = h.bind_original_trade(state, trade, rule, original_binding_sha256='3' * 64)
    policy = dict(trade_key=h.trade_key(trades[0]), owner_rule_sha256=h.rule_digest(rule),
        action='EXIT', policy_sha256='4' * 64)
    return state, trades, policy


def exercise(h):
    cases = []

    def run(name, mutate, expected_modes, *, policy_errors=0, unknown=0, data_errors=0):
        state, trades, policy = fixture(h)
        policies = mutate(state, trades, policy)
        before = deepcopy((state, trades, policies))
        expected = dict(modes=expected_modes, policy_errors=policy_errors,
                        unknown=unknown, data_errors=data_errors, unchanged=True)
        try:
            view = h.execution_view(state, trades, now=10, verified_exit_policies=policies)
            actual = dict(modes={r['identity']['pair']: r['mode'] for r in view['exits']},
                policy_errors=len(view.get('policy_errors', [])),
                unknown=len(view['unknown_owners']), data_errors=len(view.get('data_errors', [])),
                unchanged=(state, trades, policies) == before)
        except Exception as exc:
            actual = dict(exception=type(exc).__name__, reason=str(exc),
                          unchanged=(state, trades, policies) == before)
        cases.append(dict(case=name, expected=expected, actual=actual, passed=expected == actual))

    both = {BTC: 'ORIGINAL_EXIT', ETH: 'ORIGINAL_EXIT'}
    run('baseline_two_original_exits', lambda s,t,p: [], both)
    run('owner_mismatch_preserves_both_original_exits',
        lambda s,t,p: [dict(p, owner_rule_sha256='5' * 64)], both, policy_errors=1)
    run('bad_policy_pin_preserves_both_original_exits',
        lambda s,t,p: [dict(p, policy_sha256='invalid')], both, policy_errors=1)
    run('duplicate_policy_rejects_replacement_and_preserves_both_exits',
        lambda s,t,p: [p, dict(p, policy_sha256='6' * 64)], both, policy_errors=1)

    def invalid_frame(state, trades, policy):
        trades[0]['timeframe'] = 'invalid'
        return []
    run('bad_trade_timeframe_only_isolates_affected_trade', invalid_frame,
        {ETH: 'ORIGINAL_EXIT'}, unknown=1, data_errors=1)
    run('valid_override_is_still_used_for_its_trade', lambda s,t,p: [p],
        {BTC: 'VERIFIED_POLICY_EXIT', ETH: 'ORIGINAL_EXIT'})

    def mixed(state, trades, policy):
        second = dict(policy, trade_key=h.trade_key(trades[1]), policy_sha256='7' * 64)
        return [dict(policy, policy_sha256='invalid'), second]
    run('bad_policy_does_not_drop_other_verified_override', mixed,
        {BTC: 'ORIGINAL_EXIT', ETH: 'VERIFIED_POLICY_EXIT'}, policy_errors=1)

    def missing_owner(state, trades, policy):
        del state['owners'][h.trade_key(trades[0])]
        return []
    run('unknown_owner_does_not_invent_exit_or_suppress_other_exit', missing_owner,
        {ETH: 'ORIGINAL_EXIT'}, unknown=1)

    def missing_key(state, trades, policy):
        del trades[0]['run_id']
        return []
    run('bad_trade_key_is_local_and_keeps_other_exit', missing_key,
        {ETH: 'ORIGINAL_EXIT'}, unknown=1)
    run('malformed_policy_without_trade_does_not_remove_proven_exits',
        lambda s,t,p: [None], both, policy_errors=1)
    run('valid_then_invalid_policy_cannot_authorize_replacement',
        lambda s,t,p: [p, dict(p, policy_sha256='invalid')], both, policy_errors=1)
    run('invalid_then_valid_policy_cannot_authorize_replacement',
        lambda s,t,p: [dict(p, policy_sha256='invalid'), p], both, policy_errors=1)
    return cases


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--module', type=Path,
        default=Path(__file__).resolve().parents[3] / 'executor/held_rule_adoption.py')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('candidate', args.module)
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    cases = exercise(h)
    result = dict(scope='synthetic two-position fault isolation; no production consumer',
        module_sha256=hashlib.sha256(args.module.read_bytes()).hexdigest(),
        test_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        passed=sum(c['passed'] for c in cases), total=len(cases), venue_calls=0, cases=cases)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k:v for k,v in result.items() if k != 'cases'}, indent=2))
    for case in cases:
        if not case['passed']:
            print(json.dumps(case, ensure_ascii=False))
    raise SystemExit(0 if result['passed'] == result['total'] else 1)


if __name__ == '__main__':
    main()
