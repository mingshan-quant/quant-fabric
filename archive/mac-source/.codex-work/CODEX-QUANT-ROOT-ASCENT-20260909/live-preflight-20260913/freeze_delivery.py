"""Freeze scoped117 delivery; existing registry discovery only, never acceptance.

Main stages/runs this file on the identity-guarded Hub. Import has no effects.
"""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import urllib.request
import uuid

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
D = B.parent
F = B / 'frozen'
MANIFEST_ID = 'QF-20260913-PAIRED-LIVE-PREFLIGHT-CLOSURE-R1'
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
PARENT_SHA = 'ef7c99a5c6cbe2401998ade4110e9669ac56c6364b058efb3ca66771f90cb452'
SOURCE117 = 'e485489f91b350e9c3b77ebb81dce8c558c2b6effbfae77ac94e5c9990286eb7'
MANIFEST117 = 'aaf5d1e941f24b8a3f7c33515b439893b46220482e359c23a612034de46ff9a9'
ARCHIVE117 = '75210166dda450335ede274cde83b9fc8644bd57d7a1f56078a12f29c14f2e73'
DEPLOYED = {
    '06_services/cloud-hub-api/main.py', '10_scripts/paired_research_contract.py',
    '10_scripts/research_program_controller.py', '10_scripts/reporting_snapshot.py',
    '10_scripts/reporting_dimensions.py', '10_scripts/operating_report.py',
    '11_packages/local-worker-client_windows_v1/local_worker_client.py',
    '11_packages/local-worker-client_windows_v1/qf_paired_worker.py',
    '11_packages/local-worker-client_windows_v1/qf_paired_calibration.py',
}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def read(path):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode), 'nonregular_input')
    raw = path.read_bytes()
    after = path.lstat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) and
            len(raw) == after.st_size, 'input_changed_during_read')
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(path):
    return digest(read(path))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def ref(path, role, raw=None):
    raw = read(path) if raw is None else raw
    return {'path': str(path), 'sha256': digest(raw), 'bytes': len(raw), 'role': role}


def within(base, relative):
    path = base / relative
    require(path.resolve().is_relative_to(base.resolve()) and
            not any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(base)),
            'reference_outside_scope_or_symlink')
    return path


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def put_once(path, raw):
    if path.exists():
        require(read(path) == raw, 'immutable_file_conflict')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + path.name + '-' + uuid.uuid4().hex + '.pending')
    try:
        with temporary.open('xb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path, follow_symlinks=False)
        fsync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def checked_reference(row, base=R):
    path = within(base, Path(row['path']))
    raw = read(path)
    require(digest(raw) == row['sha256'] and len(raw) == row['bytes'], 'referenced_identity_mismatch')
    return raw


def inputs():
    parent = D / 'paired-readiness-20260913/frozen/delivery-manifest.json'
    require(sha(parent) == PARENT_SHA, 'parent_delivery_changed')
    facts_raw = read(B / 'delivery-facts.json')
    facts = json.loads(facts_raw)
    runtime_path = within(B, facts['runtime_receipt'])
    runtime_raw = read(runtime_path)
    runtime = json.loads(runtime_raw)
    proof_path = B / 'runtime-proof/verified-live-chain.json'
    proof_raw = read(proof_path)
    proof = json.loads(proof_raw)
    require(runtime['root']['sha256'] == ROOT_SHA and sha(R / '00_root_seed/current_root_package.json') == ROOT_SHA,
            'active_root_changed')
    require(proof['canonical_commits'] == [3365, 3367, 3368, 3369] and
            proof['real_authenticated117_same_handler'] is True and proof['frozen73_quality_complete'] is True and
            proof['economic_result_increment'] == proof['economic_execution_attempts'] == proof['models_called'] == 0 and
            proof['formal_acceptance'] is False, 'wrong_live_proof_scope')
    require(runtime['economic_result_increment'] == runtime['new_economic_attempts'] == 0 and
            runtime['independent_acceptance'] is False and
            runtime['canonical_program_reader']['validated_engineering_probe_excluded'] is True and
            proof['task_id'] not in runtime['canonical_program_reader']['task_ids'], 'economic_scope_mismatch')
    require(runtime['dispatch_gate']['dispatch_eligible'] is True and runtime['dispatch_gate']['blockers'] == [],
            'runtime_receipt_not_ready')
    worker = runtime['worker']
    require(worker['worker_version'] == '1.1.23.117' and worker['runtime_source_hash'] == SOURCE117 and
            worker['package_hash'] == ARCHIVE117 and worker['runtime_instance_id'] == proof['worker_generation'],
            'runtime117_identity_mismatch')
    manifest_raw = checked_reference(runtime['worker_manifest'])
    archive_raw = checked_reference(runtime['worker_archive'])
    require(digest(manifest_raw) == MANIFEST117 and digest(archive_raw) == ARCHIVE117, 'release117_pin_mismatch')
    manifest_obj = json.loads(manifest_raw)
    manifest_identity = digest(json.dumps(manifest_obj, ensure_ascii=True, sort_keys=True,
                                         separators=(',', ':'), allow_nan=False).encode())
    require(worker['manifest_identity_hash'] == manifest_identity and manifest_obj['source_hash'] == SOURCE117,
            'runtime_manifest_identity_mismatch')
    original_evidence = checked_reference(proof['evidence'])
    evidence_obj = json.loads(original_evidence)
    binding = evidence_obj['preflight_binding']
    require(evidence_obj['schema'] == 'qf_paired_live_preflight_evidence_v1' and
            evidence_obj['economic_authority_class'] == 'NON_ECONOMIC_DIAGNOSTIC' and
            all(evidence_obj[k] is False for k in ('engine_started', 'economic_execution_performed',
                'allocation_created', 'reservation_created', 'settlement_performed', 'formal_acceptance')) and
            evidence_obj['quality']['events'] == 73 and evidence_obj['quality']['no_economic_results_computed'] is True and
            binding['current_claim'] == {k: proof[k] for k in ('task_id', 'claim_id', 'worker_generation')} and
            binding['runtime_identity'] == {k: worker[k] for k in (
                'worker_version', 'runtime_source_hash', 'package_hash', 'manifest_identity_hash')}, 'raw_worker_proof_mismatch')
    evidence = []
    for row in facts['evidence']:
        path = within(B, row['relative_path'])
        raw = read(path)
        require(digest(raw) == row['sha256'], 'facts_evidence_hash_mismatch')
        if 'bytes' in row:
            require(len(raw) == row['bytes'], 'facts_evidence_size_mismatch')
        evidence.append(ref(path, row['role'], raw))
    recovery = B / 'worker/post-activation-recovery117/README.md'
    require(recovery.is_file(), 'tested_recovery_procedure_missing')
    payloads = {'DELIVERY.md': read(B / 'DELIVERY.md'), 'ACCEPTANCE-DELTA.md': read(B / 'ACCEPTANCE-DELTA.md'),
                'delivery-facts.json': facts_raw, 'runtime-receipt.json': runtime_raw,
                'verified-live-chain.json': proof_raw, 'worker-original-evidence.json': original_evidence,
                'worker-release-manifest.json': manifest_raw}
    deployed = []
    require({str(Path(row['path']).relative_to(R)) for row in runtime['deployed']} == DEPLOYED and
            len(runtime['deployed']) == len(DEPLOYED), 'deployed_inventory_mismatch')
    for row in runtime['deployed']:
        path = Path(row['path'])
        raw = checked_reference(row)
        relative = 'sources/' + str(path.relative_to(R))
        payloads[relative] = raw
        deployed.append({**ref(path, 'DEPLOYED_RUNTIME_SHA256', raw), 'frozen_path': str(F / relative)})
    evidence.extend([ref(runtime_path, 'RUNTIME_RECEIPT', runtime_raw), ref(proof_path, 'LIVE_ENGINEERING_CHAIN', proof_raw),
                     ref(Path(proof['evidence']['path']), 'ORIGINAL_NON_ECONOMIC_WORKER_EVIDENCE', original_evidence)])
    return parent, runtime, proof, evidence, payloads, deployed


def validate_frozen(folder, manifest, fingerprint, payloads):
    require(manifest['manifest_id'] == MANIFEST_ID and manifest['freeze_input_sha256'] == fingerprint and
            manifest['parent_delivery']['sha256'] == PARENT_SHA and manifest['independent_acceptance'] is False,
            'frozen_scope_or_input_conflict')
    actual = {str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file() or p.is_symlink()}
    commits = {name for name in ('delivery-manifest.json', '.manifest.pending') if (folder / name).exists()}
    require(len(commits) == 1, 'ambiguous_freeze_commit_record')
    require(actual == set(payloads) | commits, 'frozen_inventory_conflict')
    for name, raw in payloads.items():
        require(read(within(folder, name)) == raw, 'frozen_payload_conflict')
    require(manifest['files'] == [ref(F / name, 'FROZEN_BUILDER_ARTIFACT', payloads[name])
                                 for name in sorted(payloads)], 'frozen_manifest_file_binding_conflict')


def freeze(parent, runtime, proof, evidence, payloads, deployed):
    fingerprint = digest(encoded({'payloads': {k: digest(v) for k, v in payloads.items()},
                                  'evidence': evidence, 'parent': PARENT_SHA}))
    pending = '.manifest.pending'
    if F.exists():
        require(F.is_dir() and not F.is_symlink(), 'unsafe_existing_frozen_path')
        path = F / ('delivery-manifest.json' if (F / 'delivery-manifest.json').exists() else pending)
        require(path.is_file(), 'incomplete_frozen_without_commit_record_preserved_needs_reconciliation')
        manifest = json.loads(read(path))
        validate_frozen(F, manifest, fingerprint, payloads)
        if path.name == pending:
            os.rename(path, F / 'delivery-manifest.json')
            fsync_dir(F)
        return manifest
    stage = B / ('.freeze-stage-' + fingerprint[:24])
    require(not stage.is_symlink(), 'unsafe_staging_path')
    stage.mkdir(exist_ok=True)
    allowed = set(payloads) | {pending}
    require(all(str(p.relative_to(stage)) in allowed for p in stage.rglob('*') if p.is_file() or p.is_symlink()),
            'unrecognized_partial_stage_preserved')
    for name, raw in payloads.items():
        put_once(within(stage, name), raw)
    path = stage / pending
    if path.exists():
        manifest = json.loads(read(path))
    else:
        manifest = {
            'manifest_id': MANIFEST_ID, 'task_id': D.name, 'builder': 'OpenAI Codex',
            'registry_role': 'CURRENT_FROZEN_DELIVERY', 'immutable_delivery_manifest': True,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE', 'engineering_status': 'READY_FOR_GOVERNANCE',
            'independent_acceptance': False, 'whole_mission_complete': False, 'freeze_input_sha256': fingerprint,
            'active_root_sha256': ROOT_SHA, 'parent_delivery': ref(parent, 'PRESERVED_OLD_FROZEN_DELIVERY'),
            'criteria_authority': 'Original Mission and SOP-2.12; engineering evidence does not replace independent acceptance',
            'supersede_semantics': 'Scoped117 live-preflight successor; old failures,116 grant and originals preserved. No new economic attempt, allocation, settlement or acceptance.',
            'files': [ref(F / name, 'FROZEN_BUILDER_ARTIFACT', payloads[name]) for name in sorted(payloads)],
            'deployed_runtime': deployed, 'worker_manifest': runtime['worker_manifest'], 'worker_archive': runtime['worker_archive'],
            'worker_runtime_identity': runtime['worker'], 'live_engineering_chain': proof,
            'economic_result_increment': 0, 'new_economic_attempts': 0, 'evidence_references': evidence,
        }
        put_once(path, encoded(manifest))
    validate_frozen(stage, manifest, fingerprint, payloads)
    for p in stage.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    fsync_dir(stage)
    os.rename(stage, F)
    fsync_dir(B)
    os.rename(F / pending, F / 'delivery-manifest.json')
    fsync_dir(F)
    return manifest


def discover_and_receipt(parent):
    manifest_ref = ref(F / 'delivery-manifest.json', 'FROZEN_DELIVERY_MANIFEST')
    delivery_ref = ref(F / 'delivery-facts.json', 'BUILDER_FACTS')
    path = B / 'frozen-receipt.json'
    if path.exists():
        receipt = json.loads(read(path))
        require(receipt['manifest'] == manifest_ref and receipt['delivery'] == delivery_ref and
                receipt['qualified_review_claimed'] is False and receipt['acceptance_consumed'] is False and
                receipt['previous_manifest_unchanged'] == sha(parent), 'existing_receipt_conflict')
        return receipt  # Historical discovery receipt; no new review/consumption claim.
    sys.path.insert(0, str(R / '10_scripts'))
    import canonical_delivery_registry as registry
    with registry.LOCK.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = registry.read_jsonl(registry.LEDGER)
        changes = registry.discover_new({str(x.get('event_id') or '') for x in rows}, rows)
        state = registry.project(registry.read_jsonl(registry.LEDGER), changes)
        registry.atomic_json(registry.STATE, state)
        registry.atomic_json(registry.REPORT, state)
    matches = [row for row in state['deliveries'] if row.get('manifest_path') == str(F / 'delivery-manifest.json')]
    require(len(matches) == 1 and matches[0]['canonical_accepted'] is False, 'discovery_not_unaccepted_unique_delivery')
    receipt = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'manifest': manifest_ref,
        'delivery': delivery_ref, 'registry_discovery': matches[0], 'qualified_review_claimed': False,
        'acceptance_consumed': False, 'acceptance_key_accessed': False, 'previous_manifest_unchanged': sha(parent)}
    put_once(path, encoded(receipt))
    return receipt


def main():
    require(B == R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/live-preflight-20260913', 'guarded_hub_path_required')
    for key, expected in {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}.items():
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
            require(response.read(1024).decode().strip() == expected, 'hub_identity_mismatch')
    lock_path = B / '.freeze-delivery.lock'
    require(not lock_path.is_symlink(), 'unsafe_freeze_lock')
    with lock_path.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        values = inputs()
        for name in ('DELIVERY.md', 'ACCEPTANCE-DELTA.md', 'delivery-facts.json'):
            require(read(B / name) == values[4][name], 'builder_inputs_still_changing')
        freeze(*values)
        require(sha(values[0]) == PARENT_SHA, 'parent_changed_during_freeze')
        print(json.dumps(discover_and_receipt(values[0]), ensure_ascii=False))


if __name__ == '__main__':
    main()
