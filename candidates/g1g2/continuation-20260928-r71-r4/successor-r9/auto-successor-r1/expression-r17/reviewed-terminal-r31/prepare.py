"""CAS-bound successor to accepted R30; no policy, task or evidence mutation."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'probe-recovery-r30'
spec = importlib.util.spec_from_file_location('_r31_freeze', HERE.parent / 'parent-origin-r29-v2/prepare.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)

def main():
    for script, output in (('test_migration_builder.py', 'BUILDER_MIGRATION_TEST_RESULT.json'),
                           ('test_runtime_commit.py', 'BUILDER_RUNTIME_COMMIT_TEST_RESULT.json')):
        dependency = 'research_supply_migration.py' if script == 'test_migration_builder.py' else 'deploy.py'
        binding = dict(test=F.ref(HERE / script), source=F.ref(HERE / dependency))
        if (HERE / output).exists():
            recorded = json.loads(F.raw(HERE / output))
            if recorded.get('binding') != binding or recorded.get('exit_code') != 0:
                raise ValueError('existing_actual_test_binding:' + script)
            continue
        result = subprocess.run([sys.executable, '-B', str(HERE / script)],
                                capture_output=True, text=True, timeout=30)
        F.freeze(HERE / output, dict(exit_code=result.returncode,
                                    stdout=result.stdout, stderr=result.stderr, binding=binding))
        result.check_returncode()
    prior = json.loads(F.raw(OLD / 'review/manifest.json'))
    before = F.raw(ROOT / '09_configs/research_programs_v1.json')
    pointer = json.loads(before)['development_supply']
    if pointer['consumer_migration'] != F.ref(OLD / 'accepted/consumer_migration.json'):
        raise ValueError('current_accepted_R30_pointer')
    scope = copy.deepcopy(prior['consumer_migration_scope'])
    original = dict(scope['replacement_source_pins'])
    for name, pin in original.items():
        if F.sha(F.raw(ROOT / '10_scripts' / name)) != pin:
            raise ValueError('current_source_CAS:' + name)
    changed = ('research_program_controller.py', 'research_supply_migration.py')
    for name in changed:
        F.freeze(HERE / 'preimage' / name, F.raw(ROOT / '10_scripts' / name))
        scope['replacement_source_pins'][name] = F.sha(F.raw(HERE / name))
    scope['reviewed_terminal_transition'] = {
        'schema_version': 'reviewed_single_trial_terminal_v1',
        'max_trials': 1, 'max_executions': 1, 'required_result_count': 1,
        'gate': 'original_reviewed_termination_after_authenticated_runtime_and_effective_cost_binding',
        'effect': 'operational_settlement_only_no_economic_acceptance_or_budget_refill',
    }
    for key, reference in scope['replacement_descriptors'].items():
        value = json.loads(F.raw(ROOT / reference['path']))
        for row in value['sources']:
            row['sha256'] = scope['replacement_source_pins'][Path(row['path']).name]
        target = HERE / 'review' / (key + '.json')
        F.freeze(target, value)
        scope['replacement_descriptors'][key] = F.ref(target)
    F.freeze(HERE / 'review/consumer_migration_scope.json', scope)
    owners = copy.deepcopy(prior['consumer_owner_scope'])
    owners['entrypoints'].pop(str(OLD / 'live_probe.py'))
    owners['entrypoints'][str(HERE / 'live_probe.py')] = F.sha(F.raw(HERE / 'live_probe.py'))
    F.freeze(HERE / 'review/consumer_owner_scope.json', owners)
    plan = copy.deepcopy(prior['launcher_plan'])
    old_prefix = plan['new_prefix']
    new_prefix = old_prefix
    for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
        new_prefix = new_prefix.replace(str(OLD / 'review' / name), str(HERE / 'review' / name))
        new_prefix = new_prefix.replace(F.sha(F.raw(OLD / 'review' / name)), F.sha(F.raw(HERE / 'review' / name)))
    rows = []
    for row in plan['launchers']:
        target = Path(row['target'])
        body = F.raw(target)
        if F.sha(body) != row['after_sha256'] or body.count(old_prefix.encode()) != 1:
            raise ValueError('launcher_current_CAS:' + str(target))
        after = body.replace(old_prefix.encode(), new_prefix.encode(), 1)
        staged = HERE / 'launchers' / target.name
        F.freeze(staged, after)
        F.freeze(HERE / 'preimage/launchers' / target.name, body)
        rows.append(dict(target=str(target), before_sha256=F.sha(body),
                         after_sha256=F.sha(after), staged_path=str(staged.relative_to(ROOT))))
    plan.update(old_prefix=old_prefix, new_prefix=new_prefix, launchers=rows)
    F.freeze(HERE / 'review/launcher-plan.json', plan)
    F.freeze(HERE / 'review/registry-before.json', before)
    result = json.loads(F.raw(HERE / 'INDEPENDENT_PROBE_RESULT_V2.json'))
    if result['status'] != 'PASS' or result['candidate_sha256'] != scope['replacement_source_pins']['research_program_controller.py']:
        raise ValueError('actual_independent_counterexamples_not_passed')
    manifest = copy.deepcopy(prior)
    manifest.update(manifest_id='g1g2-ascent-20260926-r31-reviewed-terminal-transition',
        generated_at=datetime.now(timezone.utc).isoformat(),
        scope='Original authenticated one-trial operational review before unnecessary recovery; explicit cost binding; no frozen economic conformance upgrade or new allocation',
        consumer_migration_scope=scope, consumer_owner_scope=owners, launcher_plan=plan,
        prior_migration=pointer['consumer_migration'], original_source_pins=original,
        prior_manifest=F.ref(OLD / 'review/manifest.json'),
        prior_acceptance=F.ref(OLD / 'acceptance/actor-receipt.json'),
        prior_runtime_acceptance=F.ref(OLD / 'acceptance-runtime-r2/actor-receipt.json'),
        candidate_deployed=False, new_model_proposals=0, new_allocation=False)
    files = {r['path']: r for r in prior['files']
             if r['path'] not in {'10_scripts/' + n for n in changed}}
    paths = [HERE / n for n in (*changed, 'prepare.py', 'deploy.py', 'live_probe.py',
        'INDEPENDENT_REVIEW_V2.md', 'independent_probe_v2.py',
        'INDEPENDENT_PROBE_RESULT_V2.json', 'request-qualification-v2.txt', 'qualification.py',
        'MIGRATION_REVIEW.md', 'INCREMENT_CORRECTIONS.md', 'test_migration_builder.py', 'BUILDER_MIGRATION_TEST_RESULT.json',
        'test_runtime_commit.py', 'BUILDER_RUNTIME_COMMIT_TEST_RESULT.json')]
    paths += [p for folder in ('review', 'preimage', 'launchers')
              for p in sorted((HERE / folder).rglob('*')) if p.is_file() and p.name != 'manifest.json']
    paths += [HERE.parent / 'original-review-gate-observations/20260930T211606Z.json',
        ROOT / '14_ledgers/research_program_review_dispositions/economic-loop-c01-finite-governed-successor-10-run-02.json',
        OLD / 'acceptance-runtime-r2/actor-receipt.json']
    for path in paths:
        files[str(path.relative_to(ROOT))] = dict(**F.ref(path), bytes=len(F.raw(path)))
    if len(files) > 128:
        raise ValueError('bounded_manifest')
    manifest['files'] = list(files.values())
    F.freeze(HERE / 'review/manifest.json', manifest)
    print(json.dumps({'manifest': F.ref(HERE / 'review/manifest.json'), 'files': len(files)}))

if __name__ == '__main__':
    main()
