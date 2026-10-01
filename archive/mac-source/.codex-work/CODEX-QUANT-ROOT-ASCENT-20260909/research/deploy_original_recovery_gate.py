"""Deploy the narrow receiving/admission guard under the existing observer lock."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
BASES = {'safe_task_ingestion.py':'624cfb0b56f09a38b3d80b079fc96d9b1f1df2baea0898ce814a0f63871b777b',
    'worker_dispatch_gate.py':'f50c22f821ecb081878d8a0b8ac908981dd963d1462ed04c3086abdea6a9db18',
    'original_export_custody.py':None}
EXPECTED = {'safe_task_ingestion.py':'39f7aa243b4ff45481b53223760eda874cc776c86d9e0079fccd7789a6c1f825',
    'worker_dispatch_gate.py':'b3559a151358afa66ee489f51eca472a49790e212da2bd557833e4eb1f2ddfad',
    'original_export_custody.py':'cee5af0d2d8dff55696148a4af318535c23a36f93e64a270f38dbf8be4653800'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def atomic(path, raw, mode=0o644):
    temp = path.with_name(path.name+'.original-recovery-'+str(os.getpid()))
    with temp.open('xb') as handle:
        handle.write(raw);handle.flush();os.fsync(handle.fileno())
    temp.chmod(mode);os.replace(temp,path)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name,path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = D/'research'/('preimage-original-recovery-gate-'+stamp)
    result = dict(role='BUILDER',at=stamp,new_scheduler=False,canonical_owner_changed=False)
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for name, expected in BASES.items():
            if sha(R/'10_scripts'/name) != expected or sha(D/'candidate'/name) != EXPECTED[name]:
                raise ValueError('gate_CAS:'+name)
            compile((D/'candidate'/name).read_bytes(),name,'exec')
        pre.mkdir(exist_ok=False)
        saved = {}
        for name in BASES:
            path = R/'10_scripts'/name
            saved[name] = {'sha256':sha(path),'mode':path.stat().st_mode&0o777 if path.exists() else 0o644}
            if path.exists():
                (pre/name).write_bytes(path.read_bytes())
        (pre/'manifest.json').write_text(json.dumps(saved,indent=2)+'\n')
        sys.path.insert(0,str(R/'10_scripts'))
        old = module(pre/'worker_dispatch_gate.py','preimage_dispatch')
        new = module(D/'candidate/worker_dispatch_gate.py','candidate_dispatch')
        types = {task for values in old.TASK_TYPES_BY_RISK_CLASS.values() for task in values}
        if any(old.classify_task_risk(t) != new.classify_task_risk(t) for t in types):
            raise ValueError('existing_task_risk_changed')
        if new.classify_task_risk('freqtrade_original_export_recovery') != 'RECOVERY_SAFE':
            raise ValueError('recovery_classification_missing')
        result['preimage_behavior_smoke'] = {'existing_types_unchanged':len(types),
            'original_recovery_previous_class':old.classify_task_risk('freqtrade_original_export_recovery')}
        try:
            for name in ('original_export_custody.py','worker_dispatch_gate.py','safe_task_ingestion.py'):
                atomic(R/'10_scripts'/name,(D/'candidate'/name).read_bytes(),saved[name]['mode'])
            from original_export_custody import original_custody
            task,outcome = original_custody(R)
            result['original_custody_check'] = dict(task=task['task_id'],commit=outcome['_v8_commit_seq'])
            import safe_task_ingestion
            if 'original_export_custody' not in safe_task_ingestion.validate_task_semantics.__code__.co_names:
                raise ValueError('new_ingestion_helper_not_loaded')
            result.update(status='DEPLOYED',hashes={name:sha(R/'10_scripts'/name) for name in BASES})
        except Exception as exc:
            for name, info in saved.items():
                path = R/'10_scripts'/name
                if info['sha256'] is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic(path,(pre/name).read_bytes(),info['mode'])
            if any(sha(R/'10_scripts'/name) != record['sha256'] for name,record in saved.items()):
                raise RuntimeError('gate_rollback_hash_failure') from exc
            restored = module(R/'10_scripts/worker_dispatch_gate.py','restored_dispatch')
            if restored.classify_task_risk('freqtrade_original_export_recovery') != 'UNKNOWN':
                raise RuntimeError('restored_behavior_failure') from exc
            result.update(status='FAILED_RESTORED',error=str(exc))
            raise
        finally:
            result.update(preimage=str(pre),preimage_manifest_sha256=sha(pre/'manifest.json'))
            target = D/'research'/('original-recovery-gate-deployment-'+stamp+'.json')
            with target.open('x') as handle:
                json.dump(result,handle,indent=2)
            print(json.dumps(dict(result,receipt=str(target),receipt_sha256=sha(target))))


if __name__ == '__main__':
    main()
