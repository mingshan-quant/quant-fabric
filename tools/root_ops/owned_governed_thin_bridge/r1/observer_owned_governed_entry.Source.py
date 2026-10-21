"""One finite original governed program, using the existing RUN/ingestion owner.

This is a new Source adapter, not the original c6e/f657 bridge. No scheduler,
task input, command input, grant issuance, fallback lane or cloud epilogue.
The original CLI loader and a separately approved measurement wrapper are
required. No business function is called while importing these definitions.
"""
import ast
import builtins
import copy
import hashlib
import json
import os
import re
import socket
import symtable
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
ENTRY_REL = '04_reports/r19-owned-governed-thin-bridge-source-r1/observer_owned_governed_entry.py'
PROFILE_REL = '11_packages/research_supply/run-source-341b36e4f95b64cd95fc8a971c63151d5b9cb221b9a4248526b47f2403b93ae7/profile.json'
PROFILE_SHA = '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6'
ORIGINAL_REL = '10_scripts/observer_candidate_bridge.py'
ORIGINAL_SHA = 'c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77'
ORIGINAL_BYTES = 260981
MAIN_REF = {'path': '06_services/cloud-hub-api/main.py', 'sha256': 'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'}
HELPERS = ('parse_ts', 'worker_version_tuple', 'active_hot_lane', 'read_json_file',
           'worker_resource_gate', 'validate_regime_adx_task',
           'validate_data_backfill_task', 'trusted_program_capacity_budget')
INGESTION = {'source': 'observer_candidate_bridge_v2', 'protect_hot': True,
             'dry_run': False, 'payload_label': 'observer_candidate_bridge_in_process',
             'write_evidence': True}


class ScopeWait(ValueError):
    """No currently qualified allocation; no historical fallback permitted."""


def need(ok, code):
    if not ok:
        raise ValueError('owned_governed_bridge:' + code)


def strict_object(raw):
    def unique(items):
        value = {}
        for key, item in items:
            need(key not in value, 'DUPLICATE_JSON')
            value[key] = item
        return value
    value = json.loads(raw, object_pairs_hook=unique,
                       parse_constant=lambda _: need(False, 'NONFINITE_JSON'))
    need(type(value) is dict, 'JSON_OBJECT')
    return value


def qualified_sources():
    """Fixed import/Source qualification only; no live program or task call."""
    need(os.geteuid() == 0 and socket.gethostname() == 'cloud-hub-01', 'ROOT_OWNER')
    import research_deterministic_grant as g
    import research_program_controller as controller
    import safe_task_ingestion as ingestion
    import hypothesis_execution_gate as hypothesis
    import worker_dispatch_gate as gate
    import topology_policy as topology
    from qf_typed_migration_r2 import loaded
    for module in (g, controller, ingestion, hypothesis, gate, topology):
        loaded.module(module)
    own = g.physical(ROOT, ENTRY_REL)
    need(Path(__file__) == own, 'FIXED_ENTRY_PATH')
    pin = globals().get('_QF_VERIFIED_SOURCE_SHA')
    need(type(pin) is str and re.fullmatch('[0-9a-f]{64}', pin) and
         hashlib.sha256(g.raw_file(own, 65536)).hexdigest() == pin, 'VERIFIED_ENTRY')
    profile_raw = g.raw_file(g.physical(ROOT, PROFILE_REL), 131072)
    need(hashlib.sha256(profile_raw).hexdigest() == PROFILE_SHA, 'PROFILE_WHOLE')
    profile = strict_object(profile_raw)
    g.run_profile_contract(profile, profile['profiles']['control'])
    import research_run_profile as loader
    loader.verify(ROOT, profile, profile['profiles']['control'])
    main_raw = g.raw_file(g.physical(ROOT, MAIN_REF['path']), 524288)
    need(hashlib.sha256(main_raw).hexdigest() == MAIN_REF['sha256'], 'MAIN_SOURCE_WHOLE')
    return g, controller, ingestion, hypothesis, gate, topology, pin


def context():
    """Read the actual live original authority; no caller-supplied facts."""
    g, controller, ingestion, hypothesis, gate, topology, pin = qualified_sources()
    try:
        scope_ref, scope = g.delegation(ROOT)
    except ValueError as error:
        raise ScopeWait('CURRENT_SCOPE_UNAVAILABLE') from error
    if not (scope.get('schema_version') == g.RUN_ISSUER_SCHEMA and
         scope['consumer_load_profile'] == {'path': PROFILE_REL, 'sha256': PROFILE_SHA} and
         scope['consumer_owners'] == {'main': MAIN_REF,
             'observer_candidate_bridge': {'path': ENTRY_REL, 'sha256': pin}}):
        raise ScopeWait('SCOPE_OWNER_PROFILE')
    registry = g.decode(g.raw_file(g.physical(ROOT, g.REGISTRY), 16777216))
    pointer = registry.get('development_supply') or {}
    if pointer.get('enabled') is not True:
        raise ScopeWait('CURRENT_SUPPLY_DISABLED')
    policy = g.obj(ROOT, {key: pointer[key] for key in ('path', 'sha256')})
    if not (policy.get('schema_version') == g.SCHEMA and policy.get('delegation') == scope_ref and
         policy.get('revocation_generation') == scope['revocation_generation'] and
         type(policy.get('catalog')) is list and len(policy['catalog']) == 1):
        raise ScopeWait('SAME_FINITE_CURRENT_POLICY')
    try:
        plan = g.verify_policy(ROOT, policy, registry)
    except ValueError as error:
        raise ScopeWait('CURRENT_POLICY_UNAVAILABLE') from error
    active = [row for row in registry.get('programs', []) if row.get('enabled')]
    need(len(active) == 1, 'ONE_ACTIVE_PROGRAM')
    program = g.obj(ROOT, {key: active[0][key] for key in ('path', 'sha256')})
    need(program.get('deterministic_grant') == plan['receipt']['policy'] and
         len(program.get('trials') or []) == 1 and
         program.get('execution_task_type', 'freqtrade_min_backtest') == 'freqtrade_min_backtest' and
         program.get('budget') == {'max_executions': 1, 'max_task_seconds': 300},
         'CURRENT_SINGLE_OWNED_PROGRAM')
    controller.validate_program(program, datetime.now(timezone.utc))
    return g, controller, ingestion, hypothesis, gate, topology, program


def original_helpers(g, gate, topology):
    """Compile only eight exact original helpers; optional imports never load."""
    path = g.physical(ROOT, ORIGINAL_REL)
    raw = g.raw_file(path, 524288)
    need(len(raw) == ORIGINAL_BYTES and hashlib.sha256(raw).hexdigest() == ORIGINAL_SHA,
         'ORIGINAL_SOURCE_WHOLE')
    tree = ast.parse(raw, filename=str(path))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    need(set(HELPERS) <= set(functions), 'ORIGINAL_HELPER_SET')
    nodes = [functions[name] for name in HELPERS]
    # Original globals below have the same definitions/values. All project
    # functions come from qualified RUN modules or the exact selected body.
    namespace = {'__name__': 'owned_governed_original_helper_cut', '__file__': str(path),
        'datetime': datetime, 'timezone': timezone, 'json': json, 'os': os, 're': re,
        'LEDGER': str(ROOT/'14_ledgers'), 'HOT_LANE_STATE': str(ROOT/'14_ledgers/asset_hot_lane_state.json'),
        'WORKER_MANIFEST': str(ROOT/'11_packages/local-worker-client_windows_v1_manifest.json'),
        'DEFAULT_HOT_ASSET': 'BNB/USDT:USDT',
        'ACTIVE_WORKER_DEFAULT': (topology.active_worker_nodes() or ('local-01',))[0],
        'evaluate_worker_dispatch': gate.evaluate_worker_dispatch}
    selection = ast.Module(body=nodes, type_ignores=[])
    table = symtable.symtable(ast.unparse(selection), str(path), 'exec')
    referenced = set()
    def visit(item):
        referenced.update(symbol.get_name() for symbol in item.get_symbols()
                          if symbol.is_global() and symbol.is_referenced())
        for child in item.get_children():
            visit(child)
    visit(table)
    need(not referenced - set(namespace) - set(HELPERS) - set(dir(builtins)), 'ORIGINAL_GLOBALS')
    exec(compile(selection, str(path), 'exec', dont_inherit=True), namespace)
    return namespace


def hot_lane(g, helpers):
    """Preserve the original independent HOT gate; malformed state holds."""
    path = g.physical(ROOT, '14_ledgers/asset_hot_lane_state.json')
    try:
        raw = g.raw_file(path, 1048576)
    except FileNotFoundError:
        return bool(helpers['active_hot_lane']())
    value = strict_object(raw)
    need('active' not in value or type(value['active']) is bool, 'HOT_STATE_UNKNOWN')
    first_active = False
    if value.get('active'):
        expires = helpers['parse_ts'](value.get('expires_at'))
        need(expires is not None and expires.tzinfo is not None, 'HOT_EXPIRY_UNKNOWN')
        first_active = expires > datetime.now(timezone.utc)
    # A second original read is deliberate. A concurrent change may hold the
    # action; protect_hot is also retained at the original ingestion boundary.
    return first_active or bool(helpers['active_hot_lane']())


def guarded_governed_candidate(candidate, controller, program):
    """New finite adapter for the original build_task governed branch3577."""
    need(type(candidate) is dict and candidate.get('candidate') == 'governed_research_program' and
         candidate.get('program_id') == program['program_id'], 'FIXED_CANDIDATE')
    planned = candidate.get('planned_task') or {}
    controller.validate_registered_task(planned)
    params = planned.get('params') or {}
    need(planned.get('task_type') == 'freqtrade_min_backtest' and
         planned.get('source_metric') == 'governed_research_program' and
         planned.get('target_node') == 'local-01' and
         params.get('research_program_id') == program['program_id'] and
         (params.get('source_revision') or {}).get('schema') == 'r19_owned_worker_leaf_execution_contract_v2' and
         params.get('research_only') is True and params.get('live_forbidden') is True and
         params.get('dry_run_forbidden') is True and params.get('require_trade_cashflows') is True and
         type(planned.get('task_id')) is str and len(planned['task_id']) <= 180 and
         len(json.dumps(planned, ensure_ascii=True).encode()) <= 1024**2,
         'FIXED_OWNED_TASK')
    return planned


def run():
    g, controller, ingestion, hypothesis, gate, topology, program = context()
    helpers = original_helpers(g, gate, topology)
    if hot_lane(g, helpers):
        return {'status': 'WAIT_ACTIVE_HOT_LANE', 'task_write': False}
    # This original function replays canonical history and accepted evidence.
    # It also writes its original status projection; this is not a pureRO mode.
    candidate = controller.observer_candidate()
    if candidate is None:
        return {'status': 'STATUS_FIRST_NO_CURRENT_ADMISSIBLE_TASK', 'task_write': False}
    task = guarded_governed_candidate(candidate, controller, program)
    pre_emit = hypothesis.annotate_task(task)
    need(type(pre_emit) is dict and pre_emit.get('status') == 'PASS', 'PRE_EMIT_HYPOTHESIS')
    for name in ('validate_regime_adx_task', 'validate_data_backfill_task'):
        valid, errors = helpers[name](task)
        need(valid is True and not errors, 'ORIGINAL_SCHEMA_GUARD')
    # A single governed handler has original priority96 and no competing pool.
    # Its frozen task priority is retained; nothing is promoted or reprioritized.
    capabilities = list(task.get('required_capabilities') or [])
    risk = str(task.get('task_risk_class') or
               gate.classify_task_risk(task['task_type'], task.get('params') or {})).upper()
    allowed, observation = helpers['worker_resource_gate']('local-01',
        required_capabilities=capabilities, required_version=task.get('require_worker_version'),
        task_risk_class=risk)
    if not allowed:
        return {'status': 'WAIT_FINAL_ORIGINAL_WORKER_RESOURCE_GATE', 'task_write': False}
    capacity = helpers['trusted_program_capacity_budget']([task])
    need(capacity == {'requested_bytes': 132*1024**2, 'requested_inodes': 256}, 'ORIGINAL_CAPACITY')
    if hot_lane(g, helpers):
        return {'status': 'WAIT_ACTIVE_HOT_LANE', 'task_write': False}
    result = ingestion.ingest_tasks([task], capacity_budget=capacity, **INGESTION)
    manifest = result.get('manifest') or {}
    need(manifest.get('dry_run') is False and
         manifest.get('task_ledger_owner') == 'v8_canonical_kernel' and
         not manifest.get('errors') and not manifest.get('post_write_confirmation_errors'),
         'INGESTION_OR_CONFIRMATION_HOLD_STATUS_FIRST')
    ids = [row.get('task_id') for row in manifest.get('ingested') or []]
    if not ids:
        skipped = manifest.get('skipped') or []
        need(len(skipped) == 1 and skipped[0].get('task_id') == task['task_id'] and
             skipped[0].get('reason') == 'task_id_seen', 'NO_CONFIRMED_INGESTION')
        return {'status': 'STATUS_FIRST_ALREADY_PRESENT', 'task_write': False,
                'task_id': task['task_id'], 'research_consumed': False}
    confirms = manifest.get('post_write_confirmations') or []
    need(ids == [task['task_id']] and len(confirms) == 1 and confirms[0].get('ok') is True and
         confirms[0].get('task_id') == task['task_id'] and
         type(manifest.get('canonical_transaction')) is dict, 'EXACT_CONFIRMED_TASK')
    return {'status': 'ORIGINAL_CANONICAL_TASK_INGESTED_NOT_CLAIMED_OR_CONSUMED',
            'task_id': task['task_id'], 'task_write': True, 'research_consumed': False,
            'evidence_path': str(result.get('evidence_path') or ''),
            'canonical_transaction': manifest['canonical_transaction']}


def main():
    need(sys.argv[1:] in ([], ['--source-check']), 'NO_CALLER_ARGS')
    if sys.argv[1:] == ['--source-check']:
        need('main' not in sys.modules, 'SOURCE_CHECK_FRESH_MAIN_CACHE')
        g, controller, ingestion, hypothesis, gate, topology, pin = qualified_sources()
        original_helpers(g, gate, topology)
        need('main' not in sys.modules, 'SOURCE_CHECK_MAIN_NOT_IMPORTED')
        print(json.dumps({'status': 'SOURCE_QUALIFIED_NO_LIVE_SCOPE_OR_TASK_CALL',
                          'task_write': False, 'runtime_research_permission': False,
                          'main_Source_whole_checked_not_imported': True}, sort_keys=True))
        return 0
    try:
        value = run()
    except ScopeWait as error:
        # Preserve original cause in the original redirected private stream.
        # WAIT is an explicit no-task state, never success/consumption evidence.
        traceback.print_exception(error, file=sys.stderr)
        value = {'status': 'WAIT_CURRENT_QUALIFIED_SCOPE_OR_POLICY',
                 'reason': str(error), 'task_write': False}
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)
    need(len(raw.encode()) <= 8192, 'PUBLIC_RESULT_BOUND')
    print(raw)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
