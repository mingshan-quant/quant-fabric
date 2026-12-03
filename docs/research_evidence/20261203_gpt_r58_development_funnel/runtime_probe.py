#!/usr/bin/env python3
"""R58 exact-source counterexamples; isolated, no venue, no account or key access.

Extracts unmodified function ASTs from a frozen checkout. Only dependencies before
the rejected branch are small synthetic fixtures; no order-creation seam succeeds.
This is not an SDK/production adoption test.
"""
import argparse
import ast
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys
import types

PINS = {
    'executor/account_native_root.py': '0f2ec8f290db09e8d1c26296ad21b29178246aa5',
    'executor/account_native_client.py': 'cb411ee80e07112e53d17cd4ddc0fd1a961d38c5',
    'executor/freqtrade_bootstrap.py': '80010c7b8bc36fc6a8615127daef5727a8f3322e',
    'executor/native_test_rotation.py': 'ebfeeea6ea54841dd15e24f613b4d3e16af36b47',
}

class Rejected(Exception):
    pass

def need(ok, why):
    if not ok:
        raise Rejected(why)

def utc(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace('Z', '+00:00'))

def canonical_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def load_function(root, path, name, globs):
    raw = (root / path).read_bytes()
    # apply_patch's local text export may append one LF to an original ending LF.
    candidates = (raw, raw[:-1]) if raw.endswith(b'\n\n') else (raw,)
    for source in candidates:
        blob = hashlib.sha1(b'blob ' + str(len(source)).encode() + b'\0' + source).hexdigest()
        if blob == PINS[path]:
            break
    else:
        raise AssertionError(f'wrong source {path}: {blob}')
    tree = ast.parse(source, filename=path)
    selected = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(selected) == 1, (path, name)
    node = copy.deepcopy(selected[0])
    node.decorator_list = []
    module = ast.Module(body=[node], type_ignores=[])
    namespace = dict(globs)
    exec(compile(module, path, 'exec'), namespace)
    return namespace[name]

def run(root):
    checks = []
    def check(name, condition, **evidence):
        assert condition, (name, evidence)
        checks.append(dict(check=name, result='PASS', **evidence))
    def rejects(name, fn, reason):
        try:
            fn()
        except Rejected as error:
            check(name, str(error) == reason, reason=str(error))
        else:
            raise AssertionError(name + ': unexpectedly passed')

    now = datetime(2026, 12, 3, 10, 15, tzinfo=timezone.utc)
    engine = {'image': 'synthetic-exact-same-engine'}
    profile = {'engine': engine}
    scope = {'run_id': 'A', 'package_sha256': 'a' * 64}
    def record(mode, rid, package, roi=0.1):
        config = dict(scope, run_id=rid, package_sha256=package)
        return dict(mode=mode, run_id=rid, package_sha256=package,
                    receipt_id=rid, expires_at='2026-12-10T00:00:00Z',
                    strategy_class='SameClass', freqtrade_version_required='2026.11',
                    execution_profile=profile, account_execution_role='ORIGINAL_STRATEGY',
                    params_mode='OFFICIAL_SIDECAR', account_gate_scope=config,
                    account_gate_config_sha256=canonical_digest(config), roi=roi,
                    native_prepared_files={'account_gate_config.json': canonical_digest(config)})
    calls = []
    writer, source = record('LIVE', 'A', 'a' * 64), record('LIVE', 'B', 'b' * 64)
    consumer = types.SimpleNamespace(_authoritative=lambda value: value)
    def prepare(package, **kwargs):
        calls.append(kwargs)
        return source
    consumer.prepare = prepare
    owner = types.SimpleNamespace(consumer=consumer, record=writer, clock=lambda: now,
                                  incident=None, cfg={})
    select = load_function(root, 'executor/account_native_root.py', 'select_equivalent_entry',
                           dict(need=need, utc=utc, hub_engine_for=lambda version: engine,
                                is_dynamic=lambda cfg: False, digest=canonical_digest))
    rejects('same_class_LIVE_rejected', lambda: select(owner, source), 'held_TEST_entry_source_ineligible')
    check('selector_asks_DRYRUN_preparation', calls == [{'now': now, 'execution_mode': 'DRYRUN'}], calls=str(calls))
    writer, source = record('DRYRUN', 'A', 'a' * 64), record('DRYRUN', 'B', 'b' * 64, roi=0.0)
    owner.record = writer
    rejects('same_class_TEST_changed_exit_recipe_rejected', lambda: select(owner, source), 'held_TEST_entry_recipe_changed')

    predispatch = load_function(root, 'executor/account_native_client.py', 'predispatch', dict(need=need, utc=utc))
    worker = types.SimpleNamespace(expected=lambda *a, **kw: {}, row=lambda *a: None,
                                   environment='LIVE', binding={'run_id': 'A'})
    replacement = {'writer_run_id': 'A', 'selected_at': '2026-12-03T10:00:00Z',
                   'expires_at': '2026-12-10T00:00:00Z'}
    rejects('LIVE_worker_rejects_TEST_handoff_source',
            lambda: predispatch(worker, None, client_id='qf-test', slot=now,
                                pair='BTC/USDT:USDT', entry_source=replacement),
            'account_entry_source_signal_window')

    # Module imports are inert fixtures only; validate_order is the exact function.
    package = types.ModuleType('executor')
    policy = types.ModuleType('executor.position_policy')
    policy.is_dynamic, policy.LEGACY_POLICY = lambda binding: True, {}
    package.position_policy = policy
    sys.modules['executor'] = package
    sys.modules['executor.position_policy'] = policy
    switch = {'enabled': True, 'schema_version': 1, 'source_commit': 'source',
              'run_id': 'A', 'package_sha256': 'a' * 64}
    binding = dict(switch, mode='LIVE', account_gate_scope={'source_commit': 'source'})
    guard = types.SimpleNamespace(binding=binding, control=Path('/never-accessed/control.json'))
    validate = load_function(root, 'executor/freqtrade_bootstrap.py', 'validate_order',
                             {'read_json': lambda path: switch})
    result = validate(guard, {'initial_order': False})
    check('LIVE_add_still_rejected_after_valid_switch', result == (False, 'position_addition_not_enabled'), result_value=result)

    globals_ = dict(Decimal=Decimal, re=re, datetime=datetime, timezone=timezone, timedelta=timedelta, need=need)
    timestamp = load_function(root, 'executor/native_test_rotation.py', 'timestamp', globals_)
    due = load_function(root, 'executor/native_test_rotation.py', 'due', dict(globals_, timestamp=timestamp))
    snap = {'trades': [{'is_open': True}], 'orders': [], 'completed_rounds': 3}
    check('expiry_does_not_force_close_held', due(snap, now.isoformat(), now, '2026-12-01T00:00:00Z') is None)
    snap['trades'] = []
    check('flat_three_completed_rotates_without_72h', due(snap, now.isoformat(), now) == 'THREE_CLOSED_TRADES')
    snap['completed_rounds'] = 0
    check('flat_expired_rotates_without_72h', due(snap, now.isoformat(), now, '2026-12-01T00:00:00Z') == 'EXPIRED_PACKAGE_FLAT')
    check('flat_not_automatically_immediate_before_due', due(snap, now.isoformat(), now) is None)

    rank = load_function(root, 'executor/native_test_rotation.py', 'rank_evidence', globals_)
    high_net = {'double_cost': {'profit_total_abs': '100'}, 'walk_forward': [{'metrics': {'profit_total_abs': 1}}] * 4}
    more_positive_folds = {'double_cost': {'profit_total_abs': '10'}, 'walk_forward': [{'metrics': {'profit_total_abs': 1}}] * 5}
    check('current_rank_is_fold_count_before_net', rank(more_positive_folds) > rank(high_net),
          low_net_rank=str(rank(more_positive_folds)), high_net_rank=str(rank(high_net)))

    # Synthetic turnover arithmetic, not an instruction to trade or live PnL.
    held, target, fee = Decimal('100'), Decimal('100'), Decimal('0.001')
    direct = abs(target - held) * fee
    via_flat = (abs(held) + abs(target)) * fee
    check('forced_flat_not_cost_minimal_when_target_unchanged', direct == 0 and via_flat == Decimal('.2'),
          synthetic_direct_fee=str(direct), synthetic_flat_then_open_fee=str(via_flat))
    return {'status': 'PASS', 'checks': checks, 'count': len(checks),
            'baseline': '25e028f08be389aaa9bd9f0a2354fb02833223fa', 'source_git_blobs': PINS,
            'scope': 'Exact source function branches plus synthetic turnover; no SDK/venue/production adoption',
            'seams': ['Consumer authoritatives/prepare: synthetic same-class records',
                      'engine equality/digest/policy: synthetic before rejection',
                      'owner switch reader: valid synthetic LIVE switch',
                      'Worker expected/row: no prior synthetic request; rejection precedes SQL',
                      'holding/target turnover example: synthetic, not observed portfolio']}

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-root', type=Path, default=Path(__file__).with_name('runtime_source'))
    args = parser.parse_args()
    print(json.dumps(run(args.source_root), ensure_ascii=False, indent=2))
