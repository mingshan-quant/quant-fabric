"""Publish a read-only recovered-result consumer with behavioral rollback proof."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
FILES = {
    'research_program_controller.py': ('candidate/research_program_controller.py',
        '39c132e56d0705fb543f2d9288530317a9ad12f10886b54ff291feb622230ad1',
        'f3e5b9e2139412727288aa576c6bd0d4e47e45bc642974da07e10429fbef6adc'),
    'original_export_consumer.py': ('candidate/original_export_consumer.py', None,
        '77876edb1e695453e5f997a0961b5e421130325d06965f743b1c0c9bccff3c27'),
    'qf_research_cashflow.py': ('worker-v106/qf_research_cashflow.py', None,
        '9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e'),
}
DEPENDENCIES = {
    '10_scripts/original_export_custody.py': '4a8de1391c1859d21938dbe38a4fceaa8a0ed0d7135a04e752c76918d1bb9b14',
    '10_scripts/research_program_recovery.py': '84f02358c7da4a83570b110d7bf61dc38a4102f915ee3b3c83e88a0d5767a948',
    '10_scripts/strategy_compatibility.py': 'beeb8d74a18b4ef53ff0439e70ab3516fdf36c5caa08ae23919f5714915f4326',
    '10_scripts/development_economic_interpretation.py': '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
    '11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json':
        '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79',
}
PROBE = '''
import json,sys
from pathlib import Path
sys.path[:0] = [sys.argv[1], '/opt/quant-fabric/10_scripts']
import research_program_controller as c
r = Path('/opt/quant-fabric')
p = c.load(r/'11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json')
selection, refs = c.program_runtime(p,r)
print(json.dumps({'selection':selection, 'references':refs},sort_keys=True))
'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def atomic(path, raw, mode=0o644):
    tmp = path.with_name(path.name + '.scope-' + str(os.getpid()))
    with tmp.open('xb') as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    tmp.chmod(mode)
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def probe(directory):
    process = subprocess.run([sys.executable, '-B', '-c', PROBE, str(directory)],
                             capture_output=True, text=True, timeout=60)
    if process.returncode:
        raise RuntimeError('behavior_probe_failed:' + process.stderr[-2000:])
    return json.loads(process.stdout)


def require_new(result):
    s = result['selection']
    assert s['status'] == 'WAIT_ZERO_SIGNAL_REVIEW'
    assert s['initial_balance_conformance'] == 'MISMATCH'
    assert s['preregistered_result_eligible'] is False and 'trial' not in s
    ref = result['references']['carry']
    assert ref['archive_sha256'] == '26e29d2c6d8fb13defe018c6167b348904002df27aa3a5d5fc87d95365a411e4'
    assert ref['new_economic_execution'] is False and ref['formal_acceptance'] is False


def main():
    assert os.uname().nodename == 'cloud-hub-01'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    pre = D/'research'/('preimage-recovered-scope-' + stamp)
    live = R/'10_scripts'
    result = {'recorded_at':stamp, 'role':'BUILDER', 'canonical_write':False,
              'economic_execution':False, 'task_dispatch':False}
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for path, expected in DEPENDENCIES.items():
            assert digest(R/path) == expected, 'dependency_CAS:' + path
        for name, (source, old, new) in FILES.items():
            assert digest(live/name) == old, 'live_CAS:' + name
            assert digest(D/source) == new, 'candidate_CAS:' + name
            compile((D/source).read_bytes(), str(D/source), 'exec')
        result['before'] = probe(live)
        assert result['before']['selection']['status'] == 'WAIT_RESULT_CUSTODY_OR_REPAIR'
        pre.mkdir(exist_ok=False)
        stage = pre/'isolated-behavior'
        stage.mkdir()
        manifest = {}
        for name, (source, old, new) in FILES.items():
            mode = (live/name).stat().st_mode & 0o777 if old else 0o644
            manifest[name] = {'preimage_sha256':old, 'successor_sha256':new, 'mode':mode}
            if old:
                (pre/name).write_bytes((live/name).read_bytes())
            (stage/name).write_bytes((D/source).read_bytes())
        (pre/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
        result['candidate_behavior'] = probe(stage)
        require_new(result['candidate_behavior'])
        for name, (_, old, _) in FILES.items():
            if old:
                (stage/name).write_bytes((pre/name).read_bytes())
            else:
                (stage/name).unlink()
        result['isolated_restored_behavior'] = probe(stage)
        assert result['isolated_restored_behavior'] == result['before']
        changed = []
        try:
            for name in ('qf_research_cashflow.py', 'original_export_consumer.py', 'research_program_controller.py'):
                atomic(live/name, (D/FILES[name][0]).read_bytes(), manifest[name]['mode'])
                changed.append(name)
            result['live_behavior'] = probe(live)
            require_new(result['live_behavior'])
            result['status'] = 'DEPLOYED_RECOVERED_SCOPE_CONSUMER'
        except Exception as exc:
            for name in reversed(changed):
                if manifest[name]['preimage_sha256']:
                    atomic(live/name, (pre/name).read_bytes(), manifest[name]['mode'])
                else:
                    (live/name).unlink()
            result['rollback_behavior'] = probe(live)
            result.update(status='ROLLED_BACK', error_type=type(exc).__name__)
            raise
        finally:
            result.update(preimage=str(pre), manifest_sha256=digest(pre/'manifest.json'),
                          deployed_hashes={name:digest(live/name) for name in FILES})
            receipt = D/'research'/('recovered-scope-deployment-' + stamp + '.json')
            with receipt.open('x') as out:
                json.dump(result, out, indent=2)
            print(json.dumps({'status':result.get('status'), 'receipt':str(receipt), 'sha256':digest(receipt)}))


if __name__ == '__main__':
    main()
