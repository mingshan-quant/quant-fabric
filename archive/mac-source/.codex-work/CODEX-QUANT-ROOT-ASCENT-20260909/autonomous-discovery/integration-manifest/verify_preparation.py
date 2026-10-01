#!/usr/bin/env python3
"""Local preparation checks; original 52 tests stay unchanged."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
AUTO = BASE.parent
MISSION = AUTO.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    manifest = json.loads((BASE/'INTEGRATION_MANIFEST.template.json').read_text())
    scripts = BASE/'composed/10_scripts'
    changed_main = []
    for name, item in manifest['files'].items():
        assert digest(scripts/name) == item['composed_sha256'], name
        compile((scripts/name).read_bytes(), name, 'exec')
        if item.get('Main_current'):
            assert digest(MISSION/item['source_path']) == item['source_sha256'], 'Main changed after composition:'+name
            if item['source_sha256'] != item['composed_sha256']:
                changed_main.append(name)
    assert set(changed_main) == {'observer_candidate_bridge.py', 'safe_task_ingestion.py', 'hypothesis_execution_gate.py'}
    observer = (scripts/'observer_candidate_bridge.py').read_text()
    assert 'governance_intake = receive_for_observer(' in observer
    assert 'return autonomous.observer_candidate(' in observer
    assert 'development = trusted_task_budget(tasks, ROOT)' in observer
    before = ast.parse((BASE/'baseline/10_scripts/safe_task_ingestion.py').read_text())
    after = ast.parse((scripts/'safe_task_ingestion.py').read_text())
    pick = lambda tree: next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'normalize_task')
    assert ast.dump(pick(before)) == ast.dump(pick(after)), 'Main recovery normalization changed'
    for path in (BASE/'composed/09_configs').glob('*.json'):
        policy = json.loads(path.read_text())
        assert policy['enabled'] is False and not policy.get('controller_sha256')
        assert not policy.get('code_sha256') and not policy.get('main_controller_pins')
    seed = manifest['known_ordinary_seed']
    assert digest(BASE/'observed'/seed['declaration_reference']['path']) == seed['declaration_reference']['sha256']
    assert seed['result_verified'] is False and seed['maintenance_seed_adapter'] is False
    verified = []
    for directory, name in ((AUTO, 'release/SHA256SUMS'), (AUTO, 'handoff-20260909-0925/SHA256SUMS'),
                            (AUTO/'capacity-followup', 'SHA256SUMS')):
        check = subprocess.run(['shasum', '-a', '256', '-c', name], cwd=directory,
                               capture_output=True, text=True, timeout=30)
        assert check.returncode == 0, 'previous release changed:'+name
        verified.append(str(directory.relative_to(AUTO)/name))
    test = subprocess.run([sys.executable, str(AUTO/'capacity-followup/test_capacity_route.py')],
        cwd=BASE, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'), stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, timeout=120)
    (BASE/'DSL52_TEST_OUTPUT.txt').write_text(test.stdout)
    assert test.returncode == 0, test.stdout
    assert int(re.search(r'Ran (\d+) tests', test.stdout).group(1)) == 52
    result = {'status': 'PASS', 'unchanged_DSL_tests': 52, 'compiled_composed_files': len(manifest['files']),
        'patch_operations': len(manifest['patch_order']), 'Main_only_changes_in_composed_copy': sorted(changed_main),
        'unchanged_previous_release_manifests': verified, 'both_policies_disabled_and_unpinned': True,
        'classic_plus_typed_plus_capacity_hooks_present': True, 'recovery_normalization_preserved': True,
        'seed_declared_not_economic_result': seed['task_id'], 'Main_writes': 0, 'Hub_writes': 0, 'model_calls': 0,
        'scope': 'PATCH_COMPOSITION_STATIC_CHECKS_PLUS_ORIGINAL_FIXTURE_SUITE_NOT_LIVE_PROOF'}
    (BASE/'VERIFICATION.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
    files = sorted(p for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                   and p.name not in {'SHA256SUMS', 'PREPARATION_ID.json'} and p.suffix not in {'.orig', '.rej'})
    sums = ''.join(f'{digest(p)}  {p.relative_to(BASE)}\n' for p in files)
    (BASE/'SHA256SUMS').write_text(sums)
    identity = {'status': 'DISABLED_DRY_RUN_COMPOSITION_NOT_FINAL_PINNED', 'files': len(files),
        'manifest_sha256': digest(BASE/'SHA256SUMS'),
        'integration_manifest_sha256': digest(BASE/'INTEGRATION_MANIFEST.template.json'),
        'unchanged_DSL_tests': 52, 'Main_acceptance': 'PENDING_BOOLE'}
    (BASE/'PREPARATION_ID.json').write_text(json.dumps(identity, indent=2, sort_keys=True)+'\n')
    print(json.dumps({'verification': result, 'identity': identity}, indent=2))


if __name__ == '__main__':
    main()
