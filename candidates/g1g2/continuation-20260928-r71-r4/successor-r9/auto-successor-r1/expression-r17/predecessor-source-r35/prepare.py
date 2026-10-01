"""Freeze source-only R35 from authenticated R31; Main invokes on actual root only."""
import argparse
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys

from contracts import (SOURCE, SOURCE_SHA, PRIOR_SHA, scope_delta, descriptor_delta,
                       owner_delta, bounded_refs, require)

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'reviewed-terminal-r31'
EXPECTED = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
                   'r71-integration/auto-successor-r1/expression-r17/predecessor-source-r35')

def helpers():
    path = HERE.parent / 'layout-resume-r24/deploy_accepted.py'
    import hashlib
    require(hashlib.sha256(path.read_bytes()).hexdigest() ==
            '1db585acab20a92ea7434bf071f043ac1003c1256442c71508f25ffe021f3a45',
            'retained_R24_helper_identity')
    recovery = HERE.parent / 'rollout-r18/deploy_accepted.py'
    require(hashlib.sha256(recovery.read_bytes()).hexdigest() ==
            '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73',
            'retained_R18_helper_identity')
    spec = importlib.util.spec_from_file_location('_r35_retained_r24', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, module.helpers()

def freeze(U, path, value):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'candidate_write_set')
    body = value if isinstance(value, bytes) else U.encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        U.require(U.raw(path) == body, 'immutable_candidate:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(body)

def main():
    require(sys.platform == 'linux' and HERE == EXPECTED, 'actual_root_only_no_Mac_execution')
    parser = argparse.ArgumentParser()
    parser.add_argument('--prior-acceptance', type=Path, required=True)
    parser.add_argument('--prior-acceptance-sha256', required=True)
    args = parser.parse_args()
    P, U = helpers()
    prior_path = OLD / 'review/manifest.json'
    require(U.sha(U.raw(prior_path)) == PRIOR_SHA, 'fixed_R31_manifest')
    actor = P.accepted(U, args.prior_acceptance, args.prior_acceptance_sha256, prior_path)
    prior = json.loads(U.raw(prior_path))
    require(prior['registry_role'] == 'CURRENT_FROZEN_DELIVERY', 'prior_role')
    before = U.raw(ROOT / '09_configs/research_programs_v1.json')
    pointer = json.loads(before)['development_supply']
    require(pointer['consumer_migration'] == U.ref(OLD / 'accepted/consumer_migration.json'),
            'current_accepted_R31_pointer')
    accepted = json.loads(U.checked(pointer['consumer_migration']))
    require(accepted['acceptance'] == U.ref(args.prior_acceptance)
            and accepted['scope'] == prior['consumer_migration_scope'], 'authenticated_prior_scope')
    scope = copy.deepcopy(prior['consumer_migration_scope'])
    original = dict(scope['replacement_source_pins'])
    for name, pin in original.items():
        require(U.sha(U.raw(ROOT / '10_scripts' / name)) == pin, 'source_CAS:' + name)
    require(U.sha(U.raw(HERE / SOURCE)) == SOURCE_SHA, 'candidate_exact_F')
    freeze(U, HERE / 'preimage' / SOURCE, U.raw(ROOT / '10_scripts' / SOURCE))
    scope['replacement_source_pins'][SOURCE] = SOURCE_SHA
    for key, reference in scope['replacement_descriptors'].items():
        require(Path(key).name == key, 'descriptor_key')
        value = descriptor_delta(json.loads(U.checked(reference)), original,
                                 scope['replacement_source_pins'])
        target = HERE / 'review' / (key + '.json')
        freeze(U, target, value)
        scope['replacement_descriptors'][key] = U.ref(target)
    scope_delta(prior['consumer_migration_scope'], scope, original)
    require(pointer['proposal_layout_resume'] == scope['proposal_layout_resume'], 'same_layout')
    freeze(U, HERE / 'review/consumer_migration_scope.json', scope)
    owners = owner_delta(prior['consumer_owner_scope'], str(OLD / 'live_probe.py'),
                         str(HERE / 'live_probe.py'), U.sha(U.raw(HERE / 'live_probe.py')))
    freeze(U, HERE / 'review/consumer_owner_scope.json', owners)
    plan = copy.deepcopy(prior['launcher_plan'])
    old_prefix = plan['new_prefix']
    new_prefix = old_prefix
    for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
        old, new = OLD / 'review' / name, HERE / 'review' / name
        require(str(old) in new_prefix and U.sha(U.raw(old)) in new_prefix, 'old_scope_prefix')
        new_prefix = new_prefix.replace(str(old), str(new)).replace(U.sha(U.raw(old)), U.sha(U.raw(new)))
    require(len(plan['launchers']) == 4, 'four_launchers')
    rows = []
    for row in plan['launchers']:
        target = Path(row['target'])
        body = U.raw(target)
        require(U.sha(body) == row['after_sha256'] and body.count(old_prefix.encode()) == 1,
                'launcher_current_CAS')
        staged = HERE / 'launchers' / target.name
        freeze(U, staged, body.replace(old_prefix.encode(), new_prefix.encode(), 1))
        freeze(U, HERE / 'preimage/launchers' / target.name, body)
        rows.append(dict(target=str(target), before_sha256=U.sha(body),
                         after_sha256=U.sha(U.raw(staged)), staged_path=str(staged.relative_to(ROOT))))
    plan.update(old_prefix=old_prefix, new_prefix=new_prefix, launchers=rows)
    freeze(U, HERE / 'review/launcher-plan.json', plan)
    freeze(U, HERE / 'review/registry-before.json', before)
    for relative, pin in prior['history_unchanged'].items():
        require(U.sha(U.raw(ROOT / relative)) == pin, 'original_history')
    manifest = {k: copy.deepcopy(prior[k]) for k in
                ('schema_version', 'task_id', 'builder', 'root_sha256', 'active_root',
                 'root_pointer', 'business_timezone', 'history_unchanged') if k in prior}
    manifest.update(manifest_id='g1g2-ascent-20260926-r35-predecessor-source-only',
        registry_role='CURRENT_FROZEN_DELIVERY', status='CURRENT_FROZEN', delivery_role='FROZEN_DELIVERY',
        generated_at=datetime.now(timezone.utc).isoformat(),
        scope='F settled_predecessor custody fix only; unchanged original economic and resource authority',
        consumer_migration_scope=scope, consumer_owner_scope=owners, launcher_plan=plan,
        prior_migration=pointer['consumer_migration'], original_source_pins=original,
        prior_manifest=U.ref(prior_path), prior_acceptance=U.ref(args.prior_acceptance),
        candidate_source=U.ref(HERE / SOURCE), changed_source_count=1,
        candidate_deployed=False, new_model_proposals=0, new_allocation=False,
        economic_promotion=False, economic_result=None)
    # Authenticated prior manifest retains its full graph; only directly used utilities are frozen here.
    paths = [HERE / name for name in (SOURCE, 'prepare.py', 'deploy.py', 'live_probe.py',
             'full_probe.py', 'contracts.py', 'test_r35.py', 'local-tests.raw.txt', 'IMPLEMENTATION_NOTES.md')]
    paths += [p for folder in ('review', 'preimage', 'launchers')
              for p in sorted((HERE / folder).rglob('*')) if p.is_file() and p.name != 'manifest.json']
    paths += [prior_path, args.prior_acceptance, ROOT / pointer['consumer_migration']['path'],
              *[ROOT / actor[k]['path'] for k in ('signature', 'registry_readback')],
              HERE.parent / 'layout-resume-r24/deploy_accepted.py',
              HERE.parent / 'layout-resume-r24/review/manifest.json',
              HERE.parent / 'rollout-r18/deploy_accepted.py',
              HERE.parent / 'parent-origin-r29-v2/research_development_publication.py',
              HERE.parent / 'descriptor-repair-r27/review/consumer_migration_scope.json']
    manifest['files'] = bounded_refs([dict(**U.ref(p), bytes=len(U.raw(p))) for p in dict.fromkeys(paths)])
    freeze(U, HERE / 'review/manifest.json', manifest)
    print(json.dumps(dict(manifest=U.ref(HERE / 'review/manifest.json'), files=len(manifest['files']),
                          signed=False, deployed=False)))

if __name__ == '__main__':
    main()
