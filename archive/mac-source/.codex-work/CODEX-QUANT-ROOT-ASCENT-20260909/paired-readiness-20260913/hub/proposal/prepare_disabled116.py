"""Refresh the existing disabled proposal only; no network or economic engine."""
import argparse
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
from urllib.parse import urlsplit
import zipfile

HERE = Path(__file__).resolve().parent
N = HERE.parent.parent
PRIOR = N.parent / 'research-operating-20260913'
PARENT = PRIOR / 'final-proposal/revisions/20260913T044409966412Z'
LEGACY = PRIOR / 'final-proposal/prepare_disabled115_r2.py'
spec = importlib.util.spec_from_file_location('disabled115_helpers', LEGACY)
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)
raw, sha, read, reference, save = legacy.raw, legacy.sha, legacy.read, legacy.reference, legacy.save
CORE_SHA = legacy.CORE_SHA
SEMANTIC_SHA = legacy.SEMANTIC_SHA
PARENT_SHA = '789b0ff1591729306c8f7d5c626f44d3e8fd76a15057a1de8f7d176d63e8e9d9'
V10_PATH = '11_packages/research_programs/carry-cashflow-development-20260909-v10/program.json'
V10_SHA = 'd970e768a4e182d18ba47a61ed9d9cfc040c598035117dcabcba7ae44f44754a'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify_release(release_dir):
    release = Path(release_dir).resolve(strict=True)
    cas_path = release / 'CAS_RECEIPT.json'
    manifest_path = release / 'local-worker-client_windows_v1_v116_manifest.json'
    package_path = release / 'local-worker-client_windows_v1_v116.zip'
    cas, manifest = read(cas_path), read(manifest_path)
    require(str(manifest['worker_version']).lstrip('Vv') == '1.1.23.116', 'final116_version_required')
    require('research_paired_calibration_v1' in manifest['capabilities'], 'paired_capability_required')
    require(sha(manifest_path.read_bytes()) == cas['manifest_sha256'], 'manifest_raw_hash')
    require(sha(raw(manifest)) == cas['manifest_identity_sha256'], 'manifest_identity_hash')
    require(package_path.stat().st_size <= 32 * 1024 * 1024, 'package_size_bound')
    require(sha(package_path.read_bytes()) == cas['package_sha256'] == manifest['package_hash'], 'package_hash')
    require(sha((release / 'local_worker_client.py').read_bytes()) == cas['source_sha256'] == manifest['source_hash'], 'source_hash')
    with zipfile.ZipFile(package_path) as package:
        names = package.namelist()
        declared = [item['path'] for item in manifest['files']]
        require(len(names) == len(set(names)) == cas['package_members'], 'duplicate_or_wrong_package_members')
        require(len(declared) == len(set(declared)) and set(names) == set(declared), 'manifest_member_set')
        for item in manifest['files']:
            path = Path(item['path'])
            require(not path.is_absolute() and '..' not in path.parts, 'member_path_scope')
            local = (release / path).resolve(strict=True)
            require(local.is_relative_to(release) and not (release / path).is_symlink(), 'member_link_scope')
            require(package.getinfo(item['path']).file_size <= 8 * 1024 * 1024, 'member_size_bound')
            require(sha(package.read(item['path'])) == item['sha256'] == sha(local.read_bytes()), 'member_hash:' + item['path'])
    require(sha((release / 'qf_paired_calibration.py').read_bytes()) == CORE_SHA, 'frozen_core_changed')
    identity = dict(version='1.1.23.116', source_hash=cas['source_sha256'],
                    package_hash=cas['package_sha256'], manifest_identity_hash=cas['manifest_identity_sha256'])
    return manifest, identity, [reference(p, role) for p, role in (
        (cas_path, 'final116_CAS_not_live_acceptance'), (manifest_path, 'final116_manifest'),
        (package_path, 'final116_verified_package'))]


def generate(release_dir=None, *, output_dir=None, registry_snapshot=None, now=None):
    """Only release_dir is needed; all outputs must remain under hub/proposal/."""
    now = now or datetime.now(timezone.utc)
    require(now.tzinfo is not None, 'timezone_required')
    output = Path(output_dir or HERE / 'revisions' / now.strftime('%Y%m%dT%H%M%S%fZ')).resolve()
    require(output.is_relative_to(HERE.resolve()) and output != HERE.resolve(), 'output_must_be_new_child_of_hub_proposal')
    require(not output.exists(), 'output_revision_already_exists')
    release = Path(release_dir or N / 'publication116/worker-v116')
    manifest, identity, release_refs = verify_release(release)
    registry_path = Path(registry_snapshot or N / 'hub/live/09_configs/research_programs_v1.json')
    registry = read(registry_path)
    active = [ref for ref in registry['programs'] if ref.get('enabled')]
    require(len(active) == 1 and active[0]['path'] == V10_PATH and active[0]['sha256'] == V10_SHA,
            'registry_not_only_expected_v10_do_not_guess_retirement')
    v10_path = N / 'hub/live' / V10_PATH
    require(sha(v10_path.read_bytes()) == V10_SHA, 'expired_v10_source_hash')
    require(datetime.fromisoformat(read(v10_path)['expires_at'].replace('Z', '+00:00')) <= now, 'v10_not_expired')
    parent = read(PARENT / 'proposal.json')
    require(sha((PARENT / 'proposal.json').read_bytes()) == PARENT_SHA, 'parent_proposal_changed')
    parent_manifest = read(PARENT / 'manifest.json')
    for name in ('task-template.json', 'program-template.json', 'actual73-quality-only.json'):
        ref = next(r for r in parent_manifest['files'] if Path(r['path']).name == name)
        require(sha((PARENT / name).read_bytes()) == ref['sha256'], 'parent_member_changed:' + name)
    task, program = read(PARENT / 'task-template.json'), read(PARENT / 'program-template.json')
    private_input = copy.deepcopy(task['params']['paired_input'])
    require('/api/research-artifact/private/' in urlsplit(private_input['url']).path, 'private_url_required')
    require(parent['event_count'] == 73 and sha(raw(parent['research_identity'])) == SEMANTIC_SHA, 'frozen_identity')
    require(task == parent['task_template_not_admissible'], 'parent_task_binding')
    frozen_task = copy.deepcopy(task)
    task['require_worker_version'] = 'V1.1.23.116'
    task['params']['require_cashflow_worker_identity'] = identity
    require(task['task_id'] is None and task['params']['paired_execution_contract']['engine_sha256'] == CORE_SHA, 'inert_frozen_task')
    for key in ('allocation_id', 'allocation_sha256', 'reopen_sha256'):
        require(task['params']['paired_execution_contract'][key] is None, 'parent_task_must_be_ungranted')
    require(task['params']['paired_input'] == private_input, 'private_input_mutation')
    require(program['budget'] == {'max_executions': 1, 'max_task_seconds': 1800}, 'bounded_program')
    require(len(program['trials']) == 1 and program['trials'][0]['research_identity'] == parent['research_identity'], 'single_frozen_trial')
    program.update(program_id='root-ascent-paired-' + SEMANTIC_SHA[:16] + '-w116-proposal',
                   expires_at=(now + timedelta(hours=24)).isoformat(),
                   enabled=False, registered=False, status='NOT_REGISTERED', owner_allocation=None,
                   paired_governance={'allocation': None, 'reopen': None}, budget_grant_status='NOT_GRANTED')
    output.mkdir(parents=True, exist_ok=False)
    task_ref = save(output / 'task-template.json', task)
    program['trials'][0]['task_payload_path'] = 'task-template.json'
    program['trials'][0]['task_payload_sha256'] = task_ref['sha256']
    program_ref = save(output / 'program-template.json', program)
    proposal = copy.deepcopy(parent)
    proposal.update(proposal_revision='disabled-worker116-readiness-refresh', generated_at=now.isoformat(),
        prior_disabled115=reference(PARENT / 'manifest.json', 'immutable_disabled115_r2'),
        worker_identity=identity, task_template_not_admissible=task, program_template=program_ref,
        status='NOT_REGISTERED', enabled=False, registered=False, allocation=None, reopen=None,
        owner_allocation=None, paired_governance={'allocation': None, 'reopen': None},
        budget_grant_status='NOT_GRANTED', actual_economic_result=None, new_economic_result=False,
        runtime_activation='Final116 local CAS verified only; loaded Worker and independent acceptance are Main evidence.',
        final116_release=release_refs,
        next_receiver='Main / existing lawful allocation and REOPEN registration, then the single program observer')
    proposal['required_conditions'] = [
        {'id':'OWNER_ALLOCATION','status':'NOT_GRANTED','condition':'One exact final116 paired development attempt; source and execution intent required.'},
        {'id':'LEGAL_REOPEN','status':'MISSING','condition':'Hermes legal REOPEN for the preserved exposed73 identity and declared execution-semantics delta; preserve old evidence.'},
        {'id':'PRIVATE_DISTRIBUTION','status':'INHERITED_EXACT_PRIVATE_REVISION','condition':'Private URL/pins are unchanged; prior publication receipts are historical. Fresh Worker116 consumption proof belongs to Main.'},
        {'id':'EXECUTION_READINESS','status':'REQUIRES_MAIN_FINAL_RUNTIME_AND_INDEPENDENT_DISPOSITION','condition':'Local CAS is not loaded runtime, claim, result or independent acceptance.'}]
    decision = {'status':'REQUEST_ONLY_NOT_GRANTED', 'decision_count':1,
        'purpose':'Frozen73 same-event legacy versus corrected sign calibration, development only; not a new independent mechanism.',
        'research_semantic_sha256':SEMANTIC_SHA, 'worker_identity':identity,
        'limits':{'max_executions':1,'max_seconds':1800,'concurrency':1,'model_calls':0,
                  'external_paid':0,'automatic_retry':False,'real_funds':False},
        'sample_class':program['sample_class'], 'allocation':None, 'reopen':None,
        'first_result_rule':'Settle the first success, negative, zero, failure or timeout once. Preserve actual full-cost base/stress results. The existing Hermes consumer decides whether sign semantics changes the prior interpretation; no rerun to positive.',
        'next_decision':'A valid result changes the next research decision; failure creates a named engineering repair. Any second economic trial needs separate lawful authorization and is never automatic.',
        'stop_conditions':['one terminal attempt','identity/input/cost mismatch','time or resource cap','authority expiry/revocation'],
        'registration_precondition':{'registry_snapshot':reference(registry_path,'read_only_registry_snapshot_not_live_authority'),
            'retire_only_enabled_pointer':copy.deepcopy(active[0]), 'retirement_action':'set enabled=false only after lawful successor registration decision',
            'expired_program_source':reference(v10_path,'hash_verified_expired_v10'),
            'preserve_all_program_files_ledger_history_and_other_entries':True,
            'max_enabled_programs_after_authorized_transition':1, 'registration_performed':False,
            'recheck_current_registry_before_any_write':True}}
    decision_ref = save(output / 'owner-decision.json', decision)
    proposal['owner_decision_request'] = decision_ref
    proposal_ref = save(output / 'proposal.json', proposal)
    # The same normal builder must still refuse the null-authority task.
    sys.path[:0] = [str(N/'hub/candidate/10_scripts'), str(N/'hub/live/10_scripts')]
    controller = legacy.import_path('research_program_controller', N/'hub/candidate/10_scripts/research_program_controller.py')
    require(controller.validate_program(program, now) == program, 'program_shape')
    try:
        controller.build_task(program, {'trial':program['trials'][0], 'research_semantic_sha256':SEMANTIC_SHA}, output)
    except (ValueError, KeyError, TypeError) as exc:
        refusal = {'refused':True, 'reason':str(exc)}
    else:
        raise ValueError('ungranted_task_unexpectedly_buildable')
    expected = copy.deepcopy(task)
    expected['require_worker_version'] = frozen_task['require_worker_version']
    expected['params']['require_cashflow_worker_identity'] = frozen_task['params']['require_cashflow_worker_identity']
    require(expected == frozen_task, 'unexpected_task_change')
    proof_ref = save(output / 'validation.json', {'status':'PASS_INERT_REFRESH', 'normal_build_refusal':refusal,
        'private_input_unchanged':True, 'research_identity_unchanged':True, 'core_sha256':CORE_SHA,
        'events':73, 'economic_engine_calls':0, 'quality_reused_not_recomputed':parent['quality_proof'],
        'prior_proposal_unchanged':sha((PARENT/'proposal.json').read_bytes()) == PARENT_SHA,
        'production_writes':False, 'registered':False, 'allocations_created':0, 'reopen_receipts_created':0})
    delivery = save(output / 'manifest.json', {'schema':'qf_disabled116_proposal_delivery_v1',
        'status':'NOT_REGISTERED_NOT_GRANTED', 'generated_at':now.isoformat(),
        'files':[proposal_ref, program_ref, task_ref, decision_ref, proof_ref], 'sources':release_refs +
        [reference(PARENT/'manifest.json','preserved_parent'),reference(LEGACY,'reused115_r2_helpers')],
        'production_writes':False, 'real_pnl_calculated':False, 'task_dispatches':0})
    return {'delivery':delivery, 'output_dir':str(output), 'status':'NOT_REGISTERED_NOT_GRANTED', 'refusal':refusal}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir',type=Path,default=N/'publication116/worker-v116')
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--registry-snapshot',type=Path)
    args=parser.parse_args()
    import json
    print(json.dumps(generate(args.release_dir,output_dir=args.output_dir,registry_snapshot=args.registry_snapshot),indent=2))
