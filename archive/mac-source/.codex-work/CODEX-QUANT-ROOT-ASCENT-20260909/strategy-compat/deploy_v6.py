"""Hash-bound compatibility activation via the existing observer/producer locks."""
import copy
import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
V6 = 'carry-cashflow-development-20260909-v6'
BASES = {
    '10_scripts/research_program_controller.py': '8ea87b49bcaf4f2aced1c16d393bd5a2dd86325ea4d87b6732acdface4361d45',
    '10_scripts/strategy_compatibility.py': None,
    '09_configs/research_programs_v1.json': 'c4e9e1b945952a901d82799c60ef6ca66afee56fff403a7dabd9dbf23d2d6bdf',
    '09_configs/research_artifact_bindings_v1.json': 'c7fada62237b9974e286b3028e1708ada6e8dbec3bb9ec281f0e12a9161fdf6d',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, raw, mode=0o644):
    tmp = path.with_name(path.name + '.compat-' + str(os.getpid()))
    with tmp.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.chmod(mode)
    os.replace(tmp, path)


def behavior(c, program):
    tasks, evidence = c.canonical_program_rows(program)
    def run(ts=tasks, es=evidence, p=program):
        with patch.object(c, 'canonical_program_rows', return_value=(ts, es)):
            return c.program_runtime(p)
    selected, _ = run()
    assert selected['status'] == 'READY'
    assert run() == run()
    checks = ['fresh_canonical_predecessor_custody', 'deterministic_replay']
    for name in ('attestation', 'hash', 'contract'):
        es, p = copy.deepcopy(evidence), copy.deepcopy(program)
        target = next(e for e in es if e.get('task_id') == 'root-ascent-20260909-carry-001-r1'
                      and e.get('evidence_type') == 'freqtrade_min_backtest')
        if name == 'attestation':
            target['producer_attestation']['attestation_status'] = 'DECLARED'
        elif name == 'hash':
            target['content_sha256'] = 'f' * 64
        else:
            p['trials'][0]['research_identity']['intervention']['holding_hours'] = 1
        try:
            run(es=es, p=p)
        except ValueError:
            checks.append(name + '_fails_closed')
        else:
            raise ValueError('negative_test_failed:' + name)
    successor = c.build_task(program, selected)
    successor.update(status='claimed', timestamp=datetime.now(timezone.utc).isoformat())
    assert run(ts=tasks+[successor])[0]['status'] == 'WAIT_IN_FLIGHT'
    checks.append('already_claimed_successor_not_redispatched')
    successor['status'] = 'failed'
    assert run(ts=tasks+[successor])[0]['status'] == 'WAIT_RESULT_CUSTODY_OR_REPAIR'
    checks.append('new_failure_not_reopened_by_legacy_exception')
    return checks


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = D / 'strategy-compat' / ('preimage-' + stamp)
    receipt = {'at': stamp, 'scope': 'BUILDER_NOT_ACCEPTOR', 'checks': []}
    sys.path[:0] = [str(R / '10_scripts')]
    import research_artifact_revision_producer as producer
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as owner, producer.LOCK_PATH.open('a') as supply:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(supply, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for relative, expected in BASES.items():
            p = R / relative
            if (sha(p) if p.exists() else None) != expected:
                raise ValueError('CAS_changed:' + relative)
        program_path = R / '11_packages/research_programs' / V6 / 'program.json'
        if sha(program_path) != '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79':
            raise ValueError('v6_program_hash')
        pre.mkdir(exist_ok=False)
        before = {}
        for relative in [*BASES, '14_ledgers/research_program_state.json']:
            p = R / relative
            before[relative] = {'exists': p.exists(), 'mode': p.stat().st_mode & 0o777 if p.exists() else 0o644}
            if p.exists():
                saved = pre / relative
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(p.read_bytes())
                before[relative]['sha256'] = sha(saved)
        (pre / 'manifest.json').write_text(json.dumps(before, sort_keys=True, indent=2) + '\n')
        try:
            for name in ('strategy_compatibility.py', 'research_program_controller.py'):
                source = D / 'candidate' / name
                compile(source.read_bytes(), str(source), 'exec')
                atomic(R / '10_scripts' / name, source.read_bytes())
            import research_program_controller as c
            program = c.load(program_path)
            receipt['checks'] = behavior(c, program)
            registry_path = R / '09_configs/research_artifact_bindings_v1.json'
            registry = c.load(registry_path)
            original = copy.deepcopy(registry['bindings'])
            additions = c.load(D / 'strategy-compat' / V6 / 'source_binding_additions.json')
            existing = {row['binding_id']: row for row in original}
            for row in additions:
                if not row['binding_id'].startswith(V6 + '-'):
                    raise ValueError('binding_scope')
                if row['binding_id'] in existing and existing[row['binding_id']] != row:
                    raise ValueError('binding_conflict')
                if row['binding_id'] not in existing:
                    registry['bindings'].append(row)
            assert registry['bindings'][:len(original)] == original
            atomic(registry_path, (json.dumps(registry, indent=2) + '\n').encode())
            active = R / '09_configs/research_programs_v1.json'
            atomic(active, (D / 'strategy-compat' / V6 / 'program_registry_candidate.json').read_bytes())
            from hypothesis_execution_gate import annotate_task
            from safe_task_ingestion import ingest_tasks
            candidate = c.observer_candidate()
            if not candidate:
                raise ValueError('missing_ready_candidate')
            task = candidate['planned_task']
            gate = annotate_task(task)
            if gate['status'] != 'PASS':
                raise ValueError('existing_pre_emit_gate:' + json.dumps(gate))
            dry = ingest_tasks([task], source='compatibility_activation_preflight', dry_run=True, write_evidence=False)
            if dry['manifest']['errors'] or not dry['manifest']['ingested']:
                raise ValueError('ingestion_preflight:' + json.dumps(dry['manifest']))
            receipt.update(status='DEPLOYED_FOR_NATURAL_OBSERVER', pre_emit=gate,
                           ingestion_preflight=dry, changed_hashes={k: sha(R / k) for k in BASES},
                           program_sha256=sha(program_path), no_manual_economic_enqueue=True)
        except Exception as exc:
            for relative, item in before.items():
                if item['exists']:
                    atomic(R / relative, (pre / relative).read_bytes(), item['mode'])
                else:
                    (R / relative).unlink(missing_ok=True)
            receipt.update(status='ROLLED_BACK', error=str(exc), restored_hashes={k: sha(R / k) if (R / k).exists() else None for k in BASES})
            raise
        finally:
            receipt['preimage_manifest'] = str(pre / 'manifest.json')
            receipt['preimage_manifest_sha256'] = sha(pre / 'manifest.json')
            target = D / 'strategy-compat' / ('deployment-' + stamp + '.json')
            with target.open('x') as stream:
                json.dump(receipt, stream, indent=2)
            print(json.dumps({'status': receipt.get('status'), 'receipt': str(target), 'sha256': sha(target), 'error': receipt.get('error')}))


if __name__ == '__main__':
    main()
