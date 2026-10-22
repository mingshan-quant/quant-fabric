"""One finite original governed program, using the existing RUN/ingestion owner.

This is a new Source adapter, not the original c6e/f657 bridge. No scheduler,
task input, command input, grant issuance, fallback lane or cloud epilogue.
The original CLI loader and a separately approved measurement wrapper are
required. No business function is called while importing these definitions.
"""
import copy
import hashlib
import json
import os
import re
import socket
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
ENTRY_REL = '04_reports/r19-held-claim-owned-governed-thin-run102-r25/observer_owned_governed_entry.py'
PROFILE_REL = '11_packages/research_supply/run-source-82eabb9cb6513ff0c572dced7af2c12e34ff4e95cf23b8856f968af87758a84d/profile.json'
PROFILE_SHA = 'a194925f4e51f49d7ecb12670e7c95c39f7c2afaee39ece4def7c89fbfe13349'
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


# Build-extracted exact original helper Source; covered by this entry whole pin.
ORIGINAL_HELPERS_SOURCE = 'def parse_ts(value):\n    try:\n        return datetime.fromisoformat(str(value or \'\').replace(\'Z\', \'+00:00\'))\n    except Exception:\n        return None\n\n\ndef worker_version_tuple(value):\n    parts = [int(part) for part in re.findall(r\'\\d+\', str(value or \'\'))]\n    return tuple((parts + [0, 0, 0, 0])[:4])\n\n\ndef active_hot_lane():\n    state = read_json_file(HOT_LANE_STATE, {}) or {}\n    if not isinstance(state, dict) or not state.get(\'active\'):\n        return {}\n    expires = parse_ts(state.get(\'expires_at\'))\n    if expires and expires <= datetime.now(timezone.utc):\n        return {}\n    return state\n\n\ndef read_json_file(path, default=None):\n    try:\n        if not os.path.exists(path):\n            return default\n        with open(path, encoding=\'utf-8\') as f:\n            return json.load(f)\n    except Exception:\n        return default\n\n\ndef worker_resource_gate(\n    node_id,\n    required_capability=None,\n    required_capabilities=None,\n    required_version=None,\n    task_risk_class=None,\n):\n    state = read_json_file(f\'{LEDGER}/latest_node_state.json\', {}) or {}\n    worker = ((state.get(\'workers\') or {}).get(node_id) or {})\n    if not worker:\n        return False, {\n            \'node_id\': node_id,\n            \'reason\': f\'{node_id} state missing\',\n            \'source\': f\'{LEDGER}/latest_node_state.json\',\n        }\n    required = set(required_capabilities or [])\n    if required_capability:\n        required.add(required_capability)\n    dispatch_gate = evaluate_worker_dispatch(\n        node_id,\n        required_capabilities=sorted(required),\n        required_version=required_version,\n        require_idle=True,\n        task_risk_class=task_risk_class,\n    )\n    cpu = worker.get(\'cpu_percent\')\n    mem_total = worker.get(\'memory_gb\')\n    mem_used = worker.get(\'memory_used_gb\')\n    disk_free = worker.get(\'disk_free_gb\')\n    current_task = str(worker.get(\'current_task\') or \'\')\n    heartbeat_age = dispatch_gate.get(\'canonical_runtime_age_seconds\')\n    manifest = read_json_file(WORKER_MANIFEST, {}) or {}\n    package_hash = str(worker.get(\'package_hash\') or \'\')\n    manifest_hash = str(manifest.get(\'package_hash\') or \'\')\n    capabilities = set(worker.get(\'capabilities\') or [])\n    missing_capabilities = sorted(required - capabilities)\n    worker_version = str(worker.get(\'worker_version\') or \'\')\n    version_ok = (\n        not required_version\n        or worker_version_tuple(worker_version)\n        >= worker_version_tuple(required_version)\n    )\n    try:\n        mem_avail = float(mem_total) - float(mem_used)\n    except Exception:\n        mem_avail = None\n    ok = bool(dispatch_gate.get(\'dispatch_eligible\'))\n    reasons = list(dispatch_gate.get(\'blockers\') or [])\n    try:\n        if cpu is not None and float(cpu) > 75:\n            ok = False; reasons.append(f\'cpu_high:{cpu}\')\n    except Exception:\n        pass\n    if mem_avail is not None and mem_avail < 2.0:\n        ok = False; reasons.append(f\'mem_avail_low:{mem_avail:.2f}GB\')\n    try:\n        if disk_free is not None and float(disk_free) < 20:\n            ok = False; reasons.append(f\'disk_free_low:{disk_free}\')\n    except Exception:\n        pass\n    return ok, {\n        \'node_id\': node_id,\n        \'cpu_percent\': cpu,\n        \'memory_gb\': mem_total,\n        \'memory_used_gb\': mem_used,\n        \'memory_available_gb_estimate\': mem_avail,\n        \'disk_free_gb\': disk_free,\n        \'current_task\': current_task,\n        \'heartbeat_age_seconds\': heartbeat_age,\n        \'worker_package_hash\': package_hash,\n        \'manifest_package_hash\': manifest_hash,\n        \'worker_version\': worker_version,\n        \'required_worker_version\': required_version,\n        \'worker_version_match\': version_ok,\n        \'required_capability\': required_capability,\n        \'required_capabilities\': sorted(required),\n        \'missing_capabilities\': missing_capabilities,\n        \'required_capability_present\': (\n            required_capability in capabilities\n            if required_capability\n            else None\n        ),\n        \'administrator_recovery_required\': \'administrator_recovery_required\' in reasons,\n        \'worker_runtime_blockers\': dispatch_gate.get(\'blockers\') or [],\n        \'dispatch_eligible\': ok,\n        \'dispatch_gate\': dispatch_gate,\n        \'reasons\': reasons,\n        \'source\': f\'{LEDGER}/latest_node_state.json\',\n    }\n\n\ndef validate_regime_adx_task(task):\n    """Dependency-free guard matching bnb_regime_adx_mtf_task_v1.schema.json."""\n    if task.get(\'source_metric\') not in {\n        \'bnb_entry_regime_adx_mtf\',\n        \'bnb_entry_regime_adx_mtf_repair\',\n        \'bnb_entry_regime_fee_aware\',\n        \'bnb_strategy_family_radar\',\n    }:\n        return True, []\n    errors = []\n    params = task.get(\'params\') if isinstance(task.get(\'params\'), dict) else {}\n    if task.get(\'task_type\') != \'freqtrade_parameter_matrix\':\n        errors.append(\'task_type\')\n    if task.get(\'target_node\') != ACTIVE_WORKER_DEFAULT:\n        errors.append(\'target_node\')\n    if params.get(\'pair\') != DEFAULT_HOT_ASSET:\n        errors.append(\'pair\')\n    if (\n        task.get(\'source_metric\') != \'bnb_strategy_family_radar\'\n        and params.get(\'timeframe\') != \'15m\'\n    ):\n        errors.append(\'timeframe\')\n    if (\n        task.get(\'source_metric\') == \'bnb_strategy_family_radar\'\n        and params.get(\'timeframe\') not in {\'15m\', \'1h\'}\n    ):\n        errors.append(\'timeframe\')\n    if task.get(\'source_metric\') == \'bnb_entry_regime_fee_aware\':\n        expected_axis = \'entry_regime_fee_aware_v1\'\n    elif task.get(\'source_metric\') == \'bnb_strategy_family_radar\':\n        expected_axis = {\n            \'discovery\': \'strategy_family_radar_discovery_v1\',\n            \'sample_expansion\': (\n                \'strategy_family_radar_sample_expansion_v1\'\n            ),\n            \'full_coverage_recheck\': (\n                \'strategy_family_radar_full_coverage_v1\'\n            ),\n            \'oos_validation\': \'strategy_family_radar_oos_v1\',\n            \'temporal_robustness\': (\n                \'strategy_family_temporal_robustness_v1\'\n            ),\n            \'temporal_exit_attribution\': (\n                \'strategy_family_radar_temporal_exit_attribution_v1\'\n            ),\n            \'temporal_regime_selector\': (\n                \'strategy_family_temporal_regime_selector_v1\'\n            ),\n        }.get(params.get(\'radar_stage\'))\n    else:\n        expected_axis = \'entry_regime_adx_mtf_v1\'\n    if params.get(\'research_axis\') != expected_axis:\n        errors.append(\'research_axis\')\n    for key in (\'research_only\', \'live_forbidden\', \'deploy_forbidden\', \'dry_run_forbidden\'):\n        if params.get(key) is not True:\n            errors.append(key)\n    parameter_sets = params.get(\'parameter_sets\')\n    expected_count = (\n        len(parameter_sets or [])\n        if task.get(\'source_metric\') == \'bnb_strategy_family_radar\'\n        and params.get(\'radar_stage\') in {\n            \'sample_expansion\',\n            \'full_coverage_recheck\',\n            \'oos_validation\',\n            \'temporal_robustness\',\n            \'temporal_exit_attribution\',\n            \'temporal_regime_selector\',\n        }\n        else 6\n        if task.get(\'source_metric\') == \'bnb_strategy_family_radar\'\n        else 4\n    )\n    if (\n        not isinstance(parameter_sets, list)\n        or not parameter_sets\n        or len(parameter_sets) != expected_count\n    ):\n        errors.append(\'parameter_sets\')\n    else:\n        identifiers = [\n            str(item.get(\'parameter_set_id\') or \'\')\n            for item in parameter_sets\n        ]\n        if len(identifiers) != len(set(identifiers)) or any(\n            not value for value in identifiers\n        ):\n            errors.append(\'parameter_set_ids\')\n    return not errors, errors\n\n\ndef validate_data_backfill_task(task):\n    """Dependency-free guard matching bnb_data_backfill_historical_task_v1."""\n    if task.get(\'source_metric\') != \'data_backfill_historical\':\n        return True, []\n    errors = []\n    params = task.get(\'params\') if isinstance(task.get(\'params\'), dict) else {}\n    if task.get(\'task_type\') != \'freqtrade_download_sample_data\':\n        errors.append(\'task_type\')\n    if task.get(\'target_node\') != ACTIVE_WORKER_DEFAULT:\n        errors.append(\'target_node\')\n    if int(params.get(\'priority\') or 0) < 90:\n        errors.append(\'priority\')\n    if params.get(\'pair\') != DEFAULT_HOT_ASSET:\n        errors.append(\'pair\')\n    if params.get(\'market_type\') != \'futures\':\n        errors.append(\'market_type\')\n    if set(params.get(\'timeframes\') or []) != {\'1h\', \'4h\'}:\n        errors.append(\'timeframes\')\n    expected_ranges = {\n        \'1h\': {\'start_date\': \'2025-06-01\', \'end_date\': \'2025-12-22\'},\n        \'4h\': {\'start_date\': \'2025-05-15\', \'end_date\': \'2026-04-21\'},\n    }\n    if params.get(\'historical_ranges\') != expected_ranges:\n        errors.append(\'historical_ranges\')\n    if params.get(\'backfill_mode\') != \'historical_prepend\':\n        errors.append(\'backfill_mode\')\n    if params.get(\'check_only\') is not False:\n        errors.append(\'check_only\')\n    for key in (\n        \'research_only\',\n        \'live_forbidden\',\n        \'deploy_forbidden\',\n        \'dry_run_forbidden\',\n    ):\n        if params.get(key) is not True:\n            errors.append(key)\n    if not re.fullmatch(r\'[0-9a-f]{64}\', str(\n        params.get(\'coverage_fingerprint\') or \'\'\n    )):\n        errors.append(\'coverage_fingerprint\')\n    if len(str(params.get(\'dedup_key\') or \'\')) < 24:\n        errors.append(\'dedup_key\')\n    return not errors, errors\n\n\ndef trusted_program_capacity_budget(tasks):\n    # Two bounded evidence copies plus receipt overhead, only for frozen programs.\n    if len(tasks) != 1:\n        return None\n    task = tasks[0]\n    params = task.get(\'params\') or {}\n    if not params.get(\'research_program_id\'):\n        return None\n    from research_program_controller import validate_registered_task\n    validate_registered_task(task)\n    if (task.get(\'task_type\') != \'freqtrade_min_backtest\' or task.get(\'target_node\') != \'local-01\'\n            or params.get(\'require_trade_cashflows\') is not True\n            or params.get(\'research_only\') is not True\n            or task.get(\'source_metric\') != \'governed_research_program\'\n            or len(json.dumps(task, ensure_ascii=True).encode(\'utf-8\')) > 1024**2):\n        raise ValueError(\'frozen_program_capacity_envelope_mismatch\')\n    return {\'requested_bytes\': 132*1024**2, \'requested_inodes\': 256}\n'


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


def fixed_path_default_module(actual, loaded):
    """Two exact original modules; no generic Name/literal evaluator change.

    Every declared function still runs the original complete function checker.
    Only its exact final not_a_fixed_literal refusal for the build-listed Path
    default case has this additional fixed binding proof. No body is skipped.
    """
    from qf_typed_migration_r2 import native_source
    specifications = {
        'research_program_controller': (
            '813b9aa7e288caf042eb6dec792b039a98e93ba56b2ca60a075f5079b9893434',
            'ROOT', {'resolve':0, 'build_task':0, 'validate_registered_task':0,
                'admission_guard':0, 'registered_contract_paths':0, 'canonical_program_rows':0,
                'compatibility_parent':0, 'program_runtime':0, 'observed_program_evidence':0,
                '_program_runtime':0, '_resource_admission_baseline':0}),
        'worker_dispatch_gate': (
            'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87',
            'DEFAULT_ROOT', {'evaluate_worker_dispatch':4}),
    }
    need(actual.__name__ in specifications, 'FIXED_PATH_DEFAULT_MODULE_SET')
    pin, root_name, root_positions = specifications[actual.__name__]
    path = ROOT/Path(PROFILE_REL).parent/'runtime'/(actual.__name__+'.py')
    need(actual.__file__ == str(path) and
         getattr(actual,'_QF_VERIFIED_SOURCE_SHA',None) == pin, 'FIXED_PATH_DEFAULT_MODULE_ORIGIN')
    raw = loaded.read_source(path,pin)
    compiled = compile(raw,str(path),'exec',dont_inherit=True)
    tree = loaded.ast.parse(raw)
    loaded.constants(actual,tree)
    root_value = vars(actual).get(root_name)
    need(type(root_value) is type(Path('/opt/quant-fabric')) and
         root_value == Path('/opt/quant-fabric'), 'FIXED_PATH_MODULE_ROOT_BINDING')
    handled = set()
    for node in tree.body:
        need(not isinstance(node,loaded.ast.ClassDef), 'FIXED_PATH_UNEXPECTED_CLASS')
        if not isinstance(node,loaded.ast.FunctionDef):
            continue
        value = vars(actual).get(node.name)
        try:
            loaded.function(value,loaded.nested(compiled,node.name),node,actual,compiled)
        except ValueError as error:
            if str(error) != 'not_a_fixed_literal' or node.name not in root_positions:
                raise
            # Original function() has already verified CodeType/globals/closure
            # and the full contextmanager wrapper, before its final defaults().
            checked = value.__wrapped__ if node.decorator_list else value
            declared = node.args.defaults
            defaults = checked.__defaults__ or ()
            position = root_positions[node.name]
            need(len(defaults) == len(declared) and 0 <= position < len(declared),
                 'FIXED_PATH_DEFAULT_ARITY')
            for index, (current, expression) in enumerate(zip(defaults,declared)):
                if index == position:
                    need(isinstance(expression,loaded.ast.Name) and expression.id == root_name and
                         current is root_value, 'FIXED_PATH_DEFAULT_BINDING')
                else:
                    need(native_source.default_matches(current,expression,actual,compiled),
                         'FIXED_PATH_OTHER_DEFAULT_CHANGED')
            expected = {arg.arg:expression for arg,expression in
                zip(node.args.kwonlyargs,node.args.kw_defaults) if expression is not None}
            kw = checked.__kwdefaults__ or {}
            need(set(kw) == set(expected) and all(native_source.default_matches(
                 kw[name],expression,actual,compiled) for name,expression in expected.items()),
                 'FIXED_PATH_KW_DEFAULT_CHANGED')
            handled.add(node.name)
    need(handled == set(root_positions), 'FIXED_PATH_EXACT_DEFAULT_CASES')
    return actual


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
    for module in (g, ingestion, hypothesis, topology):
        loaded.module(module)
    for module in (controller, gate):
        fixed_path_default_module(module, loaded)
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
    """Load a build-verified fixed helper cut after fresh original whole check."""
    path = g.physical(ROOT, ORIGINAL_REL)
    raw = g.raw_file(path, 524288)
    need(len(raw) == ORIGINAL_BYTES and hashlib.sha256(raw).hexdigest() == ORIGINAL_SHA,
         'ORIGINAL_SOURCE_WHOLE')
    namespace = {'__name__': 'owned_governed_original_helper_cut', '__file__': str(path),
        'datetime': datetime, 'timezone': timezone, 'json': json, 'os': os, 're': re,
        'LEDGER': str(ROOT/'14_ledgers'), 'HOT_LANE_STATE': str(ROOT/'14_ledgers/asset_hot_lane_state.json'),
        'WORKER_MANIFEST': str(ROOT/'11_packages/local-worker-client_windows_v1_manifest.json'),
        'DEFAULT_HOT_ASSET': 'BNB/USDT:USDT',
        'ACTIVE_WORKER_DEFAULT': (topology.active_worker_nodes() or ('local-01',))[0],
        'evaluate_worker_dispatch': gate.evaluate_worker_dispatch}
    # AST extraction, exact-source comparisons and global-closure proof run
    # only in the whole-pinned local builder. This literal is in this Source.
    exec(compile(ORIGINAL_HELPERS_SOURCE, str(path), 'exec', dont_inherit=True), namespace)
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
    result = ingestion.ingest_tasks([task], capacity_budget=capacity,
        admission_baseline=candidate.get('admission_baseline'), **INGESTION)
    manifest = result.get('manifest') or {}
    try:
        need(manifest.get('dry_run') is False and
             manifest.get('task_ledger_owner') == 'v8_canonical_kernel' and
             not manifest.get('errors') and not manifest.get('post_write_confirmation_errors'),
             'INGESTION_OR_CONFIRMATION_HOLD_STATUS_FIRST')
    except Exception as error:
        try:
            from qf_current_eligible_issuer_r8 import _resource_failure_notes
            for row in (manifest.get('errors') or [])[:3]:
                if type(row)is dict and type(row.get('resource_failure_notes'))is list:
                    diagnostic=ValueError('public_diagnostic_only')
                    diagnostic.__notes__=row['resource_failure_notes'][:3]
                    for note in _resource_failure_notes(diagnostic):
                        error.add_note(note)
            error.__notes__=_resource_failure_notes(error)
        except Exception:
            pass
        raise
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
