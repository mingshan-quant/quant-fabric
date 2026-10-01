"""Single safe-idle publication with complete source/ZIP/manifest rollback."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
DELIVERY = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
STAGE = DELIVERY/'worker-v106'
sys.path.insert(0, str(ROOT/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, raw):
    temp = path.with_name(path.name+'.v106-'+str(os.getpid()))
    with temp.open('xb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    temp.chmod(0o644)
    os.replace(temp, path)


def main():
    receipt = json.loads((STAGE/'CAS_RECEIPT.json').read_bytes())
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = DELIVERY/'research'/('preimage-worker-v105-'+stamp)
    packages = ROOT/'11_packages'
    source = packages/'local-worker-client_windows_v1'
    archive = packages/'local-worker-client_windows_v1.zip'
    manifest = packages/'local-worker-client_windows_v1_manifest.json'
    staged_archive = STAGE/'local-worker-client_windows_v1_v106.zip'
    staged_manifest = STAGE/'local-worker-client_windows_v1_v106_manifest.json'
    root_before = sha(ROOT/'00_root_seed/current_root_package.json')
    result = dict(at=stamp, role='BUILDER', economic_rerun=False, Windows_direct_write=False)
    with (packages/'.worker_package_publication.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gate = evaluate_worker_dispatch('local-01', require_idle=True, task_risk_class='read_only_light',
                                       task_type='freqtrade_basic_doctor')
        if gate.get('dispatch_eligible') is not True:
            raise ValueError('worker_not_idle_eligible:'+str(gate.get('blockers')))
        bases = receipt['cas_bases']
        checks = {source/'local_worker_client.py': bases['worker-v105/local_worker_client.py'],
            source/'qf_research_cashflow.py': bases['worker-v105/qf_research_cashflow.py'],
            source/'qf_original_export_recovery.py': bases['worker-v105/qf_original_export_recovery.py'],
            source/'qf_original_export_audit.py': bases['worker-v105/qf_original_export_audit.py'],
            archive: bases['worker-v105/local-worker-client_windows_v1_v105.zip'],
            manifest: bases['worker-v105/local-worker-client_windows_v1_v105_manifest.json'],
            staged_archive: receipt['package_sha256'], staged_manifest: receipt['manifest_sha256']}
        for path, expected in checks.items():
            if sha(path) != expected:
                raise ValueError('publication_CAS:'+str(path))
        new_manifest = json.loads(staged_manifest.read_bytes())
        with zipfile.ZipFile(staged_archive) as stream:
            members = {entry.filename: stream.read(entry) for entry in stream.infolist()}
        if len(members) != len(new_manifest['files']):
            raise ValueError('package_member_count')
        for item in new_manifest['files']:
            name = item['path']
            if Path(name).name != name or '/' in name or '\\' in name or name in {'.', '..'}:
                raise ValueError('package_member_path')
            if hashlib.sha256(members[name]).hexdigest() != item['sha256']:
                raise ValueError('package_member_hash')
            if name.endswith('.py'):
                compile(members[name], name, 'exec')
        pre.mkdir(exist_ok=False)
        shutil.copy2(archive, pre/archive.name)
        shutil.copy2(manifest, pre/manifest.name)
        shutil.copytree(source, pre/source.name)
        prior_names = {p.name for p in source.iterdir() if p.is_file()}
        prior = {str(p.relative_to(pre)):sha(p) for p in pre.rglob('*') if p.is_file()}
        (pre/'manifest.json').write_text(json.dumps(prior, indent=2)+'\n')
        try:
            for name, raw in members.items():
                atomic(source/name, raw)
            atomic(archive, staged_archive.read_bytes())
            atomic(manifest, staged_manifest.read_bytes())
            if sha(archive) != receipt['package_sha256'] or sha(manifest) != receipt['manifest_sha256']:
                raise ValueError('post_publication_identity')
            if sha(ROOT/'00_root_seed/current_root_package.json') != root_before:
                raise ValueError('root_pointer_changed')
            result.update(status='HUB_PACKAGE_PUBLISHED_WINDOWS_ACTIVATION_PENDING',
                source_sha256=sha(source/'local_worker_client.py'),package_sha256=sha(archive),
                manifest_sha256=sha(manifest),manifest_identity_hash=receipt['manifest_identity_sha256'])
        except Exception as error:
            for name in members:
                if name not in prior_names:
                    (source/name).unlink(missing_ok=True)
            for path in (pre/source.name).iterdir():
                if path.is_file():
                    atomic(source/path.name,path.read_bytes())
            atomic(archive,(pre/archive.name).read_bytes())
            atomic(manifest,(pre/manifest.name).read_bytes())
            for relative, expected in prior.items():
                target = packages/relative
                if sha(target) != expected:
                    raise RuntimeError('rollback_hash_failure:'+relative) from error
            result.update(status='PUBLICATION_FAILED_RESTORED', error=str(error))
            raise
        finally:
            result.update(preimage=str(pre),preimage_manifest_sha256=sha(pre/'manifest.json'))
            target = DELIVERY/'research'/('publication-v106-'+stamp+'.json')
            with target.open('x') as handle:
                json.dump(result, handle, indent=2)
            print(json.dumps(dict(result,receipt=str(target),receipt_sha256=sha(target))))


if __name__ == '__main__':
    main()

