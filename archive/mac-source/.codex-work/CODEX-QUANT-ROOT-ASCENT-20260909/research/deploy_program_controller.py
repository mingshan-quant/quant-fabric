"""Install the bounded program adapter; preflight before releasing the owner lock."""
import fcntl
import hashlib
import json
import os
import py_compile
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
PROGRAM = 'carry-cashflow-development-20260909-v4'
NAMES = ['research_program_controller.py', 'hypothesis_execution_gate.py',
         'safe_task_ingestion.py', 'observer_candidate_bridge.py']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, data, mode=0o644):
    temp = path.with_name(path.name + '.ascent-new')
    with temp.open('xb') as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    temp.chmod(mode)
    os.replace(temp, path)


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    receipt = {'timestamp': stamp, 'scope': 'BUILDER_DEPLOYMENT_NOT_INDEPENDENT_ACCEPTANCE', 'changes': []}
    previous = json.loads((REPORT / 'preimage-research/manifest.json').read_text())
    before = {item['path']: item for item in previous['files']}
    registry = ROOT / '09_configs/research_programs_v1.json'
    if registry.exists():
        raise RuntimeError('active_program_registry_already_exists_inspect_before_replacement')
    for name in NAMES:
        source = REPORT / 'candidate' / name
        py_compile.compile(str(source), doraise=True)
        target = ROOT / '10_scripts' / name
        original = before['10_scripts/' + name]
        if original['existed'] != target.exists() or (target.exists() and sha(target) != original['sha256']):
            raise RuntimeError('preimage_compare_and_swap_conflict:' + name)
    modified = []
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            for name in NAMES:
                source, target = REPORT / 'candidate' / name, ROOT / '10_scripts' / name
                atomic(target, source.read_bytes(), before['10_scripts/' + name].get('mode', 0o644))
                modified.append(name)
                receipt['changes'].append({'path': str(target), 'sha256': sha(target)})
            proposed = REPORT / 'research' / PROGRAM / 'program_registry_candidate.json'
            atomic(registry, proposed.read_bytes())
            sys.path.insert(0, str(ROOT / '10_scripts'))
            import research_program_controller as controller
            from hypothesis_execution_gate import annotate_task
            from safe_task_ingestion import ingest_tasks
            candidate = controller.observer_candidate()
            if not candidate:
                raise RuntimeError('program_not_ready_at_first_admission')
            task = candidate['planned_task']
            gate = annotate_task(task)
            receipt['pre_emit_gate'] = gate
            if gate['status'] != 'PASS':
                raise RuntimeError('existing_pre_emit_gate_rejected')
            preflight = ingest_tasks([task], source='root_ascent_controller_deployment_preflight',
                                    dry_run=True, write_evidence=False)
            receipt['ingestion_dry_run'] = preflight
            if preflight['manifest']['errors'] or not preflight['manifest']['ingested']:
                raise RuntimeError('existing_ingestion_preflight_rejected')
            receipt.update(status='DEPLOYED_FOR_EXISTING_OBSERVER',
                           registry_sha256=sha(registry), economic_dispatch='NOT_MANUALLY_ENQUEUED',
                           owner='observer_candidate_bridge -> safe_task_ingestion -> v8_canonical_kernel')
        except BaseException as exc:
            registry.unlink(missing_ok=True)
            for name in reversed(modified):
                target = ROOT / '10_scripts' / name
                original = before['10_scripts/' + name]
                if original['existed']:
                    atomic(target, (REPORT / 'preimage-research/10_scripts' / name).read_bytes(), original['mode'])
                else:
                    target.unlink()
            receipt.update(status='DEPLOYMENT_ROLLED_BACK', error=f'{type(exc).__name__}:{exc}')
            raise
        finally:
            path = REPORT / 'research' / ('controller_deployment_' + stamp + '.json')
            with path.open('x') as handle:
                json.dump(receipt, handle, indent=2, sort_keys=True)
            print(json.dumps({'receipt': str(path), 'sha256': sha(path), 'status': receipt.get('status')}))


if __name__ == '__main__':
    main()
