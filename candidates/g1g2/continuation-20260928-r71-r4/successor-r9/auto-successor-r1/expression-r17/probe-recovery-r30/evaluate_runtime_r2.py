"""Carver independent R30 runtime readback; NOT a Signer or economic acceptance.
Hub-native: python -I -B evaluate_runtime_r2.py --output ACTOR_EMPTY_0700_DIR
Only actor outputs are written. Seven fixed checks; total budget 120 seconds.
Sequential observations are not an atomic snapshot or future recovery guarantee.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path('/opt/quant-fabric')
EXPR = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
HERE = EXPR / 'probe-recovery-r30'
R2_SHA = '1772f9c3cb560aa736788ac42955df365e6aacdbc6a7e4050e8e06ca5c6636b8'
OLD_SHA = '0617d88d722d29c9286ae4225e49571edb1d4f2b53a54c003666e9429238762e'
VERIFIER_SHA = 'e499cb3ae7987d7d3b3fd690d8abd983277a9179e9f15c85e1dfb109b7ff19d4'
QUAL_SHA = '2c73461481eb043b0a7122ae2c42cc6db9c40201a1cef5b1f0be0d875a74afa0'
SERVICES = ['cloud-hub-api.service', 'cloud-hub-api-tls.service', 'quant-fabric-self-operating-daemon.service']
START = time.monotonic()

def require(ok, detail):
    if not ok:
        raise ValueError(detail)

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def raw(path):
    require(time.monotonic() - START < 120, '120_second_budget_exhausted')
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'nonphysical_input:' + str(path))
    with path.open('rb') as stream:
        data = stream.read(2097153)
    require(len(data) <= 2097152, 'input_exceeds_2MiB:' + str(path))
    return data

def sha(data):
    return hashlib.sha256(data).hexdigest()

def bound(ref):
    path = ROOT / ref['path']
    require(path.is_relative_to(ROOT), 'reference_outside_ROOT')
    data = raw(path)
    require(sha(data) == ref['sha256'], 'hash_mismatch:' + str(path))
    require('bytes' not in ref or len(data) == ref['bytes'], 'byte_count_mismatch:' + str(path))
    return data

def doc(path):
    return json.loads(raw(path))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    out = parser.parse_args().output
    require(out.is_absolute() and out.resolve() == out and out.is_dir(), 'output_must_be_existing_physical_directory')
    require(out.parent == ROOT / '15_hub_acceptance', 'output_must_be_direct_private_acceptance_child')
    require(out.stat().st_uid == os.geteuid() and out.stat().st_mode & 0o777 == 0o700, 'output_uid_or_0700_mismatch')
    require(not any(out.iterdir()), 'output_must_be_empty')
    os.umask(0o077)
    result = {'author': 'Carver independent review context', 'formal_actor_role': False,
              'started_at': utc(), 'uid': os.geteuid(), 'manifest_sha256': R2_SHA, 'checks': {}}
    source = globals().get('EVALUATOR_SOURCE_BYTES')
    result['evaluator_sha256'] = sha(source if source is not None else raw(Path(__file__).absolute()))
    def check(name, fn):
        began = utc()
        try:
            details = fn()
            result['checks'][name] = {'status': 'PASS', 'started_at': began, 'ended_at': utc(), 'details': details}
        except Exception as exc:
            result['checks'][name] = {'status': 'FAIL', 'started_at': began, 'ended_at': utc(), 'error': type(exc).__name__ + ':' + str(exc)}
    m = {}
    def custody():
        data = raw(HERE / 'runtime-review-r2/manifest.json')
        require(sha(data) == R2_SHA, 'fixed_R2_manifest_pin')
        m.update(json.loads(data))
        require(m['supersedes_manifest']['sha256'] == OLD_SHA, 'old_manifest_pin')
        old = json.loads(bound(m['supersedes_manifest']))
        unique, duplicates = {}, []
        for ref in old['files']:
            if ref['path'] in unique:
                require(unique[ref['path']] == ref, 'conflicting_old_duplicate')
                duplicates.append(ref['path'])
            unique[ref['path']] = ref
        require(len(old['files']) == 87 and len(unique) == 86 and duplicates == [str((HERE / 'deploy.py').relative_to(ROOT))], 'old_87_86_identity')
        refs = {ref['path']: ref for ref in m['files']}
        added = {str(p.relative_to(ROOT)) for p in [HERE / 'runtime-review/manifest.json', HERE / 'freeze_runtime_r2.py', HERE / 'RUNTIME_INDEPENDENT_READBACK.md']}
        require(len(refs) == len(m['files']) == 89 and set(refs) - set(unique) == added, 'exact_89_unique_and_three_additions')
        require(all(refs[p] == ref for p, ref in unique.items()), 'original_86_refs_changed')
        excluded = {'files', 'manifest_id', 'generated_at', 'supersedes_manifest', 'evidence_correction'}
        require({k:v for k,v in m.items() if k not in excluded} == {k:v for k,v in old.items() if k not in excluded}, 'noncustody_semantics_changed')
        for ref in m['files']:
            require(type(ref['bytes']) is int, 'missing_bytes')
            bound(ref)
        return {'verified_unique_files': 89, 'preserved_unique_refs': 86, 'removed_identical_duplicates': duplicates, 'added_refs': sorted(added)}
    def authority():
        pointer = doc(ROOT / '09_configs/research_programs_v1.json')['development_supply']
        accepted = json.loads(bound(pointer['consumer_migration']))
        require(pointer['consumer_migration']['path'] == str((HERE / 'accepted/consumer_migration.json').relative_to(ROOT)), 'not_R30_pointer')
        require(accepted['scope'] == m['consumer_migration_scope'], 'pointer_scope_mismatch')
        require(pointer['proposal_layout_resume'] == accepted['scope']['proposal_layout_resume'], 'layout_pointer_mismatch')
        require({'path':pointer['path'], 'sha256':pointer['sha256']} == accepted['scope']['policy'], 'policy_pointer_mismatch')
        dep = json.loads(bound(m['deployment']))
        require(dep['qualification'] == accepted['acceptance'] == m['qualification'], 'qualification_receipt_mismatch')
        receipt = json.loads(bound(m['qualification']))
        sig = json.loads(bound(receipt['signature']))
        require(sig['manifest_path'] == str(HERE / 'review/manifest.json') and sig['manifest_sha256'] == QUAL_SHA, 'not_genuine_R30_manifest')
        verifier = EXPR / 'collect_acceptance.py'
        require(sha(raw(verifier)) == VERIFIER_SHA, 'retained_verifier_source_changed')
        proc = subprocess.run([sys.executable, '-I', '-B', str(verifier), '--signature', str(ROOT / receipt['signature']['path']), '--output', str(out / 'verifier')], capture_output=True, text=True, timeout=max(1, 120 - (time.monotonic() - START)))
        require(proc.returncode == 0, 'retained_verifier_failed:' + proc.stderr[-1500:])
        event = doc(out / 'verifier/registry-readback.json')
        require(event['canonical_accepted'] is True and event['canonical_revalidation_required'] is False and event['canonical_decision'] == sig['decision'] == 'ACCEPTED_WITH_NOTES', 'actual_registry_decision_mismatch')
        require(event['manifest_path'] == sig['manifest_path'] and event['manifest_sha256'] == QUAL_SHA, 'registry_R30_binding')
        require(json.loads(bound(receipt['registry_readback'])) == event, 'frozen_registry_readback_mismatch')
        return {'pointer': pointer['consumer_migration'], 'signature': receipt['signature'], 'event_id': event['event_id'], 'canonical_decision': event['canonical_decision'], 'verifier_stdout': proc.stdout.strip()}
    def pins():
        expected = m['consumer_migration_scope']['replacement_source_pins']
        require(len(expected) == 24, 'live_pin_count')
        for name, digest in expected.items():
            require(Path(name).name == name and sha(raw(ROOT / '10_scripts' / name)) == digest, 'live_pin_mismatch:' + name)
        return expected
    def launchers():
        plan = m['launcher_plan']; rows = plan['launchers']
        expected = {str(ROOT / '06_services/cloud-hub-api/run.sh'), str(ROOT / '06_services/cloud-hub-api/run-tls.sh'), '/etc/cron.d/quant-fabric-research-observer', '/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'}
        require(len(rows) == 4 and {row['target'] for row in rows} == expected, 'four_exact_launcher_targets')
        for row in rows:
            data = raw(Path(row['target']))
            require(data == raw(ROOT / row['staged_path']) and sha(data) == row['after_sha256'], 'launcher_bytes_mismatch:' + row['target'])
            require(plan['new_prefix'].encode() in data and plan['old_prefix'].encode() not in data, 'launcher_owner_scope_prefix')
        return rows
    def probe():
        wrapper = json.loads(bound(m['actual_probe']))
        require(type(wrapper['exit_code']) is int and wrapper['exit_code'] == 0 and wrapper['stderr'] == '', 'actual_probe_exit_or_stderr')
        q = json.loads(wrapper['stdout'])
        expected = {'status': 'R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS', 'replay_same': True, 'dispatch': False, 'model_calls': 0, 'production_registry_write': False, 'independent_mechanism_increment': False, 'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'}
        for key, value in expected.items():
            require(type(q[key]) is type(value) and q[key] == value, 'actual_probe_typed_field:' + key)
        require(q['full_package_written_only_to_inert_review_directory'] is True and q['economic_result'] is None, 'probe_not_inert')
        return {'reference': m['actual_probe'], 'exit_code': wrapper['exit_code'], 'seven_fields': expected, 'persisted_only_not_rerun': True}
    def cores():
        proc = subprocess.run(['systemctl', 'show', *SERVICES, '--property=Id,ActiveState,SubState,MainPID', '--no-pager'], capture_output=True, text=True, timeout=5)
        require(proc.returncode == 0, 'systemctl_show_failed')
        rows = [dict(line.split('=', 1) for line in block.splitlines() if '=' in line) for block in proc.stdout.strip().split('\n\n')]
        require(len(rows) == 3 and {row['Id'] for row in rows} == set(SERVICES), 'three_core_identities')
        require(all(row['ActiveState'] == 'active' and row['SubState'] == 'running' and int(row['MainPID']) > 0 for row in rows), 'core_not_active_running')
        return rows
    def worker():
        snapshot = doc(ROOT / '14_ledgers/latest_node_state.json'); w = snapshot['workers']['local-01']
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(w['last_seen'])).total_seconds()
        require('local-01' in snapshot['active_worker_nodes'] and 0 <= age <= 180, 'worker_freshness_or_active_identity')
        require(all(w[key] is True for key in ['canonical_authoritative', 'canonical_runtime_freshness_proven', 'latest_observation_authoritative']) and w['identity_conflict'] is False, 'worker_authority_snapshot')
        require(type(w['runtime_pid']) is int and w['runtime_pid'] > 0 and bool(w['runtime_instance_id']) and w['source_hash'] == w['runtime_source_hash'], 'worker_runtime_identity')
        return {'age_seconds': age, 'freshness_limit_seconds': 180, **{k:w[k] for k in ['last_seen', 'runtime_pid', 'runtime_instance_id', 'source_hash', 'runtime_source_hash', 'package_hash', 'manifest_identity_hash', 'canonical_authoritative', 'canonical_runtime_freshness_proven', 'latest_observation_authoritative', 'identity_conflict']}}
    for name, fn in [('custody_delta_89', custody), ('pointer_genuine_R30', authority), ('live_pins_24', pins), ('launchers_4', launchers), ('actual_probe_7_fields', probe), ('cores_3', cores), ('latest_worker_bounded', worker)]:
        check(name, fn)
    result.update(ended_at=utc(), elapsed_seconds=time.monotonic() - START)
    result['status'] = 'PASS' if all(c['status'] == 'PASS' for c in result['checks'].values()) else 'FAIL'
    limits = ['Sequential current-state reads; no lock/lease or atomic snapshot.', 'Worker is Hub heartbeat evidence, not an independent live Worker process/HTTP probe.', 'Persisted inert probe only; no rerun, crash/power-loss test, DB/OOS/economic validation.', 'No Signer, production mutation, model call, manual dispatch or formal acceptance.']
    payloads = {'raw.json': result, 'p0.json': {'level': 'P0', 'status': 'PASS', 'output_uid': os.geteuid(), 'output_mode': '0700', 'evaluator_sha256': result['evaluator_sha256'], 'no_signing_authority': True}, 'p1.json': {'level': 'P1', 'status': result['status'], 'checks': result['checks'], 'started_at': result['started_at'], 'ended_at': result['ended_at'], 'manifest_sha256': R2_SHA}, 'p2.json': {'level': 'P2', 'status': 'LIMITED', 'residual_risks': limits, 'economic_acceptance': False, 'formal_runtime_signature': False}}
    for name, payload in payloads.items():
        fd = os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            stream.write(json.dumps(payload, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'output': str(out), 'evaluator_sha256': result['evaluator_sha256'], 'checks': {k:v['status'] for k,v in result['checks'].items()}}))
    return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__':
    sys.exit(main())
