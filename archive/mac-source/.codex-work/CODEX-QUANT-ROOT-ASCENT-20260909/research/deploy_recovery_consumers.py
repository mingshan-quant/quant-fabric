"""CAS deploy under the existing observer lock; rollback on legal-preflight failure."""
import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
BASES = {
    '10_scripts/research_program_controller.py': '8a79f8a5e0f7242d1c4b3c45aee5ede59eae287466f507f0ba52aafd53e741ae',
    '10_scripts/evidence_index_bnb_min_backtest_absorber.py': '76ab32a1235f29fcd16d374caed3428d4b76fcd6ceec7f31446c7c5890223d4e',
    '10_scripts/development_economic_interpretation.py': None,
    '10_scripts/research_program_recovery.py': None,
    '09_configs/research_programs_v1.json': 'e63c7d697e33169ade433faabc63143e1a06d72a4de832436279458d9124d263',
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def atomic(path, data, mode):
    tmp = path.with_name(path.name + '.ascent-recovery-' + str(os.getpid()))
    with tmp.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.chmod(mode)
    os.replace(tmp, path)


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = D / 'research' / ('preimage-consumer-recovery-' + stamp)
    result = {'at': stamp, 'authority': 'BUILDER_DEPLOYMENT', 'economic_rules_changed': False}
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for relative, expected in BASES.items():
            path = R / relative
            if (sha(path) if path.exists() else None) != expected:
                raise ValueError('preimage_CAS_changed:' + relative)
        pre.mkdir(exist_ok=False)
        previous = {}
        for relative in [*BASES, '14_ledgers/research_program_state.json']:
            p = R / relative
            previous[relative] = {'exists': p.exists(), 'mode': p.stat().st_mode & 0o777 if p.exists() else 0o644}
            if p.exists():
                saved = pre / relative
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(p.read_bytes())
                previous[relative]['sha256'] = sha(saved)
        (pre / 'manifest.json').write_text(json.dumps(previous, indent=2) + '\n')
        changed = []
        try:
            names = ['development_economic_interpretation.py', 'research_program_recovery.py',
                     'research_program_controller.py', 'evidence_index_bnb_min_backtest_absorber.py']
            for name in names:
                source = D / 'candidate' / name
                compile(source.read_bytes(), str(source), 'exec')
                relative = '10_scripts/' + name
                atomic(R / relative, source.read_bytes(), previous[relative]['mode'])
                changed.append(relative)
            registry = '09_configs/research_programs_v1.json'
            atomic(R / registry, (D / 'research/v5_registry_candidate.json').read_bytes(), previous[registry]['mode'])
            changed.append(registry)
            sys.path.insert(0, str(R / '10_scripts'))
            import research_program_controller as controller
            from hypothesis_execution_gate import annotate_task
            from safe_task_ingestion import ingest_tasks
            candidate = controller.observer_candidate()
            if not candidate:
                raise ValueError('no_verified_ready_successor')
            task = candidate['planned_task']
            gate = annotate_task(task)
            result['pre_emit'] = gate
            if gate['status'] != 'PASS':
                raise ValueError('pre_emit_rejected')
            check = ingest_tasks([task], source='root_ascent_recovery_preflight', dry_run=True, write_evidence=False)
            result['ingestion_preflight'] = check
            if check['manifest']['errors'] or not check['manifest']['ingested']:
                raise ValueError('ingestion_preflight_rejected')
            result.update(status='DEPLOYED_FOR_NATURAL_OBSERVER',
                          changed_hashes={k: sha(R / k) for k in changed},
                          no_manual_economic_dispatch=True)
        except Exception as exc:
            for relative, record in previous.items():
                target = R / relative
                if record['exists']:
                    atomic(target, (pre / relative).read_bytes(), record['mode'])
                else:
                    target.unlink(missing_ok=True)
            result.update(status='ROLLED_BACK', error=str(exc),
                          restored_hashes={k: sha(R / k) if (R / k).exists() else None for k in BASES})
            raise
        finally:
            result['preimage'] = str(pre)
            result['preimage_manifest_sha256'] = sha(pre / 'manifest.json')
            path = D / 'research' / ('consumer_recovery_deployment_' + stamp + '.json')
            with path.open('x') as stream:
                json.dump(result, stream, indent=2)
            print(json.dumps({'status': result['status'], 'receipt': str(path), 'sha256': sha(path),
                              'error': result.get('error')}))


if __name__ == '__main__':
    main()
