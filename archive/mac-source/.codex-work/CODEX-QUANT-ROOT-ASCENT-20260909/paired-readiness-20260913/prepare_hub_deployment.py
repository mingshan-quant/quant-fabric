"""CAS plan and functional isolated rollback using the existing deploy adapter."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
from context import B, REMOTE, run, save, stage_files

OLD = B.parent / 'research-operating-20260913'
HELPER = OLD / 'deployment-recovery/deploy_hub_delta.py'
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def risk(path):
    names = {'TASK_TYPES_BY_RISK_CLASS', 'normalize_task_type', 'classify_task_risk'}
    ns, nodes = {}, []
    for n in ast.parse(path.read_bytes()).body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            nodes.append(n)
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names:
            nodes.append(n)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), ns)
    return ns['classify_task_risk']


def main():
    files = []
    for source in sorted((B / 'routes/candidate').rglob('*.py')):
        target = str(source.relative_to(B / 'routes/candidate'))
        prior = B / 'route-preimage' / source.name
        files.append({'target': target, 'source': str(source.relative_to(B)),
                      'before_sha256': sha(prior) if prior.exists() else None, 'after_sha256': sha(source)})
    for source in sorted((B / 'hub/candidate/10_scripts').glob('*.py')):
        target = '10_scripts/' + source.name
        prior = B / 'hub/live' / target
        files.append({'target': target, 'source': str(source.relative_to(B)),
                      'before_sha256': sha(prior), 'after_sha256': sha(source)})
    assert len(files) == 6 and len({r['target'] for r in files}) == 6
    plan = {'batch': 'paired-readiness-hub', 'root_pointer_sha256': ROOT_SHA,
        'existing_locks': ['/run/lock/quant-fabric-canonical-control-cycle.lock',
                          '/opt/quant-fabric/14_ledgers/.research_program_admission.lock'], 'files': files}
    spec = importlib.util.spec_from_file_location('existing_deploy_adapter', HELPER)
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    with tempfile.TemporaryDirectory() as temp:
        root, stage = Path(temp) / 'root', Path(temp) / 'stage'
        stage.mkdir(); (root / '00_root_seed').mkdir(parents=True)
        pointer = B / 'hub/live/00_root_seed/current_root_package.json'
        assert sha(pointer) == ROOT_SHA
        shutil.copyfile(pointer, root / '00_root_seed/current_root_package.json')
        for row in files:
            target, source = root / row['target'], stage / row['source']
            target.parent.mkdir(parents=True, exist_ok=True); source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(B / row['source'], source)
            if row['before_sha256']:
                prior = B / 'route-preimage' / target.name
                if not prior.exists(): prior = B / 'hub/live' / row['target']
                assert sha(prior) == row['before_sha256']; shutil.copyfile(prior, target)
        lock = Path(temp) / 'existing.lock'; lock.touch()
        isolated = dict(plan, existing_locks=[str(lock)])
        dry = helper.apply(root, stage, isolated, 'dry-run')
        applied = helper.apply(root, stage, isolated, 'apply')
        classify = risk(root / '10_scripts/worker_dispatch_gate.py')
        assert classify('worker_paired_readiness') == 'PACKAGE_ATTESTATION'
        assert classify('research_paired_calibration') == 'RESEARCH_EXECUTION'
        restored = helper.apply(root, stage, isolated, 'restore-before-first-new-seal')
        for row in files:
            path = root / row['target']
            assert (sha(path) if path.exists() else None) == row['before_sha256']
        classify = risk(root / '10_scripts/worker_dispatch_gate.py')
        assert classify('worker_paired_readiness') == 'UNKNOWN'
        assert classify('research_paired_calibration') == 'RESEARCH_EXECUTION'
        assert classify('live_small') == 'LIVE_TRADING'
        recovery = {'dry_run': dry, 'apply': applied, 'restore': restored,
                    'restored_all_six_source_identities': True,
                    'restored_legacy_routing_behavior': True, 'new_proof_route_removed': True,
                    'real_Hub_changed': False, 'independent_acceptance': False}
    frozen_plan = save('hub-deployment/plan.json', plan)
    frozen_recovery = save('hub-deployment/isolated-rollback.json', recovery)
    receipt = stage_files([frozen_plan, frozen_recovery, *[B / r['source'] for r in files]])
    save('hub-deployment/staging-receipt.json', receipt)
    print(json.dumps({'files': files, 'isolated_rollback': 'PASS', 'stage': REMOTE}))


if __name__ == '__main__':
    main()
