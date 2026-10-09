"""Read-only v2 custody over the original canonical task/result/evidence ledger.

No task dispatch, package download, engine invocation or economic authority.
The shared Worker consumer and Cloud arithmetic are deployment-pinned inputs.
"""
from contextlib import closing
from pathlib import Path, PureWindowsPath
import hashlib
import io
import json
import math
import sqlite3
import time
import zipfile

from native_execution_result_custody import require, identity, seconds, receipt_identity

SOURCE_TYPE = 'freqtrade_native_cost_sources_v2'
REPORT_TYPE = 'freqtrade_native_cost_settlement_v2'
MAX_HISTORY = 256
MAX_HISTORY_BYTES = 8 * 1024**2


def requested(params):
    # Keep legacy deployments lazy: importing this selector needs no new provider.
    cash = params.get('cashflow_evidence_contract') or {}
    native = params.get('native_execution_contract') or {}
    return (params.get('freqtrade_version') == '2026.9' or
            isinstance(cash, dict) and cash.get('schema') == 'cashflow_evidence_v2' or
            isinstance(native, dict) and native.get('schema') == 'qf_native_execution_contract_v3')


def history(root, task_id, *, deadline_monotonic=None):
    import qf_freqtrade_cost_consumer as cost
    identity(task_id, 'task_id')
    root = Path(root)
    require(root.is_absolute() and root.resolve(strict=True) == root, 'canonical_root_path')
    database = root / '14_ledgers/v8_canonical_core.sqlite3'
    require(database.resolve(strict=True) == database, 'canonical_database_path')
    deadline = min(float('inf') if deadline_monotonic is None else deadline_monotonic, time.monotonic() + 5)
    require(time.monotonic() < deadline, 'versioned_history_deadline')
    ledgers = [str(root / '14_ledgers' / name) for name in
               ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl')]
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        db.execute('BEGIN')
        rows, total = [], 0
        for path, raw, seq in db.execute(
                'SELECT ledger_path,payload_json,commit_seq FROM outbox '
                'WHERE ledger_path IN (?,?,?) AND json_extract(payload_json,?)=? '
                'ORDER BY commit_seq,ordinal LIMIT ?', (*ledgers, '$.task_id', task_id, MAX_HISTORY + 1)):
            total += len(raw.encode())
            require(len(rows) < MAX_HISTORY and total <= MAX_HISTORY_BYTES and time.monotonic() < deadline,
                    'versioned_history_bound')
            value = cost.decode(raw)
            require(type(seq) is int and seq > 0 and value.get('_v8_commit_seq', seq) == seq,
                    'canonical_sequence')
            value['_v8_commit_seq'] = seq
            rows.append((Path(path).name, value))
    return rows


def authenticated(row, claim, runtime):
    att = row.get('producer_attestation') or {}
    lineage = att.get('lineage') or {}
    observed = att.get('runtime_identity') or {}
    require(row.get('node_id') == claim.get('target_node') == 'local-01' and
            att.get('attestation_status') == 'VERIFIED' and att.get('runtime_identity_match') is True and
            att.get('authenticated_scope') == 'node_bound' and not att.get('conflicts') and
            lineage.get('task_id') == row.get('task_id') == claim.get('task_id') and
            lineage.get('claim_id') == claim.get('claim_id') and
            observed.get('runtime_instance_id') == claim.get('worker_generation'), 'versioned_authenticated_claim')
    require(str(observed.get('worker_version', '')).lstrip('Vv') == runtime.get('version') and
            all(observed.get(k) == runtime.get(k) and runtime.get(k)
                for k in ('source_hash', 'package_hash', 'manifest_identity_hash')), 'versioned_runtime_identity')
    require(claim['_v8_commit_seq'] < row['_v8_commit_seq'], 'versioned_claim_order')
    if row.get('event') == 'evidence_upload':
        receipt_identity(row, 'local-01')
        binding = att.get('artifact_binding') or {}
        require(binding.get('bound') is True and binding.get('hub_computed') is True,
                'versioned_hub_artifact_binding')
    else:
        # The canonical row node is already bound to the claim above. Result
        # attestations have no upload receipt, so check only their node fields.
        require(('node_id' not in att or att['node_id'] == row['node_id']) and
                ('node_id' not in lineage or lineage['node_id'] == row['node_id']),
                'versioned_result_node')
        require(lineage.get('result_id') == row.get('result_id') and row.get('result_id'),
                'versioned_result_identity')
        envelope = {k: row.get(k) for k in ('node_id', 'task_id', 'status', 'summary', 'details')}
        envelope.update(claim_id=claim['claim_id'], worker_generation=claim['worker_generation'])
        raw = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        binding = att.get('artifact_binding') or {}
        require(binding.get('bound') is True and binding.get('hub_computed') is True and
                binding.get('artifact_id') == 'result-envelope:' + row['result_id'] and
                binding.get('artifact_sha256') == hashlib.sha256(raw).hexdigest(), 'versioned_result_envelope')


def received(root, row, limit):
    import qf_freqtrade_cost_consumer as cost
    name = row.get('stored_as')
    require(type(name) is str and name not in ('', '.', '..') and
            Path(name).name == name and '/' not in name and '\\' not in name, 'versioned_receipt_path')
    raw = cost.plain_read(Path(root) / '03_evidence/inbox' / name, limit)
    require(type(row.get('size_bytes')) is int and len(raw) == row['size_bytes'] and
            cost.sha(raw) == row.get('content_sha256'), 'versioned_receipt_bytes')
    return raw, {'status': 'stored', 'file_id': name, 'size_bytes': len(raw),
                 'content_sha256': cost.sha(raw)}


def packaged_workspace(root, runtime, task_id):
    """Historic immutable package, not the current desired manifest or task paths."""
    import qf_freqtrade_cost_consumer as cost
    import qf_freqtrade_runtime_binding as binding
    import qf_freqtrade_candidate_observation as observation
    import re
    version = runtime.get('version')
    require(type(version) is str and re.fullmatch(r'1\.1\.23\.[0-9]+', version), 'versioned_package_version')
    stem = 'local-worker-client_windows_v' + version
    package_root = Path(root) / '11_packages'
    # Release notes are not cashflow-export fields (and can exceed 4096 chars).
    manifest = json.loads(cost.plain_read(package_root / (stem + '_manifest.json'), 4 * 1024**2),
                          object_pairs_hook=cost.legacy._unique_object,
                          parse_constant=cost.legacy._invalid_constant)
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    require(cost.sha(encoded) == runtime['manifest_identity_hash'] and
            manifest.get('package_hash') == runtime['package_hash'] and
            manifest.get('source_hash') == runtime['source_hash'] and
            str(manifest.get('worker_version', '')).lstrip('Vv') == version, 'versioned_historical_package')
    raw = cost.plain_read(package_root / (stem + '.zip'), 128 * 1024**2)
    require(cost.sha(raw) == runtime['package_hash'], 'versioned_package_bytes')
    rows = manifest.get('files')
    require(type(rows) is list and len(rows) <= 512 and
            len({r['path'] for r in rows}) == len(rows), 'versioned_package_inventory')
    pins = {r['path']: r['sha256'] for r in rows}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(len(archive.namelist()) == len(set(archive.namelist())) <= 512, 'versioned_package_duplicates')
        client = archive.getinfo('local_worker_client.py')
        require(0 < client.file_size <= 2 * 1024**2 and
                pins.get(client.filename) == runtime['source_hash'] == cost.sha(archive.read(client)),
                'versioned_runtime_source_bytes')
        # These exact modules own the fixed workspace identity and source consumer.
        for module in (cost, binding, observation):
            name = Path(module.__file__).name
            info = archive.getinfo(name)
            require(0 < info.file_size <= 1024**2 and
                    pins.get(name) == cost.sha(cost.plain_read(module.__file__, 1024**2)) == cost.sha(archive.read(info)),
                    'versioned_shared_package_pin')
        for name, pin in cost.PROVIDERS.items():
            name = 'freqtrade-cost-v2/' + name
            info = archive.getinfo(name)
            require(0 < info.file_size <= 256 * 1024 and pins.get(name) == pin == cost.sha(archive.read(info)),
                    'versioned_cloud_package_pin')
        for name, pin in ((observation.REQUEST_FILE, observation.REQUEST_SHA256),
                          (observation.RECEIPT_FILE, observation.RECEIPT_SHA256)):
            info = archive.getinfo(name)
            require(0 < info.file_size <= 1024**2 and pins.get(name) == pin and
                    cost.sha(archive.read(info)) == pin, 'versioned_original_install_pin')
    return str(binding._workspace(observation.IDENTITY, task_id))


def recompute_result(root, task_id, result_id, *, deadline_monotonic=None):
    """Authenticate from canonical storage, then invoke the exact shared consumer.

    Original task/result IDs are selectors only. No caller-supplied authority or
    ACK is accepted. Replays retain the original generation/package/window.
    """
    import qf_freqtrade_cost_consumer as cost
    deadline = min(float('inf') if deadline_monotonic is None else deadline_monotonic, time.monotonic() + 12)
    rows = history(root, task_id, deadline_monotonic=deadline)
    results = [v for p, v in rows if p == 'results.jsonl' and v.get('result_id') == result_id]
    require(len(results) == 1, 'versioned_unique_result')
    result = results[0]
    cid = (result.get('producer_attestation') or {}).get('lineage', {}).get('claim_id')
    tasks = [v for p, v in rows if p == 'tasks.jsonl' and v['_v8_commit_seq'] < result['_v8_commit_seq']]
    claims = [v for v in tasks if v.get('status') == 'claimed' and v.get('claim_id') == cid]
    require(len(claims) == 1, 'versioned_unique_claim')
    claim = claims[0]
    terminals = [v for p, v in rows if p == 'tasks.jsonl' and
                 v.get('result_id') == result_id and v['_v8_commit_seq'] == result['_v8_commit_seq']]
    require(len(terminals) == 1 and terminals[0].get('claim_id') == cid and
            terminals[0].get('worker_generation') == claim.get('worker_generation') and
            terminals[0].get('result_fence_status') == 'lease_fence_match' and
            terminals[0].get('status') == ('completed' if result.get('status') == 'success' else 'partial'),
            'versioned_terminal_fence')
    fields = ('task_type', 'target_node', 'params', 'require_worker_version', 'required_capabilities')
    require(claim.get('task_type') == 'freqtrade_min_backtest' and claim.get('lease_fencing_required') is True and all(
        all(v.get(k) == claim.get(k) for k in fields) for v in tasks + terminals), 'versioned_historical_task_mutation')
    params = claim['params']
    cost.validate_request(params)
    require(params.get('research_only') is True and params.get('candidate_stage') == 'discovery' and
            params.get('live_forbidden') is True and params.get('dry_run_forbidden') is True and
            not params.get('oos_timerange'), 'versioned_development_only')
    runtime = params['require_cashflow_worker_identity']
    authenticated(result, claim, runtime)
    require(result.get('event') == 'task_result' and result.get('status') in ('success', 'partial'),
            'versioned_result_status')
    details = result.get('details') or {}
    require(result.get('details_hash') == cost.sha(json.dumps(details, sort_keys=True, ensure_ascii=False).encode()),
            'versioned_details_hash')
    require(details.get('task_id') == task_id and details.get('financial_status') == 'HELD' and
            details.get('formal_acceptance') is False and details.get('runtime_authorization') is False,
            'versioned_result_scope')
    selected = []
    for typ, limit in ((SOURCE_TYPE, cost.MAX_CAPSULE), (REPORT_TYPE, 8 * 1024**2)):
        candidates = [v for p, v in rows if p == 'evidence_index.jsonl' and v.get('evidence_type') == typ and
                      (v.get('producer_attestation') or {}).get('lineage', {}).get('claim_id') == cid and
                      v['_v8_commit_seq'] < result['_v8_commit_seq']]
        require(len(candidates) == 1, 'versioned_unique_' + typ)
        row = candidates[0]
        authenticated(row, claim, runtime)
        require(row.get('event') == 'evidence_upload', 'versioned_upload_event')
        raw, ack = received(root, row, limit)
        selected.append((row, raw, ack))
    (source_index, capsule, archive_ack), (report_index, report_raw, report_ack) = selected
    require(source_index['_v8_commit_seq'] < report_index['_v8_commit_seq'] < result['_v8_commit_seq'] and
            archive_ack['file_id'] != report_ack['file_id'], 'versioned_receipt_order')
    report = cost.decode(report_raw)
    process = report['process']
    window = tuple(cost.artifact.execution_window(process))
    require(window[0] >= math.floor(seconds(claim.get('claimed_at'), 'canonical_claim_time')) - 2 and
            window[1] <= math.ceil(seconds(source_index.get('timestamp'), 'source_receipt_time')) + 2 and
            seconds(source_index['timestamp'], 'source_time') <= seconds(report_index['timestamp'], 'report_time')
            <= seconds(result.get('timestamp'), 'result_time') + 2, 'versioned_execution_window')
    workspace = packaged_workspace(root, runtime, task_id)
    require(time.monotonic() < deadline, 'versioned_recompute_deadline')
    require(PureWindowsPath(process.get('cwd', '')) == PureWindowsPath(workspace), 'versioned_process_workspace')
    # Read only bounded data members to derive hashes. Never copy binding.json's
    # authority. The shared parser subsequently validates the COMPLETE inventory.
    with zipfile.ZipFile(io.BytesIO(capsule)) as archive:
        require(len(archive.infolist()) == len(cost.PARTS) and
                len(set(archive.namelist())) == len(cost.PARTS), 'versioned_capsule_inventory')
        parts = {}
        for name in ('native.zip', 'observation.json', 'request.json', 'summary.json'):
            info = archive.getinfo(name)
            require(0 < info.file_size <= cost.PARTS[name], 'versioned_part_size')
            parts[name] = archive.read(info)
    summary = details['structured_backtest_result']
    require(parts['request.json'] == cost.canonical(params) and
            parts['summary.json'] == cost.canonical(summary), 'versioned_request_summary_originals')
    with zipfile.ZipFile(io.BytesIO(parts['native.zip'])) as native:
        names = [n for n in native.namelist() if n.endswith('.json') and
                 not n.endswith(('_config.json', '.meta.json'))]
        require(len(names) == 1 and '/' not in names[0] and '\\' not in names[0], 'versioned_native_basename')
        basename = names[0][:-5] + '.zip'
    authority = cost.SourceAuthority(task_id=task_id, claim_id=identity(cid, 'claim_id'),
        worker_generation=identity(claim.get('worker_generation'), 'generation'),
        package_sha256=runtime['package_hash'], worker_source_sha256=runtime['source_hash'],
        workspace=workspace, window=window, archive_basename=basename,
        archive_sha256=cost.sha(parts['native.zip']), request_sha256=cost.sha(cost.canonical(params)),
        summary_sha256=cost.sha(cost.canonical(summary)), observation_sha256=cost.sha(parts['observation.json']))
    settled = cost.settle_produced(capsule, report_raw, authority=authority,
                                  capsule_receipt=archive_ack, report_receipt=report_ack)
    require(settled.get('conformant') is True, 'versioned_shared_settlement')
    computed = cost.recompute_v2(capsule, authority=authority, receipt=archive_ack)
    require(computed.get('conformant') is True and
            computed['report']['cashflow'] == summary.get('trade_cashflow_evidence'), 'versioned_recomputed_summary')
    require(time.monotonic() < deadline, 'versioned_recompute_deadline')
    refs = [{'evidence_id': row['evidence_id'], 'kernel_commit_seq': row['_v8_commit_seq'],
             'path': str(Path(root) / '03_evidence/inbox' / row['stored_as']), 'sha256': row['content_sha256']}
            for row, _, _ in selected]
    return {'schema': 'hub_native_cost_custody_v2', 'report': computed['report'], 'sources': refs,
            'source_authority': cost.authority_fields(authority), 'hub_recomputed': True,
            'params_sha256': cost.sha(cost.canonical(params)),
            'task_id': task_id, 'result_id': result_id, 'kernel_commit_seq': result['_v8_commit_seq'],
            'financial_status': 'HELD', 'formal_acceptance': False, 'economic_promotion': False,
            'runtime_authorization': False}


def program_results(program, tasks, root, *, deadline_monotonic=None):
    """Connect the existing program reader to results, not a fabricated v1 index."""
    import qf_freqtrade_cost_consumer as cost
    deadline = min(float('inf') if deadline_monotonic is None else deadline_monotonic, time.monotonic() + 12)
    selected = {}
    for task in tasks:
        params = task.get('params') or {}
        if params.get('research_program_id') == program['program_id'] and requested(params):
            selected[task['task_id']] = params
    require(len(selected) <= 8, 'versioned_program_task_bound')
    outcomes, references = {}, {}
    for task_id, params in selected.items():
        cost.validate_request(params)
        for ledger, result in history(root, task_id, deadline_monotonic=deadline):
            if ledger != 'results.jsonl' or result.get('status') not in ('success', 'partial'):
                continue
            ref = recompute_result(root, task_id, result['result_id'], deadline_monotonic=deadline)
            require(ref['params_sha256'] == cost.sha(cost.canonical(params)), 'versioned_program_params')
            trial = params['research_program_trial_id']
            cash = ref['report']['cashflow']
            require(trial not in outcomes or outcomes[trial] == cash, 'versioned_conflicting_results')
            outcomes[trial], references[trial] = cash, ref
    return outcomes, references
