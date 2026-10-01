"""CAS a recovery-only guard; probe canonical reads, never enqueue or accept."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from datetime import datetime, timezone

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'cee5af0d2d8dff55696148a4af318535c23a36f93e64a270f38dbf8be4653800'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def atomic(path, raw, mode):
    temporary = path.with_name(path.name+'.custody-'+str(os.getpid()))
    with temporary.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(mode)
    os.replace(temporary, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def probe(path):
    spec = importlib.util.spec_from_file_location('custody_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    task, result = module.original_custody(R)
    history = module.task_rows(R, module.TASK_PREFIX+'inventory-001')
    indexes = [value for relative, value in history if relative.endswith('/evidence_index.jsonl')]
    assert len(indexes) == 1
    document, _ = module.read_received(R, indexes[0], history, module.TYPE)
    assert document['status_ok'] is False and document['engine_started'] is False
    return dict(original_task_id=task['task_id'], original_result_id=result['result_id'],
                maintenance_evidence_id=indexes[0]['evidence_id'], evidence_status='FAILED_PRESERVED')


def main():
    target = R/'10_scripts/original_export_custody.py'
    candidate = D/'candidate/original_export_custody.py'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = D/'research'/('preimage-custody-successor-'+stamp)
    receipt = dict(at=stamp, role='BUILDER', canonical_write=False, economic_execution=False)
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old = target.read_bytes()
        assert sha(old) == OLD, 'custody_live_CAS'
        new = candidate.read_bytes()
        compile(new, str(candidate), 'exec')
        receipt['preflight'] = probe(candidate)
        pre.mkdir(exist_ok=False)
        (pre/target.name).write_bytes(old)
        mode = target.stat().st_mode & 0o777
        manifest = dict(path=str(target), preimage_sha256=sha(old), successor_sha256=sha(new), mode=mode)
        (pre/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
        try:
            atomic(target, new, mode)
            receipt['runtime_probe'] = probe(target)
            assert sha(target.read_bytes()) == sha(new)
            receipt['status'] = 'DEPLOYED_RECOVERY_GUARD_ONLY'
        except Exception as error:
            atomic(target, old, mode)
            receipt['rollback_probe'] = probe(target)
            assert sha(target.read_bytes()) == OLD
            receipt.update(status='ROLLED_BACK', error_type=type(error).__name__)
            raise
        finally:
            receipt.update(preimage=str(pre), manifest_sha256=sha((pre/'manifest.json').read_bytes()),
                           source_sha256=sha(target.read_bytes()))
            output = D/'research'/('custody-successor-deployment-'+stamp+'.json')
            with output.open('x') as stream:
                json.dump(receipt, stream, indent=2)
            print(json.dumps(dict(status=receipt['status'], receipt=str(output),
                                  sha256=sha(output.read_bytes()))))


if __name__ == '__main__':
    main()
