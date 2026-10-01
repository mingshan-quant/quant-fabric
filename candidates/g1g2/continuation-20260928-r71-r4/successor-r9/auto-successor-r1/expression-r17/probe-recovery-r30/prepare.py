"""Additive operational qualification; preserve the accepted R29 source delivery."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'parent-origin-r29-v2'
ROOT = Path('/opt/quant-fabric')
spec = importlib.util.spec_from_file_location('_r29_freeze', OLD / 'prepare.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)

def main():
    test = subprocess.run([sys.executable, '-B', str(HERE / 'test_probe.py')],
                          capture_output=True, text=True, timeout=30)
    F.freeze(HERE / 'review/builder-probe-tests.json',
             dict(exit_code=test.returncode, stdout=test.stdout, stderr=test.stderr))
    test.check_returncode()
    prior = json.loads(F.raw(OLD / 'review/manifest.json'))
    manifest = copy.deepcopy(prior)
    before = F.raw(ROOT / '09_configs/research_programs_v1.json')
    pointer = json.loads(before)['development_supply']
    if pointer['consumer_migration'] != prior['prior_migration']:
        raise ValueError('restored_R27_pointer_required')
    for name, pin in prior['original_source_pins'].items():
        if F.sha(F.raw(ROOT / '10_scripts' / name)) != pin:
            raise ValueError('source_CAS:' + name)
    for name in ('research_development_publication.py', 'research_development_supply.py'):
        F.freeze(HERE / name, F.raw(OLD / name))
    scope = prior['consumer_migration_scope']
    F.freeze(HERE / 'review/consumer_migration_scope.json', scope)
    owners = copy.deepcopy(prior['consumer_owner_scope'])
    del owners['entrypoints'][str(OLD / 'live_probe.py')]
    owners['entrypoints'][str(HERE / 'live_probe.py')] = F.sha(F.raw(HERE / 'live_probe.py'))
    F.freeze(HERE / 'review/consumer_owner_scope.json', owners)
    plan = copy.deepcopy(prior['launcher_plan'])
    prefix = plan['new_prefix']
    for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
        prefix = prefix.replace(str(OLD / 'review' / name), str(HERE / 'review' / name))
        prefix = prefix.replace(F.sha(F.raw(OLD / 'review' / name)), F.sha(F.raw(HERE / 'review' / name)))
    plan['new_prefix'] = prefix
    rows = []
    for row in plan['launchers']:
        target = Path(row['target'])
        data = F.raw(target)
        if F.sha(data) != row['before_sha256'] or data.count(plan['old_prefix'].encode()) != 1:
            raise ValueError('launcher_CAS:' + str(target))
        updated = data.replace(plan['old_prefix'].encode(), prefix.encode(), 1)
        staged = HERE / 'launchers' / target.name
        F.freeze(staged, updated)
        rows.append(dict(target=str(target), before_sha256=F.sha(data),
                         after_sha256=F.sha(updated), staged_path=str(staged.relative_to(ROOT))))
    plan['launchers'] = rows
    F.freeze(HERE / 'review/registry-before.json', before)
    F.freeze(HERE / 'review/launcher-plan.json', plan)
    manifest.update(manifest_id='g1g2-ascent-20260926-r30-additive-probe-recovery',
        generated_at=datetime.now(timezone.utc).isoformat(),
        scope='R29 accepted two-source delta reused; correct probe import binding and exact owner entry, qualified historical-receipt deploy helper; no research or budget change',
        consumer_owner_scope=owners, launcher_plan=plan,
        reused_R29_source_manifest=F.ref(OLD / 'review/manifest.json'),
        reused_R29_acceptance=F.ref(OLD / 'acceptance/actor-receipt.json'))
    paths = [HERE / name for name in ('prepare.py', 'live_probe.py', 'deploy.py',
             'research_development_publication.py', 'research_development_supply.py',
             'INDEPENDENT_REVIEW.md', 'test_probe.py', 'qualification.py', 'request-qualification.txt')]
    paths += [HERE / 'qualification/resource.json', HERE / 'qualification/history39.json',
              HERE / 'qualification/native-invocation.json']
    paths += [p for p in sorted((HERE / 'review').rglob('*')) if p.is_file() and p.name != 'manifest.json']
    paths += [p for p in sorted((HERE / 'launchers').rglob('*')) if p.is_file()]
    paths += [OLD / 'acceptance/actor-receipt.json', OLD / 'INDEPENDENT_DEPLOY_RECEIPT_V2_REVIEW.md',
              OLD / 'test_deployment_receipt_v2.py', OLD / 'RECEIPT_COMMIT_TEST_RESULTS.md']
    files = {row['path']: row for row in prior['files']}
    for path in paths:
        files[str(path.relative_to(ROOT))] = dict(**F.ref(path), bytes=len(F.raw(path)))
    manifest['files'] = list(files.values())
    if len(files) > 128:
        raise ValueError('bounded_manifest')
    F.freeze(HERE / 'review/manifest.json', manifest)
    print(json.dumps({'manifest': F.ref(HERE / 'review/manifest.json'), 'files': len(files)}))

if __name__ == '__main__':
    main()
