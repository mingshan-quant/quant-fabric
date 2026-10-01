#!/usr/bin/env python3
"""Generate local test evidence and review diffs. No install or target writes."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
OUT = BASE / 'release'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def emit(name, value):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def main():
    OUT.mkdir(exist_ok=True)
    paths = list((BASE / 'candidate').glob('*.py')) + list((BASE / 'tests').glob('*.py'))
    paths += [BASE / 'prepare_policy_candidate.py', Path(__file__)]
    for path in paths:
        compile(ast.parse(path.read_text()), str(path), 'exec')
    result = subprocess.run([sys.executable, str(BASE / 'tests/test_native_route.py')],
        cwd=BASE, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    (OUT / 'TEST_OUTPUT.txt').write_text(result.stdout)
    count = re.search(r'Ran (\d+) tests', result.stdout)
    emit('TEST_RESULTS.json', {'status': 'PASS' if result.returncode == 0 else 'FAIL',
        'test_count': int(count.group(1)) if count else None, 'exit_code': result.returncode,
        'interpreter': sys.executable, 'compiled_files': len(paths),
        'boundaries': {'model': 'FIXTURE_NO_PROVIDER_CALL', 'worker': 'SYNTHETIC_AUTHENTICATED_ENVELOPE_FIXTURE',
            'kernel_transport': 'FIXTURE_SQLITE_OUTBOX_AND_PROJECTIONS', 'pandas': 'ACTUAL_EXECUTION',
            'freqtrade_base_class': 'FIXTURE', 'live_deployment': False},
        'test_output_sha256': sha(OUT / 'TEST_OUTPUT.txt')})
    if result.returncode:
        print(result.stdout)
        raise SystemExit(result.returncode)
    baselines, new_files, main_hooks = {}, [], []
    for candidate in sorted((BASE / 'candidate').glob('*.py')):
        source = BASE / 'source' / candidate.name
        if not source.exists():
            new_files.append({'path': str(candidate.relative_to(BASE)), 'sha256': sha(candidate)})
            continue
        baselines[candidate.name] = {'source_sha256': sha(source), 'candidate_sha256': sha(candidate)}
        diff = ''.join(difflib.unified_diff(source.read_text().splitlines(keepends=True),
            candidate.read_text().splitlines(keepends=True), fromfile='a/' + candidate.name, tofile='b/' + candidate.name))
        if diff:
            folder = OUT / 'patches'
            folder.mkdir(exist_ok=True)
            (folder / (candidate.name + '.patch')).write_text(diff)
            if candidate.name in {'observer_candidate_bridge.py', 'safe_task_ingestion.py'}:
                main_hooks.append(diff)
    (OUT / 'main-owner-hooks.patch').write_text(''.join(main_hooks))
    emit('SOURCE_BASELINES.json', baselines)
    emit('NEW_FILES.json', new_files)
    include = []
    for folder in ('candidate', 'source', 'tests', 'release'):
        include += [p for p in (BASE / folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts
                    and p.name not in {'SHA256SUMS', 'RELEASE_ID.json'}]
    include += [BASE / name for name in ('README.md', 'build_release.py', 'prepare_policy_candidate.py', 'policy.template.json')]
    sums = ''.join(f'{sha(p)}  {p.relative_to(BASE)}\n' for p in sorted(include))
    (OUT / 'SHA256SUMS').write_text(sums)
    release = {'status': 'FROZEN_STAGED_NOT_DEPLOYED', 'sha256sums_sha256': sha(OUT / 'SHA256SUMS'),
        'file_count': len(include), 'main_owner_hook_sha256': sha(OUT / 'main-owner-hooks.patch'),
        'tests': int(count.group(1)), 'real_model_calls': 0, 'hub_writes': 0,
        'policy_enabled': False, 'independent_acceptance': False}
    emit('RELEASE_ID.json', release)
    print(json.dumps(release, indent=2))


if __name__ == '__main__':
    main()
