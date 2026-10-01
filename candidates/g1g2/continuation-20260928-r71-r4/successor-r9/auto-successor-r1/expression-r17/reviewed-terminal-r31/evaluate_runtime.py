"""Carver fixed R31 runtime readback, not a Signer or economic acceptance.
Hub-native Python -I -B; --output existing empty actor-owned 0700 child of
/opt/quant-fabric/15_hub_acceptance. Only that directory receives output.
No DB, network, lease, probe rerun, economic generation or model calls.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time

ROOT = Path('/opt/quant-fabric')
EXPR = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
HERE = EXPR / 'reviewed-terminal-r31'
RUNTIME_SHA = '17f1c1b69bd44e546c25041a32b306b87f4370dc509fb25f75aaa93894dc0e1b'
DEPLOY_SHA = '9698a31574c9717e5cf4f1d7d97fb092d3062cb083031fe5d6ab876fb813b5ad'
QUAL_SHA = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'
RECEIPT_SHA = 'b51530c2fc7aeffd7840aae06bcb88df9e8ca73243daf52e485bc896225cf34a'
SIGNATURE_SHA = '3e4a169209536b861d75a32991a06a819b3c52fc282ef23a1bf3a4f0f456b67f'
VERIFIER_SHA = 'e499cb3ae7987d7d3b3fd690d8abd983277a9179e9f15c85e1dfb109b7ff19d4'
POINTER_SHA = '69178fd6ab85edb55c9e2e8c3e711c9a5ab003f05b526936d36e70d0e3b8ec40'
DISPOSITION_SHA = 'd502d4e7e7305997d2cfbd37eb0f7bab54ffd2a0f48991646b874681a974eb30'
PROGRAM_SHA = '3b90634eb12dbfd0a4f5ff6a3bbe3dd5f99bf3deeafa45cb3a5327b134d306f2'
PROGRAM = ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json'
SERVICES = ['cloud-hub-api.service', 'cloud-hub-api-tls.service', 'quant-fabric-self-operating-daemon.service']
START = time.monotonic()

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def raw(path, limit=2097152):
    require(time.monotonic() - START < 120, 'runtime_budget_120_seconds')
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file:' + str(path))
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'bounded_input:' + str(path))
    return data

def doc(path, expected=None):
    data = raw(path)
    require(expected is None or sha(data) == expected, 'fixed_pin:' + str(path))
    return json.loads(data)

def bound(ref):
    rel = Path(ref['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_scope')
    data = raw(ROOT / rel, 8388608)
    require(sha(data) == ref['sha256'], 'reference_hash:' + str(rel))
    require('bytes' not in ref or type(ref['bytes']) is int and len(data) == ref['bytes'], 'reference_bytes:' + str(rel))
    return data

def core_rows():
    proc = subprocess.run(['systemctl', 'show', *SERVICES, '--property=Id,ActiveState,SubState,MainPID', '--no-pager'], capture_output=True, text=True, timeout=5)
    require(proc.returncode == 0, 'core_read_failed')
    rows = [dict(line.split('=', 1) for line in block.splitlines() if '=' in line) for block in proc.stdout.strip().split('\n\n')]
    require(len(rows) == 3 and {r['Id'] for r in rows} == set(SERVICES), 'three_core_identities')
    require(all(r['ActiveState'] == 'active' and r['SubState'] == 'running' and int(r['MainPID']) > 0 for r in rows), 'core_not_active_running')
    return {r['Id']: r for r in rows}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    out = parser.parse_args().output
    require(out.is_absolute() and out.resolve() == out and out.is_dir(), 'existing_physical_output')
    require(out.parent == ROOT / '15_hub_acceptance' and out.stat().st_uid == os.geteuid() and out.stat().st_mode & 0o777 == 0o700, 'private_actor_output')
    require(not any(out.iterdir()), 'empty_output_required')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
    signal.alarm(120)
    output_fds = set()
    def audit(event, args):
        if event == 'open' and args[2] & (1 | 2 | 64 | 512 | 1024):
            if type(args[0]) is int:
                require(args[0] in output_fds, 'unregistered_output_descriptor')
            else:
                require(isinstance(args[0], (str, bytes, os.PathLike)) and Path(os.fsdecode(args[0])).resolve().is_relative_to(out), 'no_writes_outside_actor_output')
        if event in {'sqlite3.connect', 'socket.connect', 'os.system'}:
            raise PermissionError('no_DB_network_or_shell')
        if event == 'subprocess.Popen':
            argv = args[1]
            allowed = (argv[:2] == ['systemctl', 'show'] or argv == [sys.executable, '-I', '-B', str(EXPR / 'collect_acceptance.py'), '--signature', str(ROOT / receipt['signature']['path']), '--output', str(out / 'verifier')])
            require(allowed, 'subprocess_not_in_readback_allowlist')
    sys.addaudithook(audit)
    result = {'author': 'Carver independent review context', 'formal_actor_role': False, 'uid': os.geteuid(), 'started_at': utc(), 'runtime_sha256': RUNTIME_SHA, 'checks': {}}
    source = globals().get('EVALUATOR_SOURCE_BYTES')
    result['evaluator_sha256'] = sha(source if source is not None else raw(Path(__file__).absolute()))
    m, qual, dep, receipt, state = {}, {}, {}, {}, {}
    def check(name, fn):
        began = utc()
        try:
            value = fn()
            limited = isinstance(value, dict) and value.get('limited') is True
            result['checks'][name] = {'status': 'LIMITED' if limited else 'PASS', 'started_at': began, 'ended_at': utc(), 'details': value}
        except Exception as exc:
            result['checks'][name] = {'status': 'FAIL', 'started_at': began, 'ended_at': utc(), 'error': type(exc).__name__ + ':' + str(exc)}
    def custody():
        m.update(doc(HERE / 'runtime-review/manifest.json', RUNTIME_SHA))
        qual.update(doc(HERE / 'review/manifest.json', QUAL_SHA))
        dep.update(doc(HERE / 'review/deployment.json', DEPLOY_SHA))
        refs = {r['path']: r for r in m['files']}
        require(len(m['files']) == len(refs) <= 128 and len(qual['files']) == 118, 'unique_bounded_manifest')
        for ref in m['files']:
            require(type(ref.get('bytes')) is int and 0 <= ref['bytes'] <= 8388608, 'manifest_bytes_required')
            bound(ref)
        require(all(refs.get(r['path']) == r for r in qual['files']), 'frozen_118_refs_changed')
        require(m['consumer_migration_scope'] == qual['consumer_migration_scope'] and m['consumer_owner_scope'] == qual['consumer_owner_scope'] and m['launcher_plan'] == qual['launcher_plan'], 'qualified_scope_changed')
        require(m['deployment']['sha256'] == DEPLOY_SHA and dep['manifest']['sha256'] == QUAL_SHA and m['actual_probe'] == dep['probe'], 'runtime_receipt_probe_binding')
        require(m['qualification'] == dep['qualification'] and m['qualification']['sha256'] == RECEIPT_SHA, 'qualification_binding')
        require(dep['status'] == 'DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED' and dep['historical_observation_only'] is True and dep['requires_current_pointer_and_pins'] is True, 'receipt_not_historical')
        require(m['current_deployment_state'] == 'REQUIRES_LIVE_AUTHORITY_CHECK' and 'candidate_deployed' not in m, 'historical_file_not_current_authority')
        return {'runtime_unique_refs': len(refs), 'unchanged_qualification_refs': 118, 'deployment_sha256': DEPLOY_SHA}
    def authority():
        receipt.update(json.loads(bound(m['qualification'])))
        require(receipt['signature']['sha256'] == SIGNATURE_SHA, 'qualified_signature_pin')
        sig = json.loads(bound(receipt['signature']))
        require(sig['manifest_path'] == str(HERE / 'review/manifest.json') and sig['manifest_sha256'] == QUAL_SHA, 'R31_source_qualification')
        require(sha(raw(EXPR / 'collect_acceptance.py')) == VERIFIER_SHA, 'retained_verifier_pin')
        proc = subprocess.run([sys.executable, '-I', '-B', str(EXPR / 'collect_acceptance.py'), '--signature', str(ROOT / receipt['signature']['path']), '--output', str(out / 'verifier')], capture_output=True, text=True, timeout=max(1, 120 - (time.monotonic() - START)))
        require(proc.returncode == 0, 'genuine_original_verifier_failed:' + proc.stderr[-1000:])
        event = doc(out / 'verifier/registry-readback.json')
        require(event == json.loads(bound(receipt['registry_readback'])), 'current_registry_not_frozen_consumption')
        require(event['canonical_accepted'] is True and event['canonical_revalidation_required'] is False and event['status'] == event['event_type'] == 'CANONICAL_ACCEPTED' and event['canonical_decision'] == sig['decision'], 'current_accepted_authority')
        return {'source_signature': receipt['signature'], 'event_id': event['event_id'], 'canonical_decision': event['canonical_decision'], 'verifier_source_sha256': VERIFIER_SHA, 'not_runtime_signature': True}
    def pointer_and_sources():
        pointer = doc(ROOT / '09_configs/research_programs_v1.json')['development_supply']
        expected = {'path': str((HERE / 'accepted/consumer_migration.json').relative_to(ROOT)), 'sha256': POINTER_SHA}
        require(pointer['consumer_migration'] == expected, 'current_R31_pointer')
        accepted = json.loads(bound(expected)); scope = m['consumer_migration_scope']
        require(accepted['scope'] == scope and accepted['acceptance'] == m['qualification'], 'current_scope_qualification')
        require(pointer['proposal_layout_resume'] == scope['proposal_layout_resume'] and {'path': pointer['path'], 'sha256': pointer['sha256']} == scope['policy'], 'original_policy_layout_preserved')
        pins = scope['replacement_source_pins']; require(len(pins) == 24, '24_live_source_pins')
        for name, digest in pins.items():
            require(Path(name).name == name and sha(raw(ROOT / '10_scripts' / name)) == digest, 'live_source:' + name)
        state['pointer'] = expected
        return {'current_pointer': expected, 'live_source_pins': pins}
    def launchers():
        plan = m['launcher_plan']; rows = plan['launchers']
        expected = {str(ROOT / '06_services/cloud-hub-api/run.sh'), str(ROOT / '06_services/cloud-hub-api/run-tls.sh'), '/etc/cron.d/quant-fabric-research-observer', '/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'}
        require(len(rows) == 4 and {r['target'] for r in rows} == expected, 'exact_four_launcher_targets')
        for row in rows:
            body = raw(Path(row['target']))
            require(sha(body) == row['after_sha256'] and body == raw(ROOT / row['staged_path']), 'launcher_exact_bytes')
            require(body.count(plan['new_prefix'].encode()) == 1 and plan['old_prefix'].encode() not in body, 'launcher_scope_prefix')
        for path, digest in plan['unchanged_production_owner_pins'].items():
            require(sha(raw(Path(path))) == digest, 'owner_source:' + path)
        return rows
    def cores_and_pid_scope():
        rows = core_rows()
        flags = {'--root': str(ROOT), '--scope': str(HERE / 'review/consumer_migration_scope.json'), '--scope-sha256': sha(raw(HERE / 'review/consumer_migration_scope.json')), '--owner-scope': str(HERE / 'review/consumer_owner_scope.json'), '--owner-scope-sha256': sha(raw(HERE / 'review/consumer_owner_scope.json'))}
        for row in rows.values():
            argv = raw(Path('/proc') / row['MainPID'] / 'cmdline', 16384).decode().split('\0')
            require(str(ROOT / '10_scripts/research_consumer_bootstrap.py') in argv, 'PID_bootstrap_identity')
            for flag, value in flags.items():
                require(argv.count(flag) == 1 and argv[argv.index(flag) + 1] == value, 'PID_scope_flag:' + flag)
            entry = argv[argv.index('--entry') + 1]
            require(entry in m['consumer_owner_scope']['entrypoints'] and sha(raw(Path(entry))) == m['consumer_owner_scope']['entrypoints'][entry], 'PID_entry_source_pin')
            row['checked_entry'] = entry
        state['cores'] = rows
        return {'cores': rows, 'scope_flags': flags, 'resident_modules_directly_inspected': False}
    def persisted_probe():
        wrapper = json.loads(bound(m['actual_probe']))
        require(type(wrapper['exit_code']) is int and wrapper['exit_code'] == 0 and wrapper['stderr'] == '', 'actual_probe_exit')
        q = json.loads(wrapper['stdout'])
        expected = {'status': 'R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS', 'replay_same': True, 'dispatch': False, 'model_calls': 0, 'production_registry_write': False, 'independent_mechanism_increment': False, 'economic_result_upgraded': False}
        for key, value in expected.items():
            require(type(q[key]) is type(value) and q[key] == value, 'probe_typed_field:' + key)
        require(q['economic_result'] is None and q['sample_class'] == 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'probe_economic_authority')
        terminal = q['reviewed_terminal']
        require(terminal['status'] == 'BUDGET_COMPLETE' and terminal['review_settled_trials'] == ['trial'] and terminal['no_refund_or_automatic_budget_refill'] is True and terminal['review_disposition']['sha256'] == DISPOSITION_SHA, 'actual_original_terminal')
        require(type(q['cost_inputs']['cashflow_evidence_contract']['max_trades']) is int and q['cost_inputs']['cashflow_evidence_contract']['max_trades'] == 1000, 'original_cap_not_upgraded')
        state['probe'] = q
        return {'actual_probe': m['actual_probe'], 'typed_fields': expected, 'reviewed_terminal': terminal, 'original_cap': 1000, 'rerun': False}
    def immutable_history():
        for rel, digest in qual['history_unchanged'].items():
            require(sha(raw(ROOT / rel)) == digest, 'original_request_decision_history')
        program = doc(PROGRAM, PROGRAM_SHA); trial = program['trials'][0]
        task = json.loads(bound({'path': trial['task_payload_path'], 'sha256': trial['task_payload_sha256']}))
        params = task['params']; contract = params['cashflow_evidence_contract']
        state['worker_expected'] = params['require_cashflow_worker_identity']
        evpath = ROOT / '03_evidence/inbox/2026-09-30T20-07-00_local-01_67eafc266bce_freqtrade_min_backtest_local-01_20260930T200658Z.json'
        ev = doc(evpath, 'd54afd85a5475590adf79bb8a3c7aed4446f2389d19950da50fdf7dce631f964')
        cash = ev['structured_backtest_result']['trade_cashflow_evidence']
        require(cash['contract'] == contract and contract['max_trades'] == 1000 and cash['status'] == 'INVALID' and cash['valid'] is False and cash['errors'] == [{'code': 'trade_limit_exceeded', 'field': 'trades'}] and cash['count']['observed'] == 4240, 'original_failure_or_cap_rewritten')
        require(params['fee'] == program['cost_model']['fee_per_side'] == 0.0005 and params['slippage_assumption'] == program['cost_model']['slippage_per_side'] == 0.0005, 'immutable_effective_costs')
        require(state['probe']['cost_inputs'] == {'cashflow_evidence_contract': contract, 'stake_amount': params['stake_amount'], 'leverage': params['leverage'], 'timerange': params['timerange']}, 'probe_immutable_cost_inputs')
        disposition = json.loads(bound(state['probe']['reviewed_terminal']['review_disposition']))
        require(disposition['boundaries']['no_refund'] is True and disposition['boundaries']['contract_cap_unchanged'] is True and disposition['covered_trials'][0]['consumed'] is False, 'raw_not_formal_outcome')
        return {'program_sha256': PROGRAM_SHA, 'task_sha256': trial['task_payload_sha256'], 'original_cashflow_canonical_sha256': cash['canonical_sha256'], 'original_status': 'INVALID', 'observed': 4240, 'max_trades': 1000, 'formal_economic_outcome': False, 'fees_unchanged': True}
    def worker():
        snapshot = doc(ROOT / '14_ledgers/latest_node_state.json'); w = snapshot.get('workers', {}).get('local-01')
        if not w or not w.get('last_seen'):
            return {'limited': True, 'reason': 'no_worker_heartbeat_observation', 'root_failure_inferred': False}
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(w['last_seen'])).total_seconds()
        selected = {k: w.get(k) for k in ['last_seen', 'runtime_pid', 'runtime_instance_id', 'source_hash', 'runtime_source_hash', 'package_hash', 'manifest_identity_hash', 'canonical_authoritative', 'canonical_runtime_freshness_proven', 'latest_observation_authoritative', 'identity_conflict']}
        if age > 180 or age < 0 or 'local-01' not in snapshot.get('active_worker_nodes', []):
            return {'limited': True, 'reason': 'stale_offline_or_clock_inconsistent_heartbeat', 'age_seconds': age, 'root_failure_inferred': False, **selected}
        require(all(w.get(k) is True for k in ['canonical_authoritative', 'canonical_runtime_freshness_proven', 'latest_observation_authoritative']) and w.get('identity_conflict') is False and w['source_hash'] == w['runtime_source_hash'], 'fresh_worker_identity_conflict')
        require(type(w.get('runtime_pid')) is int and w['runtime_pid'] > 0 and bool(w.get('runtime_instance_id')), 'worker_runtime_observation')
        require(w.get('worker_version', '').lstrip('Vv') == state['worker_expected']['version'] and all(w.get(k) == state['worker_expected'][k] for k in ['source_hash', 'package_hash', 'manifest_identity_hash']), 'worker_frozen_identity_mismatch')
        return {'age_seconds': age, 'freshness_limit_seconds': 180, 'evidence_basis': 'Hub_heartbeat_not_independent_Worker_process_probe', **selected}
    def stable_readback():
        require(doc(ROOT / '09_configs/research_programs_v1.json')['development_supply']['consumer_migration'] == state['pointer'], 'pointer_changed_during_readback')
        for name, digest in m['consumer_migration_scope']['replacement_source_pins'].items():
            require(sha(raw(ROOT / '10_scripts' / name)) == digest, 'source_changed_during_readback')
        after = core_rows()
        require(all(after[k]['MainPID'] == state['cores'][k]['MainPID'] for k in SERVICES), 'core_PID_changed_during_readback')
        return {'pointer_sources_PIDs_stable': True, 'atomic_snapshot_claim': False}
    for name, fn in [('unique_runtime_custody', custody), ('genuine_source_qualification', authority), ('current_pointer_24_sources', pointer_and_sources), ('exact_four_launchers', launchers), ('three_cores_PID_source_scope', cores_and_pid_scope), ('persisted_actual_terminal_probe', persisted_probe), ('immutable_original_history_cost_failure', immutable_history), ('fresh_worker_truth', worker), ('end_readback_stability', stable_readback)]:
        check(name, fn)
    statuses = [c['status'] for c in result['checks'].values()]
    result.update(status='FAIL' if 'FAIL' in statuses else 'PASS_WITH_LIMITS' if 'LIMITED' in statuses else 'PASS', ended_at=utc(), elapsed_seconds=time.monotonic() - START)
    residuals = ['Sequential readback, no lease/lock or crash/recovery guarantee.', 'PID cmdline and on-disk closure, not direct resident-module memory inspection.', 'Persisted actual full gate/probe only; no new program_runtime/DB or economic execution.', 'Heartbeat may be LIMITED without attributing failure to R31.', 'Source qualification verification is not a runtime signature, economic acceptance or deployment authority.']
    payloads = {'raw.json': result, 'p0.json': {'level': 'P0', 'status': 'PASS', 'private_output_uid': os.geteuid(), 'evaluator_sha256': result['evaluator_sha256'], 'no_signing_authority': True}, 'p1.json': {'level': 'P1', 'status': result['status'], 'checks': result['checks'], 'started_at': result['started_at'], 'ended_at': result['ended_at']}, 'p2.json': {'level': 'P2', 'status': 'LIMITED', 'residuals': residuals, 'economic_acceptance': False, 'formal_runtime_signature': False}}
    for name, payload in payloads.items():
        fd = os.open(out / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        output_fds.add(fd)
        try:
            with os.fdopen(fd, 'w') as stream:
                stream.write(json.dumps(payload, sort_keys=True, indent=2) + '\n')
        finally:
            output_fds.discard(fd)
    print(json.dumps({'status': result['status'], 'evaluator_sha256': result['evaluator_sha256'], 'output': str(out), 'started_at': result['started_at'], 'ended_at': result['ended_at'], 'checks': {k: v['status'] for k, v in result['checks'].items()}}))
    return 1 if result['status'] == 'FAIL' else 0

if __name__ == '__main__':
    sys.exit(main())
