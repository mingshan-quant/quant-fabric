"""CAS install existing-observer support, without restarting any daemon."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from datetime import datetime, timezone

R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
S = D / 'support-integration/stage'
K = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, raw, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.support-' + str(os.getpid()))
    with temporary.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(mode)
    os.replace(temporary, path)


def main():
    if socket.gethostname() != 'cloud-hub-01':
        raise ValueError('host_identity')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    release = json.loads((S/'manifest.json').read_text())
    records = release['files']
    for name, expected in (
            ('latest_handoff.md', 'a0a3abbabb8f96b9bb2f2efb0a8c5cbbe13a60f695273cef99c74182ec90b8d0'),
            ('publication.json', '91b2bf16354f2d761baf0b5b63e3720c1d4598f975c29f697dc78a926051d73a')):
        source = S/'knowledge-pair'/name
        if sha(source) != expected:
            raise ValueError('knowledge_pair_stage_hash')
        records.append({'path': K+name, 'sha256': expected, 'mode': 0o644,
                        'old_sha256': (json.loads((S/'knowledge_preimage.json').read_text()))[name]})
    root_before = sha(R/'00_root_seed/current_root_package.json')
    pre = D/'support-integration'/('preimage-'+stamp)
    receipt = {'at': stamp, 'authority_class': 'BUILDER_DEPLOYMENT_NOT_ACCEPTANCE',
               'root_before': root_before, 'daemon_restart': False, 'changed': []}
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (R/K/'runtime/observer-publication-pending.json').exists():
            raise ValueError('pending_publication_requires_reconciliation')
        for row in records:
            path = R/row['path']
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError('nonregular_target:'+row['path'])
            actual = sha(path) if path.exists() else None
            if actual != row['old_sha256']:
                raise ValueError('preimage_cas:'+row['path'])
            source = S/row['path'] if row['path'].startswith('10_scripts/') else S/'knowledge-pair'/path.name
            if sha(source) != row['sha256']:
                raise ValueError('source_hash:'+row['path'])
            if path.suffix == '.py':
                compile(source.read_bytes(), str(path), 'exec')
        pre.mkdir(exist_ok=False)
        previous = {}
        for row in records:
            path = R/row['path']
            record = {'exists': path.exists(), 'sha256': row['old_sha256'],
                      'mode': (path.stat().st_mode & 0o777) if path.exists() else row['mode']}
            if path.exists():
                saved = pre/row['path']
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(path.read_bytes())
                if sha(saved) != record['sha256']:
                    raise ValueError('preimage_copy_hash')
            previous[row['path']] = record
        (pre/'manifest.json').write_text(json.dumps(previous, indent=2)+'\n')
        changed = []
        try:
            # Install dependencies and publication pair before exposing the epilogue.
            ordered = sorted(records, key=lambda x: (x['path'].endswith('observer_candidate_bridge.py'),
                                                    x['path'].endswith('safe_task_ingestion.py')))
            for row in ordered:
                target = R/row['path']
                source = S/row['path'] if row['path'].startswith('10_scripts/') else S/'knowledge-pair'/target.name
                atomic(target, source.read_bytes(), previous[row['path']]['mode'])
                changed.append(row['path'])
            probe = subprocess.run([sys.executable, '-B', '-c',
                'import sys,json;sys.path.insert(0,"/opt/quant-fabric/10_scripts");'
                'import capacity_guard as c;import safe_task_ingestion as s;'
                'import observer_candidate_bridge as o;'
                'print(json.dumps({"capacity":c.current_policy(),"observer_import":True,'
                '"empty_budget":o.trusted_program_capacity_budget([])}))'],
                capture_output=True, timeout=30)
            (pre/'installed_import_smoke.log').write_bytes(probe.stdout+probe.stderr)
            if probe.returncode:
                raise ValueError('installed_import_smoke')
            receipt['installed_import_smoke'] = json.loads(probe.stdout)
            for n in range(2):
                probe = subprocess.run([sys.executable, '-B', str(R/'10_scripts/observer_knowledge_projection.py'), '--apply'],
                                       capture_output=True, timeout=8)
                (pre/('knowledge_smoke_'+str(n)+'.log')).write_bytes(probe.stdout+probe.stderr)
                value = json.loads(probe.stdout)
                if probe.returncode or value.get('readback_verified') is not True:
                    raise ValueError('knowledge_apply_smoke')
                receipt['knowledge_smoke_'+str(n)] = value
            if receipt['knowledge_smoke_1']['status'] != 'DEDUP_NOOP':
                raise ValueError('knowledge_replay_not_noop')
            if sha(R/'00_root_seed/current_root_package.json') != root_before:
                raise ValueError('root_changed_during_deployment')
            receipt.update(status='DEPLOYED_AWAITING_NATURAL_OBSERVER',
                           changed=[dict(path=r, sha256=sha(R/r)) for r in changed],
                           economic_dispatch_performed=False)
        except Exception as exc:
            receipt['failure'] = type(exc).__name__+':'+str(exc)
            for relative in reversed(changed):
                record = previous[relative]
                if record['exists']:
                    atomic(R/relative, (pre/relative).read_bytes(), record['mode'])
                else:
                    (R/relative).unlink(missing_ok=True)
            receipt['status'] = 'ROLLED_BACK'
            receipt['restored_hashes'] = {r: sha(R/r) if (R/r).exists() else None for r in previous}
            if any(receipt['restored_hashes'][r] != previous[r]['sha256'] for r in previous):
                receipt['status'] = 'ROLLBACK_INCOMPLETE'
            raise
        finally:
            receipt.update(preimage=str(pre), preimage_manifest_sha256=sha(pre/'manifest.json'))
            target = D/'support-integration'/('deployment-'+stamp+'.json')
            with target.open('x') as stream:
                json.dump(receipt, stream, indent=2)
            print(json.dumps({'status': receipt['status'], 'receipt': str(target), 'sha256': sha(target)}))


if __name__ == '__main__':
    main()
