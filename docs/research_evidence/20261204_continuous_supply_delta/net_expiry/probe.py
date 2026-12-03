#!/usr/bin/env python3
"""Reproduce expired entry authority clearing a still-held rule target.

Runs exact AST functions from frozen PR #1064 dfa8634a, no exchange or SDK.
python probe.py --source-root /path/to/dfa8634a-checkout --output /tmp/net-expiry.json
Synthetic account and signals; not a field event or full runtime validation.
"""
import argparse
import ast
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re

HEAD = 'dfa8634a169e063d0608b2a73a28a7afcb5fd0a4'
PINS = {
    'executor/live_net_targets.py': '3faedab55a053df39ca23fd68816b46884b939b8',
    'executor/account_gate_v1.py': '8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74',
    'executor/live_venue_v1.py': 'dd3278634810fe6c21e24574242885ebfd82ebeb',
    'producer/contract_v1.py': 'c1009887f741ed4d14d51fffb59137952e2da50b',
}


def extract(source_root, path, names, namespace):
    raw = (source_root / path).read_bytes()
    blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    if blob != PINS[path]:
        raise ValueError(f'Source blob changed: {path}: {blob}')
    tree = ast.parse(raw)
    selected = [node for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    if {node.name for node in selected} != set(names):
        raise ValueError('Missing frozen functions')
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), path, 'exec'), namespace)
    return {'path': path, 'git_blob': blob, 'sha256': hashlib.sha256(raw).hexdigest(),
            'functions': sorted(names)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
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
    apply, reconcile = net['apply_rule_decision'], net['reconcile_rule_targets']
    digest, stamp = gate['digest'], gate['stamp']
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    pair, a, b = 'ETH/USDT:USDT', 'a' * 64, 'b' * 64
    writer, run = 'c' * 64, 'live-' + '0' * 32

    def member(package, until):
        return dict(package_sha256=package, strategy_sha256=package, params_sha256='d' * 64,
                    config_fragment_sha256='e' * 64, pairs=[pair],
                    source_at=stamp(now - timedelta(days=1)), expires_at=stamp(until))

    revision = dict(schema_version=1, writer_run_id=run, writer_package_sha256=writer,
                    revision=1, staged_at=stamp(now),
                    rules=[member(a, now + timedelta(hours=1, seconds=30)),
                           member(b, now + timedelta(days=1))])

    def receipt(at, entry_a=False):
        eligible = [m for m in revision['rules'] if contract['utc'](m['expires_at']) > at]
        rules = [dict(package_sha256=m['package_sha256'], source_sha256=m['strategy_sha256'],
                      params_sha256=m['params_sha256'], config_sha256=m['config_fragment_sha256'],
                      signals={pair: dict(entry='long' if entry_a and m['package_sha256'] == a else None,
                                          exit_long=False, exit_short=False)}) for m in eligible]
        until = min([at + timedelta(seconds=60)] + [contract['utc'](m['expires_at']) for m in eligible])
        body = dict(schema_version=1, run_id=run, writer_package_sha256=writer, revision=1,
                    revision_sha256=digest(revision), boundary=stamp(at), valid_until=stamp(until), rules=rules)
        return dict(body, decision_sha256=digest(body))

    first = apply(revision, receipt(now, True), {a: {pair: '1'}}, None, now=now)
    before = now + timedelta(hours=1)
    held = apply(revision, receipt(before), {}, first, now=before)
    after = now + timedelta(hours=2)
    expired = apply(revision, receipt(after), {}, held, now=after)
    snapshot = {'trades': [dict(id=1, pair=pair, is_open=True, is_short=False)],
                'orders': [dict(ft_trade_id=1, ft_pair=pair, order_id='11', ft_is_open=False,
                                ft_order_side='buy', filled='1')]}
    venue_state = dict(modes_ok=True, quantities={pair: '1'}, open_orders=[])
    prior_plan = reconcile(held, snapshot, venue_state, target_trade_ids={1}, unknown_pairs=set())
    next_plan = reconcile(expired, snapshot, venue_state, target_trade_ids={1}, unknown_pairs=set())
    assert first['targets'][pair] == held['targets'][pair] == '1'
    assert prior_plan[pair]['state'] == 'AT_TARGET'
    assert expired['targets'][pair] == '0' and expired['retired_packages'] == [a]
    assert next_plan[pair]['state'] == 'CLOSE' and next_plan[pair]['residual_quantity'] == '-1'
    output = dict(scope='SYNTHETIC_EXACT_FUNCTION_COUNTEREXAMPLE_NOT_FIELD_TRADE', source_head=HEAD,
                  source_provenance=provenance,
                  fact='Entry expiry alone changes an unchanged rule revision from AT_TARGET to CLOSE.',
                  exit_signals_seen=False, revision_changed=False, initial=first,
                  before_expiry=held, before_plan=prior_plan,
                  after_expiry=expired, after_plan=next_plan,
                  expected_under_S31='Close new entry authority; keep the existing target until original exit or separately authorized retirement.',
                  limitation='No SDK, Root integration, venue create, live position or fee was exercised.')
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: output[key] for key in ('scope', 'source_head', 'fact', 'exit_signals_seen',
                                                   'revision_changed', 'before_plan', 'after_plan')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
