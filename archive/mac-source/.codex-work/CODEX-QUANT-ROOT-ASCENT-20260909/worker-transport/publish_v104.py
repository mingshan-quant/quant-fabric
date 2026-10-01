"""Publish a verified successor through the existing Worker package surface."""
import fcntl
import hashlib
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
S = D / 'worker-transport'
P = R / '11_packages'
sys.path.insert(0, str(R / '10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    receipt = json.loads((S / 'CAS_RECEIPT.json').read_text())
    live_manifest = P / 'local-worker-client_windows_v1_manifest.json'
    live_zip = P / 'local-worker-client_windows_v1.zip'
    live_source = P / 'local-worker-client_windows_v1'
    pre = D / 'preimage-worker-v103'
    with (P / '.worker_package_publication.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gate = evaluate_worker_dispatch('local-01', require_idle=True,
                    task_risk_class='read_only_light', task_type='freqtrade_basic_doctor')
        if gate.get('dispatch_eligible') is not True:
            raise ValueError('worker_not_idle_or_eligible:' + str(gate.get('blockers')))
        bases = receipt['cas_bases']
        assert sha(live_manifest) == bases['worker-package/local-worker-client_windows_v1_manifest.json']
        assert sha(live_zip) == bases['worker-package/local-worker-client_windows_v1.zip']
        assert sha(live_source / 'local_worker_client.py') == bases['worker-candidate/local_worker_client.py']
        stage_manifest = S / 'local-worker-client_windows_v1_v104_manifest.json'
        stage_zip = S / 'local-worker-client_windows_v1_v104.zip'
        assert sha(stage_manifest) == receipt['manifest_sha256']
        assert sha(stage_zip) == receipt['package_sha256']
        manifest = json.loads(stage_manifest.read_text())
        with zipfile.ZipFile(stage_zip) as archive:
            members = {i.filename: archive.read(i) for i in archive.infolist()}
        assert len(members) == len(manifest['files'])
        for row in manifest['files']:
            name = row['path']
            assert Path(name).name == name and '/' not in name and '\\' not in name
            assert hashlib.sha256(members[name]).hexdigest() == row['sha256']
            if name.endswith('.py'):
                compile(members[name], name, 'exec')
        pre.mkdir(exist_ok=False)
        shutil.copy2(live_manifest, pre / live_manifest.name)
        shutil.copy2(live_zip, pre / live_zip.name)
        shutil.copytree(live_source, pre / live_source.name)
        private_manifest = {'created_at': datetime.now(timezone.utc).isoformat(),
                            'version': '1.1.23.103', 'files': {
                                str(p.relative_to(pre)): sha(p) for p in pre.rglob('*') if p.is_file()}}
        (pre / 'manifest.json').write_text(json.dumps(private_manifest, indent=2) + '\n')
        try:
            for name, data in members.items():
                target = live_source / name
                tmp = target.with_suffix(target.suffix + '.v104.tmp')
                tmp.write_bytes(data)
                os.chmod(tmp, 0o644)
                os.replace(tmp, target)
            for source, target in ((stage_zip, live_zip), (stage_manifest, live_manifest)):
                tmp = target.with_suffix(target.suffix + '.v104.tmp')
                shutil.copy2(source, tmp)
                os.replace(tmp, target)
            assert sha(live_manifest) == receipt['manifest_sha256']
            assert sha(live_zip) == receipt['package_sha256']
        except Exception:
            for target in (live_zip, live_manifest):
                tmp = target.with_suffix(target.suffix + '.restore.tmp')
                shutil.copy2(pre / target.name, tmp)
                os.replace(tmp, target)
            for source in (pre / live_source.name).iterdir():
                if source.is_file():
                    shutil.copy2(source, live_source / source.name)
            raise
        result = {'status': 'HUB_PACKAGE_PUBLISHED_WINDOWS_ACTIVATION_PENDING',
                  'at': datetime.now(timezone.utc).isoformat(), 'preimage': str(pre),
                  'preimage_manifest_sha256': sha(pre / 'manifest.json'),
                  'package_sha256': sha(live_zip), 'manifest_sha256': sha(live_manifest),
                  'source_sha256': sha(live_source / 'local_worker_client.py'),
                  'no_direct_windows_write': True}
        (S / 'publication_receipt.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result))


if __name__ == '__main__':
    main()
