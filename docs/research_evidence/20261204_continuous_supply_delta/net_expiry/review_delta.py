#!/usr/bin/env python3
"""Review the expiry fix at #1064 558ef957 using its exact functions.

python review_delta.py --source-root /path/to/558ef957-checkout --output /tmp/delta.json
Controls: held expired target stays; missing expired exposure must not be reopened.
Counterexample: a filled expired target blocks a different valid rule's approved add.
Synthetic quantities; no SDK or live order.
"""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import probe as frozen_probe

HEAD = '558ef957f72d2caea61347d485494deed89df3a4'
NET_BLOB = 'bd03b4bfda15c6b77c1ebdc259776ce401d00e56'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    frozen_probe.PINS['executor/live_net_targets.py'] = NET_BLOB
    extract = frozen_probe.extract
    common = dict(datetime=datetime, timezone=timezone, Decimal=Decimal,
                  InvalidOperation=InvalidOperation, json=json, hashlib=hashlib, re=re)
    gate = dict(common)
    provenance = [extract(args.source_root, 'executor/account_gate_v1.py',
                          ['GateError', 'need', 'number', 'encoded', 'digest', 'stamp'], gate)]
    contract = dict(common)
    provenance.append(extract(args.source_root, 'producer/contract_v1.py', ['ContractError', 'utc'], contract))
    venue = dict(common)
    provenance.append(extract(args.source_root, 'executor/live_venue_v1.py',
                              ['ReadError', 'number', 'pair', 'reconcile'], venue))
    net = dict(common, ZERO=Decimal(0), digest=gate['digest'], number=gate['number'],
               pair=venue['pair'], reconcile=venue['reconcile'],
               ContractError=contract['ContractError'], utc=contract['utc'])
    provenance.append(extract(args.source_root, 'executor/live_net_targets.py',
                              ['_require', '_quantity', '_sum_targets',
                               'apply_rule_decision', 'reconcile_rule_targets'], net))
    apply, reconcile, digest, stamp = net['apply_rule_decision'], net['reconcile_rule_targets'], gate['digest'], gate['stamp']
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    symbol, a, b, writer, run = 'ETH/USDT:USDT', 'a' * 64, 'b' * 64, 'c' * 64, 'live-' + '0' * 32
    def member(package, until):
        return dict(package_sha256=package, strategy_sha256=package, params_sha256='d' * 64,
                    config_fragment_sha256='e' * 64, pairs=[symbol],
                    source_at=stamp(now - timedelta(days=1)), expires_at=stamp(until))
    revision = dict(schema_version=1, writer_run_id=run, writer_package_sha256=writer,
                    revision=1, staged_at=stamp(now),
                    rules=[member(a, now + timedelta(hours=1, seconds=30)), member(b, now + timedelta(days=1))])
    def receipt(at, selected=None):
        members = [m for m in revision['rules'] if contract['utc'](m['expires_at']) > at]
        rules = [dict(package_sha256=m['package_sha256'], source_sha256=m['strategy_sha256'],
                      params_sha256=m['params_sha256'], config_sha256=m['config_fragment_sha256'],
                      signals={symbol: dict(entry='long' if m['package_sha256'] == selected else None,
                                            exit_long=False, exit_short=False)}) for m in members]
        until = min([at + timedelta(seconds=60)] + [contract['utc'](m['expires_at']) for m in members])
        body = dict(schema_version=1, run_id=run, writer_package_sha256=writer, revision=1,
                    revision_sha256=digest(revision), boundary=stamp(at), valid_until=stamp(until), rules=rules)
        return dict(body, decision_sha256=digest(body))
    first = apply(revision, receipt(now, a), {a: {symbol: '1'}}, None, now=now)
    after = now + timedelta(hours=2)
    held = apply(revision, receipt(after), {}, first, now=after)
    snapshot = {'trades': [dict(id=1, pair=symbol, is_open=True, is_short=False)],
                'orders': [dict(ft_trade_id=1, ft_pair=symbol, order_id='11', ft_is_open=False,
                                ft_order_side='buy', filled='1')]}
    venue_state = dict(modes_ok=True, quantities={symbol: '1'}, open_orders=[])
    held_plan = reconcile(held, snapshot, venue_state, target_trade_ids={1}, unknown_pairs=set())
    assert held['targets'][symbol] == '1' and held['retired_packages'] == []
    assert held_plan[symbol]['state'] == 'AT_TARGET'
    flat_plan = reconcile(held, {'trades': [], 'orders': []},
                          dict(modes_ok=True, quantities={}, open_orders=[]),
                          target_trade_ids=set(), unknown_pairs=set())
    assert flat_plan[symbol]['state'] == 'WAIT_RULE_ENTRY_AUTHORITY'
    later = now + timedelta(hours=3)
    joined = apply(revision, receipt(later, b), {b: {symbol: '1'}}, held, now=later)
    add_plan = reconcile(joined, snapshot, venue_state, target_trade_ids={1}, unknown_pairs=set())
    assert joined['contributions'] == {a: {symbol: '1'}, b: {symbol: '1'}}
    assert joined['targets'][symbol] == '2' and add_plan[symbol]['residual_quantity'] == '1'
    assert add_plan[symbol]['state'] == 'WAIT_RULE_ENTRY_AUTHORITY'
    # Separate, fully hashed synthetic control: A also remains valid. This is
    # not permission to extend any real signed rule or modify a bound receipt.
    revision['rules'][0]['expires_at'] = stamp(now + timedelta(days=1))
    live_first = apply(revision, receipt(now, a), {a: {symbol: '1'}}, None, now=now)
    live_held = apply(revision, receipt(after), {}, live_first, now=after)
    live_joined = apply(revision, receipt(later, b), {b: {symbol: '1'}}, live_held, now=later)
    assert live_joined['contributions'] == joined['contributions']
    live_plan = reconcile(live_joined, snapshot, venue_state, target_trade_ids={1}, unknown_pairs=set())
    assert live_plan[symbol]['state'] == 'ADD'
    result = dict(scope='SYNTHETIC_EXACT_FUNCTION_DELTA_REVIEW_NOT_FIELD_TRADE', source_head=HEAD,
                  source_provenance=provenance,
                  old_close_counterexample='FIXED_FOR_THE_TESTED_CASE',
                  held_after_expiry=held_plan, missing_expired_exposure=flat_plan,
                  approved_new_rule_contributions=joined, valid_B_add=add_plan, all_valid_control=live_plan,
                  counterexample='Expired A is already fully held; B has fresh signal and approved quantity. +1 belongs to B, but A expiry blocks the whole same-symbol add.',
                  required_distinction='Preserve original exits and disallow resurrecting expired unmet exposure, while allowing separately authorized new rule delta after original allocation and reconciliation.',
                  limitation='The pure planner consumes approved sizes. Actual authorization, rule ownership, Root integration, SDK, venue creates and real fees were not exercised.')
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('source_head', 'old_close_counterexample', 'held_after_expiry',
                                            'missing_expired_exposure', 'valid_B_add', 'all_valid_control')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
