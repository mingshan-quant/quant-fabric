"""New finite source subject from exact original material; no grant or dispatch."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
INPUT = BASE / 'inputs/new-subject-a16fd01'
OUT = Path(__file__).resolve().parents[1] / 'root'
PREFIX = '04_reports/finite-research187-20261014-r2'
WHO = 'Cloud /root finite-subject-r2 constructor'
OWNER_SHA = '4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'
WORKER = {'version': '1.1.23.187',
    'source_hash': '242be11e199167d118cfcde986119879ca73bc8df39d284e256aa458bfb32acf',
    'package_hash': '2478294c7e23f47d057aa78d71497132459dab2863ccbc7ea3161569605f4a09',
    'manifest_identity_hash': '5bb73d0574afc5115f03f54d5afbe8acb9495231c58f86955086c600deccc750'}

def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()

def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()

def save(path, value):
    raw = encoded(value) if not isinstance(value, bytes) else value
    p = OUT / path; p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.read_bytes() != raw:
        raise ValueError('subject:create_once_conflict')
    p.write_bytes(raw)
    return {'path': path, 'sha256': hashlib.sha256(raw).hexdigest()}

def obj(path):
    return json.loads(path.read_bytes())

def build():
    if OUT.exists():
        raise ValueError('subject:already_constructed_no_refreeze')
    source_index = obj(INPUT / 'SOURCE_INDEX.json')
    executable = obj(Path(__file__).resolve().parents[1] / 'metadata/ISSUER_PYTHON.json')
    assert set(executable) == {'path', 'sha256'}
    assert not Path(executable['path']).is_absolute() and '..' not in Path(executable['path']).parts
    assert len(executable['sha256']) == 64 and all(c in '0123456789abcdef' for c in executable['sha256'])
    for row in source_index['members']:
        raw = (INPUT / row['path']).read_bytes()
        assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
    receipt = obj(INPUT / 'materialized/ASSEMBLY_RECEIPT.json')
    old_plan = obj(INPUT / 'materialized/epoch-plan.json')
    assert len(old_plan['epochs']) == 1 and len(old_plan['epochs'][0]['catalog']) == 3
    current_profile_path = next((INPUT / 'current-hub/11_packages/research_supply').glob('run-source-*/profile.json'))
    current_profile = obj(current_profile_path)
    assert current_profile_path.parent.name == 'run-source-e9c577d246ad8604b8ecdfe4f5a485a941fce246d69d1ebfff3de95db5165ac6'
    current_root = obj(INPUT / 'current-hub/00_root_seed/current_root_package.json')
    root_raw = (INPUT / 'current-hub/00_root_seed/distributed_quant_self_operating_root_v9.txt').read_bytes()
    assert hashlib.sha256(root_raw).hexdigest() == current_root['sha256']
    old = INPUT / 'materialized'
    # New files live in a new source namespace. Existing market ZIPs keep their
    # original immutable paths/hash and require actual Main staging/readback.
    mapping = {r['path']: PREFIX + '/material/' + r['path'] for r in receipt['files']
        if not r['path'].endswith('.zip') and r['path'] != 'epoch-plan.json'}
    refs = {}
    for row in receipt['files']:
        path = row['path']
        if path.endswith('.zip'):
            assert any(x['path'] == path and x['sha256'] == row['sha256'] for x in source_index['market_archive_references_only'])
            refs[path] = {'path': path, 'sha256': row['sha256']}
        elif path not in {'epoch-plan.json', 'execution/engine.json'} and not path.endswith(('/program.json', '/trial.task.json')):
            raw = (old / path).read_bytes()
            assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
            refs[path] = save(mapping[path], raw)
    start = datetime.now(timezone.utc)
    rule_raw = (Path(__file__).resolve().parents[1] / 'metadata/GENERATION_RULE.json').read_bytes()
    assert hashlib.sha256(rule_raw).hexdigest() == 'e4cf04c630889b0609bc2eb54daa6fb3a7e1b2f972c09c1d813fcd28eb7f1a6f'
    rule = json.loads(rule_raw)
    assert datetime.fromisoformat(rule['registered_at']) < start
    expiry = start + timedelta(seconds=rule['scope_seconds'])
    epoch_start = start + timedelta(seconds=rule['epoch_start_offset_seconds'])
    assert (expiry-epoch_start).total_seconds() == rule['epoch_seconds'] == old_plan['epochs'][0]['limits']['max_epoch_seconds']
    stamp = lambda t: t.isoformat()
    tag = digest({'worker': WORKER, 'profile': hashlib.sha256(current_profile_path.read_bytes()).hexdigest(),
        'window': [stamp(start), stamp(expiry)], 'catalog': source_index['original_catalog_sha256']})[:16]
    profile_ref = save(PREFIX + '/current-RUN-profile.json', current_profile_path.read_bytes())
    allocation = save(PREFIX + '/ENGINEERING_PLAN_NOT_AUTHORITY.json', {
        'schema': 'finite_source_engineering_plan_not_authority_v1',
        'max_epochs': 1, 'max_executions': 3, 'max_worker_seconds': 5400,
        'sum_output_reservations_bytes': 402653184, 'max_concurrent_executions': 1,
        'shared_task_budget_cny_upper': 100, 'new_budget': False,
        'billing_remaining_cny': None, 'unknown_old_charges_retained': True,
        'numeric_resources_are_plan_not_admission': True,
        'actual_D_adopt_7754': 'FAILED_EFFECT_UNKNOWN_NO_REFUND_NO_RETRY',
        'new_owner_source_sha256': 'a7a4b0545628300caabc0efe93776ba8c807791600abfcf74688dbb7eabd212a',
        'shared_budget_source_is_task_cap_not_invented_daily_or_monthly_allowance': True,
        'grant': False, 'allocation_committed': False, 'execution_eligible': False})
    engine = {'schema_version': 'main_source_assembly_engine_descriptor_v1',
        'worker_identity': WORKER, 'native_generation_observed': '56975f6c2715451da5fc13fd1677226d',
        'freqtrade_version': '2026.8', 'RUN_profile': profile_ref,
        'economic_contract': 'unchanged actual-notional-fee-funding-slippage-v1',
        'source_assembly_only': True, 'authority': False, 'runnable': False,
        'typed_IO_Job_resources_parent_effects': 'SOURCE_ENGINEERING_IN_PROGRESS_NOT_QUALIFIED_BY_METADATA',
        'FT2026_9_is_parallel_migration_not_this_plan_gate': True}
    refs['execution/engine.json'] = save(mapping['execution/engine.json'], engine)
    catalog = []
    changes = []
    for index, item in enumerate(old_plan['epochs'][0]['catalog'], 1):
        original_program_path = item['program']['path']
        original_program = obj(old / original_program_path)
        program = deepcopy(original_program)
        trial = program['trials'][0]
        original_task_path = trial['task_payload_path']
        task = obj(old / original_task_path)
        original_task = deepcopy(task)
        assert task['params']['freqtrade_version'] == '2026.8'
        assert task['params']['cost_model'] == program['cost_model']
        original_semantic = deepcopy(trial['research_identity'])
        mechanism = original_semantic['mechanism']
        # Preserve the original semantic/candidate/stress registration identities;
        # new task/program IDs distinguish this scope, never claim new OOS.
        assert original_program['program_id'] == 'finite178-' + mechanism + '-0f5948a25e756f45'
        program['program_id'] = 'finite187-' + mechanism + '-' + tag
        program['batch_id'] = 'r10-r2-source3-20261014-' + tag
        program['expires_at'] = stamp(expiry)
        program['owner_allocation'] = allocation
        program['owner_mission_source'] = {'path': '04_reports/finite-source3-parentless/owner-source.txt', 'sha256': OWNER_SHA}
        program['review_consumer'] = 'New exact source subject; native enrollment/resources/typed execution remain separate'
        program['enabled'] = program['registered'] = False
        task['task_id'] = 'qf-finite187-' + mechanism + '-' + tag
        task['require_worker_version'] = WORKER['version']
        task['params']['require_worker_version'] = WORKER['version']
        task['params']['require_cashflow_worker_identity'] = deepcopy(WORKER)
        execution = {k: refs[v['path']] for k, v in item['execution_inputs'].items()}
        task['params']['deterministic_execution_inputs'] = execution
        contract_path = trial['strategy_contract_path']
        task['params']['candidate_contract_path'] = mapping[contract_path]
        task_ref = save(mapping[original_task_path], task)
        refs[original_task_path] = task_ref
        trial['task_payload_path'] = task_ref['path']; trial['task_payload_sha256'] = task_ref['sha256']
        trial['strategy_contract_path'] = refs[contract_path]['path']
        trial['strategy_contract_sha256'] = refs[contract_path]['sha256']
        assert trial['research_identity'] == original_semantic
        program_ref = save(mapping[original_program_path], program)
        refs[original_program_path] = program_ref
        catalog.append({'family': item['family'], 'program': program_ref,
            'dependencies': [refs[x['path']] for x in item['dependencies']], 'execution_inputs': execution})
        allowed = {'deterministic_execution_inputs','require_worker_version','require_cashflow_worker_identity','candidate_contract_path'}
        assert {k:v for k,v in task['params'].items() if k not in allowed} == {k:v for k,v in original_task['params'].items() if k not in allowed}
        changes.append({'old_program': item['program'], 'new_program': program_ref,
            'old_task': {'path': original_task_path,'sha256':hashlib.sha256((old/original_task_path).read_bytes()).hexdigest()},
            'new_task': task_ref, 'original_semantic_sha256': digest(original_semantic),
            'cost_unchanged': True, 'strategy_bytes_unchanged': True, 'old_history_changed': False})
    row = {k: deepcopy(v) for k, v in old_plan['epochs'][0].items() if k != 'catalog'}
    row.update(policy_id='economic-loop-c01-finite-det-current-' + tag,
        grant_id='unissued-current-' + tag, resource_id='unreserved-current-' + tag,
        not_before=stamp(epoch_start), expires_at=stamp(expiry), catalog=catalog)
    plan = {'schema_version': 'deterministic_finite_epoch_plan_v2', 'epochs': [row]}
    plan_ref = save(PREFIX + '/epoch-plan.json', plan)
    scope = {'schema_version':'hermes_deterministic_RUN_role_delegation_v3',
        'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','batch':'g1g2-ascent-20260926',
        'owner_source':{'path':'04_reports/finite-source3-parentless/owner-source.txt','sha256':OWNER_SHA},
        'issuer':'cloud-hub-01 / Hermes','issuer_uid':0,
        'issuer_entry':{'path':current_profile['source_directory']+'/research_deterministic_grant.py',
            'sha256':current_profile['profiles']['control']['research_deterministic_grant.py']},
        'issuer_python':executable,
        'source_pins':current_profile['profiles']['control'],
        'consumer_owners':{'main':{'path':'06_services/cloud-hub-api/main.py','sha256':'9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba'},
            'observer_candidate_bridge':{'path':'10_scripts/observer_candidate_bridge.py','sha256':'c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77'}},
        'not_before':stamp(start),'expires_at':stamp(expiry),'max_epochs':1,'max_total_executions':3,
        'limits':deepcopy(row['limits']),'operations':['issue','revoke'],'revocation_generation':1,
        'catalog_sha256':digest(plan),'epoch_plan':plan_ref,'consumer_load_profile':profile_ref}
    save(PREFIX + '/scope.precriteria.json', scope)
    save(PREFIX + '/REBIND_EVIDENCE.json', {'schema':'exact_original_finite_subject_rebind_v1',
        'source_commit':'a16fd01edc153e32699e7b101c527520d2bdecf9',
        'receipt_sha256':'c0f41662ee8db893c96de60ba1180174ddbfda157720eb7379e31df988e559f8',
        'active_root_sha256':current_root['sha256'],'RUN_source_directory':current_profile['source_directory'],
        'changes':changes,'external_market_archives':source_index['market_archive_references_only'],
        'original_39_references_preserved_or_exact_new_source_copies':True,
        'scope_before_observed':'Main02:40:42UTC ABSENT; must recheck native CAS',
        'generation_rule':{'path':'metadata/GENERATION_RULE.json','sha256':hashlib.sha256(rule_raw).hexdigest()},'old_window_not_extended':True,'new_signature':False,'grant':False})
    print(json.dumps({'root':str(OUT),'scope_path':PREFIX+'/scope.precriteria.json','planned_before_criteria':True}))

if __name__ == '__main__':
    build()
