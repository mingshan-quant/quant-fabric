#!/usr/bin/env python3
"""Offline original-method probe for an expired held member during pool revision.

No services, credentials, exchange requests, or production state. Original AST
nodes are compiled unchanged from pinned source. Admission and writer-slot
seams deliberately return success, so the unconditional member expiry check
is tested even under the most permissive prior checks. This is not a full-chain
signature/adoption test and cannot establish production readiness.
"""
import argparse
import ast
import builtins
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
from types import SimpleNamespace, ModuleType

ROOT = Path(__file__).resolve().parent
CANDIDATE = ROOT / 'candidate'
SHA = '94b25b822461b875253eb9ea39634a8f5d076861'
LATEST_SHA = '7f9bc6e49d530c0870bcef159f66b0466bb6771f'
COMMON_PINS = {
    'executor/account_native_client.py': 'cafa5506e2d08aef30a912585f8272419534cdd2',
    'executor/execution_environment.py': 'a83c22bf9ce5054b32873614964fc4f1f625057d',
    'executor/live_first_entry_v1.py': 'b40894511c0b1030dfcd878c9bd93bbc3ecd0f3f',
    'executor/position_policy.py': '1e2c5c796e064d3e5f025623caf3e2aaf82a62ac',
    'producer/contract_v1.py': 'c1009887f741ed4d14d51fffb59137952e2da50b',
}
PINSETS = {
    SHA: {**COMMON_PINS,
          'executor/live_account_v1.py': '65c96ed8374ca44f75d0f7c6626942e80df38184',
          'executor/live_net_targets.py': '172dcbd2ef2931300bb03e5abb82a3c336e7ea4b',
          'executor/account_gate_v1.py': '782c1ad4317e84692ccb8f9b0ddb3b493b7081cf'},
    LATEST_SHA: {**COMMON_PINS,
                 'executor/live_account_v1.py': '11f5718033a4a88ce356d70f3b6cde07c3d943a5',
                 'executor/live_net_targets.py': 'd8195886df50338bb5663861ab3e94e8d4f09c19',
                 'executor/account_gate_v1.py': 'd7ff77f95b18923ec5eb879d14a5617ee77b0803'},
}
PAIR = 'ETH/USDT:USDT'
A, B, WRITER = 'a' * 64, 'b' * 64, 'c' * 64
RUN = 'live-' + 'd' * 32
NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


def original_namespace(path, names, namespace, *, class_name=None):
    tree = ast.parse(path.read_text(), filename=str(path))
    body = tree.body
    if class_name:
        body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name).body
    chosen = [n for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    assert {n.name for n in chosen} == set(names), (path, names)
    exec(compile(ast.Module(body=chosen, type_ignores=[]), str(path), 'exec'), namespace)
    return {n.name: namespace[n.name] for n in chosen}


def pins(source_root, source_ref):
    expected = PINSETS[source_ref]
    result = {}
    for relative, wanted in expected.items():
        raw = (source_root / relative).read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if blob != wanted:
            raise ValueError('FROZEN_SOURCE_MISMATCH:' + relative + ':expected=' + wanted + ':actual=' + blob)
        result[relative] = {'git_blob_sha': blob, 'sha256': hashlib.sha256(raw).hexdigest()}
    return result


def original_constants(path, names, namespace):
    tree = ast.parse(path.read_text(), filename=str(path))
    selected = [node for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id in names for target in node.targets)]
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), namespace)
    assert set(names) <= namespace.keys()


def run(source_root=None, source_ref=SHA):
    source_root = Path(source_root or (CANDIDATE if source_ref == SHA else ROOT/'candidate_latest')).resolve()
    source_pins = pins(source_root, source_ref)  # Reject changed sources before compiling anything.
    contract = {'re': re, 'datetime': datetime, 'timezone': timezone,
                'json': json, 'hashlib': hashlib, 'SAFE_INT': 2**53-1}
    original_namespace(source_root / 'producer/contract_v1.py',
                       ['ContractError', 'utc', 'sha256', '_valid_string', 'validate_subset',
                        'canonical', '_pairs', '_forbid_number', '_safe_integer', 'strict_json'], contract)
    ContractError = contract['ContractError']
    gate = dict(Decimal=Decimal, InvalidOperation=InvalidOperation, json=json,
                hashlib=hashlib, re=re, datetime=datetime, timezone=timezone)
    original_namespace(source_root / 'executor/account_gate_v1.py',
                       ['GateError', 'need', 'number', 'encoded', 'digest', 'stamp'], gate)
    digest, encoded, stamp = (gate[name] for name in ['digest', 'encoded', 'stamp'])
    ns = dict(gate, **{'ContractError': ContractError, 'utc': contract['utc'],
                      'sha256': contract['sha256'], 'Path': Path, 'os': os, 'stat': stat,
                      'strict_json': contract['strict_json'], 'canonical': contract['canonical'],
                      'LIVE_SOURCE_BYTES': 4_000_000, 'RULE_SOURCE_BYTES': 1_000_000})
    policy = {'fixture': 'SAME_ALREADY_VERIFIED_POLICY'}
    ns['policy_for'] = lambda scope: policy
    original_namespace(source_root / 'executor/execution_environment.py', ['entry_deadline'], ns)
    ns['ordinary_slot'] = lambda consumer, record, connection: None
    io_ns = dict(ns, Blocked=ContractError, MAX_MESSAGE_BYTES=16384, tempfile=tempfile)
    ns.update(original_namespace(source_root / 'executor/account_native_client.py',
                                ['need', 'read_fixed_bytes', 'atomic_bytes'], io_ns))
    constants = {}
    original_constants(source_root/'executor/live_first_entry_v1.py',
                       ['HOLDOUT', 'DEVELOPMENT', 'EVALUATED_MINIMUM', 'RENEWAL'], constants)
    original_constants(source_root/'executor/position_policy.py', ['MINIMUM_ENTRY_SIZING'], constants)
    target_ns = dict(gate, ContractError=ContractError, utc=contract['utc'], ZERO=Decimal(0))
    target_names = ['_require', '_quantity', '_sum_targets', 'apply_rule_decision']
    if source_ref == LATEST_SHA:
        target_names.extend(['validation_weights', '_validation_sizes'])
    original_namespace(source_root/'executor/live_net_targets.py', target_names, target_ns)
    modules = {}
    for name, values in [('executor.live_net_targets', target_ns),
                         ('executor.live_first_entry_v1', constants),
                         ('executor.position_policy', constants)]:
        module = ModuleType(name)
        module.__dict__.update(values)
        modules[name] = module
    def pinned_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name in modules and level == 0:
            return modules[name]
        return builtins.__import__(name, globals, locals, fromlist, level)
    ns['__builtins__'] = {**vars(builtins), '__import__': pinned_import}
    methods = original_namespace(source_root / 'executor/live_account_v1.py',
        ['stage_rule_revision', '_rule_member', '_stage_rule_sources', '_stage_rule_input_file'],
        ns, class_name='LiveAccountRoot')
    ProbeRoot = type('OriginalStageRoot', (), methods)
    apply = target_ns['apply_rule_decision']

    with tempfile.TemporaryDirectory(prefix='qf-expired-revision-') as temporary:
        base = Path(temporary).resolve()
        (base / 'control').mkdir()
        db = sqlite3.connect(base / 'consumer.sqlite3')
        db.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, status TEXT, record TEXT)')
        scope = dict(environment='LIVE', exchange='binance', account_id='offline-fixture',
                     credentials_file='NOT_OPENED', credentials_identity='NOT_OPENED',
                     live_switch_file='NOT_OPENED', source_commit='e' * 40,
                     entry_sizing=constants['MINIMUM_ENTRY_SIZING'])
        writer = dict(run_id=RUN, package_sha256=WRITER, account_gate_scope=scope,
                      execution_profile={'engine': 'SAME_VERIFIED_ENGINE'})
        db.execute('INSERT INTO runs VALUES(?,?,?)', (WRITER, 'RUNNING', encoded(writer)))
        db.commit()
        now = [NOW]
        def selected(package, **kwargs):
            expiry = NOW + timedelta(minutes=1 if package == A else 60)
            files = {'strategy.py': ('class Rule' + package[0].upper() + ': pass\n').encode(),
                     'params.json': b'{}',
                     'config_fragment.json': encoded({'pairs': [PAIR], 'timeframe': '1m'}).encode()}
            manifest = dict(producer_id='offline-fixture', strategy_class='Rule' + package[0].upper(),
                            generated_at=stamp(NOW - timedelta(minutes=1)), expires_at=stamp(expiry))
            record = dict(mode='LIVE', package_sha256=package, account_gate_scope=scope,
                          execution_profile=writer['execution_profile'], producer_id=manifest['producer_id'],
                          strategy_class=manifest['strategy_class'], expires_at=manifest['expires_at'],
                          pairs=[PAIR], strategy_sha256=contract['sha256'](files['strategy.py']),
                          params_sha256=contract['sha256'](files['params.json']), params_mode='DEFAULTS')
            return record, manifest, files, {'kind': constants['HOLDOUT']}
        consumer = SimpleNamespace(_authoritative=lambda record: record,
            _verified_live_selection=lambda connection, package, **kwargs: selected(package, **kwargs))
        @contextmanager
        def tx():
            with db:
                yield db
        root = ProbeRoot()
        root.consumer, root.record, root.cfg = consumer, writer, scope
        root.gate = SimpleNamespace(tx=tx, scope='same-account', policy=policy)
        root.clock, root.base, root.owner = lambda: now[0], base, os.geteuid()
        revision1 = root.stage_rule_revision([A], expected_previous=None)
        now[0] = NOW + timedelta(minutes=2)
        kept_error = None
        try:
            root.stage_rule_revision([A, B], expected_previous=revision1['revision_sha256'])
        except ContractError as error:
            kept_error = str(error)
        assert kept_error == 'live_rule_signed_member_binding', kept_error
        count_after_refusal = db.execute('SELECT count(*) FROM live_rule_revisions').fetchone()[0]
        assert count_after_refusal == 1
        revision2 = root.stage_rule_revision([B], expected_previous=revision1['revision_sha256'])
        assert revision2['revision'] == 2
        first = {k: v for k, v in revision1.items() if k != 'revision_sha256'}
        second = {k: v for k, v in revision2.items() if k != 'revision_sha256'}
        def receipt(revision, at, entry=None):
            rules = [dict(package_sha256=member['package_sha256'], source_sha256=member['strategy_sha256'],
                          params_sha256=member['params_sha256'], config_sha256=member['config_fragment_sha256'],
                          signals={PAIR: dict(entry=entry, exit_long=False, exit_short=False)})
                     for member in revision['rules'] if contract['utc'](member['expires_at']) > at]
            body = dict(schema_version=1, run_id=RUN, writer_package_sha256=WRITER,
                        revision=revision['revision'], revision_sha256=digest(revision),
                        boundary=stamp(at), valid_until=stamp(at+timedelta(seconds=30)), rules=rules)
            return dict(body, decision_sha256=digest(body))
        weighted = 'validation_weights' in first
        initial_extra = {'validation_envelopes': {PAIR: '10'}} if weighted else {}
        later_extra = {'validation_envelopes': {}} if weighted else {}
        old_target = apply(first, receipt(first, NOW, 'long'), {A: {PAIR: '10'}}, None, now=NOW, **initial_extra)
        retained = apply(first, receipt(first, now[0]), {}, old_target, now=now[0], **later_extra)
        replaced = apply(second, receipt(second, now[0]), {}, old_target, now=now[0], **later_extra)
        assert retained['contributions'][A] == {PAIR: '10'}
        assert retained['targets'][PAIR] == '10' and retained['retired_packages'] == []
        assert A not in replaced['contributions'] and replaced['targets'][PAIR] == '0'
        assert replaced['retired_packages'] == [A]
        return {
            'scope': 'OFFLINE_UNMODIFIED_ORIGINAL_METHODS_WITH_PERMISSIVE_ADMISSION_AND_SLOT_FIXTURES',
            'commit': source_ref, 'source_pins': source_pins,
            'minimum_validation_weights_branch_exercised': weighted,
            'fixed_clock': stamp(NOW), 'changed_clock': stamp(now[0]),
            'old_member_expires_at': stamp(NOW+timedelta(minutes=1)),
            'original_revision': revision1['revision_sha256'],
            'keep_expired_A_add_valid_B': {'error': kept_error, 'committed_revision_count': count_after_refusal},
            'publish_only_valid_B': {'state': 'STAGED', 'revision': revision2['revision'],
                                    'sha256': revision2['revision_sha256']},
            'same_original_revision_after_A_expiry': {'target': retained['targets'][PAIR],
                                                     'retired_packages': retained['retired_packages']},
            'new_revision_omitting_A': {'target': replaced['targets'][PAIR],
                                      'retired_packages': replaced['retired_packages']},
            'counterexample': 'Cannot retain expired A in a new rule revision even with all upstream admission checks passing; excluding A changes its desired contribution to zero without an A exit signal.',
            'limits': ['Raw desired target is not an exchange fill or proof of actual force close.',
                       'No fixture claims adoption, authorization, signature validation, or current exposure.',
                       'Original entry_deadline function is used; the fixture has no shorter admission expiry.'],
            'pass': True,
        }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, help='Frozen checkout or source export; all eight source blobs must match.')
    parser.add_argument('--source-ref', choices=list(PINSETS), default=SHA)
    parser.add_argument('--output', type=Path, help='Output JSON; defaults beside this script, separated by source revision.')
    args = parser.parse_args()
    try:
        result = run(args.source_root, args.source_ref)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    output = args.output or ROOT / ('probe_expired_revision.result.json' if args.source_ref == SHA
                                   else 'probe_expired_revision.' + args.source_ref[:7] + '.result.json')
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
