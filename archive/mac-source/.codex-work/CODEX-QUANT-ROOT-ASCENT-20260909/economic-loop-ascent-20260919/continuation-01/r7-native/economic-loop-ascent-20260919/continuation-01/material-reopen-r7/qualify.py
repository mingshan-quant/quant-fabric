"""Offline qualification. All behavioral writes go to temporary root fixtures."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def hashed(path):
    raw = path.read_bytes()
    return {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def dependencies(material):
    c = HERE.parent
    package = c.parent/'research-input/correction-r1/package'
    paths = [package/'11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.zip',
             package/'11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.json',
             package/'11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json']
    paths += [material/'research_material_projection.py', material/'research_development_supply_contract.py']
    return {os.path.relpath(p, HERE): hashed(p) for p in paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--material-candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    material = args.material_candidate.resolve()
    before = dependencies(material)
    sources = {str(p.relative_to(HERE)): hashed(p) for p in HERE.rglob('*.py')}
    env = dict(os.environ, QF_R7_MATERIAL_CANDIDATE=str(material), PYTHONDONTWRITEBYTECODE='1')
    results = []
    for optimized in (False, True):
        command = [sys.executable, '-B']+(['-O'] if optimized else [])+['-m', 'unittest', '-v', 'test_reopen.py', 'test_transaction.py']
        result = subprocess.run(command, cwd=HERE, env=env, text=True, capture_output=True, timeout=60)
        results.append({'optimized': optimized, 'command': command, 'returncode': result.returncode,
                        'stdout': result.stdout, 'stderr': result.stderr})
    stable = before == dependencies(material) and sources == {str(p.relative_to(HERE)): hashed(p) for p in HERE.rglob('*.py')}
    report = {'schema_version': 'material_reopen_builder_qualification_v1',
        'at': datetime.now(timezone.utc).isoformat(), 'python': sys.version,
        'status': 'PASS' if stable and all(x['returncode'] == 0 for x in results) else 'FAIL',
        'source_identity_stable': stable, 'sources': sources, 'dependencies': before, 'runs': results,
        'production_mutations': 0, 'model_calls': 0, 'economic_executions': 0,
        'scope': 'Builder offline integration/CAS/crash/admission-revocation tests, not independent acceptance'}
    raw = (json.dumps(report, sort_keys=True, indent=2)+'\n').encode()
    if args.output:
        with args.output.open('xb') as stream: stream.write(raw)
    print(json.dumps({'status': report['status'], 'source_identity_stable': stable,
                      'output': str(args.output), 'sha256': hashlib.sha256(raw).hexdigest()}))
    if report['status'] != 'PASS':
        for result in results: print(result['stderr'])
        raise SystemExit(1)


if __name__ == '__main__':
    main()
