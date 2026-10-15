#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Safe task ingestion for Quant Fabric V7.

Staging -> validate JSON -> normalize task schema -> append the canonical task
ledger. The legacy task ledger is retained as COLD audit evidence only.
No live/deploy authorization is created here.
"""
import argparse, fcntl, hashlib, json, os, re, sys
from qf_maintenance_admission_r1 import validate_raw as _maintenance_raw, apply_classification as _maintenance_apply
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse

from jsonl_safe_reader import iter_jsonl_stream
from research_data_time_contract import validate_research_data_time_contract
from research_identity_v7 import attach_research_identity
from v8_canonical_kernel import (
    CORE_LEDGER_NAMES as V8_CORE_LEDGER_NAMES,
    submit_command as v8_submit_command,
    submit_single_projection as v8_submit_single_projection,
)
from worker_dispatch_gate import classify_task_risk, evaluate_worker_dispatch
from metadata_preflight_observability_contract import (
    marker_errors as metadata_preflight_marker_errors,
    normalize_marker as normalize_metadata_preflight_marker,
    retry_cohort_errors as metadata_preflight_retry_cohort_errors,
    requires_stage_evidence,
    STAGE_OBSERVATION_EVIDENCE,
)

ROOT = Path(os.environ.get('QF_ROOT', '/opt/quant-fabric'))
from topology_policy import active_worker_nodes  # noqa: E402

LEDGERS = ROOT/'14_ledgers'
TASKS = LEDGERS/'tasks.jsonl'
WORKER_MANIFEST = ROOT/'11_packages'/'local-worker-client_windows_v1_manifest.json'
VALIDATOR_METADATA_BUNDLE = ROOT/'11_packages'/'validator_metadata_bundle_v1.json'
VALIDATOR_METADATA_REGISTRY = ROOT/'11_packages'/'deterministic_validator_metadata_contract_registry_v1.json'
VALIDATOR_METADATA_REGISTRY_SCHEMA = 'deterministic_validator_metadata_contract_registry_v1'
VALIDATOR_METADATA_CONTRACT_SCHEMA = 'deterministic_validator_execution_contract_v1'
VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM = 'sha256_canonical_json_utf8_sort_keys_compact_v1'
VALIDATOR_METADATA_CONTENT_ADDRESSED_NAME = re.compile(
    r'validator_metadata_bundle_v1_([0-9a-f]{64})\.json'
)
LEGACY = ROOT/'02_tasks'/'tasks.jsonl'
MANIFEST = LEDGERS/'safe_task_ingestion_manifest.jsonl'
QUAR = ROOT/'02_tasks'/'quarantine'
EVID = ROOT/'03_evidence'/'inbox'
HOT = LEDGERS/'asset_hot_lane_state.json'
LATEST_NODE_STATE = LEDGERS/'latest_node_state.json'
V7_ASSET_UNIVERSE = {
    'BNB/USDT:USDT',
    'BTC/USDT:USDT',
    'ETH/USDT:USDT',
}
RESEARCH_WORKER_NODES = set(active_worker_nodes(ROOT))
ACTIVE_WORKER_DEFAULT = next(iter(RESEARCH_WORKER_NODES), 'local-01')
STRATEGY_ARTIFACT_FAMILIES = {
    'bnb_strategy_family_artifact_v1',
    'asset_strategy_family_artifact_v1',
}
STRATEGY_VALIDATION_FAMILIES = {
    'bnb_strategy_family_validation_v1',
    'asset_strategy_family_validation_v1',
}
TERMINAL = {'completed','failed','partial','archived','superseded','cancelled','skipped'}
PRIO = {'urgent': 100, 'hot': 100, 'high': 90, 'medium': 50, 'normal': 30, 'low': 10}

def now(): return datetime.now(timezone.utc).isoformat()

def sha_obj(obj): return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def canonical_contract_sha256(obj):
    """Hash a versioned execution contract independently of its self-reference."""
    return hashlib.sha256(
        json.dumps(
            obj,
            ensure_ascii=True,
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
    ).hexdigest()


def _is_sha256(value):
    return bool(re.fullmatch(r'[0-9a-f]{64}', str(value or '').lower()))


def lookup_deterministic_validator_metadata_contract(candidate_id, strategy_contract_sha256):
    """Return only a registry-pinned metadata contract for this exact candidate.

    The registry is an admission artifact, not a second truth source: it binds
    one immutable execution assumption to one existing strategy-contract hash.
    An unreadable or internally inconsistent registry deliberately yields no
    contract, making callers preserve the existing fail-closed behavior.
    """
    candidate_id = str(candidate_id or '')
    strategy_contract_sha256 = str(strategy_contract_sha256 or '').lower()
    if not candidate_id or not _is_sha256(strategy_contract_sha256):
        return {}
    try:
        registry = json.loads(VALIDATOR_METADATA_REGISTRY.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(registry, dict) or registry.get('schema_version') != VALIDATOR_METADATA_REGISTRY_SCHEMA:
        return {}
    if registry.get('contract_hash_algorithm') != VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM:
        return {}
    entries = registry.get('entries')
    if not isinstance(entries, list):
        return {}
    matches = [
        entry for entry in entries
        if isinstance(entry, dict)
        and entry.get('candidate_id') == candidate_id
        and str(entry.get('strategy_contract_sha256') or '').lower() == strategy_contract_sha256
    ]
    if len(matches) != 1:
        return {}
    entry = matches[0]
    contract = entry.get('execution_contract')
    if not isinstance(contract, dict):
        return {}
    expected = str(contract.get('execution_contract_sha256') or '').lower()
    identity = {key: value for key, value in contract.items() if key != 'execution_contract_sha256'}
    if not _is_sha256(expected) or canonical_contract_sha256(identity) != expected:
        return {}
    if str(entry.get('execution_contract_sha256') or '').lower() != expected:
        return {}
    return json.loads(json.dumps(contract, ensure_ascii=True, sort_keys=True))


def deterministic_validator_metadata_bundle_path(filename):
    """Resolve only the legacy or digest-named immutable metadata bundle."""
    filename = str(filename or '')
    if filename == VALIDATOR_METADATA_BUNDLE.name:
        return VALIDATOR_METADATA_BUNDLE
    if VALIDATOR_METADATA_CONTENT_ADDRESSED_NAME.fullmatch(filename):
        return ROOT/'11_packages'/filename
    return None


def validate_deterministic_validator_metadata_contract(rec):
    """Validate the narrow, immutable offline-metadata execution contract.

    A producer cannot turn a current exchange snapshot into historical truth,
    cannot point the Worker at an arbitrary URL, and cannot reuse an execution
    contract for a different admitted strategy or pair.
    """
    p = rec.get('params') or {}
    contract = p.get('deterministic_validator_metadata')
    if contract is None:
        return []
    errors = []
    if not isinstance(contract, dict):
        return ['metadata_contract_not_object']
    expected = {
        'schema_version': VALIDATOR_METADATA_CONTRACT_SCHEMA,
        'contract_hash_algorithm': VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM,
        'metadata_bundle_schema_version': 'deterministic_validator_metadata_bundle_v1',
        'metadata_semantic_class': 'AS_OF_AUTHORITATIVE_SNAPSHOT',
        'network_mode': 'offline_replay_fail_closed',
        'execution_assumption_semantic_class': 'PRE_REGISTERED_EXECUTION_ASSUMPTION',
        'fee_source': 'task_explicit_only',
        'implementation_release': 'V1.1.23.84',
        'execution_contract_revision': '2',
    }
    for key, value in expected.items():
        if contract.get(key) != value:
            errors.append(f'metadata_contract_{key}_invalid')
    if contract.get('historical_truth') is not False:
        errors.append('metadata_contract_must_not_claim_historical_truth')
    bundle_filename = str(contract.get('bundle_filename') or '')
    bundle_path = deterministic_validator_metadata_bundle_path(bundle_filename)
    if bundle_path is None:
        errors.append('metadata_contract_bundle_filename_invalid')
    for key in ('bundle_sha256', 'raw_exchange_info_sha256', 'execution_contract_sha256'):
        if not _is_sha256(contract.get(key)):
            errors.append(f'metadata_contract_{key}_invalid')
    identity = {key: value for key, value in contract.items() if key != 'execution_contract_sha256'}
    if _is_sha256(contract.get('execution_contract_sha256')) and canonical_contract_sha256(identity) != str(contract.get('execution_contract_sha256')).lower():
        errors.append('metadata_contract_hash_mismatch')
    if contract.get('candidate_id') != p.get('candidate_id'):
        errors.append('metadata_contract_candidate_identity_mismatch')
    if str(contract.get('strategy_contract_sha256') or '').lower() != str(p.get('strategy_contract_sha256') or '').lower():
        errors.append('metadata_contract_strategy_identity_mismatch')
    required_symbols = sorted(set(str(value) for value in (contract.get('required_symbols') or []) if str(value)))
    expected_symbols = sorted(set(str(value) for value in (p.get('pairs') or [p.get('pair')]) if str(value)))
    if not required_symbols or required_symbols != expected_symbols:
        errors.append('metadata_contract_required_symbols_mismatch')
    if contract.get('exchange') != 'binanceusdm' or contract.get('market_type') != 'futures':
        errors.append('metadata_contract_market_identity_invalid')
    if not str(contract.get('freqtrade_version_expected') or '') or not str(contract.get('ccxt_version_expected') or ''):
        errors.append('metadata_contract_runtime_version_missing')
    try:
        if float(p.get('fee')) <= 0:
            errors.append('metadata_contract_task_fee_invalid')
    except (TypeError, ValueError):
        errors.append('metadata_contract_task_fee_invalid')
    registered = lookup_deterministic_validator_metadata_contract(
        p.get('candidate_id'), p.get('strategy_contract_sha256')
    )
    if not registered:
        errors.append('metadata_contract_registry_missing_or_invalid')
    elif canonical_contract_sha256(contract) != canonical_contract_sha256(registered):
        errors.append('metadata_contract_registry_binding_mismatch')
    content_addressed = VALIDATOR_METADATA_CONTENT_ADDRESSED_NAME.fullmatch(bundle_filename)
    if content_addressed and content_addressed.group(1) != str(contract.get('bundle_sha256') or '').lower():
        errors.append('metadata_contract_content_addressed_filename_hash_mismatch')
    try:
        actual_bundle_sha = hashlib.sha256(bundle_path.read_bytes()).hexdigest() if bundle_path else ''
    except OSError:
        actual_bundle_sha = ''
    if actual_bundle_sha != str(contract.get('bundle_sha256') or '').lower():
        errors.append('metadata_contract_bundle_hash_unavailable_or_mismatch')
    return errors

def append_jsonl(path, obj):
    if path.resolve().parent == LEDGERS.resolve() and path.name in V8_CORE_LEDGER_NAMES:
        v8_submit_single_projection(
            path,
            obj,
            root=ROOT,
            command_type='safe_task_ingestion_ledger_append',
        )
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open('a+', encoding='utf-8') as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        f.write(line + '\n')
        f.flush(); os.fsync(f.fileno())
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)

def iter_jsonl(path):
    if not path.exists():
        return
    yield from iter_jsonl_stream(path, include_recovered=True)

def latest_status_by_id():
    latest={}
    for rec in iter_jsonl(TASKS) or []:
        tid=rec.get('task_id')
        if tid: latest[tid]=rec.get('status') or latest.get(tid)
    return latest


def stale_bootstrap_bridge_allowed(target, params, status_by_id=None):
    """Allow only a pinned self-update to queue behind a stale worker task.

    This does not claim or execute the task. It removes the admission deadlock
    where a timed-out worker cannot receive the package that fixes its timeout.
    The node snapshot and stale task id must agree before the bridge applies.
    """
    if target != ACTIVE_WORKER_DEFAULT or not params.get('bootstrap_stale_bridge_v1'):
        return False
    try:
        snapshot = json.loads(LATEST_NODE_STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return False
    workers = snapshot.get('workers') if isinstance(snapshot, dict) else None
    node = workers.get(target) if isinstance(workers, dict) else None
    if not isinstance(node, dict):
        return False
    stale_task_id = str(params.get('stale_current_task_id') or '').strip()
    current_task_id = str(node.get('current_task') or '').strip()
    if not stale_task_id or stale_task_id != current_task_id:
        return False
    states = status_by_id if status_by_id is not None else latest_status_by_id()
    return states.get(stale_task_id) == 'stale_claim'


def bootstrap_transport_observation_fresh(target, max_age_seconds=180):
    """Prove that the stage-only bootstrap has a recent transport witness.

    Admission may see an intentional desired-identity mismatch immediately
    after the Hub manifest changes.  The claim endpoint performs the final
    generation/source match; admission only needs the same recent SYSTEM-host
    observation so a precise bootstrap task is not trapped before it exists.
    """
    try:
        snapshot = json.loads(LATEST_NODE_STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return False
    workers = snapshot.get('workers') if isinstance(snapshot, dict) else None
    node = workers.get(target) if isinstance(workers, dict) else None
    observation = node.get('latest_transport_observation') if isinstance(node, dict) else None
    if not isinstance(observation, dict):
        return False
    try:
        observed_at = datetime.fromisoformat(
            str(observation.get('timestamp') or '').replace('Z', '+00:00')
        )
        if observed_at.tzinfo is None:
            return False
    except (TypeError, ValueError):
        return False
    age = (datetime.now(timezone.utc) - observed_at).total_seconds()
    return bool(
        0 <= age <= max_age_seconds
        and str(observation.get('runtime_instance_id') or '').strip()
        and str(observation.get('runtime_source_hash') or '').strip()
        and str(observation.get('startup_owner') or '') == 'task_scheduler_worker_host'
    )

def latest_record_by_id(path, task_id):
    latest=None
    line_no=0
    for idx, rec in enumerate(iter_jsonl(path) or [], 1):
        if rec.get('task_id') == task_id:
            latest=rec
            line_no=idx
    return latest, line_no

def post_write_confirm(task_ids):
    confirmations=[]
    for tid in task_ids:
        canonical, canonical_line = latest_record_by_id(TASKS, tid)
        confirmations.append({
            'task_id': tid,
            'canonical_found': bool(canonical),
            'canonical_line': canonical_line,
            'canonical_status': (canonical or {}).get('status'),
            'legacy_write': 'disabled_cold_audit_only',
            'ok': bool(canonical),
        })
    return confirmations

def active_hot_lane():
    try: st=json.loads(HOT.read_text())
    except Exception: return {}
    if not st.get('active'): return {}
    exp=st.get('expires_at')
    if exp:
        try:
            dt=datetime.fromisoformat(str(exp).replace('Z','+00:00')).astimezone(timezone.utc)
            if dt < datetime.now(timezone.utc): return {}
        except Exception: pass
    return st

def norm_asset(v): return str(v or '').replace(':USDT','').upper()

def task_asset(task):
    p=task.get('params') or {}
    return p.get('pair') or task.get('pair') or p.get('asset') or task.get('asset') or ''

def normalize_priority(v, protected=False):
    if protected: return 100
    if isinstance(v, (int,float)): return int(v)
    return PRIO.get(str(v or '').lower(), 30)

def normalize_task(raw, source, protect_hot=False, maintenance_binding=None):
    if maintenance_binding is not None:
        _maintenance_raw(raw, source, maintenance_binding)
    if not isinstance(raw, dict): raise ValueError('task_not_object')
    p=dict(raw.get('params') or {})
    tid=raw.get('task_id') or p.get('task_id')
    typ=raw.get('task_type') or p.get('task_type')
    if not tid or not typ: raise ValueError('missing_task_id_or_task_type')
    task_risk_class = classify_task_risk(typ, p)
    hot=active_hot_lane()
    matches_hot = bool(hot and norm_asset(task_asset({'params':p, **raw})) == norm_asset(hot.get('asset') or hot.get('asset_normalized')))
    protected = bool(raw.get('protected') or p.get('protected') or (protect_hot and matches_hot))
    lease = raw.get('protected_lease_until') or p.get('protected_lease_until')
    if protected and not lease:
        lease = (datetime.now(timezone.utc)+timedelta(minutes=45)).isoformat()
    target = raw.get('target_node') or raw.get('target') or p.get('worker_target') or p.get('target')
    dispatch_gate = (
        evaluate_worker_dispatch(
            str(target),
            required_capabilities=raw.get('required_capabilities') or p.get('required_capabilities') or [],
            required_version=raw.get('require_worker_version') or p.get('require_worker_version'),
            require_idle=(typ in {'freqtrade_original_export_recovery', 'research_paired_result_recovery', 'worker_paired_readiness'}),
            task_risk_class=task_risk_class,
            task_type=typ,
        )
        if target in RESEARCH_WORKER_NODES
        else {'dispatch_eligible': True, 'blockers': []}
    )
    bootstrap_pointer_task = (
        p.get('bootstrap_pointer_activation') is True
        and target == ACTIVE_WORKER_DEFAULT
        and _task_type_slug(typ) in {'config_file_deploy', 'worker_supervisor_recovery_canary'}
    )
    bootstrap_self_update_task = (
        p.get('bootstrap_self_update_staging') is True
        and target == ACTIVE_WORKER_DEFAULT
        and _task_type_slug(typ) == 'worker_self_update'
    )
    bootstrap_bridge_task = bootstrap_pointer_task or bootstrap_self_update_task
    stale_bootstrap_bridge = stale_bootstrap_bridge_allowed(
        target, p, latest_status_by_id()
    )
    bootstrap_transport_ready = bool(
        bootstrap_bridge_task and bootstrap_transport_observation_fresh(target)
    )
    if target in RESEARCH_WORKER_NODES:
        pool_gate = evaluate_worker_dispatch(
            str(target), require_idle=False, task_risk_class=task_risk_class,
            task_type=typ,
        )
        if pool_gate.get('decision') == 'DEFER_EXTERNAL_BLOCKER':
            pool_blockers = set(pool_gate.get('blockers') or [])
            bridge_blockers = {
                'administrator_recovery_required',
                'desired_runtime_identity_mismatch',
                'desired_worker_version_mismatch',
                'desired_package_hash_mismatch',
                'desired_runtime_source_hash_mismatch',
                'untrusted_runtime_identity_conflict',
            }
            allowed_pool_blockers = set(bridge_blockers)
            if stale_bootstrap_bridge:
                allowed_pool_blockers.update({'heartbeat_stale', 'canonical_runtime_stale'})
            if bootstrap_transport_ready:
                allowed_pool_blockers.update({
                    'heartbeat_stale',
                    'canonical_runtime_stale',
                    'untrusted_runtime_identity_conflict',
                })
            if not bootstrap_bridge_task or not pool_blockers.issubset(allowed_pool_blockers):
                raise ValueError(
                    'worker_pool_dispatch_deferred:'
                    + ','.join(pool_gate.get('blockers') or [])
                )
    if not dispatch_gate.get('dispatch_eligible'):
        dispatch_blockers = set(dispatch_gate.get('blockers') or [])
        bridge_blockers = {
            'administrator_recovery_required',
            'desired_runtime_identity_mismatch',
            'desired_worker_version_mismatch',
            'desired_package_hash_mismatch',
            'desired_runtime_source_hash_mismatch',
            'untrusted_runtime_identity_conflict',
        }
        allowed_dispatch_blockers = set(bridge_blockers)
        if stale_bootstrap_bridge:
            allowed_dispatch_blockers.update({'heartbeat_stale', 'canonical_runtime_stale'})
        if bootstrap_transport_ready:
            allowed_dispatch_blockers.update({
                'heartbeat_stale',
                'canonical_runtime_stale',
                'untrusted_runtime_identity_conflict',
            })
        if not bootstrap_bridge_task or not dispatch_blockers.issubset(allowed_dispatch_blockers):
            raise ValueError(
                'worker_dispatch_blocked:'
                + str(target)
                + ':'
                + ','.join(dispatch_gate.get('blockers') or [])
            )
    rec=dict(raw)
    rec.update({
        'event':'task_lifecycle',
        'task_id':tid,
        'task_type':typ,
        'status':'pending',
        'timestamp':now(),
        'created_at':raw.get('created_at') or now(),
        'target_node': target,
        'priority': normalize_priority(raw.get('priority') or p.get('priority'), protected),
        'ingested_by':'safe_task_ingestion_v7',
        'ingestion_source':source,
        'live_forbidden': True,
        'deploy_forbidden': True,
        'task_risk_class': task_risk_class,
    })
    if protected:
        rec['protected']=True; rec['hot_lane']=True; rec['protected_lease_until']=lease
        rec['hot_lane_asset']=hot.get('asset') or task_asset({'params':p, **raw})
        rec['campaign_id']=hot.get('campaign_id') or raw.get('campaign_id') or p.get('campaign_id')
        p.update({'protected':True,'hot_lane':True,'protected_lease_until':lease,'hot_lane_asset':rec['hot_lane_asset'],'campaign_id':rec.get('campaign_id'),'priority':100,'task_source':'hot_lane_validation'})
    if typ not in {'freqtrade_original_export_recovery', 'research_paired_result_recovery', 'worker_paired_readiness'}:
        p.setdefault('live_forbidden', True); p.setdefault('deploy_forbidden', True)
    rec['params']=p
    attach_research_identity(rec)
    validate_task_semantics(rec, maintenance_binding=maintenance_binding)
    return rec


def _task_type_slug(value):
    return str(value or '').strip().lower().replace('-', '_')


def current_worker_contract():
    """Return the single desired worker identity used by task admission."""
    try:
        manifest = json.loads(WORKER_MANIFEST.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'worker_manifest_unreadable:{exc}') from exc
    version = str(manifest.get('worker_version') or '').strip()
    capabilities = set(manifest.get('capabilities') or [])
    if not version or not capabilities:
        raise ValueError('worker_manifest_contract_incomplete')
    return version, capabilities


def validate_metadata_preflight_observability_requirement(rec):
    """Validate the release-pinned metadata-preflight retry capability.

    The candidate projection may request the additional observation surface,
    but it cannot invent a worker identity: the marker has to agree with the
    currently admitted Worker manifest and the formal task pins must agree
    with that marker.  Older metadata contracts remain on their v84 contract
    semantics when they do not request this optional v89 observation.
    """
    params = rec.get('params') or {}
    marker = params.get('metadata_preflight_observability')
    if marker is None:
        return {}, []
    errors = list(metadata_preflight_marker_errors(marker))
    normalized = normalize_metadata_preflight_marker(marker)
    if normalized:
        errors.extend(metadata_preflight_retry_cohort_errors(
            params.get('metadata_preflight_retry_cohort_id'), normalized
        ))
    capability = str(normalized.get('capability') or '')
    worker_version = str(normalized.get('worker_version') or '')
    try:
        admitted_version, admitted_capabilities = current_worker_contract()
    except ValueError as exc:
        errors.append(f'metadata_preflight_observability_worker_contract_unavailable:{exc}')
    else:
        if worker_version != admitted_version:
            errors.append('metadata_preflight_observability_worker_version_not_admitted')
        if capability not in admitted_capabilities:
            errors.append('metadata_preflight_observability_capability_not_admitted')
    if errors or not normalized:
        return {}, errors
    return normalized, []

def validate_fee_sensitivity_task(rec):
    p = rec.get('params') or {}
    errors = []
    gate = p.get('pre_emit_gate') or rec.get('pre_emit_gate')
    if not isinstance(gate, dict) or gate.get('status') != 'PASS':
        errors.append('pre_emit_gate.status_must_be_PASS')
    if not (p.get('strategy_artifact_id') or rec.get('strategy_artifact_id')):
        errors.append('missing_strategy_artifact_id')
    if not (p.get('baseline_lineage_id') or rec.get('baseline_lineage_id')):
        errors.append('missing_baseline_lineage_id')
    samples = p.get('samples')
    if samples is None and isinstance(p.get('fee_sensitivity'), dict):
        samples = p['fee_sensitivity'].get('samples')
    if not isinstance(samples, list) or not (2 <= len(samples) <= 8):
        errors.append('samples_must_be_list_2_to_8')
    else:
        sample_ids = set(); fees = set()
        allowed = {'sample_id','label','role','fee'}
        for idx, item in enumerate(samples):
            if not isinstance(item, dict):
                errors.append(f'sample_{idx}_not_object'); continue
            unsupported = sorted(set(item) - allowed)
            if unsupported:
                errors.append(f'sample_{idx}_non_fee_fields:{unsupported}')
            sid = str(item.get('sample_id') or item.get('label') or item.get('role') or f'fee_{idx:02d}')
            if sid in sample_ids:
                errors.append(f'duplicate_sample_id:{sid}')
            sample_ids.add(sid)
            try:
                fee = float(item.get('fee'))
                if not 0 < fee <= 0.01:
                    errors.append(f'sample_{idx}_fee_out_of_range')
                fees.add(fee)
            except Exception:
                errors.append(f'sample_{idx}_fee_not_numeric')
        if len(fees) < 2:
            errors.append('samples_need_two_distinct_fees')
    p.setdefault('research_only', True)
    p.setdefault('live_forbidden', True)
    p.setdefault('deploy_forbidden', True)
    p.setdefault('dry_run_forbidden', True)
    p.setdefault('handler_schema', 'freqtrade_fee_sensitivity_v1123_29')
    rec['params'] = p
    if errors:
        raise ValueError('fee_sensitivity_schema_invalid:' + ','.join(errors))

def validate_task_semantics(rec, maintenance_binding=None):
    task_type = _task_type_slug(rec.get('task_type'))
    from research_development_supply import validate_request
    validate_request(rec, ROOT)
    if task_type == 'worker_paired_readiness':
        from worker_paired_readiness_contract import validate_task
        validate_task(rec, ROOT)
    if task_type == 'research_paired_calibration':
        from paired_research_contract import contract
        contract(rec)
    if task_type == 'deepseek_harness_blind_hypothesis':
        from blind_hypothesis_admission import validate_admission
        validate_admission(rec, ROOT)
    if task_type == 'freqtrade_original_export_recovery':
        if (rec.get('params') or {}).get('schema_version') == 'normal_run_source_recovery_request_v2':
            from normal_run_recovery_custody import validate_recovery_task
        else:
            from original_export_custody import validate_recovery_task
        validate_recovery_task(rec, ROOT)
    from research_program_controller import validate_registered_task
    validate_registered_task(rec, ROOT)
    validate_worker_release_pointer_task(rec, maintenance_binding=maintenance_binding)
    if task_type in {'freqtrade_fee_sensitivity','fee_sensitivity','freqtrade_fee_matrix'}:
        validate_fee_sensitivity_task(rec)
    if task_type in {'worker_lease_continuity_canary','lease_continuity_canary'}:
        validate_worker_lease_continuity_canary(rec)
    if task_type in {'worker_supervisor_recovery_canary','supervisor_recovery_canary'}:
        validate_worker_supervisor_recovery_canary(rec)
    validate_strategy_family_artifact_task(rec)
    validate_strategy_family_data_backfill_task(rec)
    validate_futures_data_continuity_task(rec)
    validate_strategy_family_validation_task(rec)
    validate_research_input_artifact_task(rec)


def validate_research_input_artifact_task(rec):
    """Admit only explicitly pinned Hub-prepared research input delivery."""
    p = rec.get('params') or {}
    spec = p.get('research_input_artifact')
    if spec is None:
        return
    errors = []
    if not isinstance(spec, dict):
        errors.append('research_input_artifact_must_be_object')
        spec = {}
    if spec.get('source_mode') != 'hub_prepared_offline':
        errors.append('research_artifact_source_mode_invalid')
    if p.get('external_fetch_forbidden') is not True:
        errors.append('research_artifact_external_fetch_must_be_forbidden')
    if p.get('research_only') is not True:
        errors.append('research_artifact_research_only_required')
    artifact_id = str(spec.get('artifact_id') or '')
    artifact_version = str(spec.get('artifact_version') or '')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,160}', artifact_id):
        errors.append('research_artifact_id_invalid')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,80}', artifact_version):
        errors.append('research_artifact_version_invalid')
    for key in ('bundle_sha256', 'manifest_sha256'):
        if not _is_sha256(spec.get(key)):
            errors.append(f'research_artifact_{key}_invalid')
    for key in ('bundle_url', 'manifest_url'):
        value = str(spec.get(key) or '')
        parsed = urlparse(value)
        if (
            parsed.scheme != 'https'
            or parsed.query
            or parsed.fragment
            or not parsed.path.startswith('/api/research-artifact/')
            or not re.fullmatch(
                r'qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.(?:zip|json)',
                Path(parsed.path).name,
            )
        ):
            errors.append(f'research_artifact_{key}_invalid')
    required = p.get('required_components') or spec.get('required_components') or []
    if isinstance(required, str):
        required = [required]
    aliases = {'funding_rate': 'funding', 'mark_price': 'mark'}
    required = {aliases.get(str(value).lower(), str(value).lower()) for value in required}
    if not required:
        errors.append('research_artifact_required_components_missing')
    identity = spec.get('research_identity')
    if not isinstance(identity, dict) or not identity.get('candidate_id'):
        errors.append('research_artifact_research_identity_missing')
    else:
        task_identity = {
            key: p.get(key)
            for key in (
                'candidate_id',
                'strategy_artifact_sha256',
                'strategy_contract_sha256',
                'execution_contract_sha256',
                'pair',
                'pairs',
                'timeframe',
                'timerange',
            )
            if p.get(key) is not None
        }
        if identity != task_identity:
            errors.append('research_artifact_identity_must_match_task')
        expected_identity_hash = hashlib.sha256(
            json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        if str(spec.get('research_identity_sha256') or '').lower() != expected_identity_hash:
            errors.append('research_artifact_research_identity_hash_invalid')
    if errors:
        raise ValueError('research_input_artifact_schema_invalid:' + ','.join(errors))


def validate_worker_release_pointer_task(rec, maintenance_binding=None):
    """Admit only one narrow bridge for an already-running SYSTEM WorkerHost.

    The legacy worker can stage a release but its preflight installer is not
    usable under SYSTEM. This bridge writes only the WorkerHost release
    pointer, never a worker config or credential, and is accepted only when
    every desired package identity is pinned to the active Hub manifest.
    """
    p = rec.get('params') or {}
    task_type = _task_type_slug(rec.get('task_type'))
    if p.get('bootstrap_self_update_staging') is True:
        errors = []
        if rec.get('target_node') != ACTIVE_WORKER_DEFAULT:
            errors.append(f'target_node_must_be_{ACTIVE_WORKER_DEFAULT}')
        if task_type != 'worker_self_update':
            errors.append('bootstrap_self_update_task_type_invalid')
        manifest = {}
        try:
            manifest = json.loads(WORKER_MANIFEST.read_text(encoding='utf-8'))
        except Exception as exc:
            errors.append(f'worker_manifest_unreadable:{exc}')
        desired_version = str(manifest.get('worker_version') or manifest.get('current_worker_version') or '').lstrip('Vv')
        desired_package = str(manifest.get('package_hash') or '').lower()
        desired_source = str(manifest.get('source_hash') or '').lower()
        desired_manifest = hashlib.sha256(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest() if manifest else ''
        if str(p.get('target_worker_version') or '').lstrip('Vv') != desired_version:
            errors.append('target_worker_version_must_match_manifest')
        if str(p.get('package_hash') or '').lower() != desired_package:
            errors.append('package_hash_must_match_manifest')
        if str(p.get('source_hash') or '').lower() != desired_source:
            errors.append('source_hash_must_match_manifest')
        if str(p.get('manifest_identity_hash') or '').lower() != desired_manifest:
            errors.append('manifest_identity_hash_must_match_manifest')
        p.update({
            'research_only': True, 'no_trading': True,
            'live_forbidden': True, 'forward_forbidden': True,
            'dry_run_forbidden': True, 'deploy_forbidden': True,
            'enforce_capabilities': True,
            'handler_schema': 'worker_self_update_stage_v1',
            'mutation_scope': 'worker_release_staging_and_system_workerhost_handoff',
        })
        if errors:
            raise ValueError('bootstrap_self_update_schema_invalid:' + ','.join(errors))
        if maintenance_binding is not None:
            _maintenance_apply(rec, manifest, maintenance_binding)
        return
    if p.get('bootstrap_pointer_activation') is not True:
        return
    errors = []
    if rec.get('target_node') != ACTIVE_WORKER_DEFAULT:
        errors.append(f'target_node_must_be_{ACTIVE_WORKER_DEFAULT}')
    if task_type not in {'config_file_deploy', 'worker_supervisor_recovery_canary'}:
        errors.append('bootstrap_pointer_task_type_invalid')
    manifest = {}
    try:
        manifest = json.loads(WORKER_MANIFEST.read_text(encoding='utf-8'))
    except Exception as exc:
        errors.append(f'worker_manifest_unreadable:{exc}')
    desired_version = str(manifest.get('worker_version') or manifest.get('current_worker_version') or '').strip()
    desired_package = str(manifest.get('package_hash') or '').lower()
    desired_source = str(manifest.get('source_hash') or '').lower()
    desired_manifest_identity = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest() if manifest else ''
    if task_type == 'config_file_deploy':
        target = str(p.get('file_path') or p.get('config_path') or p.get('target_path') or '').replace('/', '\\').lower()
        expected_target = r'c:\quant-fabric\workers\local-01\work\active_worker_release.json'
        if target != expected_target:
            errors.append('bootstrap_pointer_target_path_invalid')
        pointer = p.get('config_content')
        if not isinstance(pointer, dict):
            errors.append('bootstrap_pointer_content_must_be_object')
            pointer = {}
        expected_release = f"c:\\quant-fabric\\workers\\local-01\\work\\worker_releases\\V{desired_version.lstrip('Vv')}"
        if pointer.get('schema_version') != 'worker_active_release_pointer_v1':
            errors.append('bootstrap_pointer_schema_invalid')
        if str(pointer.get('release_dir') or '').rstrip('\\').lower() != expected_release.lower():
            errors.append('bootstrap_pointer_release_dir_invalid')
        if str(pointer.get('worker_version') or '').lstrip('Vv') != desired_version.lstrip('Vv'):
            errors.append('bootstrap_pointer_version_mismatch')
        if str(pointer.get('package_hash') or '').lower() != desired_package:
            errors.append('bootstrap_pointer_package_hash_mismatch')
        if str(pointer.get('source_hash') or '').lower() != desired_source:
            errors.append('bootstrap_pointer_source_hash_mismatch')
        if str(pointer.get('manifest_identity_hash') or '').lower() != desired_manifest_identity:
            errors.append('bootstrap_pointer_manifest_identity_mismatch')
        if len(str(pointer.get('activation_nonce') or '')) < 16:
            errors.append('bootstrap_pointer_activation_nonce_missing')
        p.update({
            'research_only': True, 'live_forbidden': True,
            'forward_forbidden': True, 'dry_run_forbidden': True,
            'deploy_forbidden': True, 'enforce_capabilities': True,
            'handler_schema': 'worker_release_pointer_activation_v1',
            'mutation_scope': 'active_worker_release_pointer_only',
        })
    else:
        pointer_task_id = str(p.get('pointer_task_id') or '')
        if not pointer_task_id:
            errors.append('bootstrap_pointer_task_id_missing')
        bootstrap_version = str(p.get('bootstrap_runtime_version') or '').lstrip('Vv')
        if not bootstrap_version:
            errors.append('bootstrap_runtime_version_missing')
        p.update({
            'research_only': True, 'live_forbidden': True,
            'forward_forbidden': True, 'dry_run_forbidden': True,
            'deploy_forbidden': True, 'enforce_capabilities': True,
            'handler_schema': 'worker_supervisor_recovery_after_pointer_v1',
            'mutation_scope': 'foreground_exit_for_existing_system_workerhost_only',
        })
    rec['params'] = p
    if errors:
        raise ValueError('worker_release_pointer_schema_invalid:' + ','.join(errors))


def validate_worker_lease_continuity_canary(rec):
    p = rec.get('params') or {}
    errors = []
    desired_version, manifest_capabilities = current_worker_contract()
    expected_capability = 'worker_lease_continuity_canary_v1123_42'
    if rec.get('target_node') not in RESEARCH_WORKER_NODES:
        errors.append('target_node_must_be_local_worker')
    try:
        duration = int(p.get('duration_seconds') or 90)
        if not 15 <= duration <= 900:
            errors.append('duration_seconds_out_of_range_15_900')
    except Exception:
        errors.append('duration_seconds_not_integer')
    if str(p.get('require_worker_version') or '') != desired_version:
        errors.append(f'require_worker_version_must_match_manifest:{desired_version}')
    required = set(p.get('required_capabilities') or [])
    if expected_capability not in manifest_capabilities:
        errors.append('worker_manifest_missing_lease_continuity_capability')
    if expected_capability not in required:
        errors.append('lease_continuity_capability_missing')
    p.update({
        'research_only': True,
        'live_forbidden': True,
        'deploy_forbidden': True,
        'dry_run_forbidden': True,
        'enforce_capabilities': True,
        'task_min_survival_seconds': max(900, int(p.get('duration_seconds') or 90) + 300),
        'handler_schema': 'worker_lease_continuity_canary_v1',
    })
    rec['params'] = p
    if errors:
        raise ValueError('worker_lease_continuity_canary_schema_invalid:' + ','.join(errors))


def validate_worker_supervisor_recovery_canary(rec):
    p = rec.get('params') or {}
    errors = []
    desired_version, manifest_capabilities = current_worker_contract()
    bootstrap_pointer = p.get('bootstrap_pointer_activation') is True
    if rec.get('target_node') not in RESEARCH_WORKER_NODES:
        errors.append('target_node_must_be_local_worker')
    required_runtime_version = (
        str(p.get('bootstrap_runtime_version') or '').lstrip('Vv')
        if bootstrap_pointer else desired_version
    )
    if str(p.get('require_worker_version') or '').lstrip('Vv') != str(required_runtime_version).lstrip('Vv'):
        errors.append(f'require_worker_version_must_match_runtime:{required_runtime_version}')
    required = set(p.get('required_capabilities') or [])
    expected = {
        'worker_supervisor_recovery_canary_v1123_43',
        'worker_transactional_supervisor_install_v1123_44',
        'worker_preexit_host_handoff_v1123_44',
    }
    unavailable = sorted(expected - manifest_capabilities)
    if unavailable:
        errors.append('worker_manifest_missing_recovery_capabilities:' + '|'.join(unavailable))
    missing = sorted(expected - required)
    if missing:
        errors.append('supervisor_recovery_capabilities_missing:' + '|'.join(missing))
    p.update({
        'research_only': True,
        'live_forbidden': True,
        'deploy_forbidden': True,
        'dry_run_forbidden': True,
        'enforce_capabilities': True,
        'task_min_survival_seconds': max(900, int(p.get('task_min_survival_seconds') or 900)),
        'handler_schema': 'worker_supervisor_recovery_canary_v1',
    })
    rec['params'] = p
    if errors:
        raise ValueError('worker_supervisor_recovery_canary_schema_invalid:' + ','.join(errors))


def validate_strategy_family_artifact_task(rec):
    """Fail closed for inline, research-only strategy-family experiments."""
    p = rec.get('params') or {}
    if (
        p.get('task_family') not in STRATEGY_ARTIFACT_FAMILIES
        and rec.get('source_metric') not in {
            'bnb_strategy_family_artifact',
            'asset_strategy_family_artifact',
        }
    ):
        return
    errors = []
    execution_asset = str(
        p.get('execution_asset')
        or p.get('hot_asset')
        or p.get('pair')
        or ''
    )
    if _task_type_slug(rec.get('task_type')) != 'freqtrade_min_backtest':
        errors.append('task_type_must_be_freqtrade_min_backtest')
    if rec.get('target_node') not in RESEARCH_WORKER_NODES:
        errors.append('target_node_must_be_research_worker')
    if execution_asset not in V7_ASSET_UNIVERSE:
        errors.append('execution_asset_outside_v7_universe')
    if p.get('pair') != execution_asset or p.get('pairs') != [execution_asset]:
        errors.append('execution_pairs_must_equal_execution_asset')
    if p.get('trading_mode') != 'futures' or p.get('market_type') != 'futures':
        errors.append('futures_mode_required')
    if p.get('timeframe') != '1h':
        errors.append('timeframe_must_be_1h')
    if not str(p.get('timerange') or ''):
        errors.append('timerange_required')
    if str(p.get('backtest_cache_policy') or '') != 'none':
        errors.append('backtest_cache_policy_must_be_none')
    for key in ('research_only', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden'):
        if p.get(key) is not True:
            errors.append(f'{key}_must_be_true')
    if p.get('artifact_deploy_scope') != 'ephemeral_research_only':
        errors.append('artifact_deploy_scope_invalid')
    if p.get('candidate_stage') not in {'discovery', 'oos_validation'}:
        errors.append('candidate_stage_invalid')
    if not p.get('candidate_id') or not p.get('strategy_class'):
        errors.append('candidate_identity_missing')
    content = p.get('strategy_file_content')
    expected = str(p.get('strategy_file_sha256') or '').lower()
    if not isinstance(content, str) or not content.strip():
        errors.append('strategy_file_content_missing')
    elif not re.fullmatch(r'[0-9a-f]{64}', expected):
        errors.append('strategy_file_sha256_invalid')
    else:
        actual = hashlib.sha256(
            (content if content.endswith('\n') else content + '\n').encode('utf-8')
        ).hexdigest()
        if actual != expected:
            errors.append('strategy_file_sha256_mismatch')
    gate = p.get('pre_emit_gate') or {}
    if gate.get('status') != 'PASS':
        errors.append('pre_emit_gate.status_must_be_PASS')
    if p.get('generated_by') in {
        'strategy_family_proposer_v1', 'strategy_family_proposer_v2',
        'strategy_family_proposer_v3', 'research_opportunity_compiler_v1'
    }:
        for key in (
            'hypothesis_id', 'single_innovation', 'economic_mechanism', 'expected_regime',
            'baseline_lineage_sha256', 'feature_tags', 'source_gaps', 'source_cluster_ids',
            'parent_failure_memory_fingerprint', 'knowledge_cutoff', 'oos_seal',
            'trial_budget', 'sealed_oos_id', 'cost_model', 'strategy_contract_sha256',
        ):
            if not p.get(key):
                errors.append(f'governor_metadata_missing:{key}')
        if not re.fullmatch(r'[0-9a-f]{64}', str(p.get('strategy_contract_sha256') or '')):
            errors.append('strategy_contract_sha256_invalid')
        if not isinstance(p.get('feature_tags'), list) or len(p.get('feature_tags') or []) < 2:
            errors.append('feature_tags_invalid')
        try:
            if float(p.get('orthogonality_score') or 0.0) < 0.60:
                errors.append('orthogonality_score_below_gate')
        except (TypeError, ValueError):
            errors.append('orthogonality_score_invalid')
        seal = p.get('oos_seal') if isinstance(p.get('oos_seal'), dict) else {}
        if seal.get('state') != 'SEALED_UNOBSERVED' or seal.get('one_shot') is not True:
            errors.append('oos_seal_policy_invalid')
        if p.get('candidate_stage') == 'oos_validation':
            not_before = str(seal.get('not_before') or '')
            if not_before and datetime.now(timezone.utc).strftime('%Y%m%d') < not_before:
                errors.append('sealed_oos_window_not_complete')
        data_pairs = p.get('data_pairs') or [execution_asset]
        informative_pairs = p.get('informative_pairs') or []
        needs_bridge = bool(
            informative_pairs or set(data_pairs) - {execution_asset}
        )
        if not isinstance(data_pairs, list) or execution_asset not in data_pairs:
            errors.append('data_pairs_missing_execution_asset')
        elif not set(data_pairs).issubset(V7_ASSET_UNIVERSE):
            errors.append('data_pairs_outside_v7_universe')
        if p.get('generated_by') in {
            'strategy_family_proposer_v2', 'strategy_family_proposer_v3',
            'research_opportunity_compiler_v1'
        } and not re.fullmatch(
            r'[0-9a-f]{64}', str(p.get('mechanism_spec_sha256') or '')
        ):
            errors.append('mechanism_spec_sha256_invalid')
        if p.get('task_family') in STRATEGY_ARTIFACT_FAMILIES:
            errors.extend(
                'research_time_contract_' + value
                for value in validate_research_data_time_contract(p)
            )
        if p.get('generated_by') == 'strategy_family_proposer_v3':
            semantic_sha = str(p.get('semantic_lineage_sha256') or '')
            if p.get('mechanism_grammar_version') != 'bounded_compositional_mechanism_v3':
                errors.append('mechanism_grammar_version_invalid')
            if not re.fullmatch(r'[0-9a-f]{64}', semantic_sha):
                errors.append('semantic_lineage_sha256_invalid')
            if p.get('mechanism_lineage_id') != f'mechanism_{semantic_sha[:20]}':
                errors.append('mechanism_lineage_id_invalid')
            if not re.fullmatch(
                r'[0-9a-f]{64}', str(p.get('mechanism_experiment_sha256') or '')
            ):
                errors.append('mechanism_experiment_sha256_invalid')
        if (
            p.get('generated_by') == 'research_opportunity_compiler_v1'
            and p.get('mechanism_grammar_version') in {
                'deterministic_hypothesis_dsl_v1',
                'deterministic_hypothesis_dsl_v2',
            }
        ):
            if not str(p.get('admission_id') or ''):
                errors.append('admission_id_missing')
            for key in (
                'admission_contract_sha256',
                'execution_contract_sha256',
                'builder_translation_contract_sha256',
            ):
                if not re.fullmatch(r'[0-9a-f]{64}', str(p.get(key) or '')):
                    errors.append(f'{key}_invalid')
        sidecars = p.get('feature_sidecars') or []
        if sidecars:
            sidecar = {}
            if len(sidecars) != 1 or not isinstance(sidecars[0], dict):
                errors.append('exactly_one_feature_sidecar_required')
            else:
                sidecar = sidecars[0]
                if sidecar.get('source') != 'binance_vision_usdm_daily_metrics':
                    errors.append('feature_sidecar_source_invalid')
                if sidecar.get('source_period') != '5m':
                    errors.append('feature_sidecar_source_period_invalid')
                if sidecar.get('output_period') != '1h':
                    errors.append('feature_sidecar_output_period_invalid')
                if sidecar.get('aggregation') != 'last_complete_bucket':
                    errors.append('feature_sidecar_aggregation_invalid')
                if sidecar.get('availability_lag_buckets') != 1:
                    errors.append('feature_sidecar_lag_invalid')
                if not re.fullmatch(
                    r'\d{4}-\d{2}-\d{2}',
                    str(sidecar.get('start_date') or ''),
                ) or not re.fullmatch(
                    r'\d{4}-\d{2}-\d{2}',
                    str(sidecar.get('end_date') or ''),
                ):
                    errors.append('feature_sidecar_window_invalid')
            gap_policy = str(sidecar.get('gap_policy') or 'strict_fail_closed')
            if gap_policy not in {
                'strict_fail_closed', 'exclude_incomplete_bucket',
            }:
                errors.append('feature_sidecar_gap_policy_invalid')
            if gap_policy == 'exclude_incomplete_bucket':
                if sidecar.get('data_quality_schema_version') != (
                    'feature_sidecar_data_quality_v2'
                ):
                    errors.append('feature_sidecar_data_quality_schema_invalid')
                if p.get('mechanism_grammar_version') != (
                    'deterministic_hypothesis_dsl_v2'
                ):
                    errors.append('feature_sidecar_no_fill_dsl_v2_required')
            expected_capabilities = {
                'freqtrade_python_module_launcher_v1123_39',
                'futures_microstructure_sidecar_v1123_38',
                'microstructure_source_quality_proof_v1123_38',
                'microstructure_dataset_manifest_sha256_v1123_37',
            }
            if gap_policy == 'exclude_incomplete_bucket':
                expected_capabilities.add(
                    'futures_microstructure_sidecar_gap_exclusion_v1123_82'
                )
                expected_worker_version = 'V1.1.23.82'
            else:
                expected_worker_version = 'V1.1.23.39'
        else:
            expected_capabilities = {
                'informative_pair_data_bridge_v1123_34'
                if needs_bridge
                else 'min_backtest_custom_strategy_payload_v1123_3'
            }
            expected_worker_version = (
                'V1.1.23.34' if needs_bridge else 'V1.1.23.33'
            )
        metadata_required = (
            p.get('market_type') == 'futures'
            and p.get('exchange') == 'binanceusdm'
            and p.get('task_family') in STRATEGY_ARTIFACT_FAMILIES
        )
        if metadata_required and p.get('deterministic_validator_metadata') is None:
            errors.append('deterministic_validator_metadata_contract_required')
        if metadata_required or p.get('deterministic_validator_metadata') is not None:
            errors.extend(validate_deterministic_validator_metadata_contract(rec))
            expected_worker_version = 'V1.1.23.84'
            expected_capabilities.update({
                'freqtrade_offline_market_metadata_bundle_v1123_83',
                'freqtrade_offline_market_metadata_fail_closed_v1123_83',
                'deterministic_validator_metadata_semantics_v1',
                'freqtrade_offline_market_metadata_filename_contract_v1123_84',
                'freqtrade_offline_market_metadata_preflight_evidence_v1123_84',
            })
            metadata_observability, marker_errors = (
                validate_metadata_preflight_observability_requirement(rec)
            )
            errors.extend(marker_errors)
            if metadata_observability:
                expected_worker_version = metadata_observability['worker_version']
                expected_capabilities.add(metadata_observability['capability'])
                if (
                    'deterministic_validator_metadata_failure_observation'
                    not in set(rec.get('expected_evidence') or [])
                ):
                    errors.append(
                        'metadata_preflight_observability_expected_evidence_missing'
                    )
                if (
                    requires_stage_evidence(metadata_observability['capability'])
                    and STAGE_OBSERVATION_EVIDENCE
                    not in set(rec.get('expected_evidence') or [])
                ):
                    errors.append(
                        'metadata_preflight_stage_observability_expected_evidence_missing'
                    )
        if rec.get('require_worker_version') != expected_worker_version:
            errors.append('worker_version_pin_missing')
        if not expected_capabilities.issubset(
            set(rec.get('required_capabilities') or [])
        ):
            errors.append('required_capability_pin_missing')
    if errors:
        raise ValueError('strategy_family_artifact_schema_invalid:' + ','.join(errors))


def validate_strategy_family_data_backfill_task(rec):
    p = rec.get('params') or {}
    if p.get('task_family') != 'bnb_strategy_family_data_backfill_v1':
        return
    errors = []
    if _task_type_slug(rec.get('task_type')) != 'freqtrade_download_sample_data':
        errors.append('task_type_must_be_freqtrade_download_sample_data')
    if rec.get('target_node') not in RESEARCH_WORKER_NODES:
        errors.append('target_node_must_be_research_worker')
    if p.get('pair') != 'BNB/USDT:USDT':
        errors.append('pair_must_be_bnb_usdt_futures')
    if p.get('market_type') != 'futures' or p.get('trading_mode') != 'futures':
        errors.append('futures_mode_required')
    timeframes = set(p.get('timeframes') or [])
    if not timeframes or not timeframes.issubset({'1h', '4h'}):
        errors.append('timeframes_must_be_supported_nonempty_subset')
    ranges = p.get('historical_ranges')
    if not isinstance(ranges, dict) or set(ranges) != timeframes:
        errors.append('historical_ranges_invalid')
    elif any(
        not isinstance(spec, dict)
        or not str(spec.get('start_date') or '')
        or not str(spec.get('end_date') or '')
        for spec in ranges.values()
    ):
        errors.append('historical_range_dates_missing')
    if p.get('backfill_mode') != 'historical_prepend' or p.get('check_only') is not False:
        errors.append('historical_prepend_required')
    if not p.get('candidate_id') or p.get('candidate_stage') != 'data_backfill':
        errors.append('candidate_identity_invalid')
    if not re.fullmatch(r'[0-9a-f]{64}', str(p.get('strategy_artifact_sha256') or '')):
        errors.append('strategy_artifact_sha256_invalid')
    if not re.fullmatch(r'[0-9a-f]{64}', str(p.get('strategy_contract_sha256') or '')):
        errors.append('strategy_contract_sha256_invalid')
    errors.extend(
        'research_time_contract_' + value
        for value in validate_research_data_time_contract(p)
    )
    for key in ('research_only', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden'):
        if p.get(key) is not True:
            errors.append(f'{key}_must_be_true')
    if errors:
        raise ValueError('strategy_family_data_backfill_schema_invalid:' + ','.join(errors))


def validate_futures_data_continuity_task(rec):
    """Fail closed for exact-window OHLCV/mark/funding repair."""
    p = rec.get('params') or {}
    if p.get('task_family') != 'futures_data_continuity_repair_v1':
        return
    errors = []
    execution_asset = str(
        p.get('execution_asset')
        or p.get('hot_asset')
        or p.get('pair')
        or ''
    )
    if _task_type_slug(rec.get('task_type')) != 'freqtrade_futures_data_continuity':
        errors.append('task_type_must_be_freqtrade_futures_data_continuity')
    if rec.get('target_node') != ACTIVE_WORKER_DEFAULT:
        errors.append(f'target_node_must_be_{ACTIVE_WORKER_DEFAULT}')
    if execution_asset not in V7_ASSET_UNIVERSE:
        errors.append('execution_asset_outside_v7_universe')
    if p.get('pair') != execution_asset or p.get('pairs') != [execution_asset]:
        errors.append('execution_pairs_must_equal_execution_asset')
    if p.get('market_type') != 'futures' or p.get('trading_mode') != 'futures':
        errors.append('futures_mode_required')
    if p.get('timeframe') != '1h' or not re.fullmatch(
        r'\d{8}-\d{8}', str(p.get('timerange') or '')
    ):
        errors.append('one_hour_fixed_timerange_required')
    try:
        if int(p.get('startup_candle_count') or 0) < 1:
            errors.append('startup_candle_count_required')
    except (TypeError, ValueError):
        errors.append('startup_candle_count_invalid')
    if p.get('required_components') != ['ohlcv', 'mark', 'funding']:
        errors.append('required_components_invalid')
    if p.get('proof_semantics') != 'futures_exact_window_continuity_v1':
        errors.append('proof_semantics_invalid')
    if not p.get('candidate_id') or p.get('candidate_stage') != 'data_continuity_repair':
        errors.append('candidate_identity_invalid')
    for key in ('strategy_artifact_sha256', 'strategy_contract_sha256'):
        if not re.fullmatch(r'[0-9a-f]{64}', str(p.get(key) or '')):
            errors.append(f'{key}_invalid')
    for key in ('research_only', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden'):
        if p.get(key) is not True:
            errors.append(f'{key}_must_be_true')
    required = set(rec.get('required_capabilities') or [])
    expected = {
        'futures_exact_window_continuity_v1123_35',
        'futures_mark_price_history_v1123_35',
        'futures_funding_history_v1123_35',
        'futures_mark_price_api_gap_repair_v1123_36',
    }
    if rec.get('require_worker_version') != 'V1.1.23.36':
        errors.append('worker_version_pin_missing')
    if p.get('repair_generation') not in {1, 2}:
        errors.append('repair_generation_invalid')
    if not expected.issubset(required):
        errors.append('required_capability_pin_missing')
    if errors:
        raise ValueError('futures_data_continuity_schema_invalid:' + ','.join(errors))


def validate_strategy_family_validation_task(rec):
    """Fail closed for post-OOS lookahead/recursive/walk-forward tasks."""
    p = rec.get('params') or {}
    if p.get('task_family') not in STRATEGY_VALIDATION_FAMILIES:
        return
    errors = []
    execution_asset = str(
        p.get('execution_asset')
        or p.get('hot_asset')
        or p.get('pair')
        or ''
    )
    stage = str(p.get('candidate_stage') or '')
    task_type = _task_type_slug(rec.get('task_type'))
    if stage in {'lookahead_analysis', 'recursive_analysis'}:
        if task_type != 'freqtrade_bias_analysis':
            errors.append('bias_stage_requires_freqtrade_bias_analysis')
        expected_kind = 'lookahead' if stage == 'lookahead_analysis' else 'recursive'
        if p.get('analysis_kind') != expected_kind:
            errors.append('analysis_kind_stage_mismatch')
    elif stage == 'walk_forward':
        if task_type != 'freqtrade_walk_forward_validation':
            errors.append('walk_forward_task_type_invalid')
        folds = p.get('walk_forward_folds')
        if not isinstance(folds, list) or not (2 <= len(folds) <= 6):
            errors.append('walk_forward_folds_invalid')
    else:
        errors.append('candidate_stage_invalid')
    if rec.get('target_node') != ACTIVE_WORKER_DEFAULT:
        errors.append(f'target_node_must_be_{ACTIVE_WORKER_DEFAULT}')
    if execution_asset not in V7_ASSET_UNIVERSE:
        errors.append('execution_asset_outside_v7_universe')
    if p.get('pair') != execution_asset or p.get('pairs') != [execution_asset]:
        errors.append('execution_pairs_must_equal_execution_asset')
    if p.get('trading_mode') != 'futures' or p.get('market_type') != 'futures':
        errors.append('futures_mode_required')
    if p.get('timeframe') != '1h' or not str(p.get('timerange') or ''):
        errors.append('one_hour_timerange_required')
    for key in ('research_only', 'live_forbidden', 'deploy_forbidden', 'dry_run_forbidden'):
        if p.get(key) is not True:
            errors.append(f'{key}_must_be_true')
    if p.get('artifact_deploy_scope') != 'ephemeral_research_only':
        errors.append('artifact_deploy_scope_invalid')
    content = p.get('strategy_file_content')
    expected = str(p.get('strategy_file_sha256') or '').lower()
    if not isinstance(content, str) or not content.strip():
        errors.append('strategy_file_content_missing')
    elif not re.fullmatch(r'[0-9a-f]{64}', expected):
        errors.append('strategy_file_sha256_invalid')
    else:
        actual = hashlib.sha256(
            (content if content.endswith('\n') else content + '\n').encode('utf-8')
        ).hexdigest()
        if actual != expected:
            errors.append('strategy_file_sha256_mismatch')
    gate = p.get('pre_emit_gate') or {}
    if gate.get('status') != 'PASS':
        errors.append('pre_emit_gate.status_must_be_PASS')
    if errors:
        raise ValueError('strategy_family_validation_schema_invalid:' + ','.join(errors))

def load_payload(path):
    data=json.loads(Path(path).read_text())
    if isinstance(data, dict) and isinstance(data.get('tasks'), list): return data['tasks']
    if isinstance(data, list): return data
    if isinstance(data, dict): return [data]
    raise ValueError('payload_must_be_object_or_list')


def ingest_tasks(raw_tasks, source='manual', protect_hot=False, dry_run=False,
                 payload_label='in_process', write_evidence=True, capacity_budget=None, maintenance_binding=None):
    from research_program_controller import admission_guard
    with admission_guard(raw_tasks, ROOT):
        return _ingest_tasks_locked(raw_tasks, source, protect_hot, dry_run, payload_label, write_evidence, capacity_budget, maintenance_binding)


def _ingest_tasks_locked(raw_tasks, source='manual', protect_hot=False, dry_run=False,
                         payload_label='in_process', write_evidence=True, capacity_budget=None, maintenance_binding=None):
    """Validate and append tasks through one reusable, locked ingestion path."""
    latest=latest_status_by_id()
    ingested=[]; skipped=[]; errors=[]
    accepted_records=[]
    for raw in raw_tasks:
        try:
            rec=normalize_task(raw, source, protect_hot, maintenance_binding=maintenance_binding)
            tid=rec['task_id']
            if tid in latest:
                skipped.append({'task_id':tid,'reason':'task_id_seen','latest_status':latest[tid]})
                continue
            if not dry_run:
                accepted_records.append(rec)
            latest[tid] = rec.get('status')
            ingested.append({'task_id':tid,'priority':rec.get('priority'),'protected':rec.get('protected',False),'target_node':rec.get('target_node')})
        except Exception as e:
            errors.append({'error':str(e),'raw_sha256':sha_obj(raw) if isinstance(raw,dict) else ''})
    capacity = None
    if ingested:
        from capacity_guard import current_policy
        try:
            # This argument comes from the caller, never the producer payload.
            if capacity_budget is not None and not isinstance(capacity_budget, dict):
                raise ValueError('capacity_budget_must_be_trusted_mapping')
            declared = (capacity_budget or {}).get('requested_bytes')
            if declared is not None and (type(declared) is not int or declared <
                    len(json.dumps(raw_tasks, ensure_ascii=True).encode('utf-8'))):
                raise ValueError('capacity_budget_below_existing_payload_bytes')
            capacity = current_policy(ROOT, **(capacity_budget or {}))
        except (TypeError, ValueError) as exc:
            capacity = {'admission_allowed': False, 'blockers': [type(exc).__name__]}
        if not capacity['admission_allowed']:
            errors.append({'error': 'capacity_admission_blocked', 'capacity': capacity})
            accepted_records.clear()
            ingested.clear()
    transaction = None
    if not dry_run and accepted_records:
        transaction_identity = {
            'source': source,
            'payload': payload_label,
            'task_ids': [record['task_id'] for record in accepted_records],
            'records_sha256': sha_obj(accepted_records),
        }
        transaction = v8_submit_command(
            'task_ingestion:' + sha_obj(transaction_identity),
            'task_ingestion',
            [(TASKS, record) for record in accepted_records],
            root=ROOT,
            metadata=transaction_identity,
        )
    confirmations = [] if dry_run else post_write_confirm([x['task_id'] for x in ingested])
    confirmation_errors = [x for x in confirmations if not x.get('ok')]
    manifest={'event':'safe_task_ingestion','timestamp':now(),'source':source,'payload':payload_label,'dry_run':dry_run,'ingested':ingested,'skipped':skipped,'errors':errors,'post_write_confirmations':confirmations,'post_write_confirmation_errors':confirmation_errors,'canonical_transaction':transaction,'task_ledger_owner':'v8_canonical_kernel','task_ledger_projection':'14_ledgers/tasks.jsonl','legacy_task_ledger':'cold_audit_read_only','live_forbidden':True}
    manifest['capacity_admission'] = capacity
    evidence_path = None
    if not dry_run:
        append_jsonl(MANIFEST, manifest)
        if write_evidence:
            EVID.mkdir(parents=True, exist_ok=True)
            evidence_path=EVID/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_cloud-hub-01_safe_task_ingestion_v7.json')
            evidence_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    return {
        'manifest': manifest,
        'evidence_path': str(evidence_path) if evidence_path else None,
    }

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--source', default='manual')
    ap.add_argument('--protect-hot', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args=ap.parse_args()
    raw_tasks=load_payload(args.payload)
    result = ingest_tasks(
        raw_tasks,
        source=args.source,
        protect_hot=args.protect_hot,
        dry_run=args.dry_run,
        payload_label=args.payload,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result['manifest']['errors'] or result['manifest']['post_write_confirmation_errors']:
        sys.exit(2)
if __name__=='__main__': main()
