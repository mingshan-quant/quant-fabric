"""One bounded old07 qualification window, always restoring original services.

No production code replacement, policy registration, dispatch or acceptance.
"""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926'
HB = BASE / 'r71-integration'
TARGET = HB / 'versioned-integration-r2'
OUT = TARGET / 'qualification-01'
PYTHON = ROOT / '06_services/cloud-hub-api/venv/bin/python'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    raw = value if isinstance(value, bytes) else (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def load(path, pin, name):
    assert path.resolve(strict=True) == path and sha(path) == pin
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert str(PYTHON) == sys.executable and Path('/usr/bin/bwrap').is_file()
    assert not OUT.exists(), 'read the previous result; never overwrite or blind retry'
    H = load(BASE / 'site_window_checked.py',
             '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd', 'site')
    G = load(HB / 'governance-final-r4/governance_window.py',
             '9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563', 'fence')
    R = load(TARGET / 'replay_frozen07.py',
             '4ecc5bfbed27f683e01be1dfd9ff0d10046a70f1d9b9a38d515d1a8eabb1e52d', 'replay')
    captured = HB / 'versioned-source-r9/snapshot'
    manifest = captured / 'snapshot.json'
    assert sha(manifest) == '193c7d216142634a0cda7be64b95340ad29bd324b49f7c5f5e8cda9b92b27a21'
    spec = R.versions.snapshot_sources(captured, sha(manifest))
    R.require_replay_sources(spec)
    assert all(sha(ROOT / row['path']) == row['sha256'] for row in spec['sources'])
    protected_paths = [ROOT / row['path'] for row in spec['sources']]
    protected_paths += [ROOT / '09_configs/research_programs_v1.json',
                        ROOT / '00_root_seed/current_root_package.json']
    pdir = ROOT / Path(R.versions.POLICY_PATH).parent
    protected_paths += [pdir / n for n in ('policy.json', 'publication.json', 'initial-material.json',
                       'requests/001/request.json', 'requests/001/decision.json',
                       'requests/002/request.json', 'requests/002/decision.json')]
    protected = {str(p): sha(p) for p in protected_paths}
    baseline = H.services()
    assert all(v['ActiveState'] == 'active' for v in baseline.values())
    assert not H.active_tasks(), 'active work; no maintenance started'
    OUT.mkdir(mode=0o700)
    save(OUT / 'before.json', {'at': datetime.now(timezone.utc).isoformat(),
                              'services': baseline, 'protected': protected})
    custody = ROOT / R.versions.CUSTODY
    if custody.exists():
        assert R.versions.snapshot_sources(custody, sha(manifest)) == spec
    else:
        custody.mkdir(parents=True, mode=0o700)
        (custody / '10_scripts').mkdir(mode=0o700)
        for row in spec['sources']:
            save(custody / row['path'], (captured / row['path']).read_bytes())
        save(custody / 'snapshot.json', manifest.read_bytes())
    R.versions.verify_terminal_custody(ROOT, R.versions.settled07_records(ROOT)[0])
    runtime = OUT / 'runtime.json'
    save(runtime, {'schema_version': 'research_replay_runtime_v1',
                   'runtime': R.runtime_header(), 'modules': {}})
    command = [str(PYTHON), '-B', str(TARGET / 'replay_frozen07.py'), '--root', str(ROOT),
               '--snapshot', str(custody), '--manifest-sha256', sha(manifest),
               '--runtime-manifest', str(runtime), '--runtime-sha256', sha(runtime)]
    result, error, pause_started = None, None, None
    # All consumers listed by the previously accepted transition are drained.
    trace = json.loads((HB / 'material-site-r4/consumer-source-trace.json').read_bytes())
    consumers = set(trace['records']) | {Path(x['path']).stem for x in spec['sources']}
    with G.existing_locks(H.LOCKS) as check:
        try:
            check()
            pause_started = time.monotonic()
            H.systemctl('stop', *H.UNITS, timeout=90)
            stopped = H.services()
            assert all(v['ActiveState'] == 'inactive' and v['MainPID'] == '0' for v in stopped.values())
            assert not H.active_tasks() and not H.consumers(consumers)
            locks = [ROOT / '14_ledgers/.research_development_supply.lock',
                     ROOT / '14_ledgers/.research_program_admission.lock',
                     ROOT / '14_ledgers/.canonical_delivery_registry.lock']
            with G.existing_locks(locks) as check_inner:
                check(); check_inner()
                assert {str(p): sha(p) for p in protected_paths} == protected
                save(OUT / 'drained.json', {'services': stopped, 'active_tasks': [],
                    'locks': [str(x) for x in H.LOCKS + locks], 'consumer_processes': []})
                with G.canonical_read_anchor(ROOT):
                    start = time.monotonic()
                    result = subprocess.run(command, capture_output=True, timeout=50,
                                            stdin=subprocess.DEVNULL)
                execution = {'exit_code': result.returncode, 'seconds': time.monotonic() - start,
                             'argv': command, 'stdout': save(OUT / 'stdout.json', result.stdout),
                             'stderr': save(OUT / 'stderr.txt', result.stderr)}
                save(OUT / 'execution.json', execution)
                assert {str(p): sha(p) for p in protected_paths} == protected
                if result.returncode:
                    raise RuntimeError('read_only_replay_failed; inspect exact saved stderr')
                value = json.loads(result.stdout)
                assert value['status'] == 'READ_ONLY_HISTORICAL_REPLAY'
        except Exception as exc:
            error = {'type': type(exc).__name__, 'reason': str(exc)}
            save(OUT / 'failure.json', error)
        finally:
            H.systemctl('start', *reversed(H.UNITS), timeout=90)
            resumed = H.services()
            assert all(v['ActiveState'] == 'active' and int(v['MainPID']) > 1 for v in resumed.values())
            assert {str(p): sha(p) for p in protected_paths} == protected
            save(OUT / 'resumed.json', {'services': resumed,
                'interruption_seconds': time.monotonic() - pause_started,
                'production_bytes_unchanged': True, 'policy_unchanged': True})
    summary = {'status': 'REPLAY_QUALIFIED_NOT_DEPLOYED' if error is None else 'REPLAY_FAILED_BASELINE_RESTORED',
        'at': datetime.now(timezone.utc).isoformat(), 'error': error,
        'production_changed': False, 'resource_registration': False, 'economic_result': None,
        'self_acceptance': False, 'custody_code_bytes': sum((captured / x['path']).stat().st_size for x in spec['sources'])}
    save(OUT / 'summary.json', summary)
    print(json.dumps(summary))
    return 0 if error is None else 1


if __name__ == '__main__':
    raise SystemExit(main())
